# Immutable local receipt media and OCR evidence v1

`finance_core.intake.receipt_media` provides an additive, local media evidence
seam. It retains the **bytes actually received**, normalizes one supported
static image to PNG, invokes the explicit local OCR engine on that exact PNG,
and publishes an immutable, replayable reference. Suggested fields can be read
from that reference. The processor has no database, proposal persistence,
confirmation, final-fact, provider, Telegram or runtime operations.

Install the optional `finance-core[media]` extra: `Pillow==13.0.0` and
`pillow-heif==1.8.0`. Base Core imports and existing consumers retain their
existing dependency contract. The native worker requires Linux and a
single-threaded caller. Actual Ubuntu 24.04 qualification is separate from
unit tests with synthetic decoder or OCR fault adapters.

## Execution and historical read compatibility

New decoding uses the `large_raster_half_v1` resize policy with the exact
Pillow 13.0.0 and pillow-heif 1.8.0 installation. `read_verified()` also
admits the complete former no-resize parameter profiles for Pillow 12.3.0 and
13.0.0, each paired with the original bounds and exact JSON value types. It
checks every original, declaration, PNG, OCR and terminal member, along with
their hashes, links, permissions and operation custody. Historical reads verify
the original fingerprints using the evidence already retained.

Reusing an old operation ID with a new decoder/code installation conflicts,
including an old failed or UNKNOWN operation. It cannot retry decoding under
the former version. A new operation needs a distinct ID and records its own
new intent and normalization fingerprints even when pixels are identical.
No public request can select an older decoder or alter the admitted profile.

## Trusted composition and captured input

```python
from finance_core.intake.receipt_media import ReceiptMediaProcessor

processor = ReceiptMediaProcessor(
    "/absolute/private/captured-sources",  # existing, current-user-owned 0700
    "/absolute/private/media-evidence",   # existing, disjoint, owned 0700
    ocr_engine=explicit_local_engine,
)
result = processor.process(
    operation_id="media_example_1",
    source_relative_path="received.png",  # captured regular file, mode 0400
    expected_source_sha256=received_sha256,
    expected_source_size=received_size,
    declared_mime_type="image/png",
    original_filename="received.png",
    received_via="telegram_photo",
)
if result.reference is not None:
    verified = processor.read_verified(result.reference)
    # When the OCR output supplies complete TSV hierarchy:
    suggested = processor.read_total_fields_v1(result.reference)
```

The composition fixes the source/evidence roots, local OCR identity/limits,
installed decoder, interpreter, helper, normalization parameters and budgets.
A request cannot choose code, an interpreter, a module, an OCR engine or a
budget. Installation and the OS owner are trusted; installed decoder code and
native library bytes, versions and helper/interpreter hashes are recorded in
the operation identity. This is not a cryptographic attestation against a
malicious OS owner.

Paths are relative to the held source root. Source directories are private
0700, source files are current-user-owned regular 0400 files, and symlink
traversal is refused. Expected size/hash must agree with the current opened
source. Original bytes are reverified after copying and processing; source
root and nested directory path identities must still agree with held handles.
The caller supplies captured local input; this API does not download files.

`received_via` is `local`, `telegram_photo` or `telegram_document`. These are
provenance descriptions only. A Telegram photo may already have been
transcoded before receipt. The retained copy does not claim to be an unseen
camera original. Source-event/channel authentication and later proposal
lifecycle integration remain separate consumer responsibilities.

## Supported subset and fixed normalization

JPEG and PNG require agreeing actual format, declared MIME and filename,
strict decoding, and one frame. Valid EXIF orientations 1–8 are applied once.
Malformed or conflicting EXIF/XMP orientation is refused. XMP-only nondefault
raster orientation is explicitly ambiguous rather than substituted for EXIF.
Only the validated raw TIFF orientation entry counts as EXIF evidence; Pillow's
XMP-to-EXIF synthesis does not. Metadata is observed after strict raster load,
including PNG eXIf chunks following IDAT, with geometry checked before loading.
The validated orientation selects one fixed pixel transpose directly.
APNG and unsupported pixel layouts are refused.

Static HEVC HEIC/HEIF requires exactly one top-level image. Sequence brands or
a track container (`moov`), multiple top-level images, unsupported codecs and
bit depths are refused. The pinned native decoder exposes the primary item's
ordered `irot`, `imir` and `clap` properties. libheif applies these normative
container transforms exactly once. Original EXIF/XMP orientation is observed
before the binding clears it; it is recorded and removed from the derivative.
Descriptive HEIF metadata does not authorize a second rotation. Nondefault
EXIF/XMP without `irot`/`imir` returns
`unsupported_input / ambiguous_orientation`. Malformed and internally
contradictory direction metadata is refused.

