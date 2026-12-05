"""Admitted ordinary income/expense lifecycle with one protected finalization."""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from types import MappingProxyType

from ..contracts import (
    CommitReceipt,
    ExpectedAction,
    ExpectedDisplay,
    LifecycleError,
    ProposalRef,
    VerifiedSource,
    canonical,
    digest,
)
from ..historical_evidence_v1 import _active_scope
from ..service import _RECEIPT_CAPTURE, _capture_payload, _event, _fact_material, _id, _row
from ._impacts_v1 import (
    account_inventory,
    movement_review_effects,
    require_accounts,
    review_impact_changes,
    selected_dependency,
)
from .accounts import (
    MAX_PROPOSALS,
    DailyAccountServiceV1,
    _audit,
    _fingerprint,
    _require_current,
    _require_fact_capacity,
    _require_prefix,
    _review_dto,
    _row_version,
    _source_instruction,
    _tail,
    bundle_ref,
)
from .contracts import (
    BundleFactRefV1,
    _reason,
    account_ref,
    exact,
    instruction_ref,
    strict_json,
    text,
)
from .movement_contracts import (
    COMMANDS,
    CORRECTION_OPENING_LINK,
    EXPENSE_PAYMENT_LINK,
    EXPENSE_PAYMENT_MISSING,
    INCOMPLETE_FORMAT,
    OBSERVATION_FORMAT,
    RECEIPT_SOURCE_REF,
    REVIEW_FORMAT,
    TARGET_SELECTION_LINK,
    DailyMovementReceiptV1,
    ExpectedMovementInvocationV1,
    MovementInstructionTargetV1,
    VerifiedMovementInstructionLinkV1,
    VerifiedMovementProposalV1,
    _receipt_change_source_ref,
    compile_proposal,
    decode_command,
    decode_expected,
    decode_instruction_link,
    expense_payment_terms,
    movement_record_id_v1,
    receipt_movement_source_ref_v1,
    validate_before,
    validate_movement,
    without_coverage,
)
from .review_history_scope_v1 import _movement_review_history_scope_v1


def _movement_id(source_id):
    return movement_record_id_v1(source_id)


def _pending_view(row):
    return {
        "proposal": asdict(
            ProposalRef(
                row["proposal_id"],
                row["source_id"],
                row["version"],
                row["proposal_sha256"],
            )
        ),
        "values": strict_json(row["values_json"]),
    }


def _movement_source(service, conn, source_id, record_id, *, allow_archived, _rows=None):
    if record_id is not None:
        row = (
            _rows.one(conn, "source", source_id)
            if _rows is not None
            else _row(conn, "l2_sources", "source_id", source_id)
        )
        if row is None:
            raise LifecycleError("Missing l2_sources identity")
        if (
            row["source_key"].startswith("receipt:v1:")
            and json.loads(_capture_payload(conn, source_id)).get("format") == _RECEIPT_CAPTURE
        ):
            with _active_scope(conn, service):
                source = service._receipt_source(conn, source_id, allow_archived=allow_archived)
            reference = receipt_movement_source_ref_v1(source, row["generation"])
            action_id = _receipt_origin_confirmation(conn, row, record_id, _rows=_rows)
            return row, reference, action_id
    row = service._source(conn, source_id, allow_archived=allow_archived, _rows=_rows)
    return row, None, None


def _receipt_origin_confirmation(conn, source, record_id, *, _rows=None):
    from .. import receipt_posting_v1 as receipt_posting

    fact = (
        _rows.one(conn, "fact_version", record_id, 1)
        if _rows is not None
        else _row_version(conn, record_id, 1)
    )
    if (
        fact is None
        or record_id != _movement_id(source["source_id"])
        or fact["source_id"] != source["source_id"]
        or fact["economic_event_id"] != source["source_key"]
    ):
        raise LifecycleError("Exact posted receipt expense origin required")
    values = validate_movement(strict_json(fact["values_json"]))
    review = (
        _rows.one(conn, "review", fact["review_id"])
        if _rows is not None
        else _row(conn, "l2_reviews", "review_id", fact["review_id"])
    )
    if (
        values["kind"] != "expense"
        or values["transition"] != "movement_create"
        or fact["predecessor_sha256"] is not None
        or fact["fact_sha256"]
        != digest(
            _fact_material(record_id, 1, source["source_key"], source["source_id"], values, None)
        )
        or review is None
        or review["expected_version"] != 0
        or review["record_id"] != record_id
        or review["values_json"] != fact["values_json"]
    ):
        raise LifecycleError("Exact original receipt expense review required")
    proposal = (
        _rows.one(conn, "proposal", review["proposal_id"])
        if _rows is not None
        else _row(conn, "l2_proposals", "proposal_id", review["proposal_id"])
    )
    decision = (
        _rows.one(conn, "decision_version", record_id, 1)
        if _rows is not None
        else conn.execute(
            "SELECT * FROM l2_decisions WHERE record_id=? AND version=1", (record_id,)
        ).fetchone()
    )
    if (
        proposal is None
        or proposal["source_id"] != source["source_id"]
        or proposal["record_id"] != record_id
        or strict_json(proposal["observation_json"]).get("format")
        not in receipt_posting.OBSERVATION_FORMATS
        or decision is None
        or decision["review_id"] != fact["review_id"]
    ):
        raise LifecycleError("Exact typed receipt proposal and original confirmation required")
    return decision["action_evidence_id"]


def _instruction_target(binding, source, instruction, record_id, kind, previous, ref, receipt_ref):
    return MovementInstructionTargetV1(
        binding,
        source["source_id"],
        source["source_sha256"],
        receipt_ref if receipt_ref is not None else instruction_ref(_source_instruction(source)),
        instruction_ref(instruction),
        record_id,
        kind,
        {
            "proposal_id": previous["proposal_id"],
            "version": previous["version"],
            "proposal_sha256": previous["proposal_sha256"],
        }
        if previous
        else None,
        asdict(ref) if ref else None,
    )


def _instruction_link(
    service, conn, instruction, target, previous, *, current=False, before_seq=None
):
    fingerprint = _fingerprint(conn)
    actual = service.port.movement_instruction_link(conn, instruction["evidence_id"], target)
    if type(actual) is not VerifiedMovementInstructionLinkV1:
        raise LifecycleError("Exact independent movement instruction link required")
    value = asdict(actual)
    link = decode_instruction_link(value, target)
    if "selection" in link:
        selection = link["selection"]
        reply = selection["reply_ref"]
        if target.source_instruction_ref["format"] == RECEIPT_SOURCE_REF and (
            _reuses_receipt_review_evidence(
                conn, target.record_id, reply["evidence_id"], before_seq=before_seq
            )
        ):
            raise LifecycleError("Receipt change requires a fresh receipt target selection reply")
        selected = service.port.source(conn, reply["evidence_id"])
        if (
            type(selected) is not VerifiedSource
            or instruction_ref(asdict(selected), target.binding) != reply
            or selected.raw_input.strip() != str(selection["choice"])
        ):
            raise LifecycleError("Target selection differs from the authenticated reply")
    if "correction" in link:
        prior = strict_json(previous["values_json"])
        if prior.get("format") != INCOMPLETE_FORMAT or prior.get("missing_fields") != [
            "opening_coverage"
        ]:
            raise LifecycleError("Opening supplement requires the pending correction")
        command = decode_command(canonical(prior["command"]))
        retained = strict_json(previous["observation_json"])
        if retained.get("format") != OBSERVATION_FORMAT:
            raise LifecycleError("Opening supplement requires a retained movement correction")
        original = decode_expected(retained["expected"])
        if (
            original.command_kind != "movement_correct"
            or command["command_kind"] != "movement_correct"
            or original.binding != target.binding
            or original.source_id != target.source_id
            or original.source_sha256 != target.source_sha256
            or original.target_bundle_ref != target.target_fact_ref
            or original.reply_evidence_id is None
            or original.reply_evidence_id == instruction["evidence_id"]
        ):
            raise LifecycleError("Opening supplement differs from the original correction target")
        actual_reason_source = service.port.source(conn, original.reply_evidence_id)
        if (
            type(actual_reason_source) is not VerifiedSource
            or actual_reason_source.evidence_id != original.reply_evidence_id
            or asdict(actual_reason_source) != original.instruction
            or prior["instruction_ref"] != instruction_ref(original.instruction, target.binding)
            or canonical(link["correction"])
            != canonical(
                {
                    "fields": without_coverage(command["fields"]),
                    "reason_ref": _reason(command["reason_span"], original, True),
                }
            )
        ):
            raise LifecycleError("Opening supplement differs from the authenticated correction")
    question = link["question"]
    if (
        current
        and target.command_kind == "movement_correct"
        and question is not None
        and question["purpose"] == "opening_coverage"
        and "correction" not in link
    ):
        raise LifecycleError("Correction opening reply requires the original correction evidence")
    if question is not None and question["purpose"] == "account_selection":
        _require_initial_payment_draft(
            previous, question["subject"]["draft_fields"], ["account_id"]
        )
    if _fingerprint(conn) != fingerprint:
        raise LifecycleError("Instruction link callback changed protected state")
    return value


