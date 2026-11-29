"""Immutable local image normalization and engine-only OCR evidence bundles.

This additive seam has no SQLite, posting, provider or runtime write authority.
Legacy receipt OCR attachment identity and fingerprints are untouched.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import stat
import sys
import threading
import time
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any

from finance_core.intake import attachment_publication as publication
from finance_core.intake import receipt_ocr_evidence as ocr
from finance_core.intake.receipt_ocr_evidence import (
    ReceiptOcrBlock,
    ReceiptOcrEngine,
    ReceiptOcrExtractionStatus,
    ReceiptOcrLimits,
    ReceiptOcrSource,
)
from finance_core.parser_proposals.receipt_total_parser import (
    MEDIA_FIELDS_PARSER_VERSIONS,
    PARSER_VERSION_MEDIA_FIELDS_V1,
    PARSER_VERSION_MEDIA_FIELDS_V2,
    ParserOcrBlock,
    ReceiptTotalParseResult,
    parse_receipt_total,
)

CONTRACT = "receipt-media-ocr-v1"
SOURCE_BYTES = 20_000_000
PNG_BYTES = 20_000_000
PIXELS = 24_000_000
DECODED_BYTES = 134_217_728
_LARGE_RASTER_PIXELS = 50_000_000
_LARGE_RASTER_SIDE = 8192
_LARGE_PNG_SURFACE_BYTES = 192 * 1024**2
_LARGE_RASTER_POLICY = "large_raster_half_v1"
TEMP_BYTES = 268_435_456
NORMALIZATION_SECONDS = 30.0
_MAX_JSON = 8_000_000
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_OPERATION = re.compile(r"media_[A-Za-z0-9_-]{1,120}\Z")
_CODE = re.compile(r"[a-z0-9_]{1,64}\Z")
_failure_injection_hook: Callable[[str], None] | None = None
_PREVIOUS_DECODER_PARAMETERS = {
    "Pillow": "13.0.0",
    "pillow-heif": "1.8.0",
    "hevc_decoder": "libde265",
    "decode_threads": 1,
    "security_limits_disabled": False,
    "convert_hdr_to_8bit": True,
    "allowed_heif_bit_depths": [8, 10],
    "output_mode": "RGB",
    "alpha_policy": "white_matte",
    "png_compression_level": 6,
    "png_optimize": False,
    "resize": False,
    "orientation_policy": "container_once_exif_metadata_only_refused",
}
_DECODER_PARAMETERS = {**_PREVIOUS_DECODER_PARAMETERS, "resize": _LARGE_RASTER_POLICY}
_HISTORICAL_DECODER_PARAMETERS = {**_PREVIOUS_DECODER_PARAMETERS, "Pillow": "12.3.0"}
_PREVIOUS_BOUNDS = {
    "source_bytes": SOURCE_BYTES,
    "pixels": PIXELS,
    "decoded_bytes": DECODED_BYTES,
    "png_bytes": PNG_BYTES,
    "temporary_bytes": TEMP_BYTES,
    "address_space_bytes": 536_870_912,
    "cpu_seconds": 30,
    "process_count": 16,
    "open_file_count": 64,
    "stdout_bytes": 262_144,
    "stderr_bytes": 65_536,
    "termination_grace_seconds": 0.25,
    "normalization_wall_seconds": NORMALIZATION_SECONDS,
    "concurrency": 1,
}
_BOUNDS = {
    **_PREVIOUS_BOUNDS,
    "large_raster_source_pixels": _LARGE_RASTER_PIXELS,
    "large_raster_source_side": _LARGE_RASTER_SIDE,
    "large_png_surface_bytes": _LARGE_PNG_SURFACE_BYTES,
}


class ReceiptMediaError(RuntimeError):
    """Base error; malformed requests and integrity conflicts never succeed."""


class MediaIntegrityError(ReceiptMediaError):
    """Evidence, source, installed decoder or immutable identity changed."""


class MediaOperationConflictError(ReceiptMediaError):
    """An operation ID is already bound to different inputs or configuration."""


class MediaUnsupportedPlatformError(ReceiptMediaError):
    """The bounded native worker requires single-threaded Linux composition."""


class MediaWriterCloseUnknown(ReceiptMediaError):
    """The original writer and processing custody must remain held in this process."""

    def __init__(self, member: str, writer_fd: int, identity: os.stat_result | None) -> None:
        super().__init__("Receipt media writer closure could not be established")
        self.member = member
        self.writer_fd = writer_fd
        self.writer_identity = identity
        self.operation_id: str | None = None
        self._custody: ExitStack | None = None


@dataclass(frozen=True)
class MediaOcrReference:
    operation_id: str
    intent_sha256: str
    manifest_sha256: str
    original_sha256: str
    normalization_fingerprint: str
    png_sha256: str
    ocr_fingerprint: str
    ocr_result_sha256: str


@dataclass(frozen=True)
class MediaProcessingResult:
    operation_id: str
    status: str
    outcome_code: str
    reference: MediaOcrReference | None
    persistence_idempotent: bool


@dataclass(frozen=True)
class VerifiedMediaOcrEvidence:
    reference: MediaOcrReference
    manifest: dict[str, Any]
    blocks: tuple[ReceiptOcrBlock, ...]
    inventory: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class ReceiptMediaTotalFieldsV1:
    """Suggested fields and their original immutable OCR reference."""

    reference: MediaOcrReference
    ocr_status: ReceiptOcrExtractionStatus
    parser_version: str
    fields: ReceiptTotalParseResult


def _canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _inject(stage: str) -> None:
    if _failure_injection_hook is not None:
        _failure_injection_hook(stage)


def _checked_json(raw: bytes) -> dict[str, Any]:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for name, value in pairs:
            if name in result:
                raise MediaIntegrityError("Evidence has duplicate JSON keys")
            result[name] = value
        return result

    try:
        result = json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: None)
        if not isinstance(result, dict) or _canonical(result) != raw:
            raise MediaIntegrityError("Evidence JSON is not canonical")
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise MediaIntegrityError("Evidence JSON is malformed") from exc


def _identity(value: os.stat_result) -> tuple[int, ...]:
    return (
        value.st_dev,
        value.st_ino,
        value.st_mode,
        value.st_uid,
        value.st_size,
        value.st_mtime_ns,
        value.st_ctime_ns,
    )


def _regular(fd: int, *, mode: int, maximum: int) -> os.stat_result:
    value = os.fstat(fd)
    if (
        not stat.S_ISREG(value.st_mode)
        or stat.S_IMODE(value.st_mode) != mode
        or value.st_uid != os.getuid()
        or value.st_size > maximum
    ):
        raise MediaIntegrityError("Member type, ownership, mode or size is unsafe")
    return value


def _read_member(directory: int, name: str, maximum: int) -> tuple[bytes, dict[str, Any]]:
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        before = _regular(fd, mode=0o400, maximum=maximum)
        chunks = []
        count = 0
        while chunk := os.read(fd, min(65_536, maximum + 1 - count)):
            chunks.append(chunk)
            count += len(chunk)
            if count > maximum:
                raise MediaIntegrityError("Member exceeded its bounded size")
        raw = b"".join(chunks)
        after = os.fstat(fd)
        current = os.stat(name, dir_fd=directory, follow_symlinks=False)
        if _identity(before) != _identity(after) or _identity(after) != _identity(current):
            raise MediaIntegrityError("Member changed while being read")
        return raw, {
            "name": name,
            "size_bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    finally:
        os.close(fd)


class _MediaWriter:
    """Own one exclusive writer and make at most one attempt to close its descriptor."""

    def __init__(self, directory: int, name: str, access: int, *, mode: int = 0o600) -> None:
        self.name = name
        self.fd = os.open(
            name, access | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=directory
        )

    def close(self) -> None:
        fd = self.fd
        if fd < 0:
            return
        before = None
        try:
            self.fd = -1
            try:
                before = os.fstat(fd)
            except OSError:
                pass
            os.close(fd)
        except BaseException as error:
            self.fd = -1
            try:
                after = os.fstat(fd)
            except BaseException as probe:
                if isinstance(probe, OSError) and probe.errno == errno.EBADF:
                    raise error from None
            else:
                if before is not None and not os.path.samestat(before, after):
                    raise
            raise MediaWriterCloseUnknown(self.name, fd, before) from error


def _write_json(fd: int, raw: bytes) -> None:
    view = memoryview(raw)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("Evidence write made no progress")
        view = view[written:]


def _write_member(directory: int, name: str, raw: bytes, *, claim: bool = False) -> dict[str, Any]:
    """Exclusive write: incomplete files are retained and never promoted on replay."""
    if len(raw) > _MAX_JSON:
        raise MediaIntegrityError("Evidence JSON exceeded its bounded size")
    writer = _MediaWriter(directory, name, os.O_WRONLY)
    fd = writer.fd
    try:
        if claim:
            # Reserve the ID durably even if the initial claim writer cannot be closed.
            os.fsync(directory)
            _inject("after_claim_create")
        _write_json(fd, raw)
        if claim:
            _inject("after_claim_write")
        os.fsync(fd)
        os.fchmod(fd, 0o400)
        os.fsync(fd)
    finally:
        writer.close()
    os.fsync(directory)
    if claim:
        _inject("after_claim_seal")
    return {"name": name, "size_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _assert_terminal_identity(
    root: publication.StorageRootHandle, directory: int, fd: int, *, mode: int
) -> os.stat_result:
    opened = _regular(fd, mode=mode, maximum=_MAX_JSON)
    named = os.stat("result.json", dir_fd=directory, follow_symlinks=False)
    if (
        opened.st_dev != root.device
        or opened.st_nlink != 1
        or named.st_nlink != 1
        or _identity(opened) != _identity(named)
    ):
        raise MediaIntegrityError("Terminal evidence no longer matches its opened file")
    return opened


def _terminal_unsealed(root: publication.StorageRootHandle, directory: int) -> bool:
    named = os.stat("result.json", dir_fd=directory, follow_symlinks=False)
    if stat.S_IMODE(named.st_mode) != 0o600:
        return False
    fd = os.open("result.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    try:
        opened = _assert_terminal_identity(root, directory, fd, mode=0o600)
        if not os.path.samestat(named, opened):
            raise MediaIntegrityError("Unsealed terminal evidence changed while being opened")
        return True
    finally:
        os.close(fd)


def _publish_terminal(
    root: publication.StorageRootHandle,
    operation: str,
    directory: int,
    claim: _OperationClaim,
    raw: bytes,
    custody: ExitStack,
) -> int:
    if len(raw) > _MAX_JSON:
        raise MediaIntegrityError("Evidence JSON exceeded its bounded size")
    # Creation must never have the sealed mode, regardless of the caller's umask.
    writer = _MediaWriter(directory, "result.json", os.O_WRONLY, mode=0o200)
    try:
        os.fchmod(writer.fd, 0o600)
        _regular(writer.fd, mode=0o600, maximum=_MAX_JSON)
        _write_json(writer.fd, raw)
        os.fsync(writer.fd)
        os.fsync(directory)
        reader = os.open(
            "result.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
        )
        custody.callback(os.close, reader)
        opened = _assert_terminal_identity(root, directory, reader, mode=0o600)
        if not os.path.samestat(os.fstat(writer.fd), opened):
            raise MediaIntegrityError("Terminal reader does not identify its writer")
    finally:
        writer.close()

    _assert_processing(root, operation, directory, claim)
    _assert_terminal_identity(root, directory, reader, mode=0o600)
    # The original inode becomes consumable only after its writer closed successfully.
    os.fchmod(reader, 0o400)
    os.fsync(reader)
    os.fsync(directory)
    _assert_terminal_identity(root, directory, reader, mode=0o400)
    return reader


def _open_operation(root: publication.StorageRootHandle, operation: str) -> int:
    fd = os.open(operation, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=root.fd)
    try:
        _assert_operation(root, operation, fd)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _assert_operation(root: publication.StorageRootHandle, operation: str, fd: int) -> None:
    """A held descriptor is usable only while its canonical directory is held."""
    try:
        publication.assert_storage_root_identity(root)
        value = os.fstat(fd)
        current = os.stat(operation, dir_fd=root.fd, follow_symlinks=False)
        if (
            not stat.S_ISDIR(value.st_mode)
            or not stat.S_ISDIR(current.st_mode)
            or stat.S_IMODE(value.st_mode) != 0o700
            or value.st_uid != os.getuid()
            or value.st_dev != root.device
            or value.st_nlink < 2
            or value.st_nlink != current.st_nlink
            or _identity(value) != _identity(current)
        ):
            raise MediaIntegrityError("Operation directory custody was lost")
    except (OSError, publication.UnsafeStorageRootError) as exc:
        raise MediaIntegrityError("Operation directory custody is unavailable") from exc


@dataclass(frozen=True)
class _OperationClaim:
    fd: int
    identity: tuple[int, ...]
    raw: bytes


def _claim_name(operation: str) -> str:
    return operation + ".claim.json"


def _open_claim(
    root: publication.StorageRootHandle, operation: str, intent_hash: str
) -> _OperationClaim:
    fd = -1
    try:
        fd = os.open(
            _claim_name(operation),
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
            dir_fd=root.fd,
        )
        value = _regular(fd, mode=0o400, maximum=4096)
        raw, _ = _read_member(root.fd, _claim_name(operation), 4096)
        parsed = _checked_json(raw)
        if (
            set(parsed) != {"contract", "operation_id", "intent_sha256"}
            or parsed.get("contract") != "receipt-media-operation-claim-v1"
            or parsed.get("operation_id") != operation
            or not isinstance(parsed.get("intent_sha256"), str)
            or _HASH.fullmatch(parsed["intent_sha256"]) is None
        ):
            raise MediaIntegrityError("Operation claim is malformed")
        if parsed["intent_sha256"] != intent_hash:
            raise MediaOperationConflictError("Operation claim binds a different intent")
        claim = _OperationClaim(fd, _identity(value), raw)
        _assert_claim(root, operation, claim)
        return claim
    except BaseException as exc:
        if fd >= 0:
            os.close(fd)
        if isinstance(exc, OSError):
            raise MediaIntegrityError("Operation claim is missing or unsafe") from exc
        raise


def _assert_claim(
    root: publication.StorageRootHandle, operation: str, claim: _OperationClaim
) -> None:
    try:
        publication.assert_storage_root_identity(root)
        value = _regular(claim.fd, mode=0o400, maximum=4096)
        raw, _ = _read_member(root.fd, _claim_name(operation), 4096)
        current = os.stat(_claim_name(operation), dir_fd=root.fd, follow_symlinks=False)
        if (
            value.st_dev != root.device
            or value.st_nlink != 1
            or current.st_nlink != 1
            or _identity(value) != claim.identity
            or _identity(current) != claim.identity
            or raw != claim.raw
        ):
            raise MediaIntegrityError("Operation claim custody or contents changed")
    except (OSError, publication.UnsafeStorageRootError) as exc:
        raise MediaIntegrityError("Operation claim custody is unavailable") from exc


def _assert_processing(
    root: publication.StorageRootHandle, operation: str, fd: int, claim: _OperationClaim
) -> None:
    _assert_claim(root, operation, claim)
    _assert_operation(root, operation, fd)


def _platform() -> None:
    if (
        not sys.platform.startswith("linux")
        or threading.current_thread() is not threading.main_thread()
        or threading.active_count() != 1
    ):
        raise MediaUnsupportedPlatformError(
            "Media decoding requires a single-threaded Linux caller"
        )
    try:
        native_threads = len(list(Path("/proc/self/task").iterdir()))
        status = Path("/proc/self/status").read_text()
        capabilities = [
            re.search(r"^" + field + r":\s+([0-9a-fA-F]+)$", status, re.MULTILINE)
            for field in ("CapEff", "CapPrm")
        ]
        if (
            native_threads != 1
            or os.getuid() == 0
            or any(match is None or int(match[1], 16) != 0 for match in capabilities)
        ):
            raise MediaUnsupportedPlatformError(
                "Media caller requires one OS thread, nonroot UID "
                "and no permitted/effective capabilities"
            )
    except OSError as exc:
        raise MediaUnsupportedPlatformError(
            "Linux caller thread/capability evidence is unavailable"
        ) from exc


def _worker_run(
    arguments: list[str], *, pass_fds: tuple[int, ...], directory: str, deadline: float
) -> dict[str, Any]:
    _platform()
    limits = replace(
        ReceiptOcrLimits(),
        max_stdout_bytes=262_144,
        max_stderr_bytes=65_536,
        output_file_bytes=PNG_BYTES,
        open_file_count=64,
    )
    try:
        output = ocr._run_bounded_process(
            arguments,
            pass_fds=pass_fds,
            limits=limits,
            deadline=deadline,
            working_directory=directory,
            pinned_environment=True,
        )
        if output.returncode != 0:
            return {"status": "engine_failed", "outcome_code": "decoder_exit_nonzero"}
        raw = output.stdout.strip()
        return _checked_json(raw)
    except ocr.OcrDeadlineExceededError:
        return {"status": "resource_rejected", "outcome_code": "normalization_deadline"}
    except ocr.OcrResourceLimitExceededError:
        return {"status": "resource_rejected", "outcome_code": "decoder_output_limit"}
    except ocr.ReceiptOcrError:
        return {"status": "engine_failed", "outcome_code": "decoder_launch_failed"}


class ReceiptMediaProcessor:
    """Trusted fixed-root composition; requests cannot select code or limits."""

    def __init__(
        self,
        source_root: str | Path,
        evidence_root: str | Path,
        *,
        ocr_engine: ReceiptOcrEngine,
        ocr_limits: ReceiptOcrLimits = ReceiptOcrLimits(),
    ) -> None:
        if not isinstance(ocr_engine, ReceiptOcrEngine) or not isinstance(
            ocr_limits, ReceiptOcrLimits
        ):
            raise ReceiptMediaError("An explicit local OCR engine and limits are required")
        defaults = ReceiptOcrLimits()
        if any(
            getattr(ocr_limits, name) > getattr(defaults, name)
            for name in ocr_limits.__dataclass_fields__
        ):
            raise ReceiptMediaError("Media OCR limits may tighten, never enlarge, fixed defaults")
        self._source_root = Path(source_root)
        self._evidence_root = Path(evidence_root)
        identities = []
        for path in (self._source_root, self._evidence_root):
            root = publication.open_storage_root(path)
            identities.append((root.device, root.inode))
            root.close()
        if (
            self._source_root == self._evidence_root
            or self._source_root.is_relative_to(self._evidence_root)
            or self._evidence_root.is_relative_to(self._source_root)
        ):
            raise ReceiptMediaError("Source and evidence roots must be disjoint")
        self._root_identities = tuple(identities)
        self._engine, self._ocr_limits = ocr_engine, ocr_limits
        self._ocr_identity = asdict(
            ocr._validate_engine_identity(ocr_engine.identity, limits=ocr_limits)
        )
        self._worker = Path(__file__).with_name("_receipt_media_worker.py").resolve(strict=True)
        # Preserve the venv executable spelling: resolving its symlink invokes
        # the base interpreter and loses pyvenv.cfg/site-packages selection.
        self._python = Path(os.path.abspath(sys.executable))
        self._code = self._code_identity()
        observed = _worker_run(
            [str(self._python), "-I", "-B", str(self._worker), "--identity"],
            pass_fds=(),
            directory=str(self._evidence_root),
            deadline=time.monotonic() + NORMALIZATION_SECONDS,
        )
        if observed.get("status") != "identity" or not isinstance(observed.get("decoder"), dict):
            raise ReceiptMediaError(
                "Installed bounded decoder identity is unavailable: "
                + str(observed.get("outcome_code", "identity_invalid"))
            )
        self._decoder = observed["decoder"]
        if (
            self._decoder.get("packages") != {"Pillow": "13.0.0", "pillow-heif": "1.8.0"}
            or self._decoder.get("python_prefix") != sys.prefix
            or self._decoder.get("python_base_prefix") != sys.base_prefix
        ):
            raise ReceiptMediaError("Decoder Python environment differs from the trusted caller")

    def _code_identity(self) -> dict[str, str]:
        binary = self._python.resolve(strict=True)
        return {
            "worker_sha256": hashlib.sha256(self._worker.read_bytes()).hexdigest(),
            "python_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
            "python_resolved_path": str(binary),
            "python_invocation_path": str(self._python),
        }

    def _open_root(self, index: int) -> publication.StorageRootHandle:
        root = publication.open_storage_root((self._source_root, self._evidence_root)[index])
        if (root.device, root.inode) != self._root_identities[index]:
            root.close()
            raise MediaIntegrityError("Trusted root identity changed")
        return root

    def _source(
        self, root: publication.StorageRootHandle, relative: str, size: int, digest: str
    ) -> tuple[int, list[int], tuple[int, ...]]:
        parts = Path(relative).parts
        if (
            not parts
            or Path(relative).is_absolute()
            or str(Path(relative)) != relative
            or any(part in {".", ".."} for part in parts)
            or any(ord(c) < 32 for c in relative)
        ):
            raise ReceiptMediaError("Source must be a canonical relative captured path")
        parents = [os.dup(root.fd)]
        try:
            for part in parts[:-1]:
                fd = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parents[-1])
                value = os.fstat(fd)
                if (
                    stat.S_IMODE(value.st_mode) != 0o700
                    or value.st_uid != os.getuid()
                    or value.st_dev != root.device
                ):
                    os.close(fd)
                    raise MediaIntegrityError("Captured source directory is unsafe")
                parents.append(fd)
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parents[-1])
            try:
                before = _regular(fd, mode=0o400, maximum=SOURCE_BYTES)
                identity = _identity(before)
                if before.st_size != size:
                    raise MediaIntegrityError("Captured source size differs from expected identity")
                self._verify_source(fd, parents[-1], parts[-1], identity, digest)
                return fd, parents, identity
            except BaseException:
                os.close(fd)
                raise
        except BaseException:
            for parent in parents:
                os.close(parent)
            raise

    @staticmethod
    def _verify_source_tree(
        root: publication.StorageRootHandle, relative: str, parents: list[int]
    ) -> None:
        publication.assert_storage_root_identity(root)
        for index, part in enumerate(Path(relative).parts[:-1]):
            current = os.stat(part, dir_fd=parents[index], follow_symlinks=False)
            opened = os.fstat(parents[index + 1])
            if (current.st_dev, current.st_ino, current.st_mode, current.st_uid) != (
                opened.st_dev,
                opened.st_ino,
                opened.st_mode,
                opened.st_uid,
            ):
                raise MediaIntegrityError("Captured source directory path changed")

    @staticmethod
    def _verify_source(
        fd: int, parent: int, leaf: str, identity: tuple[int, ...], digest: str
    ) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        observed = hashlib.sha256()
        count = 0
        while chunk := os.read(fd, 65_536):
            observed.update(chunk)
            count += len(chunk)
            if count > SOURCE_BYTES:
                raise MediaIntegrityError("Captured source exceeds the fixed input bound")
        if (
            _identity(os.fstat(fd)) != identity
            or _identity(os.stat(leaf, dir_fd=parent, follow_symlinks=False)) != identity
            or observed.hexdigest() != digest
        ):
            raise MediaIntegrityError("Captured source bytes or path identity changed")
        os.lseek(fd, 0, os.SEEK_SET)

    def _intent(
        self,
        operation: str,
        relative: str,
        size: int,
        digest: str,
        mime: str | None,
        filename: str | None,
        received: str,
    ) -> dict[str, Any]:
        if not isinstance(operation, str) or _OPERATION.fullmatch(operation) is None:
            raise ReceiptMediaError("operation_id must be a bounded media_ ASCII token")
        if (
            not isinstance(digest, str)
            or _HASH.fullmatch(digest) is None
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size <= 0
            or size > SOURCE_BYTES
        ):
            raise ReceiptMediaError("Source identity exceeds the fixed captured-input contract")
        if received not in {"local", "telegram_photo", "telegram_document"}:
            raise ReceiptMediaError("received_via is unsupported")
        if not isinstance(relative, str) or not relative or len(relative) > 4096:
            raise ReceiptMediaError("Source relative path is malformed")
        for value in (mime, filename):
            if value is not None and (
                not isinstance(value, str)
                or not value
                or len(value) > 512
                or any(ord(c) < 32 for c in value)
            ):
                raise ReceiptMediaError("Received declarations are malformed")
        return {
            "contract": CONTRACT,
            "operation_id": operation,
            "source": {
                "relative_path": relative,
                "size_bytes": size,
                "sha256": digest,
                "declared_mime_type": mime,
                "original_filename": filename,
                "received_via": received,
            },
            "decoder": self._decoder,
            "code": self._code,
            "decoder_parameters": _DECODER_PARAMETERS,
            "bounds": _BOUNDS,
            "ocr_identity": self._ocr_identity,
            "ocr_limits": ocr._limits_payload(self._ocr_limits),
        }

    def process(
        self,
        *,
        operation_id: str,
        source_relative_path: str,
        expected_source_sha256: str,
        expected_source_size: int,
        declared_mime_type: str | None = None,
        original_filename: str | None = None,
        received_via: str = "local",
    ) -> MediaProcessingResult:
        intent = self._intent(
            operation_id,
            source_relative_path,
            expected_source_size,
            expected_source_sha256,
            declared_mime_type,
            original_filename,
            received_via,
        )
        custody = ExitStack()
        reference: MediaOcrReference | None
        try:
            source_root = self._open_root(0)
            custody.callback(source_root.close)
            evidence_root = self._open_root(1)
            custody.callback(evidence_root.close)
            source_fd, parents, source_identity = self._source(
                source_root, source_relative_path, expected_source_size, expected_source_sha256
            )
            for parent in parents:
                custody.callback(os.close, parent)
            custody.callback(os.close, source_fd)
            self._verify_source_tree(source_root, source_relative_path, parents)
            deadline = time.monotonic() + NORMALIZATION_SECONDS
            publication.acquire_storage_root_lock(
                evidence_root, deadline=deadline, clock=time.monotonic
            )
            custody.callback(publication.release_storage_root_lock, evidence_root)
            try:
                os.stat(_claim_name(operation_id), dir_fd=evidence_root.fd, follow_symlinks=False)
                new = False
            except FileNotFoundError:
                try:
                    os.stat(operation_id, dir_fd=evidence_root.fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise MediaIntegrityError("Existing operation lacks its processing claim")
                _write_member(
                    evidence_root.fd,
                    _claim_name(operation_id),
                    _canonical(
                        {
                            "contract": "receipt-media-operation-claim-v1",
                            "operation_id": operation_id,
                            "intent_sha256": _digest(intent),
                        }
                    ),
                    claim=True,
                )
                new = True
            claim = _open_claim(evidence_root, operation_id, _digest(intent))
            custody.callback(os.close, claim.fd)
            if new:
                _assert_claim(evidence_root, operation_id, claim)
                try:
                    os.mkdir(operation_id, 0o700, dir_fd=evidence_root.fd)
                except FileExistsError as exc:
                    raise MediaIntegrityError(
                        "Operation appeared after its claim was reserved"
                    ) from exc
                os.fsync(evidence_root.fd)
            try:
                operation_fd = _open_operation(evidence_root, operation_id)
            except FileNotFoundError:
                _assert_claim(evidence_root, operation_id, claim)
                self._verify_source(
                    source_fd,
                    parents[-1],
                    Path(source_relative_path).name,
                    source_identity,
                    expected_source_sha256,
                )
                self._verify_source_tree(source_root, source_relative_path, parents)
                _assert_claim(evidence_root, operation_id, claim)
                return MediaProcessingResult(
                    operation_id, "unknown", "incomplete_operation", None, True
                )
            custody.callback(os.close, operation_fd)
            if not new:
                raw, _ = _read_member(operation_fd, "intent.json", _MAX_JSON)
                if raw != _canonical(intent):
                    raise MediaOperationConflictError("Operation ID is already bound differently")
                try:
                    terminal, _ = _read_member(operation_fd, "result.json", _MAX_JSON)
                except FileNotFoundError:
                    terminal = None
                except MediaIntegrityError:
                    if not _terminal_unsealed(evidence_root, operation_fd):
                        raise
                    terminal = None
                if terminal is None:
                    _assert_processing(evidence_root, operation_id, operation_fd, claim)
                    return MediaProcessingResult(
                        operation_id, "unknown", "incomplete_operation", None, True
                    )
                result = _checked_json(terminal)
                self._verify_source(
                    source_fd,
                    parents[-1],
                    Path(source_relative_path).name,
                    source_identity,
                    expected_source_sha256,
                )
                self._verify_source_tree(source_root, source_relative_path, parents)
                publication.assert_storage_root_identity(evidence_root)
                if result.get("status") == "succeeded":
                    reference = self._reference(
                        intent, result, hashlib.sha256(terminal).hexdigest()
                    )
                    self._read_verified(operation_fd, reference)
                    _assert_processing(evidence_root, operation_id, operation_fd, claim)
                    return MediaProcessingResult(operation_id, "succeeded", "ok", reference, True)
                self._verify_terminal_failure(operation_fd, intent, result)
                _assert_processing(evidence_root, operation_id, operation_fd, claim)
                return MediaProcessingResult(
                    operation_id, result["status"], result["outcome_code"], None, True
                )
            _write_member(operation_fd, "intent.json", _canonical(intent))
            _inject("after_intent")
            _assert_processing(evidence_root, operation_id, operation_fd, claim)
            original_writer = _MediaWriter(operation_fd, "original.bin", os.O_RDWR)
            original_fd = original_writer.fd
            try:
                remaining = expected_source_size
                while remaining:
                    chunk = os.read(source_fd, min(65_536, remaining))
                    if not chunk:
                        raise MediaIntegrityError("Captured source ended before its expected size")
                    view = memoryview(chunk)
                    while view:
                        written = os.write(original_fd, view)
                        if written <= 0:
                            raise OSError("Original publication made no progress")
                        view = view[written:]
                    remaining -= len(chunk)
                os.fsync(original_fd)
                os.fchmod(original_fd, 0o400)
                os.fsync(original_fd)
                os.fsync(operation_fd)
                self._verify_source(
                    source_fd,
                    parents[-1],
                    Path(source_relative_path).name,
                    source_identity,
                    expected_source_sha256,
                )
                self._verify_source_tree(source_root, source_relative_path, parents)
                original = {
                    "name": "original.bin",
                    "size_bytes": expected_source_size,
                    "sha256": expected_source_sha256,
                }
                _inject("after_original")
                _assert_processing(evidence_root, operation_id, operation_fd, claim)
                original_writer.close()
                original_fd = os.open(
                    "original.bin", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=operation_fd
                )
                custody.callback(os.close, original_fd)
                result = self._execute(
                    evidence_root,
                    claim,
                    operation_fd,
                    intent,
                    original,
                    original_fd,
                    deadline,
                    custody,
                )
                self._verify_source(
                    source_fd,
                    parents[-1],
                    Path(source_relative_path).name,
                    source_identity,
                    expected_source_sha256,
                )
                self._verify_source_tree(source_root, source_relative_path, parents)
                publication.assert_storage_root_identity(source_root)
                publication.assert_storage_root_identity(evidence_root)
                _inject("before_terminal")
                _assert_processing(evidence_root, operation_id, operation_fd, claim)
                terminal = _canonical(result)
                terminal_fd = _publish_terminal(
                    evidence_root, operation_id, operation_fd, claim, terminal, custody
                )
                _inject("after_terminal")
                if result["status"] == "succeeded":
                    reference = self._reference(
                        intent, result, hashlib.sha256(terminal).hexdigest()
                    )
                    self._read_verified(operation_fd, reference)
                else:
                    observed, _ = _read_member(operation_fd, "result.json", _MAX_JSON)
                    if observed != terminal:
                        raise MediaIntegrityError("Sealed terminal bytes changed")
                    reference = None
                _assert_processing(evidence_root, operation_id, operation_fd, claim)
                _assert_terminal_identity(evidence_root, operation_fd, terminal_fd, mode=0o400)
                return MediaProcessingResult(
                    operation_id, result["status"], result["outcome_code"], reference, False
                )
            finally:
                original_writer.close()
        except MediaWriterCloseUnknown as error:
            error.operation_id = operation_id
            error._custody = custody.pop_all()
            raise
        finally:
            custody.close()

    def _execute(
        self,
        root: publication.StorageRootHandle,
        claim: _OperationClaim,
        directory: int,
        intent: dict[str, Any],
        original: dict[str, Any],
        original_fd: int,
        deadline: float,
        custody: ExitStack,
    ) -> dict[str, Any]:
        base = {
            "contract": CONTRACT,
            "operation_id": intent["operation_id"],
            "intent_sha256": _digest(intent),
            "original": original,
        }
        declaration = {
            key: intent["source"][key] for key in ("declared_mime_type", "original_filename")
        }
        _write_member(directory, "declaration.json", _canonical(declaration))
        declaration_fd = os.open(
            "declaration.json", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
        )
        custody.callback(os.close, declaration_fd)
        png_writer = _MediaWriter(directory, "normalized.png", os.O_RDWR)
        png_fd = png_writer.fd
        try:
            original_identity = _identity(_regular(original_fd, mode=0o400, maximum=SOURCE_BYTES))
            self._verify_source(
                original_fd, directory, "original.bin", original_identity, original["sha256"]
            )
            if self._code != self._code_identity():
                raise MediaIntegrityError("Trusted worker code identity changed")
            _assert_processing(root, intent["operation_id"], directory, claim)
            observed = _worker_run(
                [
                    str(self._python),
                    "-I",
                    "-B",
                    str(self._worker),
                    "--source-fd",
                    str(original_fd),
                    "--output-fd",
                    str(png_fd),
                    "--declaration-fd",
                    str(declaration_fd),
                ],
                pass_fds=(original_fd, png_fd, declaration_fd),
                directory=str(self._evidence_root / intent["operation_id"]),
                deadline=deadline,
            )
            self._verify_source(
                original_fd, directory, "original.bin", original_identity, original["sha256"]
            )
            _assert_processing(root, intent["operation_id"], directory, claim)
            if "usage" in observed:
                base["decoder_process_usage"] = observed["usage"]
            if "uid_tasks" in observed:
                base["decoder_uid_tasks_at_admission"] = observed["uid_tasks"]
            if observed.get("status") != "normalized":
                return self._failure(base, observed.get("status"), observed.get("outcome_code"))
            if observed.get("decoder") != self._decoder:
                return self._failure(base, "engine_failed", "decoder_identity_changed")
            if self._code != self._code_identity():
                raise MediaIntegrityError("Trusted worker code changed during normalization")
            if time.monotonic() >= deadline:
                return self._failure(base, "resource_rejected", "normalization_deadline")
            metadata = observed.get("normalization")
            self._validate_normalization(
                metadata,
                versioned_geometry=intent["decoder_parameters"]["resize"] == _LARGE_RASTER_POLICY,
            )
            assert isinstance(metadata, dict)
            os.fsync(png_fd)
            os.fchmod(png_fd, 0o400)
            os.fsync(png_fd)
            os.fsync(directory)
            # The decoder had a write descriptor; OCR receives a newly opened
            # read-only descriptor after immutable publication.
            png_writer.close()
            png_fd = os.open(
                "normalized.png", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory
            )
            custody.callback(os.close, png_fd)
            raw, png = _read_member(directory, "normalized.png", PNG_BYTES)
            png_identity = _identity(_regular(png_fd, mode=0o400, maximum=PNG_BYTES))
            self._verify_source(png_fd, directory, "normalized.png", png_identity, png["sha256"])
            self._verify_png_header(raw, metadata)
            self._temporary_bound(directory)
            if time.monotonic() >= deadline:
                return self._failure(base, "resource_rejected", "normalization_deadline")
            normalization = {
                "original": original,
                "png": png,
                "metadata": metadata,
                "decoder": self._decoder,
                "parameters": _DECODER_PARAMETERS,
                "bounds": _BOUNDS,
                "code": self._code,
            }
            normalization_fingerprint = _digest(normalization)
            base.update(
                {
                    "normalization": normalization,
                    "normalization_fingerprint": normalization_fingerprint,
                }
            )
            _inject("after_normalization")
            _assert_processing(root, intent["operation_id"], directory, claim)
            if (
                asdict(
                    ocr._validate_engine_identity(self._engine.identity, limits=self._ocr_limits)
                )
                != self._ocr_identity
            ):
                return self._failure(base, "engine_failed", "ocr_identity_changed")
            source = ReceiptOcrSource(
                png_fd,
                str(self._evidence_root / intent["operation_id"] / "normalized.png"),
                png["size_bytes"],
                png["sha256"],
                "image/png",
            )
            os.lseek(png_fd, 0, os.SEEK_SET)
            ocr_deadline = time.monotonic() + self._ocr_limits.total_timeout_seconds
            _assert_processing(root, intent["operation_id"], directory, claim)
            try:
                actual = self._engine.extract(
                    source, limits=self._ocr_limits, deadline=ocr_deadline
                )
                outcome = ocr._normalize_engine_result(actual, limits=self._ocr_limits)
                if time.monotonic() >= ocr_deadline:
                    return self._failure(base, "engine_failed", "ocr_deadline")
            except ocr.OcrDeadlineExceededError:
                return self._failure(base, "engine_failed", "ocr_deadline")
            except ocr.OcrResourceLimitExceededError:
                return self._failure(base, "resource_rejected", "ocr_resource_limit")
            except Exception:
                return self._failure(base, "engine_failed", "ocr_failed")
            _assert_processing(root, intent["operation_id"], directory, claim)
            if (
                asdict(
                    ocr._validate_engine_identity(self._engine.identity, limits=self._ocr_limits)
                )
                != self._ocr_identity
            ):
                return self._failure(base, "engine_failed", "ocr_identity_changed")
            _, reverified = _read_member(directory, "normalized.png", PNG_BYTES)
            self._verify_source(png_fd, directory, "normalized.png", png_identity, png["sha256"])
            if reverified != png:
                raise MediaIntegrityError("OCR input changed during extraction")
            original_raw, reverified_original = _read_member(
                directory, "original.bin", SOURCE_BYTES
            )
            if (
                reverified_original != original
                or hashlib.sha256(original_raw).hexdigest() != intent["source"]["sha256"]
            ):
                raise MediaIntegrityError("Original changed during extraction")
            payload = {
                "status": outcome.status.value,
                "outcome_code": outcome.outcome_code,
                "blocks": [asdict(block) for block in outcome.blocks],
            }
            result_hash = _digest(payload)
            fingerprint = _digest(
                {
                    "contract": CONTRACT,
                    "normalization_fingerprint": normalization_fingerprint,
                    "original": original,
                    "png": png,
                    "engine": self._ocr_identity,
                    "limits": ocr._limits_payload(self._ocr_limits),
                    "result_sha256": result_hash,
                    "status": payload["status"],
                }
            )
            ocr_member = _write_member(directory, "ocr.json", _canonical(payload))
            base.update(
                {
                    "ocr": {
                        "fingerprint": fingerprint,
                        "identity": self._ocr_identity,
                        "limits": ocr._limits_payload(self._ocr_limits),
                        "result_sha256": result_hash,
                        "member": ocr_member,
                    }
                }
            )
            _inject("after_ocr")
            _assert_processing(root, intent["operation_id"], directory, claim)
            if outcome.status not in {
                ReceiptOcrExtractionStatus.SUCCEEDED,
                ReceiptOcrExtractionStatus.NO_TEXT,
            }:
                return self._failure(base, "engine_failed", "ocr_engine_failed")
            return {**base, "status": "succeeded", "outcome_code": "ok"}
        finally:
            png_writer.close()

    @staticmethod
    def _failure(base: dict[str, Any], status: Any, code: Any) -> dict[str, Any]:
        if (
            status not in {"unsupported_input", "engine_failed", "resource_rejected"}
            or not isinstance(code, str)
            or _CODE.fullmatch(code) is None
        ):
            status, code = "engine_failed", "decoder_result_invalid"
        return {**base, "status": status, "outcome_code": code}

    @staticmethod
    def _temporary_bound(directory: int) -> None:
        total = 0
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.name not in {
                    "intent.json",
                    "original.bin",
                    "declaration.json",
                    "normalized.png",
                    "ocr.json",
                    "result.json",
                }:
                    raise MediaIntegrityError(
                        "Unexpected operation member is not covered by evidence"
                    )
                value = os.stat(entry.name, dir_fd=directory, follow_symlinks=False)
                if not stat.S_ISREG(value.st_mode):
                    raise MediaIntegrityError("Unexpected non-file operation member")
                total += value.st_size
        if total > TEMP_BYTES:
            raise MediaIntegrityError("Aggregate temporary space exceeded its fixed bound")

    @staticmethod
    def _validate_normalization(metadata: Any, *, versioned_geometry: bool) -> None:
        if not isinstance(metadata, dict):
            raise MediaIntegrityError("Decoder omitted normalization metadata")
        dimensions = metadata.get("dimensions")
        if (
            not isinstance(dimensions, list)
            or len(dimensions) != 2
            or any(isinstance(n, bool) or not isinstance(n, int) or n <= 0 for n in dimensions)
            or dimensions[0] * dimensions[1] > PIXELS
        ):
            raise MediaIntegrityError("Decoder geometry is invalid or exceeds its bound")
        if (
            metadata.get("frame_count") != 1
            or metadata.get("output_mode") != "RGB"
            or metadata.get("decoded_bytes") != dimensions[0] * dimensions[1] * 3
            or metadata["decoded_bytes"] > DECODED_BYTES
        ):
            raise MediaIntegrityError("Decoder output layout is invalid")
        if (
            metadata.get("alpha_policy") != "white_matte"
            or not isinstance(metadata.get("source_has_alpha"), bool)
            or metadata.get("original_bit_depth") not in {8, 10}
            or metadata.get("convert_hdr_to_8bit") is not True
            or metadata.get("detected_mime_type")
            not in {"image/jpeg", "image/png", "image/heic", "image/heif"}
        ):
            raise MediaIntegrityError("Decoder normalization policy differs from fixed parameters")
        if versioned_geometry:
            ReceiptMediaProcessor._validate_geometry_strategy(metadata, dimensions)

    @staticmethod
    def _validate_geometry_strategy(metadata: dict[str, Any], dimensions: list[int]) -> None:
        source = metadata.get("source_dimensions")
        if (
            not isinstance(source, list)
            or len(source) != 2
            or any(type(n) is not int or n <= 0 for n in source)
        ):
            raise MediaIntegrityError("Decoder source geometry is invalid")
        strategy = metadata.get("geometry_strategy")
        pixels = source[0] * source[1]
        mime = metadata["detected_mime_type"]
        if pixels <= PIXELS:
            if strategy != "none":
                raise MediaIntegrityError("Decoder geometry strategy differs from fixed policy")
            if mime in {"image/heic", "image/heif"}:
                return  # The native decoder applies container rotation and aperture.
            expected = source
        else:
            strategies = {"image/jpeg": "jpeg_decode_half_v1", "image/png": "png_box_half_v1"}
            if (
                mime not in strategies
                or strategy != strategies[mime]
                or pixels > _LARGE_RASTER_PIXELS
                or max(source) > _LARGE_RASTER_SIDE
                or (mime == "image/png" and pixels * 4 > _LARGE_PNG_SURFACE_BYTES)
                or metadata["source_has_alpha"]
                or type(metadata["original_bit_depth"]) is not int
                or metadata["original_bit_depth"] != 8
            ):
                raise MediaIntegrityError("Decoder geometry strategy differs from fixed policy")
            expected = [(n + 1) // 2 for n in source]
        orientation = metadata.get("exif_orientation")
        if orientation is not None and (
            type(orientation) is not int or orientation not in range(1, 9)
        ):
            raise MediaIntegrityError("Decoder source orientation is invalid")
        if orientation in (5, 6, 7, 8):
            expected = expected[::-1]
        if dimensions != expected:
            raise MediaIntegrityError("Decoder derivative geometry differs from fixed policy")

    @staticmethod
    def _verify_png_header(raw: bytes, metadata: dict[str, Any]) -> None:
        import struct
        import zlib

        if (
            len(raw) < 33
            or raw[:8] != b"\x89PNG\r\n\x1a\n"
            or raw[8:16] != b"\x00\x00\x00\rIHDR"
            or list(struct.unpack(">II", raw[16:24])) != metadata["dimensions"]
            or raw[24:29] != b"\x08\x02\x00\x00\x00"
        ):
            raise MediaIntegrityError("Exact PNG layout differs from decoder evidence")
        offset, saw_data, ended = 8, False, False
        while offset < len(raw):
            if len(raw) - offset < 12:
                raise MediaIntegrityError("PNG chunk is incomplete")
            length = struct.unpack_from(">I", raw, offset)[0]
            if length > len(raw) - offset - 12:
                raise MediaIntegrityError("PNG chunk exceeds bounded input")
            kind = raw[offset + 4 : offset + 8]
            if kind not in {b"IHDR", b"IDAT", b"IEND"}:
                raise MediaIntegrityError("Normalized PNG forwards unexpected metadata or chunks")
            payload_end = offset + 8 + length
            crc = struct.unpack_from(">I", raw, payload_end)[0]
            if zlib.crc32(raw[offset + 4 : payload_end]) != crc:
                raise MediaIntegrityError("PNG chunk integrity differs")
            if kind == b"IDAT":
                saw_data = True
            if kind in {b"acTL", b"fcTL", b"fdAT"}:
                raise MediaIntegrityError("Normalized PNG unexpectedly has multiple frames")
            offset = payload_end + 4
            if kind == b"IEND":
                ended = length == 0 and offset == len(raw)
                break
        if not saw_data or not ended:
            raise MediaIntegrityError("Normalized PNG is incomplete or has trailing bytes")

    @staticmethod
    def _reference(
        intent: dict[str, Any], result: dict[str, Any], manifest_hash: str
    ) -> MediaOcrReference:
        try:
            return MediaOcrReference(
                intent["operation_id"],
                _digest(intent),
                manifest_hash,
                result["original"]["sha256"],
                result["normalization_fingerprint"],
                result["normalization"]["png"]["sha256"],
                result["ocr"]["fingerprint"],
                result["ocr"]["result_sha256"],
            )
        except (KeyError, TypeError) as exc:
            raise MediaIntegrityError("Successful terminal reference is incomplete") from exc

    @classmethod
    def _verify_completed_normalization(
        cls,
        directory: int,
        intent: dict[str, Any],
        result: dict[str, Any],
        original: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        profiles = (
            (_DECODER_PARAMETERS, _BOUNDS),
            (_PREVIOUS_DECODER_PARAMETERS, _PREVIOUS_BOUNDS),
            (_HISTORICAL_DECODER_PARAMETERS, _PREVIOUS_BOUNDS),
        )
        # Historical profiles are read only and pair only with their original bounds.
        parameters = _canonical(intent.get("decoder_parameters"))
        bounds = _canonical(intent.get("bounds"))
        if (
            not any(parameters == _canonical(p) and bounds == _canonical(b) for p, b in profiles)
            or not isinstance(intent.get("decoder"), dict)
            or intent["decoder"].get("packages")
            != {
                "Pillow": intent["decoder_parameters"]["Pillow"],
                "pillow-heif": "1.8.0",
            }
        ):
            raise MediaIntegrityError("Media reference uses an unknown normalization policy")
        declaration_raw, declaration_member = _read_member(directory, "declaration.json", 4096)
        if _checked_json(declaration_raw) != {
            key: intent["source"][key] for key in ("declared_mime_type", "original_filename")
        }:
            raise MediaIntegrityError("Decoder declaration differs from received-source evidence")
        png_raw, png = _read_member(directory, "normalized.png", PNG_BYTES)
        normalization = result["normalization"]
        if not isinstance(normalization, dict):
            raise MediaIntegrityError("Recorded normalization stage is malformed")
        cls._validate_normalization(
            normalization.get("metadata"),
            versioned_geometry=intent["decoder_parameters"]["resize"] == _LARGE_RASTER_POLICY,
        )
        cls._verify_png_header(png_raw, normalization["metadata"])
        if (
            original != result["original"]
            or original != normalization["original"]
            or png != normalization["png"]
            or _digest(normalization) != result["normalization_fingerprint"]
            or original["sha256"] != intent["source"]["sha256"]
            or original["size_bytes"] != intent["source"]["size_bytes"]
        ):
            raise MediaIntegrityError("Original or exact normalized PNG binding differs")
        if (
            normalization.get("decoder") != intent["decoder"]
            or _canonical(normalization.get("parameters"))
            != _canonical(intent["decoder_parameters"])
            or _canonical(normalization.get("bounds")) != _canonical(intent["bounds"])
            or normalization.get("code") != intent["code"]
        ):
            raise MediaIntegrityError("Normalization identity differs from admitted operation")
        return declaration_member, png

    @staticmethod
    def _verify_completed_ocr(
        directory: int,
        intent: dict[str, Any],
        result: dict[str, Any],
        original: dict[str, Any],
        png: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any], tuple[ReceiptOcrBlock, ...]]:
        ocr_raw, ocr_member = _read_member(directory, "ocr.json", _MAX_JSON)
        payload = _checked_json(ocr_raw)
        info = result["ocr"]
        if not isinstance(info, dict):
            raise MediaIntegrityError("Recorded OCR stage is malformed")
        fingerprint = _digest(
            {
                "contract": CONTRACT,
                "normalization_fingerprint": result["normalization_fingerprint"],
                "original": original,
                "png": png,
                "engine": intent["ocr_identity"],
                "limits": intent["ocr_limits"],
                "result_sha256": _digest(payload),
                "status": payload["status"],
            }
        )
        if (
            info["fingerprint"] != fingerprint
            or info["identity"] != intent["ocr_identity"]
            or info["limits"] != intent["ocr_limits"]
            or info["member"] != ocr_member
            or info["result_sha256"] != _digest(payload)
        ):
            raise MediaIntegrityError("OCR input, engine, result or fingerprint differs")
        try:
            limits = ReceiptOcrLimits(**intent["ocr_limits"])
            blocks = tuple(ReceiptOcrBlock(**block) for block in payload["blocks"])
            actual = ocr.ReceiptOcrEngineResult(
                ReceiptOcrExtractionStatus(payload["status"]), blocks, payload["outcome_code"]
            )
            outcome = ocr._normalize_engine_result(actual, limits=limits)
            if payload != {
                "status": outcome.status.value,
                "outcome_code": outcome.outcome_code,
                "blocks": [asdict(block) for block in outcome.blocks],
            }:
                raise MediaIntegrityError("OCR evidence has contradictory canonical payload")
        except (KeyError, ValueError, TypeError, ocr.ReceiptOcrError) as exc:
            raise MediaIntegrityError("Canonical OCR evidence is invalid") from exc
        return payload, ocr_member, blocks

    def _verify_terminal_failure(
        self, directory: int, intent: dict[str, Any], result: dict[str, Any]
    ) -> None:
        if (
            result.get("contract") != CONTRACT
            or result.get("operation_id") != intent["operation_id"]
            or result.get("intent_sha256") != _digest(intent)
            or result.get("status")
            not in {"unsupported_input", "engine_failed", "resource_rejected"}
            or not isinstance(result.get("outcome_code"), str)
            or _CODE.fullmatch(result["outcome_code"]) is None
        ):
            raise MediaIntegrityError("Terminal failure binding is malformed")
        _, member = _read_member(directory, "original.bin", SOURCE_BYTES)
        if (
            member != result.get("original")
            or member["sha256"] != intent["source"]["sha256"]
            or member["size_bytes"] != intent["source"]["size_bytes"]
        ):
            raise MediaIntegrityError("Failed operation original integrity differs")
        try:
            if ("normalization" in result) != ("normalization_fingerprint" in result):
                raise MediaIntegrityError("Failed operation normalization stage is incomplete")
            if "normalization" in result:
                _, png = self._verify_completed_normalization(directory, intent, result, member)
                if "ocr" in result:
                    self._verify_completed_ocr(directory, intent, result, member, png)
            elif "ocr" in result:
                raise MediaIntegrityError("Failed operation OCR stage lacks normalization")
            self._temporary_bound(directory)
        except (OSError, KeyError, TypeError, ValueError) as exc:
            raise MediaIntegrityError(
                "Recorded failed-operation stage is missing or malformed"
            ) from exc

    def read_verified(self, reference: MediaOcrReference) -> VerifiedMediaOcrEvidence:
        _require_media_reference(reference)
        root = self._open_root(1)
        try:
            return _read_verified_in_root(root, reference, self._read_verified)
        finally:
            root.close()

    def read_total_fields_v1(
        self, reference: MediaOcrReference, *, expected_original_size: int | None = None
    ) -> ReceiptMediaTotalFieldsV1:
        """Read a total-level suggestion using the verified blocks' TSV hierarchy."""
        return _total_fields_from_verified(self.read_verified(reference), expected_original_size)

    @classmethod
    def _read_verified(
        cls, directory: int, reference: MediaOcrReference
    ) -> VerifiedMediaOcrEvidence:
        intent_raw, intent_member = _read_member(directory, "intent.json", _MAX_JSON)
        terminal_raw, terminal_member = _read_member(directory, "result.json", _MAX_JSON)
        if (
            intent_member["sha256"] != reference.intent_sha256
            or terminal_member["sha256"] != reference.manifest_sha256
        ):
            raise MediaIntegrityError(
                "Media reference does not bind the exact successful operation"
            )
        intent, result = _checked_json(intent_raw), _checked_json(terminal_raw)
        if (
            intent.get("contract") != CONTRACT
            or result.get("contract") != CONTRACT
            or intent.get("operation_id") != reference.operation_id
            or result.get("operation_id") != reference.operation_id
            or result.get("status") != "succeeded"
            or result.get("intent_sha256") != _digest(intent)
            or cls._reference(intent, result, terminal_member["sha256"]) != reference
        ):
            raise MediaIntegrityError(
                "Media reference does not bind the exact successful operation"
            )
        original_raw, original = _read_member(directory, "original.bin", SOURCE_BYTES)
        declaration_member, png = cls._verify_completed_normalization(
            directory, intent, result, original
        )
        payload, ocr_member, blocks = cls._verify_completed_ocr(
            directory, intent, result, original, png
        )
        if payload["status"] not in {
            ReceiptOcrExtractionStatus.SUCCEEDED.value,
            ReceiptOcrExtractionStatus.NO_TEXT.value,
        }:
            raise MediaIntegrityError("Successful terminal claims a failed OCR stage")
        if hashlib.sha256(original_raw).hexdigest() != reference.original_sha256:
            raise MediaIntegrityError("Original hash differs from requested reference")
        inventory = (intent_member, original, declaration_member, png, ocr_member, terminal_member)
        cls._temporary_bound(directory)
        return VerifiedMediaOcrEvidence(reference, result, blocks, inventory)