HEIF 8/10-bit inputs use the explicit fixed `convert_hdr_to_8bit=True` policy.
Original bit depth and observed color/profile identity are retained. The PNG
is RGB8, compression level 6, `optimize=False`, with no metadata forwarded.
Alpha is composited onto an explicit fixed white matte so invisible RGB cannot
become visible receipt amounts merely by dropping alpha. This policy is bound
in the parameters and normalization metadata.
Raster sources of up to 24,000,000 pixels retain their original resolution.
Static JPEG and PNG can use the large raster policy above 24,000,000 pixels
and up to 50,000,000 pixels, with a limit of 8,192 pixels on either side.

- The 8-bit baseline three-component JPEG path requests native half-resolution
  decoding and checks the actual reduced dimensions before loading pixels.
- The noninterlaced RGB8 PNG path checks the four-byte-per-pixel RGB memory
  surface before load, applies a fixed two-by-two box reduction and releases
  the source surface before orientation or encoding. PNG with transparency
  or animation is outside this path.

Both paths round each half dimension up when the source dimension is odd, then
apply the validated EXIF orientation once. The manifest binds unrotated
`source_dimensions`, final PNG `dimensions`, and `geometry_strategy`, with values
`jpeg_decode_half_v1`, `png_box_half_v1` or `none`. HEIF aperture and orientation
continue to be recorded as container transforms. Oversize HEIC/HEIF, unsupported
large raster layouts, and requests that exceed processing limits remain
eligible for a consumer's manual completion flow with the received bytes
retained. Reduced resolution can affect OCR of fine details.

## Independent resource boundaries

| Resource | Fixed media bound |
| --- | ---: |
| Actual captured input | 20,000,000 bytes |
| Decoded image pixels | 24,000,000 |
| Decoded plane bytes | 134,217,728 |
| Large JPEG/PNG source pixels | 50,000,000 |
| Large JPEG/PNG source longest side | 8,192 pixels |
| Large PNG RGB source surface | 201,326,592 bytes |
| PNG derivative | 20,000,000 bytes |
| Aggregate operation temporary files | 268,435,456 bytes |
| Decoder address space | 536,870,912 bytes |
| Decoder CPU | 30 seconds |
| Normalization wall budget, shared by launch/decode/transform/PNG verification | 30 seconds |
| Decoder threads and operation concurrency per evidence root | 1 |

Decoder stdout/stderr, metadata and manifest sizes have separate bounds.
The worker invokes the constructing interpreter using its absolute executable
spelling, preserving virtual-environment selection. The resolved binary hash
and target, invocation path, observed Python prefixes and installed native
package closure are bound; another Python environment is refused.
The decoder uses `RLIMIT_NPROC=16`, `RLIMIT_NOFILE=64`, stdout 262,144 bytes,
stderr 65,536 bytes and a 0.25-second termination grace. UID-wide process/thread
headroom is checked before native loading; root media execution is refused.
Before a `preexec_fn` launch the Linux caller must have exactly one OS thread
and zero permitted/effective capabilities. Python's active thread count is
also checked. This caller condition, the decoder's configured thread count
and UID-wide `RLIMIT_NPROC=16` are distinct; the policy does not claim the
native decoder can never create an internal OS thread.
Dimensions and decoded bytes are checked before/after decoding; image size
can change during HEIF transformation. PNG signature, geometry, RGB8 layout,
chunk CRCs and complete ending are checked without a second native decode.
Fixed worker code writes only its passed output descriptor. The complete
process group is terminated/reaped on deadlines/output bounds and after
normal exit. Native process failures never widen a budget or retry.

OCR retains its own `ReceiptOcrLimits` and separate default 30-second budget.
Trusted composition may tighten these defaults, but cannot enlarge any bound.
The actual `ReceiptOcrSource` names the immutable opened PNG, `image/png`, its
exact hash and size. The original and PNG descriptors supplied to children
are read-only after publication. The engine identity must remain fixed.
Canonical returned blocks/status/outcome are persisted; OCR output remains
untrusted evidence. `no_text` is a completed OCR evidence result, not proof
that a receipt proposal can be constructed.

## Durable operation and terminal states