def _reuses_receipt_review_evidence(conn, record_id, evidence_id, *, before_seq=None):
    # A delivered card is evidence even if the review expired without a decision.
    # During audit, a later delivery or decision cannot change an earlier verdict.
    return bool(
        conn.execute(
            "SELECT EXISTS ("
            "SELECT 1 FROM l2_deliveries dl JOIN l2_reviews r ON r.review_id=dl.review_id "
            "JOIN l2_events e ON e.kind='delivery' AND e.entity_id=dl.review_id "
            "WHERE dl.evidence_id=? AND r.record_id=? AND (? IS NULL OR e.seq<?)"
            ") OR EXISTS ("
            "SELECT 1 FROM l2_decisions d JOIN l2_facts f "
            "ON f.record_id=d.record_id AND f.version=d.version "
            "WHERE d.action_evidence_id=? AND d.record_id=? AND (? IS NULL OR f.commit_seq<?)"
            ")",
            (
                evidence_id,
                record_id,
                before_seq,
                before_seq,
                evidence_id,
                record_id,
                before_seq,
                before_seq,
            ),
        ).fetchone()[0]
    )


def _actual_expected(service, conn, expected, *, proposal_version, proposal_seq, _rows=None):
    expected = decode_expected(asdict(expected))
    source, receipt_ref, original_action = _movement_source(
        service,
        conn,
        expected.source_id,
        expected.record_id if expected.command_kind != "movement_create" else None,
        allow_archived=True,
        _rows=_rows,
    )
    if (
        expected.source_sha256 != source["source_sha256"]
        or expected.binding.instance_id != service.binding.instance_id
    ):
        raise LifecycleError("Movement source identity changed")
    if expected.reply_evidence_id is None:
        if receipt_ref is not None:
            raise LifecycleError("Receipt change requires a fresh text reply")
        instruction = _source_instruction(source)
    else:
        if expected.reply_evidence_id in {source["evidence_id"], original_action} or (
            receipt_ref is not None
            and _reuses_receipt_review_evidence(
                conn, expected.record_id, expected.reply_evidence_id, before_seq=proposal_seq
            )
        ):
            raise LifecycleError("Exact fresh movement reply required")
        actual = service.port.source(conn, expected.reply_evidence_id)
        if type(actual) is not VerifiedSource or actual.evidence_id != expected.reply_evidence_id:
            raise LifecycleError("Exact fresh movement reply required")
        instruction = asdict(actual)
    instruction_ref(instruction, expected.binding)
    if instruction != expected.instruction:
        raise LifecycleError("Movement instruction differs from actual source")
    for prior in (
        (
            (row["observation_json"],)
            for row in _rows.many(conn, "source_proposals", expected.source_id)
            if row["version"] < proposal_version
        )
        if _rows is not None
        else conn.execute(
            "SELECT observation_json FROM l2_proposals WHERE source_id=? AND version<?",
            (expected.source_id, proposal_version),
        )
    ):
        if (
            expected.reply_evidence_id is not None
            and strict_json(prior[0]).get("expected", {}).get("reply_evidence_id")
            == expected.reply_evidence_id
        ):
            raise LifecycleError("reply_evidence_already_used")
    previous = (
        _rows.one(conn, "proposal_version", expected.source_id, proposal_version - 1)
        if _rows is not None
        else conn.execute(
            "SELECT * FROM l2_proposals WHERE source_id=? AND version=?",
            (expected.source_id, proposal_version - 1),
        ).fetchone()
    )
    if (
        expected.current_proposal_id != (previous["proposal_id"] if previous else None)
        or expected.expected_proposal_version != proposal_version - 1
    ):
        raise LifecycleError("Movement predecessor proposal differs")
    if expected.accounts != account_inventory(conn, proposal_seq, _rows=_rows):
        raise LifecycleError("Movement account inventory differs from proposal prefix")
    if expected.expected_version:
        prior = (
            _rows.one(conn, "fact_version", expected.record_id, expected.expected_version)
            if _rows is not None
            else conn.execute(
                "SELECT * FROM l2_facts WHERE record_id=? AND version=?",
                (expected.record_id, expected.expected_version),
            ).fetchone()
        )
        if (
            prior is None
            or prior["source_id"] != expected.source_id
            or prior["commit_seq"] >= proposal_seq
            or strict_json(prior["values_json"]) != expected.before_values
            or asdict(bundle_ref(prior)) != expected.target_bundle_ref
        ):
            raise LifecycleError("Movement target differs from retained fact")
        validate_before(expected.before_values)
        if expected.command_kind == "movement_create" or expected.reply_evidence_id is None:
            raise LifecycleError("Movement change requires genuine reply")
    elif (
        expected.command_kind != "movement_create"
        or expected.record_id != _movement_id(expected.source_id)
        or (proposal_version == 1 and expected.reply_evidence_id is not None)
        or (proposal_version > 1 and expected.reply_evidence_id is None)
        or expected.binding.generation != source["generation"]
    ):
        raise LifecycleError("Invalid initial movement identity/reply/generation")
    target = _instruction_target(
        expected.binding,
        source,
        instruction,
        expected.record_id,
        expected.command_kind,
        previous,
        BundleFactRefV1(**expected.target_bundle_ref) if expected.target_bundle_ref else None,
        receipt_ref,
    )
    if (
        _instruction_link(service, conn, instruction, target, previous, before_seq=proposal_seq)
        != expected.instruction_link
    ):
        raise LifecycleError(
            "Authenticated movement instruction link differs from retained evidence"
        )
    return expected


def _proposal_version(conn, source_id, version, *, _rows=None):
    if _rows is not None:
        return _rows.one(conn, "proposal_version", source_id, version)
    return conn.execute(
        "SELECT * FROM l2_proposals WHERE source_id=? AND version=?", (source_id, version)
    ).fetchone()


def _require_initial_payment_draft(previous, fields, missing, *, allow_other_missing=False):
    prior = strict_json(previous["values_json"])
    prior_missing = prior.get("missing_fields")
    matches_missing = prior_missing == missing
    if allow_other_missing and type(prior_missing) is list:
        matches_missing = all(field in prior_missing for field in missing)
    if (
        prior.get("format") != INCOMPLETE_FORMAT
        or not matches_missing
        or prior["command"]["command_kind"] != "movement_create"
        or prior["command"]["reason_span"] is not None
        or canonical(prior["command"]["fields"]) != canonical(fields)
    ):
        raise LifecycleError("Account question differs from the previous incomplete draft")