def _require_media_reference(reference: MediaOcrReference) -> None:
    if (
        type(reference) is not MediaOcrReference
        or type(reference.operation_id) is not str
        or _OPERATION.fullmatch(reference.operation_id) is None
    ):
        raise ReceiptMediaError("Media reference is malformed")
    for field in fields(reference):
        if field.name != "operation_id":
            value = getattr(reference, field.name)
            if type(value) is not str or _HASH.fullmatch(value) is None:
                raise ReceiptMediaError("Media reference is malformed")


def _read_verified_in_root(
    root: publication.StorageRootHandle,
    reference: MediaOcrReference,
    read_operation: Callable[[int, MediaOcrReference], VerifiedMediaOcrEvidence],
) -> VerifiedMediaOcrEvidence:
    directory = -1
    try:
        publication.acquire_storage_root_lock(
            root, deadline=time.monotonic() + NORMALIZATION_SECONDS, clock=time.monotonic
        )
        directory = _open_operation(root, reference.operation_id)
        result = read_operation(directory, reference)
        _assert_operation(root, reference.operation_id, directory)
        return result
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise MediaIntegrityError(
            "A required exact media bundle member is missing or unsafe"
        ) from exc
    finally:
        if directory >= 0:
            os.close(directory)
        publication.release_storage_root_lock(root)