A root owner lock serializes operation processing. Each `media_` operation ID
first reserves an exclusive root-level `<operation_id>.claim.json`. Its
canonical `receipt-media-operation-claim-v1` payload contains only the operation
ID and intent SHA-256, without absolute paths or filesystem inode numbers.
Creation uses `O_EXCL`/`O_NOFOLLOW`. The root is synced after reservation so
the new name survives a failure while writing or closing the claim. The claim
uses 0600 writing, file fsync, 0400 sealing, another file fsync and root fsync
before creating the operation directory.
The claim is read with a 4096-byte bound. Its held descriptor, canonical
pathname, immutable bytes, owner/mode, device/inode and single link are
reverified at processing custody checkpoints and before returns.
The operation then gets a new private 0700 directory with an exclusive immutable `intent.json`.
The intent binds actual source identity/declarations, decoder/code identity,
normalization parameters/bounds and OCR identity/limits. Original bytes are
copied and fsynced at `original.bin`, mode 0400, before native work begins.
Complete evidence members use exclusive no-overwrite creation, file fsync,
0400 sealing and directory fsync. No source or existing member is overwritten.
The held operation directory must continue to match its canonical root/name,
device, inode, private owner/mode and directory link count. Custody is
checked before native/OCR path use, terminal publication and every return,
including replay and fresh reference reads. A moved, replaced or symlinked
operation refuses; its existing evidence remains available for inspection.
An existing claim with a missing operation directory returns UNKNOWN without
creating a directory or invoking decoder/OCR. An existing directory without
its claim refuses processing; there is no automatic adoption or repair.
Partial, malformed, mismatched, unsafe or changed claims are retained and
refused. A claim-only interrupted reservation also prevents a fresh instance
from silently retrying the operation ID. The trusted OS owner can intentionally
delete both reservation and operation state; this contract does not claim
protection against that deliberate deletion.

Each writer is closed at most once. If its close fails and the caller cannot
establish that the original descriptor closed, `process()` raises
`MediaWriterCloseUnknown`. The exception retains the original write descriptor,
operation custody and storage-root lock in the same process. The caller must
retain this object in its held owner and suspend further work. Automatic
cleanup, retry or lock reacquisition is unsafe in this state.

Successful completion includes `normalized.png`, canonical `ocr.json` and a
terminal `result.json`. The processor reserves the name without read permission
and sets 0600 explicitly before writing. The processor holds a separate
read-only descriptor to that exact file.
After synchronizing the contents and directory and confirming that the writer
closed successfully, it seals the same inode at 0400 through that descriptor,
synchronizes the file and directory again, and checks the held terminal identity.
A valid 0600 terminal stays incomplete on replay. Evidence readers require a
fully verified 0400 terminal. A sync failure after sealing prevents the first
call from succeeding. Later replay still has to verify the entire result and
its evidence. The result records exact normalization metadata,
derivative identity, normalization fingerprint, OCR identity/input
fingerprint and OCR result digest.
The completed OCR fingerprint includes its actual canonical result digest and
status in addition to the exact input, normalization, engine and limits.
Decoder process wall/CPU/peak-RSS observations are retained when the worker can
report them. Process termination
may prevent self-reported usage; a failure code is not invented usage proof.

`MediaProcessingResult` exposes `operation_id`, `status`, `outcome_code`,
`reference` and `persistence_idempotent`. Successful identical replay verifies
the retained original, current captured source and complete successful bundle
and returns its original reference without invoking either decoder or OCR.
Changed source/declarations/engine/limits/parameters cannot reuse that operation.

Decoder refusals, resource rejection and OCR errors publish terminal
`unsupported_input`, `resource_rejected` or `engine_failed` results with a
sanitized reason and retained original. Identical replay returns that terminal
failure and does not retry. Replay verifies every completed stage explicitly
recorded by the failure, including its exact PNG, normalization parameters and
fingerprint, and actual canonical OCR result/status/member/fingerprint when
present. Missing or contradictory recorded stages refuse. Unrecorded partial
work files do not gain a completeness claim. A durable intent without a completed terminal
result returns `unknown / incomplete_operation`; partial/malformed publication
or an integrity conflict refuses. Work files, original and intent remain
available for inspection. No missing terminal automatically reruns OCR or
promotes a partial PNG. A deliberate new attempt must receive a different
operation ID, preserving prior evidence.

## Exact reference and export unit