@dataclass(frozen=True, slots=True)
class _PaymentAuthority:
    question_version: int
    delivery_id: str
    fields_json: str
    draft_json: str
    account_json: str | None


@dataclass(frozen=True, slots=True)
class _PaymentHistory:
    authority: Mapping[int, _PaymentAuthority]
    evidence_version: Mapping[str, int]


_EMPTY_PAYMENT_HISTORY = _PaymentHistory(MappingProxyType({}), MappingProxyType({}))


def _clarification_evidence_ids(link):
    refs = (
        link["target"]["source_instruction_ref"],
        link["target"]["instruction_ref"],
        link["association_ref"],
    )
    question = link["question"]
    if question is not None:
        refs += (question["delivery_ref"],)
    return tuple(ref["evidence_id"] for ref in refs)


def _edited_payment_authority(sealed, previous):
    fields = without_coverage(decode_command(sealed["observation"]["raw_proposal"])["fields"])
    selected = next(
        (
            item["values"]
            for item in sealed["expected"]["accounts"]
            if item["values"]["account"]["account_id"] == fields.get("account_id")
        ),
        None,
    )
    account = (
        {"account_ref": asdict(account_ref(selected)), "currency": selected["account"]["currency"]}
        if selected is not None
        else None
    )
    return _PaymentAuthority(
        previous.question_version,
        previous.delivery_id,
        canonical(fields),
        canonical({**fields, "account_id": None, "account_amount": None}),
        canonical(account) if account is not None else None,
    )


def _build_payment_history(rows):
    if len(rows) > MAX_PROPOSALS:
        raise LifecycleError("complete_read_limit_exceeded")
    authority = {}
    evidence_version = {}
    current = None
    for row in rows:
        version = row["version"]
        sealed = strict_json(row["observation_json"])
        if sealed.get("format") == OBSERVATION_FORMAT:
            link = strict_json(sealed["expected"]["instruction_link"]["link_json"])
            question = link["question"]
            if link["format"] == EXPENSE_PAYMENT_LINK:
                subject = question["subject"]
                account, fields = expense_payment_terms(subject)
                current = _PaymentAuthority(
                    question["question_version"],
                    question["delivery_ref"]["evidence_id"],
                    canonical(without_coverage(fields)),
                    canonical(subject["draft_fields"]),
                    canonical(account),
                )
            elif (
                current is not None
                and link["target"]["command_kind"] == "movement_create"
                and (
                    link["mode"] == "direct_targeted_instruction"
                    or (question is not None and question["purpose"] == "account_selection")
                )
            ):
                # An opening-only answer never replaces the authorized draft.
                current = _edited_payment_authority(sealed, current)
            for identity in _clarification_evidence_ids(link):
                evidence_version.setdefault(identity, version)
        if current is not None:
            authority[version] = current
    return _PaymentHistory(MappingProxyType(authority), MappingProxyType(evidence_version))


def _audit_payment_histories(rows):
    # Inspect legacy rows for the marker without decoding unrelated proposals.
    relevant = {
        row["source_id"]
        for row in rows
        if row["version"] > 1 and EXPENSE_PAYMENT_LINK in row["observation_json"]
    }
    groups = {source_id: [] for source_id in relevant}
    for row in rows:
        if row["version"] > 1 and row["source_id"] in relevant:
            groups[row["source_id"]].append(row)
    return MappingProxyType(
        {
            source_id: _build_payment_history(sorted(group, key=lambda row: row["version"]))
            for source_id, group in groups.items()
        }
    )


def _payment_history(conn, source_id, version, *, _rows=None):
    if version > MAX_PROPOSALS:
        raise LifecycleError("complete_read_limit_exceeded")
    if version < 2:
        return _EMPTY_PAYMENT_HISTORY
    if _rows is not None:
        histories = _rows.daily_projection(
            conn,
            "expense_payment_history",
            EXPENSE_PAYMENT_LINK,
            None,
            None,
            lambda: _audit_payment_histories(_rows.table(conn, "proposals")),
        )
        return histories.get(source_id, _EMPTY_PAYMENT_HISTORY)
    if not conn.execute(
        "SELECT 1 FROM l2_proposals WHERE source_id=? AND version BETWEEN 2 AND ?"
        " AND instr(observation_json, ?) > 0 LIMIT 1",
        (source_id, version, EXPENSE_PAYMENT_LINK),
    ).fetchone():
        return _EMPTY_PAYMENT_HISTORY
    return _build_payment_history(
        conn.execute(
            "SELECT version,observation_json FROM l2_proposals"
            " WHERE source_id=? AND version BETWEEN 2 AND ? ORDER BY version LIMIT ?",
            (source_id, version, MAX_PROPOSALS + 1),
        ).fetchall()
    )


def _payment_account_current(accounts, selected):
    return any(
        asdict(account_ref(item["values"])) == selected["account_ref"]
        and item["values"]["account"]["currency"] == selected["currency"]
        for item in accounts
    )


def expense_payment_reask_material_v1(
    conn, source_id, expected_proposal_version, *, before_seq=None
):
    """Derive an exact replacement-question context from the specified ledger prefix."""
    text(source_id, "movement source id")
    if (
        type(expected_proposal_version) is not int
        or not 1 <= expected_proposal_version <= MAX_PROPOSALS
    ):
        raise LifecycleError("Exact pending proposal version required")
    if before_seq is not None and (type(before_seq) is not int or before_seq < 1):
        raise LifecycleError("Exact ledger prefix required")
    current = conn.execute(
        "SELECT p.* FROM l2_proposals p JOIN l2_events e"
        " ON e.kind='propose' AND e.entity_id=p.proposal_id"
        " WHERE p.source_id=? AND (? IS NULL OR e.seq<?)"
        " ORDER BY p.version DESC LIMIT 1",
        (source_id, before_seq, before_seq),
    ).fetchone()
    if current is None or current["version"] != expected_proposal_version:
        raise LifecycleError("stale_proposal_version")
    if conn.execute(
        "SELECT 1 FROM l2_facts WHERE source_id=? AND (? IS NULL OR commit_seq<?) LIMIT 1",
        (source_id, before_seq, before_seq),
    ).fetchone():
        return None
    history = _payment_history(conn, source_id, expected_proposal_version)
    authority = history.authority.get(expected_proposal_version)
    if authority is None or authority.account_json is None:
        return None
    draft = strict_json(authority.draft_json)
    if draft.get("kind") != "expense":
        return None
    selected = strict_json(authority.account_json)
    accounts = account_inventory(conn, before_seq)
    if _payment_account_current(accounts, selected):
        return None
    return {
        "proposal": _pending_view(current)["proposal"],
        "draft_fields": draft,
        "previous_account": selected,
        "accounts": accounts,
    }