def _total_fields_from_verified(
    verified: VerifiedMediaOcrEvidence,
    expected_original_size: int | None,
    *,
    parser_version: str | None = None,
) -> ReceiptMediaTotalFieldsV1:
    if expected_original_size is not None and (
        type(expected_original_size) is not int
        or expected_original_size != verified.manifest["original"]["size_bytes"]
    ):
        raise MediaIntegrityError("Verified original size differs from receipt evidence")
    # The verified terminal normalization parameters are bound to the original
    # intent. Published no-resize bundles keep their original interpretation.
    policy = verified.manifest["normalization"]["parameters"]["resize"]
    admitted_version = (
        PARSER_VERSION_MEDIA_FIELDS_V2
        if policy == _LARGE_RASTER_POLICY
        else PARSER_VERSION_MEDIA_FIELDS_V1
    )
    if parser_version is None:
        parser_version = admitted_version
    elif type(parser_version) is not str or parser_version not in (
        PARSER_VERSION_MEDIA_FIELDS_V1,
        admitted_version,
    ):
        raise MediaIntegrityError("Retained parser version differs from admitted receipt evidence")
    status = (
        ReceiptOcrExtractionStatus.SUCCEEDED
        if verified.blocks
        else ReceiptOcrExtractionStatus.NO_TEXT
    )
    blocks = tuple(
        ParserOcrBlock(
            sequence_index=block.sequence_index,
            page_index=block.page_index,
            text=block.text,
            left=block.left,
            top=block.top,
            engine_line_index=block.engine_line_index,
            confidence_scaled=block.confidence_scaled,
            engine_block_index=block.engine_block_index,
            engine_paragraph_index=block.engine_paragraph_index,
            height=block.height,
        )
        for block in verified.blocks
    )
    try:
        fields = parse_receipt_total(
            blocks,
            extraction_status=status.value,
            parser_version=parser_version,
        )
    except ValueError as exc:
        raise ReceiptMediaError("Verified OCR evidence has no complete TSV layout") from exc
    return ReceiptMediaTotalFieldsV1(verified.reference, status, parser_version, fields)