`MediaOcrReference` binds operation ID, intent SHA, terminal manifest SHA,
original SHA, normalization fingerprint, PNG SHA, OCR fingerprint and OCR
result SHA. `read_verified(reference)` reopens the trusted evidence root and
checks the reference, canonical manifests, immutable modes, member hashes,
normalization policy/metadata, precise OCR links and canonical blocks. A
caller-created DTO is a request to verify evidence, never a verified
capability by itself. Missing, wrong or tampered references/members refuse.

`read_total_fields_v1(reference)` verifies the same complete bundle before
reading total, currency, date and merchant suggestions. It requires complete
TSV positions and hierarchy for text-bearing results and returns the original
reference, OCR status, parser version, and the parser's field excerpts and
block indexes. The verified `large_raster_half_v1` normalization policy uses
`media-fields-v2`. Published no-resize profiles use `media-fields-v1`.
`no_text` leaves all fields empty. A numeric total line must contain one
complete unsigned amount after the total label, with an explicit currency
marker for the amount to resolve. Conflicts, split digits, negative totals,
and unrecognized formatting leave the amount unresolved, even if a
different line contains a well-formed total. The read uses a fixed decimal
context and accepts explicit MYR under the Money Contract, including
`RM12.34` and `RM 12.34`, while preserving the original evidence excerpt.
Version `media-fields-v2` also checks independent Chinese total rows headed by
`合计`, `合計`, `总计`, or `總計` within the verified TSV hierarchy, including
labels the engine splits into separate words. A different amount, conflicting
currency markers, or malformed amount on such a row leaves both amount and
currency unresolved for manual completion. Repeating the same amount without
a currency marker leaves the explicit currency and evidence from the English
total eligible for suggestion. The Chinese rows corroborate the English total.
When corroborating an English total, the parser checks every numeric row that
begins with one of these labels. Unrecognized currency notation and annotations
on a total keep it pending for manual completion. Explicit standalone subtotals,
taxes, discounts, counts, points, and percentages are excluded.
The legacy parser versions `v1` and `v2` retain their original interpretation.

Other engine layouts and unavailable or failed media references require a
consumer's manual completion flow. This read invokes neither decoder nor
OCR. Suggested fields are inputs to the later review and confirmation flow.
Reference reads do not require the processing claim: the six-member evidence
bundle remains portable and can be copied into a trusted reader-only root.
Resuming processing after a root copy/restore requires preserving all claims
and operation directories, including claim-only UNKNOWN reservations. A
six-member-only copy can verify references but cannot be adopted for processing.
The returned manifest and inventory are ordinary projection dictionaries;
changing them does not modify durable evidence or authorize an effect. A
consumer must reopen the frozen reference before making an evidence-bound
decision.

`VerifiedMediaOcrEvidence` contains the verified reference, terminal manifest,
typed blocks and complete required member inventory: `intent.json`,
`original.bin`, `declaration.json`, `normalized.png`, `ocr.json`, `result.json`.
An export/backup of this successful seam must copy and verify the entire unit;
retaining only its PNG loses original and processing evidence. The reference
is relative to the trusted evidence root and can be reopened after an exact
verified copy. Retained incomplete/failure operation directories must also be
preserved rather than silently reclaimed as successful units.

Existing `receipt_ocr_extractions`, original attachment/source hashes, proposal
source bindings and managed snapshot inventory remain unchanged. They do not
automatically consume or back up this new bundle. A later consumer must
explicitly verify this reference and link its original source-event identity
and exact normalized OCR result; it must not pretend the legacy OCR API
consumed the PNG or alias the derivative as the received original.

## Read-only receipt review preparation

`ReceiptReviewReaderV1.prepare(source_id)` reads the original receipt and its
manual draft on one protected ledger snapshot. The installed evidence port
authenticates the reply choosing the payment account and the separate reply
giving the amount actually debited. Core checks their order and links to the
draft, compares the selected account and opening against the current ledger,
and validates both the receipt total and actual debit in their own currencies.
The account shown in the delivered debit question must match the account
chosen in the earlier question.

`completed(source_id)` adds the category from a separate authenticated reply.
The evidence port derives the purpose and complete target from the original
delivered question. Core compares it to the target of the current preparation.
The port receives a receipt lookup identity and must authenticate the original
question and reply before returning the target.

Both reads accept the same optional verified processor and reference as the
payment handoff. Core reopens the OCR members before the protected transaction
and checks the original again inside it. The retained account question must
identify the exact whole draft, including its OCR and manual evidence. A later
change to either source requires a new payment question. An OCR-only draft
still needs the separately authenticated account selection, debit and category.