def _compile_movement_proposal(conn, command, expected, *, _rows=None):
    link = strict_json(expected.instruction_link["link_json"])
    question = link["question"]
    if (
        expected.command_kind != "movement_create"
        or question is None
        or question["purpose"] not in {"expense_payment", "opening_coverage"}
    ):
        return compile_proposal(command, expected)
    version = expected.expected_proposal_version
    history = _payment_history(conn, expected.source_id, version, _rows=_rows)
    authority = history.authority.get(version)
    if link["format"] == EXPENSE_PAYMENT_LINK:
        draft = question["subject"]["draft_fields"]
        if authority is None or authority.account_json is None:
            previous = _proposal_version(conn, expected.source_id, version, _rows=_rows)
            _require_initial_payment_draft(
                previous, draft, list(EXPENSE_PAYMENT_MISSING), allow_other_missing=True
            )
        else:
            selected = strict_json(authority.account_json)
            if _payment_account_current(expected.accounts, selected):
                raise LifecycleError("Payment reask requires an obsolete selected account")
            if canonical(draft) != authority.draft_json:
                raise LifecycleError(
                    "Payment reask must retain the latest authorized expense draft"
                )
        if authority is not None and (
            question["question_version"] <= authority.question_version
            or question["delivery_ref"]["evidence_id"] == authority.delivery_id
        ):
            raise LifecycleError("Payment reask requires a newer separate question delivery")
    opening = authority is not None and question["purpose"] == "opening_coverage"
    if opening:
        if command["reason_span"] is not None or (
            canonical(without_coverage(command["fields"])) != authority.fields_json
        ):
            raise LifecycleError("Expense payment opening reply can only supply coverage")
        if authority.account_json is None:
            raise LifecycleError("Expense payment opening reply requires an authorized account")
        selected = strict_json(authority.account_json)
        if question["subject"]["account_ref"] != selected["account_ref"]:
            raise LifecycleError("Opening reply differs from the offered payment account version")
    values = compile_proposal(command, expected, payment_opening=opening)
    if opening and values["format"] == INCOMPLETE_FORMAT:
        raise LifecycleError(
            "Expense payment requires the current complete opening coverage answer"
        )
    return values


def _current_movement_source_key(service, conn, expected, *, allow_archived):
    if expected.binding != service.binding:
        raise LifecycleError("stale_proposal_binding")
    source, receipt_ref, _ = _movement_source(
        service,
        conn,
        expected.source_id,
        expected.record_id if expected.command_kind != "movement_create" else None,
        allow_archived=allow_archived,
    )
    if receipt_ref != _receipt_change_source_ref(expected):
        raise LifecycleError("Original receipt reference differs from retained movement")
    return source["source_key"]


def verify_proposal(service, conn, proposal, *, _rows=None):
    from .. import receipt_posting_v1 as receipt_posting

    fingerprint = _fingerprint(conn)
    sealed = strict_json(proposal["observation_json"])
    if type(sealed) is dict and sealed.get("format") in receipt_posting.OBSERVATION_FORMATS:
        return receipt_posting.verify_proposal(service, conn, proposal, sealed, _rows=_rows)
    exact(sealed, {"format", "expected", "observation"}, "daily observation envelope")
    if sealed["format"] != OBSERVATION_FORMAT:
        raise LifecycleError("Unsupported daily observation")
    events = (
        _rows.many(conn, "entity_events", "propose", proposal["proposal_id"])
        if _rows is not None
        else conn.execute(
            "SELECT * FROM l2_events WHERE kind='propose' AND entity_id=?",
            (proposal["proposal_id"],),
        ).fetchall()
    )
    if len(events) != 1:
        raise LifecycleError("Daily proposal lacks exact event")
    expected = _actual_expected(
        service,
        conn,
        decode_expected(sealed["expected"]),
        proposal_version=proposal["version"],
        proposal_seq=events[0]["seq"],
        _rows=_rows,
    )
    _require_prefix(conn, expected, proposal, "proposal", _rows=_rows)
    if (
        expected.source_id != proposal["source_id"]
        or expected.record_id != proposal["record_id"]
        or expected.expected_version != proposal["expected_version"]
    ):
        raise LifecycleError("Daily proposal row differs from request")
    call = getattr(service.port, "movement_proposal", None)
    if not callable(call):
        raise LifecycleError("Daily evidence port unavailable")
    before = canonical(asdict(expected))
    actual = call(conn, proposal["observation_id"], expected)
    if (
        canonical(asdict(expected)) != before
        or type(actual) is not VerifiedMovementProposalV1
        or actual.format != OBSERVATION_FORMAT
        or actual.source_id != expected.source_id
        or actual.evidence_id != proposal["observation_id"]
        or actual.principal_id != expected.binding.principal_id
        or actual.client_id != expected.binding.client_id
        or actual.request_sha256 != digest(asdict(expected))
        or asdict(actual) != sealed["observation"]
    ):
        raise LifecycleError("Daily authenticated proposal differs")
    values = _compile_movement_proposal(
        conn, decode_command(actual.raw_proposal), expected, _rows=_rows
    )
    material = [
        proposal["source_id"],
        proposal["version"],
        asdict(actual),
        values,
        proposal["expected_version"],
        proposal["record_id"],
    ]
    if (
        canonical(values) != proposal["values_json"]
        or digest(material) != proposal["proposal_sha256"]
        or canonical(material) != events[0]["payload_json"]
    ):
        raise LifecycleError("Daily compiled values/proposal hash mismatch")
    if _fingerprint(conn) != fingerprint:
        raise LifecycleError("Evidence callback changed protected state")
    return expected


def reuses_supplement_evidence(service, conn, expected, action_evidence_id, *, _rows=None):
    """Keep clarification evidence distinct from a later confirmation."""
    from .. import receipt_posting_v1 as receipt_posting

    if type(expected) is receipt_posting._ReceiptExpectedMovementV1:
        return False
    link = strict_json(expected.instruction_link["link_json"])
    if link["format"] == CORRECTION_OPENING_LINK:
        proposal_id = expected.current_proposal_id
        prior = (
            _rows.one(conn, "proposal", proposal_id)
            if _rows is not None
            else _row(conn, "l2_proposals", "proposal_id", proposal_id)
        )
        if (
            prior is None
            or prior["source_id"] != expected.source_id
            or prior["record_id"] != expected.record_id
            or prior["version"] != expected.expected_proposal_version
        ):
            raise LifecycleError("Opening supplement lacks its original correction proposal")
        from ..reader import verify_proposal as verify_original_proposal

        original = verify_original_proposal(service, conn, prior, _rows=_rows)
        link = strict_json(original.instruction_link["link_json"])
    version = expected.expected_proposal_version
    history = _payment_history(conn, expected.source_id, version, _rows=_rows)
    if link["format"] == EXPENSE_PAYMENT_LINK or version in history.authority:
        prior_version = history.evidence_version.get(action_evidence_id)
        if (prior_version is not None and prior_version <= version) or (
            action_evidence_id in _clarification_evidence_ids(link)
        ):
            return True
    return link["format"] == TARGET_SELECTION_LINK and action_evidence_id in {
        link["target"]["instruction_ref"]["evidence_id"],
        link["association_ref"]["evidence_id"],
        link["selection"]["reply_ref"]["evidence_id"],
    }


def _reuses_receipt_change_evidence(
    service, conn, expected, values, evidence_id, *, delivery_id=None, before_seq=None, _rows=None
):
    receipt_ref = _receipt_change_source_ref(expected)
    return receipt_ref is not None and (
        evidence_id
        in {
            receipt_ref["evidence_id"],
            expected.instruction["evidence_id"],
            values["instruction_ref"]["evidence_id"],
            delivery_id,
        }
        or _reuses_receipt_review_evidence(
            conn, expected.record_id, evidence_id, before_seq=before_seq
        )
        or (
            delivery_id is None
            and reuses_supplement_evidence(service, conn, expected, evidence_id, _rows=_rows)
        )
    )