def _read_retained_media_evidence(
    evidence_root: str | Path, reference: MediaOcrReference
) -> VerifiedMediaOcrEvidence:
    _require_media_reference(reference)
    root = publication.open_storage_root(evidence_root)
    try:
        return _read_verified_in_root(root, reference, ReceiptMediaProcessor._read_verified)
    finally:
        root.close()


def read_retained_media_total_fields_v1(
    evidence_root: str | Path,
    reference: MediaOcrReference,
    *,
    expected_original_size: int,
    parser_version: str | None = None,
) -> ReceiptMediaTotalFieldsV1:
    """Verify and parse an already authenticated reference from a staged archive cut."""
    _require_media_reference(reference)
    if type(expected_original_size) is not int or not 0 < expected_original_size <= SOURCE_BYTES:
        raise ReceiptMediaError("Exact expected original size is required")
    verified = _read_retained_media_evidence(evidence_root, reference)
    return _total_fields_from_verified(
        verified, expected_original_size, parser_version=parser_version
    )


__all__ = [
    "MEDIA_FIELDS_PARSER_VERSIONS",
    "PARSER_VERSION_MEDIA_FIELDS_V1",
    "PARSER_VERSION_MEDIA_FIELDS_V2",
    "ReceiptMediaProcessor",
    "ReceiptMediaError",
    "MediaIntegrityError",
    "MediaOperationConflictError",
    "MediaUnsupportedPlatformError",
    "MediaWriterCloseUnknown",
    "MediaOcrReference",
    "MediaProcessingResult",
    "VerifiedMediaOcrEvidence",
    "ReceiptMediaTotalFieldsV1",
    "read_retained_media_total_fields_v1",
]