For detached verification, `read_retained_media_total_fields_v1` reads the
same six members from a private staged evidence root using the reference and
original size selected by the authenticated archive cut. It verifies the member
bytes and runs the same deterministic parser as the live read using the
staged members and archived reference.

`LedgerReader.receipt_retained_fields_v1(source_id, evidence_root, reference)`
binds those members to the authenticated captured message. Use
`receipt_retained_whole_draft_v1` with the same inputs to recover the original
manual replies alongside OCR. The application must supply the reference and
staging root selected by its verified archive. Core checks the derived operation
ID, original image digest and size before combining evidence. It refuses a
reference belonging to another message, even if the image bytes are identical.

The payment handoff and `ReceiptReviewReaderV1` accept
`retained_evidence_root` with the exact archived reference for the same
preparation. The processor and archive input are mutually exclusive. With a
complete authenticated fields reply, `expense_candidate` links the original
receipt and rendered movement values to the exact payment preparation and
reply. Receipt total and actual debit retain their own currencies. The
candidate leaves actual debit time unknown when no debit date was supplied.
The operation is read-only. A separately delivered review and its independent
confirmation are required before posting.

Where there is an active opening, an explicitly stated debit date strictly
after that opening determines that the debit was excluded. For an earlier or
same-day debit, the reply must include the user's inclusion answer. When both
are supplied, the review preserves the date and checks it against the answer
and the earlier authenticated report of the completed debit. The printed
receipt date alone does not determine the account's balance treatment.
Unknown fields remain pending. These reads prepare review inputs.
Posting still requires a separate delivered confirmation card and guarded
finalization.

### Guarded posting for a complete manual receipt

The admitted daily movement API starts a receipt expense with
`propose_manual_receipt_expense(source_id, fields_reply, operation_id)`.
The `ReceiptJournalReplyRefV1` selects the exact category and coverage reply
by its journal sequence, response ID and hash, message ID and update ID.
Core reads the original media source and the manual, account, debit and
category evidence from `receipt_retained_manual_history_v1`. It derives the
ordinary expense values and checks the account and opening at the ledger
event immediately preceding the proposal event. The proposal binds that
ledger position and the authenticated receipt history.

The daily API prepares the complete card, records its delivery, and accepts
a separate confirmation. The `receipt_card_delivery_v1` and
`receipt_confirm_action_v1` callbacks resolve original transport evidence
by immutable evidence ID. They authenticate the actor and client, the
full card and its delivered message, and the human confirmation that quoted
that message. The confirmation retains its own response, message and update
identity and binds the quoted message to its original delivery response.
`receipt_manual_fields_reply_at_v1` resolves the latest eligible complete
manual revision at the exact confirmation update during historical readback.
A current write also checks the latest revision and account dependency
before the shared guarded movement finalization.

The final fact uses the ordinary daily expense format and links to the typed
receipt source. The reviewed receipt total and actual debit remain separate
values. Same-generation reopen and exact operation replay return the original
confirmation and fact. Receipt-origin corrections and reversals require a
separate typed path.

Snapshot sealing authenticates receipt evidence in the admitted source
transaction and compares the complete logical database and lifecycle
inventory with a separately opened immutable copy. Independent historical
verification takes a `ReceiptSnapshotLookupV1` bound to the exact
`SnapshotCut`. The application authenticates the original historical
journal and attachment before supplying the lookup. Core verifies the
cut and passes only evidence identities to the receipt lookup. Native
detached recovery admission remains unavailable for typed receipts.

### Guarded posting from retained OCR

`ReceiptReviewReaderV1.retained_ocr_expense` rebuilds one original whole
draft from a signed receipt registration and its timed reply history. The
installed lookup authenticates the prepared and closed registration, binds
their identical inventory to the signed payment question, and selects the
private retained evidence root. Core reopens all six immutable members,
checks the complete signed inventory, and parses the verified OCR blocks.
The root path is independent of the expense identity. A verified archive can
supply the same original members from its own read-only custody.

The whole draft can contain only OCR fields, a combination of OCR fields
and authenticated manual answers, or complete manual original fields when
the successfully processed image has no text. Core preserves the origin
of every field. The retained payment, actual debit, category and opening
coverage still come from their separately authenticated original replies.

The daily movement API starts the guarded path with
`propose_ocr_receipt_expense(source_id, fields_reply, operation_id)`.
The typed OCR proposal commits the exact registration and reply history.
The OCR card requires an independently authenticated confirmation of the
exact delivered message. Core rechecks the current account, opening and
OCR draft before applying the ordinary expense fact. The historical
`ReceiptOcrSnapshotLookupV1` also supplies the original OCR receipt history
and the latest eligible OCR revision at the exact confirmation update.