def verify_review(service, conn, review, *, _rows=None):
    from .. import receipt_posting_v1 as receipt_posting

    fingerprint = _fingerprint(conn)
    proposal = (
        _rows.one(conn, "proposal", review["proposal_id"])
        if _rows is not None
        else conn.execute(
            "SELECT * FROM l2_proposals WHERE proposal_id=?", (review["proposal_id"],)
        ).fetchone()
    )
    if proposal is None:
        raise LifecycleError("Daily review lacks proposal")
    expected = verify_proposal(service, conn, proposal, _rows=_rows)
    material = strict_json(review["material_json"])
    receipt = type(expected) is receipt_posting._ReceiptExpectedMovementV1
    v2 = (
        "resolved_effects" in material
        if receipt
        else material.get("format") == "finance-daily-movement-review-v2"
    )
    review_format = (
        expected.review_format
        if receipt
        else "finance-daily-movement-review-v2"
        if v2
        else REVIEW_FORMAT
    )
    exact(
        material,
        ({"receipt"} if receipt else set())
        | ({"resolved_effects"} if v2 else set())
        | {
            "format",
            "binding",
            "review_id",
            "proposal_id",
            "proposal_sha256",
            "command_kind",
            "target_bundle_ref",
            "before_values",
            "after_values",
            "instruction_ref",
            "reason_ref",
            "account_dependencies",
            "account_impact_changes",
            "created_at",
            "expires_at",
        },
        "daily review",
    )
    events = (
        _rows.many(conn, "entity_events", "review", review["review_id"])
        if _rows is not None
        else conn.execute(
            "SELECT * FROM l2_events WHERE kind='review' AND entity_id=?", (review["review_id"],)
        ).fetchall()
    )
    _require_prefix(conn, expected, proposal, "review", review_id=review["review_id"], _rows=_rows)
    values = validate_movement(strict_json(proposal["values_json"]))
    expected_closure = selected_dependency(expected, values)
    if len(events) == 1:
        require_accounts(conn, expected, values, events[0]["seq"], _rows=_rows)
    if (
        len(events) != 1
        or material["format"] != review_format
        or material["binding"] != asdict(expected.binding)
        or material["review_id"] != review["review_id"]
        or material["proposal_id"] != proposal["proposal_id"]
        or material["proposal_sha256"] != proposal["proposal_sha256"]
        or material["command_kind"] != expected.command_kind
        or material["target_bundle_ref"] != expected.target_bundle_ref
        or material["before_values"] != expected.before_values
        or material["after_values"] != values
        or material["instruction_ref"] != values["instruction_ref"]
        or material["reason_ref"] != values["reason_ref"]
        or material["account_impact_changes"]
        != (
            movement_review_effects(conn, expected, values, events[0]["seq"], _rows=_rows)[0]
            if v2
            else review_impact_changes(expected.before_values, values)
        )
        or (
            v2
            and material["resolved_effects"]
            != movement_review_effects(conn, expected, values, events[0]["seq"], _rows=_rows)[1]
        )
        or v2
        != any(i["values"].get("opening_dependency_map") is not None for i in expected_closure)
        or material["account_dependencies"] != expected_closure
        or review["record_id"] != expected.record_id
        or review["expected_version"] != expected.expected_version
        or review["values_json"] != proposal["values_json"]
        or type(material["created_at"]) is not int
        or type(material["expires_at"]) is not int
        or not 0 < material["expires_at"] - material["created_at"] <= 600
        or material["created_at"] != review["created_at"]
        or (
            receipt
            and material["receipt"]
            != receipt_posting.receipt_card_material(expected, material["created_at"])
        )
        or digest(material) != review["review_sha256"]
        or canonical(material) != events[0]["payload_json"]
    ):
        raise LifecycleError("Daily complete review differs from proposal/closure")
    delivery = (
        _rows.one(conn, "delivery", review["review_id"])
        if _rows is not None
        else conn.execute(
            "SELECT * FROM l2_deliveries WHERE review_id=?", (review["review_id"],)
        ).fetchone()
    )
    if delivery:
        delivery_seq = _require_prefix(
            conn, expected, proposal, "delivery", review_id=review["review_id"], _rows=_rows
        )
        if _reuses_receipt_change_evidence(
            service,
            conn,
            expected,
            values,
            delivery["evidence_id"],
            before_seq=delivery_seq,
            _rows=_rows,
        ):
            raise LifecycleError("Receipt change requires separate delivery evidence")
        actual = (
            receipt_posting.read_delivery(service, conn, expected, review, delivery["evidence_id"])
            if receipt
            else service.port.delivery(
                conn,
                delivery["evidence_id"],
                ExpectedDisplay(expected.binding, review["review_id"], review["review_sha256"]),
            )
        )
        if (
            asdict(actual) != strict_json(delivery["material_json"])
            or actual.evidence_id != delivery["evidence_id"]
            or actual.review_id != review["review_id"]
            or actual.display_sha256 != review["review_sha256"]
            or actual.principal_id != expected.binding.principal_id
            or actual.client_id != expected.binding.client_id
        ):
            raise LifecycleError("Daily delivery differs from actual full card")
    if _fingerprint(conn) != fingerprint:
        raise LifecycleError("Evidence callback changed protected state")
    return expected, delivery


def verify_fact(service, conn, fact, *, _rows=None):
    from .. import receipt_posting_v1 as receipt_posting

    values = validate_movement(strict_json(fact["values_json"]))
    review = (
        _rows.one(conn, "review", fact["review_id"])
        if _rows is not None
        else _row(conn, "l2_reviews", "review_id", fact["review_id"])
    )
    if review is None:
        raise LifecycleError("Missing l2_reviews identity")
    proposal = (
        _rows.one(conn, "proposal", review["proposal_id"])
        if _rows is not None
        else _row(conn, "l2_proposals", "proposal_id", review["proposal_id"])
    )
    if proposal is None:
        raise LifecycleError("Missing l2_proposals identity")
    sealed = strict_json(proposal["observation_json"])
    expected = (
        receipt_posting.verify_proposal(service, conn, proposal, sealed, _rows=_rows)
        if sealed.get("format") in receipt_posting.OBSERVATION_FORMATS
        else decode_expected(sealed["expected"])
    )
    _require_prefix(
        conn,
        expected,
        proposal,
        "confirm",
        review_id=review["review_id"],
        commit_seq=fact["commit_seq"],
        _rows=_rows,
    )
    require_accounts(conn, expected, values, fact["commit_seq"], _rows=_rows)


def _receipt(fact):
    values = validate_movement(strict_json(fact["values_json"]))
    return DailyMovementReceiptV1(
        CommitReceipt(fact["record_id"], fact["version"], fact["fact_sha256"], fact["commit_seq"]),
        values["transition"],
        values["status"],
    )


def _existing_receipt(service, conn, review_id, action_id, operation_id):
    decision = conn.execute(
        "SELECT * FROM l2_decisions WHERE operation_id=?", (operation_id,)
    ).fetchone()
    if decision is None:
        if conn.execute("SELECT 1 FROM l2_events WHERE operation_id=?", (operation_id,)).fetchone():
            raise LifecycleError("Operation belongs to another event")
        return None
    if decision["review_id"] != review_id or decision["action_evidence_id"] != action_id:
        raise LifecycleError("Commit replay mismatch")
    review = _row(conn, "l2_reviews", "review_id", review_id)
    if strict_json(review["material_json"]).get("binding") != asdict(service.binding):
        raise LifecycleError("Committed replay belongs to another binding")
    from ..reader import verify_record

    fingerprint = _fingerprint(conn)
    verify_record(service, conn, decision["record_id"])
    if _fingerprint(conn) != fingerprint:
        raise LifecycleError("Evidence callback changed protected state")
    fact = conn.execute(
        "SELECT * FROM l2_facts WHERE record_id=? AND version=?",
        (decision["record_id"], decision["version"]),
    ).fetchone()
    if fact is None:
        raise LifecycleError("Original committed fact is absent")
    return _receipt(fact)


def _require_refund_compatible_review(conn, expected, values):
    target = expected.target_bundle_ref
    if target is not None:
        from .refund_inventory_v1 import require_refund_compatible_expense_change

        predecessor = _row_version(conn, target["record_id"], target["version"])
        require_refund_compatible_expense_change(conn, predecessor, values)