## Primary decoder contracts

The [libheif API](https://raw.githubusercontent.com/strukturag/libheif/v1.17.6/libheif/heif.h)
defines top-level image counts and normative geometry transformation during
decode. The [binding's orientation contract](https://pillow-heif.readthedocs.io/en/stable/workaround-orientation.html)
distinguishes descriptive EXIF/XMP from container transformation. The pinned
[1.8.0 native source](https://raw.githubusercontent.com/bigcat88/pillow_heif/v1.8.0/pillow_heif/_pillow_heif.c)
exposes ordered actual primary transformation properties. Real acceptance
requires asymmetric pixel/geometry vectors, 10-bit readable-content evidence,
actual local OCR, refusal/replay/resource/crash coverage and an exact installed
Ubuntu worker run; an earlier CLI decoder proof is not this binding's proof.


### Capture the original receipt in an admitted ledger

`LedgerService.capture_receipt_v1(evidence_id, operation_id)` consumes an exact
`VerifiedReceiptSourceV1` from the adapter's `receipt_source_v1(conn, evidence_id)`
read callback. The adapter supplies the hash of the original message, a unique
source key in the `receipt:v1:` namespace, the exact caption even when empty,
the received attachment's byte count and SHA-256, and the original actor and
timestamp. The adapter reopens its original message and attachment separately
on verification. The caption and the attachment have separate identities,
and OCR output does not serve as the original caption.

Core stores the original receipt identity in the capture event and compares it
with the adapter's evidence during protected audit and independent snapshot
readback. `LedgerReader.receipt_source_v1(source_id)` returns the verified
receipt origin. Exact replay returns the original source reference. Separate
messages can carry identical image bytes and still have separate source
references. New text captures reserve the receipt namespace for typed sources.
Exact replay of a historical text capture still uses its original contract.

Capturing a receipt adds no financial fact. Receipt-derived draft proposals and
their verification are delivered in separate versioned entry points. Existing
text proposal entry points require their original text source. Native legacy
expense recovery material explicitly rejects ledgers with typed receipt sources.
Archive composition must register the attachment and its original message
evidence before enabling this entry point in an installed application.

Use `receipt_media_operation_id_v1(source)` for OCR on a captured receipt. The
operation ID binds the authenticated source, including its original message
and the received image digest. `LedgerReader.receipt_fields_v1` first verifies
that source and then checks the original downloaded digest and derived
operation identity before reopening and parsing the media evidence. Two
independent messages with byte-identical images keep separate OCR identities.
The returned suggestions include their parser evidence and carry no write
authority. OCR absence or ambiguity remains eligible for manual completion.
When reopening a signed OCR registration for archive, draft, payment or review
readback, use its authenticated `parser_version`. A signed `media-fields-v1`
registration keeps its original interpretation. A `media-fields-v2` registration
requires an evidence bundle whose verified normalization policy admits it.

`LedgerReader.receipt_whole_draft_v1` reads those suggestions together with
authenticated manual replies for that original message. It labels each displayed
field with its source and retains the OCR block references and manual reply spans
separately. An explicit manual value takes precedence for that field. The draft
leaves unsupported currency or invalid amount precision unresolved, including
when an explicit currency changes how an OCR amount can be interpreted. When
the verified OCR supplies the effective currency, a later authenticated
reply can correct a manual amount that is invalid in that currency. The
original reply remains in the draft history. An OCR merchant that cannot be
used in an expense review remains unresolved until an authenticated reply
supplies a valid merchant. The OCR value remains in the retained evidence.
Media verification remains outside the protected SQLite read transaction.

The installed evidence port reads manual replies inside the same protected
transaction as the original receipt. The draft retains the exact original
and supplemental replies and points each current field to its reply and span.
The payment handoff offers account choices only when the reported receipt
total is positive and uses a valid precision for its currency. An invalid
amount or unsupported currency leaves the receipt pending and returns its
own state. An authenticated later reply can replace that unresolved value
in the same draft. The earlier reply remains visible in the history. The
draft progress and payment handoff create no account impact.

Pass an exact media processor and its reference together to
`LedgerReader.receipt_payment_handoff_v1` to use the verified whole draft for
this read. The protected snapshot checks the captured original again before
reading the authenticated manual fields, current eligible accounts and ledger
identity. The handoff remains pending when a whole-draft field is unresolved.
Calling without media keeps the existing manual handoff.