class DailyMovementServiceV1:
    def __init__(self, service):
        self._boundary = DailyAccountServiceV1(service)

    def _read(self):
        return self._boundary._read()

    def _write(self):
        return self._boundary._write()

    @staticmethod
    def _expected(
        service, conn, source_id, record_id, ref, reply, kind, expected_proposal_version=None
    ):
        if kind not in COMMANDS:
            raise LifecycleError("Unknown movement command")
        source, receipt_ref, original_action = _movement_source(
            service,
            conn,
            source_id,
            record_id if kind != "movement_create" else None,
            allow_archived=kind != "movement_create",
        )
        previous = conn.execute(
            "SELECT * FROM l2_proposals WHERE source_id=? ORDER BY version DESC LIMIT 1",
            (source_id,),
        ).fetchone()
        version = previous["version"] if previous else 0
        if expected_proposal_version is not None and (
            type(expected_proposal_version) is not int or version != expected_proposal_version
        ):
            raise LifecycleError("stale_proposal_version")
        before = None
        if kind == "movement_create":
            if conn.execute(
                "SELECT 1 FROM l2_facts WHERE source_id=? LIMIT 1", (source_id,)
            ).fetchone():
                raise LifecycleError("Movement source already posted")
            record_id = _movement_id(source_id)
            if (version == 0 and reply is not None) or (version > 0 and reply is None):
                raise LifecycleError("Supplement requires genuine fresh reply")
        else:
            if type(ref) is not BundleFactRefV1 or ref.record_id != record_id:
                raise LifecycleError("Exact movement target required")
            fact = conn.execute(
                "SELECT * FROM l2_facts WHERE record_id=? ORDER BY version DESC LIMIT 1",
                (record_id,),
            ).fetchone()
            if fact is None or bundle_ref(fact) != ref or fact["source_id"] != source_id:
                raise LifecycleError("stale_movement_ref")
            before = validate_before(strict_json(fact["values_json"]))
            if before.get("status") == "VOID":
                raise LifecycleError("movement_already_void")
            if reply is None:
                raise LifecycleError("Genuine change reply required")
        if reply is None:
            instruction = _source_instruction(source)
        else:
            if reply in {source["evidence_id"], original_action} or (
                receipt_ref is not None and _reuses_receipt_review_evidence(conn, record_id, reply)
            ):
                raise LifecycleError("Exact fresh reply required")
            actual = service.port.source(conn, reply)
            if type(actual) is not VerifiedSource or actual.evidence_id != reply:
                raise LifecycleError("Exact fresh reply required")
            instruction = asdict(actual)
            for prior in conn.execute(
                "SELECT observation_json FROM l2_proposals WHERE source_id=?", (source_id,)
            ):
                if strict_json(prior[0]).get("expected", {}).get("reply_evidence_id") == reply:
                    raise LifecycleError("reply_evidence_already_used")
        instruction_ref(instruction, service.binding)
        target = _instruction_target(
            service.binding, source, instruction, record_id, kind, previous, ref, receipt_ref
        )
        link = _instruction_link(service, conn, instruction, target, previous, current=True)
        return decode_expected(
            asdict(
                ExpectedMovementInvocationV1(
                    binding=service.binding,
                    source_id=source_id,
                    source_sha256=source["source_sha256"],
                    expected_version=ref.version if ref else 0,
                    record_id=record_id,
                    command_kind=kind,
                    before_values=before,
                    target_bundle_ref=asdict(ref) if ref else None,
                    instruction=instruction,
                    accounts=account_inventory(conn),
                    instruction_link=link,
                    current_proposal_id=previous["proposal_id"] if previous else None,
                    reply_evidence_id=reply,
                    expected_proposal_version=version,
                )
            )
        )

    def expected_movement_create(
        self, source_id, expected_proposal_version=0, *, reply_evidence_id=None
    ):
        with self._read() as (service, conn):
            _audit(service, conn)
            return self._expected(
                service,
                conn,
                source_id,
                None,
                None,
                reply_evidence_id,
                "movement_create",
                expected_proposal_version,
            )

    def expected_movement_change(
        self, record_id, expected_bundle_ref, reply_evidence_id, command_kind
    ):
        with self._read() as (service, conn):
            _audit(service, conn)
            fact = _row(conn, "l2_facts", "record_id", record_id)
            return self._expected(
                service,
                conn,
                fact["source_id"],
                record_id,
                expected_bundle_ref,
                reply_evidence_id,
                command_kind,
            )

    @staticmethod
    def _propose(
        service,
        conn,
        source_id,
        observation_id,
        operation_id,
        *,
        record_id=None,
        ref=None,
        reply=None,
        kind="movement_create",
        expected_proposal_version=None,
    ):
        text(observation_id, "observation id")
        text(operation_id, "operation id")
        existing = conn.execute(
            "SELECT * FROM l2_proposals WHERE observation_id=?", (observation_id,)
        ).fetchone()
        if existing:
            retained = verify_proposal(service, conn, existing)
            if type(retained) is not ExpectedMovementInvocationV1:
                raise LifecycleError("Receipt source requires the typed receipt entry point")
            event = conn.execute(
                "SELECT * FROM l2_events WHERE operation_id=?", (operation_id,)
            ).fetchone()
            if (
                event is None
                or event["kind"] != "propose"
                or event["entity_id"] != existing["proposal_id"]
                or retained.source_id != source_id
                or retained.command_kind != kind
                or retained.reply_evidence_id != reply
                or retained.binding != service.binding
                or retained.target_bundle_ref != (asdict(ref) if ref else None)
                or (record_id is not None and retained.record_id != record_id)
                or (
                    expected_proposal_version is not None
                    and retained.expected_proposal_version != expected_proposal_version
                )
            ):
                raise LifecycleError("Daily proposal replay mismatch")
            return ProposalRef(
                existing["proposal_id"], source_id, existing["version"], existing["proposal_sha256"]
            )
        if conn.execute("SELECT 1 FROM l2_events WHERE operation_id=?", (operation_id,)).fetchone():
            raise LifecycleError("Operation already used")
        if conn.execute("SELECT count(*) FROM l2_proposals").fetchone()[0] >= MAX_PROPOSALS:
            raise LifecycleError("complete_read_limit_exceeded")
        expected = DailyMovementServiceV1._expected(
            service, conn, source_id, record_id, ref, reply, kind, expected_proposal_version
        )
        callback = getattr(service.port, "movement_proposal", None)
        if not callable(callback):
            raise LifecycleError("Daily evidence port unavailable")
        before = canonical(asdict(expected))
        fingerprint = _fingerprint(conn)
        observation = callback(conn, observation_id, expected)
        if (
            canonical(asdict(expected)) != before
            or _fingerprint(conn) != fingerprint
            or type(observation) is not VerifiedMovementProposalV1
            or observation.format != OBSERVATION_FORMAT
            or observation.evidence_id != observation_id
            or observation.source_id != source_id
            or observation.principal_id != service.binding.principal_id
            or observation.client_id != service.binding.client_id
            or observation.request_sha256 != digest(asdict(expected))
        ):
            raise LifecycleError("Daily proposal evidence/request mismatch")
        values = _compile_movement_proposal(
            conn, decode_command(observation.raw_proposal), expected
        )
        _require_current(conn, expected)
        version = expected.expected_proposal_version + 1
        proposal_id = _id("daily-proposal")
        material = [
            source_id,
            version,
            asdict(observation),
            values,
            expected.expected_version,
            expected.record_id,
        ]
        sha = digest(material)
        sealed = {
            "format": OBSERVATION_FORMAT,
            "observation": asdict(observation),
            "expected": asdict(expected),
        }
        sealed_json = canonical(sealed)
        # Never append an envelope that this version's exact reader cannot
        # decode. Original capture remains retained on a size refusal.
        strict_json(sealed_json)
        conn.execute(
            "INSERT INTO l2_proposals VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                proposal_id,
                source_id,
                version,
                observation_id,
                expected.expected_version,
                expected.record_id,
                canonical(values),
                sealed_json,
                sha,
                service._now(),
            ),
        )
        _event(conn, operation_id, "propose", proposal_id, material)
        return ProposalRef(proposal_id, source_id, version, sha)

    def propose_movement_create(
        self,
        source_id,
        observation_id,
        expected_proposal_version,
        operation_id,
        *,
        reply_evidence_id=None,
    ):
        with self._write() as (service, conn):
            _audit(service, conn)
            result = self._propose(
                service,
                conn,
                source_id,
                observation_id,
                operation_id,
                reply=reply_evidence_id,
                expected_proposal_version=expected_proposal_version,
            )
        return result

    def propose_movement_change(
        self,
        record_id,
        observation_id,
        expected_bundle_ref,
        operation_id,
        *,
        reply_evidence_id,
        command_kind,
    ):
        with self._write() as (service, conn):
            _audit(service, conn)
            fact = _row(conn, "l2_facts", "record_id", record_id)
            result = self._propose(
                service,
                conn,
                fact["source_id"],
                observation_id,
                operation_id,
                record_id=record_id,
                ref=expected_bundle_ref,
                reply=reply_evidence_id,
                kind=command_kind,
            )
        return result

    def propose_manual_receipt_expense(self, source_id, fields_reply, operation_id):
        """Propose one expense from the current authenticated manual receipt history."""
        from .. import receipt_posting_v1 as receipt_posting

        with self._write() as (service, conn):
            _audit(service, conn)
            return receipt_posting.propose(service, conn, source_id, fields_reply, operation_id)

    def propose_ocr_receipt_expense(self, source_id, fields_reply, operation_id):
        """Propose an expense from its closed OCR bundle and authenticated receipt replies."""
        from .. import receipt_posting_v1 as receipt_posting

        with self._write() as (service, conn):
            _audit(service, conn)
            return receipt_posting.propose(
                service,
                conn,
                source_id,
                fields_reply,
                operation_id,
                observation_format=receipt_posting.OCR_OBSERVATION_FORMAT,
            )

    def prepare_review(self, proposal_id, expected_proposal_version):
        from .. import receipt_posting_v1 as receipt_posting

        with self._write() as (service, conn):
            with _movement_review_history_scope_v1(
                conn, service.port._port, service.owner, service.binding
            ):
                _audit(service, conn)
            proposal = _row(conn, "l2_proposals", "proposal_id", proposal_id)
            expected = verify_proposal(service, conn, proposal)
            receipt = type(expected) is receipt_posting._ReceiptExpectedMovementV1
            if proposal["version"] != expected_proposal_version:
                raise LifecycleError("stale_proposal_version")
            values = strict_json(proposal["values_json"])
            if values.get("format") == INCOMPLETE_FORMAT:
                raise LifecycleError("incomplete_proposal: " + ",".join(values["missing_fields"]))
            validate_movement(values)
            existing = conn.execute(
                "SELECT * FROM l2_reviews WHERE proposal_id=?", (proposal_id,)
            ).fetchone()
            if existing:
                _, retained_delivery = verify_review(service, conn, existing)
                if retained_delivery is None:
                    if receipt:
                        receipt_posting.require_current_receipt(service, conn, expected)
                    _require_current(conn, expected, proposal=proposal)
                    _require_refund_compatible_review(conn, expected, values)
                result = _review_dto(conn, existing)
            else:
                if receipt:
                    receipt_posting.require_current_receipt(service, conn, expected)
                else:
                    _current_movement_source_key(service, conn, expected, allow_archived=True)
                _require_current(conn, expected, proposal=proposal)
                review_id = _id("daily-review")
                now = service._now()
                require_accounts(conn, expected, values)
                _require_refund_compatible_review(conn, expected, values)
                dependency = selected_dependency(expected, values)
                material = {
                    "format": REVIEW_FORMAT,
                    "binding": asdict(service.binding),
                    "review_id": review_id,
                    "proposal_id": proposal_id,
                    "proposal_sha256": proposal["proposal_sha256"],
                    "command_kind": expected.command_kind,
                    "target_bundle_ref": expected.target_bundle_ref,
                    "before_values": expected.before_values,
                    "after_values": values,
                    "instruction_ref": values["instruction_ref"],
                    "reason_ref": values["reason_ref"],
                    "account_dependencies": dependency,
                    "account_impact_changes": review_impact_changes(expected.before_values, values),
                    "created_at": now,
                    "expires_at": now + 600,
                }
                if any(i["values"].get("opening_dependency_map") is not None for i in dependency):
                    changes, effects = movement_review_effects(conn, expected, values)
                    material["format"] = "finance-daily-movement-review-v2"
                    material["account_impact_changes"] = changes
                    material["resolved_effects"] = effects
                if receipt:
                    material["format"] = expected.review_format
                    material["receipt"] = receipt_posting.receipt_card_material(expected, now)
                sha = digest(material)
                conn.execute(
                    "INSERT INTO l2_reviews VALUES(?,?,?,?,?,?,?,?)",
                    (
                        review_id,
                        proposal_id,
                        expected.expected_version,
                        expected.record_id,
                        canonical(values),
                        canonical(material),
                        sha,
                        now,
                    ),
                )
                _event(conn, "prepare-" + review_id, "review", review_id, material)
                result = _review_dto(conn, _row(conn, "l2_reviews", "review_id", review_id))
        return result

    def record_delivery(self, review_id, delivery_evidence_id):
        from .. import receipt_posting_v1 as receipt_posting

        with self._write() as (service, conn):
            _audit(service, conn)
            row = _row(conn, "l2_reviews", "review_id", review_id)
            expected, retained_delivery = verify_review(service, conn, row)
            receipt = type(expected) is receipt_posting._ReceiptExpectedMovementV1
            values = strict_json(row["values_json"])
            if retained_delivery is None and _reuses_receipt_change_evidence(
                service, conn, expected, values, delivery_evidence_id
            ):
                raise LifecycleError("Receipt change requires separate delivery evidence")
            if retained_delivery is None and not receipt:
                _current_movement_source_key(service, conn, expected, allow_archived=True)
            fingerprint = _fingerprint(conn)
            actual = (
                receipt_posting.read_delivery(service, conn, expected, row, delivery_evidence_id)
                if receipt
                else service.port.delivery(
                    conn,
                    delivery_evidence_id,
                    ExpectedDisplay(expected.binding, review_id, row["review_sha256"]),
                )
            )
            service._actor(actual)
            if (
                actual.evidence_id != delivery_evidence_id
                or actual.review_id != review_id
                or actual.display_sha256 != row["review_sha256"]
                or _fingerprint(conn) != fingerprint
            ):
                raise LifecycleError("Daily actual delivery mismatch")
            existing = conn.execute(
                "SELECT * FROM l2_deliveries WHERE review_id=?", (review_id,)
            ).fetchone()
            if existing:
                if existing["evidence_id"] != delivery_evidence_id or existing[
                    "material_json"
                ] != canonical(asdict(actual)):
                    raise LifecycleError("Daily delivery replay mismatch")
            else:
                if receipt:
                    receipt_posting.require_current_receipt(service, conn, expected)
                proposal = _row(conn, "l2_proposals", "proposal_id", row["proposal_id"])
                _require_current(conn, expected, proposal=proposal)
                require_accounts(conn, expected, values)
                _require_refund_compatible_review(conn, expected, values)
                conn.execute(
                    "INSERT INTO l2_deliveries VALUES(?,?,?)",
                    (review_id, delivery_evidence_id, canonical(asdict(actual))),
                )
                _event(
                    conn, "delivery-" + delivery_evidence_id, "delivery", review_id, asdict(actual)
                )
            result = _review_dto(conn, row)
        return result

    def confirm(self, review_id, action_evidence_id, operation_id):
        from .. import receipt_posting_v1 as receipt_posting

        text(review_id, "review id")
        text(action_evidence_id, "action evidence id")
        text(operation_id, "operation id")
        from .._finalization_journal_v1 import _assert_unreserved
        from .._finalization_plan_v1 import _append_finalization, _FinalizationPlanV1

        with self._write() as (service, conn):
            _audit(service, conn)
            result = _existing_receipt(service, conn, review_id, action_evidence_id, operation_id)
            if result is None:
                _assert_unreserved(conn, review_id, action_evidence_id, operation_id)
                row = _row(conn, "l2_reviews", "review_id", review_id)
                expected, delivery = verify_review(service, conn, row)
                receipt = type(expected) is receipt_posting._ReceiptExpectedMovementV1
                material = strict_json(row["material_json"])
                values = validate_movement(strict_json(row["values_json"]))
                now = service._now()
                if (
                    delivery is None
                    or material["binding"] != asdict(service.binding)
                    or not material["created_at"] <= now < material["expires_at"]
                ):
                    raise LifecycleError("Daily review lacks current delivery/binding/expiry")
                fingerprint = _fingerprint(conn)
                action = (
                    receipt_posting.read_action(
                        service, conn, expected, row, delivery, action_evidence_id, now
                    )
                    if receipt
                    else service.port.action(
                        conn,
                        action_evidence_id,
                        ExpectedAction(
                            service.binding,
                            review_id,
                            row["review_sha256"],
                            delivery["evidence_id"],
                        ),
                    )
                )
                service._actor(action)
                if (
                    action.evidence_id != action_evidence_id
                    or (
                        not receipt
                        and action_evidence_id
                        in {
                            expected.instruction["evidence_id"],
                            values["instruction_ref"]["evidence_id"],
                        }
                    )
                    or _reuses_receipt_change_evidence(
                        service,
                        conn,
                        expected,
                        values,
                        action_evidence_id,
                        delivery_id=delivery["evidence_id"],
                    )
                    or reuses_supplement_evidence(service, conn, expected, action_evidence_id)
                    or action.review_id != review_id
                    or action.review_sha256 != row["review_sha256"]
                    or action.delivery_evidence_id != delivery["evidence_id"]
                    or action.action != "confirm"
                    or _fingerprint(conn) != fingerprint
                ):
                    raise LifecycleError("Daily action or callback state mismatch")
                proposal = _row(conn, "l2_proposals", "proposal_id", row["proposal_id"])
                _require_current(conn, expected, proposal=proposal)
                require_accounts(conn, expected, values)
                predecessor = conn.execute(
                    "SELECT * FROM l2_facts WHERE record_id=? ORDER BY version DESC LIMIT 1",
                    (expected.record_id,),
                ).fetchone()
                _require_fact_capacity(
                    conn, new_record=predecessor is None, daily_capacity=service.daily_capacity
                )
                if receipt:
                    receipt_posting.require_current_receipt(service, conn, expected)
                    source_key = expected.expense.history.source.source_key
                else:
                    source_key = _current_movement_source_key(
                        service, conn, expected, allow_archived=predecessor is not None
                    )
                # Source revalidation is an external callback too: recheck all
                # optimistic state after it and before the only three appends.
                if _fingerprint(conn) != fingerprint:
                    raise LifecycleError("State changed during source revalidation")
                _require_current(conn, expected, proposal=proposal)
                require_accounts(conn, expected, values)
                from .refund_inventory_v1 import require_refund_compatible_expense_change

                require_refund_compatible_expense_change(conn, predecessor, values)
                version = expected.expected_version + 1
                economic = predecessor["economic_event_id"] if predecessor else source_key
                previous = predecessor["fact_sha256"] if predecessor else None
                sha = digest(
                    _fact_material(
                        expected.record_id, version, economic, expected.source_id, values, previous
                    )
                )
                last_seq, last_sha = _tail(conn)
                seq = last_seq + 1
                payload = {
                    "review_id": review_id,
                    "action": asdict(action),
                    "fact_sha256": sha,
                    "version": version,
                    "accepted_at": now,
                }
                fact = (
                    expected.record_id,
                    version,
                    economic,
                    expected.source_id,
                    review_id,
                    canonical(values),
                    previous,
                    sha,
                    seq,
                )
                decision = (
                    action_evidence_id,
                    review_id,
                    operation_id,
                    expected.record_id,
                    version,
                    canonical(asdict(action)),
                )
                event = (
                    seq,
                    operation_id,
                    "confirm",
                    expected.record_id,
                    canonical(payload),
                    last_sha,
                    digest([seq, operation_id, "confirm", expected.record_id, payload, last_sha]),
                )
                _append_finalization(conn, _FinalizationPlanV1(fact, decision, event))
                result = _receipt(_row_version(conn, expected.record_id, version))
        return result

    def lookup_commit_receipt(self, operation_id, *, review_id, action_evidence_id):
        text(review_id, "review id")
        text(action_evidence_id, "action evidence id")
        text(operation_id, "operation id")
        with self._read() as (service, conn):
            _audit(service, conn)
            return _existing_receipt(service, conn, review_id, action_evidence_id, operation_id)

    def pending(self, limit=20):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise LifecycleError("Bounded pending page required")
        with self._read() as (service, conn):
            _audit(service, conn)
            rows = conn.execute(
                "SELECT p.* FROM l2_proposals p WHERE "
                "json_extract(p.observation_json,'$.format')=? AND "
                "p.version=(SELECT max(version) FROM l2_proposals WHERE source_id=p.source_id) "
                "AND NOT EXISTS(SELECT 1 FROM l2_reviews r JOIN l2_decisions d "
                "ON d.review_id=r.review_id WHERE r.proposal_id=p.proposal_id) "
                "ORDER BY p.created_at DESC,p.proposal_id LIMIT ?",
                (OBSERVATION_FORMAT, limit),
            ).fetchall()
            result = []
            for row in rows:
                if strict_json(row["observation_json"]).get("format") == OBSERVATION_FORMAT:
                    result.append(_pending_view(row))
            return tuple(result)

    def expense_payment_reask_v1(self, source_id, expected_proposal_version):
        """Read current draft and account evidence for a replacement payment question."""
        text(source_id, "movement source id")
        with self._read() as (service, conn):
            _audit(service, conn)
            service._source(conn, source_id)
            return expense_payment_reask_material_v1(conn, source_id, expected_proposal_version)

    def pending_for_source(self, source_id: str) -> dict | None:
        """Find the current unfinished movement for an exact captured source."""
        text(source_id, "movement source id")
        with self._read() as (service, conn):
            _audit(service, conn)
            proposal = conn.execute(
                "SELECT * FROM l2_proposals WHERE source_id=? ORDER BY version DESC LIMIT 1",
                (source_id,),
            ).fetchone()
            if proposal is None:
                return None
            observation = strict_json(proposal["observation_json"])
            if observation.get("format") != OBSERVATION_FORMAT:
                return None
            if observation["expected"]["binding"] != asdict(service.binding):
                return None
            if conn.execute(
                "SELECT 1 FROM l2_reviews r JOIN l2_decisions d ON d.review_id=r.review_id "
                "WHERE r.proposal_id=? LIMIT 1",
                (proposal["proposal_id"],),
            ).fetchone():
                return None
            return _pending_view(proposal)
