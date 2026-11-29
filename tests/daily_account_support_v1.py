"""Trusted synthetic source/proposal/display/action port for daily tests."""

import hashlib
import json
from dataclasses import asdict

from finance_core.lifecycle_v2 import (
    LifecycleError,
    VerifiedAction,
    VerifiedDelivery,
    VerifiedObservation,
    VerifiedSource,
)
from finance_core.lifecycle_v2.contracts import canonical, digest
from finance_core.lifecycle_v2.daily_v1.contracts import (
    VerifiedDailyProposalV1,
    instruction_ref,
    strict_json,
)
from finance_core.lifecycle_v2.daily_v1.opening_contracts_v1 import (
    VerifiedOpeningInstructionLinkV1,
    VerifiedOpeningProposalV2,
)

NOW = 1794877200


class DailyPort:
    def __init__(self):
        self.sources = {}
        self.commands = {}
        self.observations = {}
        self.movement_observations = {}
        self.movement_sources = {}
        self.movement_latest = {}
        self.movement_links = {}
        self.movement_link_origins = {}
        self.movement_questions = {}
        self.movement_delivered_questions = {}
        self.movement_latest_question = {}
        self.deliveries = {}
        self.actions = {}
        self.native_observations = {}
        self.native_raw = {}
        self.bad_actor = False
        self.on_action = None
        self.add_source("source1", "Create a MYR bank account with opening 12.30")

    def add_source(self, identity, text):
        source = VerifiedSource(
            identity,
            "user",
            "chat",
            "message-" + identity,
            text,
            hashlib.sha256(text.encode()).hexdigest(),
            NOW,
        )
        self.sources[identity] = source
        return source

    def source(self, conn, identity):
        return self.sources[identity]

    def daily_proposal(self, conn, identity, expected):
        if identity not in self.observations:
            self.observations[identity] = VerifiedDailyProposalV1(
                identity,
                expected.source_id,
                "user",
                "chat",
                digest(asdict(expected)),
                json.dumps(self.commands[identity]),
            )
        return self.observations[identity]

    def remember_movement_source(self, captured, evidence_id):
        # Called by the synthetic transport after a real capture, before Core
        # asks for a link. No expected callback context is used to manufacture it.
        self.movement_sources[captured.source_id] = {
            "source_ref": asdict(captured),
            "evidence_id": evidence_id,
        }

    def remember_movement_proposal(self, proposal):
        self.movement_latest[proposal.source_id] = {
            "proposal_id": proposal.proposal_id,
            "version": proposal.version,
            "proposal_sha256": proposal.proposal_sha256,
        }

    def _registered_target(self, binding, source_id, instruction_id, kind, fact_ref=None):
        from finance_core.lifecycle_v2.daily_v1 import movement_record_id_v1
        from finance_core.lifecycle_v2.daily_v1.contracts import instruction_ref

        registered = self.movement_sources[source_id]
        return {
            "binding": asdict(binding),
            "source_id": source_id,
            "source_sha256": registered["source_ref"]["source_sha256"],
            "source_instruction_ref": instruction_ref(
                asdict(self.sources[registered["evidence_id"]])
            ),
            "instruction_ref": instruction_ref(asdict(self.sources[instruction_id])),
            "record_id": fact_ref.record_id if fact_ref else movement_record_id_v1(source_id),
            "command_kind": kind,
            "current_proposal": self.movement_latest.get(source_id),
            "target_fact_ref": asdict(fact_ref) if fact_ref else None,
        }

    def register_movement_instruction(
        self, binding, source_id, instruction_id, kind="movement_create", fact_ref=None
    ):
        from finance_core.lifecycle_v2.contracts import canonical

        target = self._registered_target(binding, source_id, instruction_id, kind, fact_ref)
        initial = (
            target["current_proposal"] is None
            and fact_ref is None
            and target["instruction_ref"] == target["source_instruction_ref"]
        )
        if initial:
            association = {
                "evidence_id": instruction_id,
                "sha256": self.sources[instruction_id].original_sha256,
            }
        else:
            identity = "selection-" + instruction_id
            origin = {
                "format": "synthetic-explicit-target-selection-v1",
                "selected_target": target,
                "instruction_id": instruction_id,
            }
            self.movement_link_origins[identity] = origin
            association = {"evidence_id": identity, "sha256": digest(origin)}
        material = {
            "format": "finance-daily-movement-instruction-link-v1",
            "mode": "initial_instruction" if initial else "direct_targeted_instruction",
            "target": target,
            "association_ref": association,
            "question": None,
        }
        self.movement_links[instruction_id] = {
            "evidence_id": "instruction-link-" + instruction_id,
            "link_json": canonical(material),
        }

    def register_opening_question(self, binding, source_id, question_id, subject, **kwargs):
        return self.register_movement_question(
            binding, source_id, question_id, "opening_coverage", subject, **kwargs
        )

    def register_movement_question(
        self,
        binding,
        source_id,
        question_id,
        purpose,
        subject,
        *,
        version=1,
        kind="movement_create",
        fact_ref=None,
    ):
        from finance_core.lifecycle_v2.daily_v1.movement_contracts import question_target

        if purpose in {"account_selection", "expense_payment"} and set(subject) != {
            "draft_fields",
            "offered_accounts",
        }:
            raise ValueError(
                "Delivered account question contains only the draft and offered accounts"
            )
        registered = self.movement_sources[source_id]
        target = question_target(
            self._registered_target(binding, source_id, registered["evidence_id"], kind, fact_ref)
        )
        delivery_id = "question-delivery-" + question_id + "-" + str(version)
        delivered = {
            "question_id": question_id,
            "question_version": version,
            "purpose": purpose,
            "target": target,
            "subject": subject,
        }
        self.movement_delivered_questions[delivery_id] = delivered
        question = {
            **delivered,
            "delivery_ref": {"evidence_id": delivery_id, "sha256": digest(delivered)},
        }
        self.movement_questions[question_id + ":" + str(version)] = question
        self.movement_latest_question[question_id] = version
        return question

    def register_opening_reply(self, question, instruction_id, *, actual_delivery_id=None):
        self.register_movement_reply(
            question, instruction_id, actual_delivery_id=actual_delivery_id
        )

    def register_movement_reply(
        self,
        question,
        instruction_id,
        *,
        actual_delivery_id=None,
        selected_account=None,
        payment=None,
        native_payment_reply=False,
        correction=None,
    ):
        from finance_core.lifecycle_v2.contracts import canonical
        from finance_core.lifecycle_v2.daily_v1.contracts import instruction_ref

        identity = instruction_id if native_payment_reply else "reply-association-" + instruction_id
        origin = {
            "format": "synthetic-actual-question-reply-v1",
            "instruction_id": instruction_id,
            "instruction_sha256": self.sources[instruction_id].original_sha256,
            "question_id": question["question_id"],
            "question_version": question["question_version"],
            "delivery_evidence_id": actual_delivery_id or question["delivery_ref"]["evidence_id"],
            "current_version_at_reply": self.movement_latest_question[question["question_id"]],
        }
        if question["purpose"] == "account_selection":
            if selected_account is None:
                raise ValueError("The actual account reply must identify the selected account")
            origin["selected_account"] = selected_account
            question = {
                **question,
                "subject": {**question["subject"], "selected_account": selected_account},
            }
        if payment is not None:
            origin["payment"] = payment
            question = {**question, "subject": {**question["subject"], **payment}}
        if correction is not None:
            origin["correction"] = correction
        self.movement_link_origins[identity] = origin
        material = {
            "format": "finance-daily-movement-instruction-link-v1",
            "mode": "question_reply",
            "target": {
                **question["target"],
                "instruction_ref": instruction_ref(asdict(self.sources[instruction_id])),
            },
            "association_ref": {"evidence_id": identity, "sha256": digest(origin)},
            "question": question,
        }
        if payment is not None:
            material["format"] = "finance-daily-expense-payment-link-v1"
        if correction is not None:
            material["format"] = "finance-daily-movement-instruction-link-v2"
            material["correction"] = correction
        self.movement_links[instruction_id] = {
            "evidence_id": "instruction-link-" + instruction_id,
            "link_json": canonical(material),
        }

    def movement_instruction_link(self, conn, identity, expected_target):
        from finance_core.lifecycle_v2 import LifecycleError
        from finance_core.lifecycle_v2.daily_v1 import VerifiedMovementInstructionLinkV1
        from finance_core.lifecycle_v2.daily_v1.contracts import strict_json

        # Lookup and independent original-relation verification only. In
        # particular, expected_target is never copied into an evidence result.
        value = self.movement_links[identity]
        link = strict_json(value["link_json"])
        if link["mode"] != "initial_instruction":
            reference = link["association_ref"]
            original = self.movement_link_origins[reference["evidence_id"]]
            if digest(original) != reference["sha256"]:
                raise LifecycleError("Synthetic actual association evidence missing or changed")
            if link["mode"] == "question_reply":
                question = link["question"]
                retained = self.movement_questions[
                    question["question_id"] + ":" + str(question["question_version"])
                ]
                if "selected_account" in original:
                    retained = {
                        **retained,
                        "subject": {
                            **retained["subject"],
                            "selected_account": original["selected_account"],
                        },
                    }
                if "payment" in original:
                    retained = {
                        **retained,
                        "subject": {**retained["subject"], **original["payment"]},
                    }
                delivered = self.movement_delivered_questions[original["delivery_evidence_id"]]
                if (
                    retained != question
                    or original["current_version_at_reply"] != question["question_version"]
                    or original["instruction_id"] != identity
                    or original["instruction_sha256"] != self.sources[identity].original_sha256
                    or question["delivery_ref"]["evidence_id"] != original["delivery_evidence_id"]
                    or digest(delivered) != question["delivery_ref"]["sha256"]
                    or link.get("correction") != original.get("correction")
                ):
                    raise LifecycleError(
                        "Synthetic actual question/delivery/reply association mismatch"
                    )
            elif original["selected_target"] != link["target"]:
                raise LifecycleError("Synthetic actual selected target differs")
        return VerifiedMovementInstructionLinkV1(**value)

    def movement_proposal(self, conn, identity, expected):
        from finance_core.lifecycle_v2.daily_v1 import VerifiedMovementProposalV1

        if identity not in self.movement_observations:
            self.movement_observations[identity] = VerifiedMovementProposalV1(
                identity,
                expected.source_id,
                "user",
                "chat",
                digest(asdict(expected)),
                json.dumps(self.commands[identity]),
            )
        return self.movement_observations[identity]

    def provider(self, conn, identity, expected):
        if identity not in self.native_observations:
            self.native_observations[identity] = VerifiedObservation(
                identity,
                expected.source_id,
                "user",
                self.native_raw[identity],
                digest(asdict(expected)),
                expected.projection["reply_text"],
            )
        return self.native_observations[identity]

    def delivery(self, conn, identity, expected):
        if identity not in self.deliveries:
            self.deliveries[identity] = VerifiedDelivery(
                identity, expected.review_id, expected.review_sha256, "user", "chat"
            )
        return self.deliveries[identity]

    def action(self, conn, identity, expected):
        if self.on_action:
            self.on_action(conn, identity, expected)
        if identity not in self.actions:
            self.actions[identity] = VerifiedAction(
                identity,
                expected.review_id,
                expected.review_sha256,
                expected.delivery_evidence_id,
                "other" if self.bad_actor else "user",
                "chat",
            )
        return self.actions[identity]


class OpeningPort(DailyPort):
    def __init__(self):
        super().__init__()
        self.opening_links = {}
        self.opening_origins = {}
        self.opening_observations = {}
        self.opening_questions = {}
        self.opening_deliveries = {}
        self.latest_opening_questions = {}
        self.opening_reply_associations = {}

    def register_opening(
        self,
        binding,
        source,
        account,
        previous,
        response_id,
        original_id=None,
        kind="opening_correct",
        question=None,
    ):
        original_id = original_id or response_id
        target = {
            "binding": asdict(binding),
            "source_id": source.source_id,
            "source_sha256": source.source_sha256,
            "source_instruction_ref": instruction_ref(asdict(self.sources["source1"])),
            "instruction_ref": instruction_ref(asdict(self.sources[original_id])),
            "response_ref": instruction_ref(asdict(self.sources[response_id])),
            "record_id": account.account_id,
            "command_kind": kind,
            "current_proposal": {
                k: asdict(previous)[k] for k in ("proposal_id", "version", "proposal_sha256")
            },
            "target_fact_ref": asdict(account.bundle_ref),
        }
        selections = []
        if question:
            raw = self.sources[response_id].raw_input
            for line in raw.split("; "):
                selected, choice = line.split("=", 1)
                record_id, role = selected.rsplit(":", 1)
                matches = [
                    s
                    for s in question["subjects"]
                    if s["movement_fact_ref"]["record_id"] == record_id and s["impact_role"] == role
                ]
                if len(matches) != 1:
                    raise LifecycleError("Actual reply selects an unlisted row")
                start = raw.index(line) + len(selected) + 1
                selections.append(
                    {
                        "movement_fact_ref": matches[0]["movement_fact_ref"],
                        "impact_role": role,
                        "span": None
                        if choice.strip().casefold()
                        in {
                            "unknown",
                            "uncertain",
                            "unsure",
                            "not sure",
                            "不确定",
                            "未知",
                            "不清楚",
                        }
                        else [start, start + len(choice)],
                    }
                )
        origin_id = "opening-association-" + response_id
        origin = {
            "target": target,
            "response_id": response_id,
            "question": question,
            "selections": selections,
        }
        self.opening_origins[origin_id] = origin
        self.opening_reply_associations[response_id] = (
            {
                "question_id": question["question_id"],
                "question_version": question["question_version"],
                "delivery_ref": question["delivery_ref"],
                "current_version_at_reply": self.latest_opening_questions[question["question_id"]],
            }
            if question
            else None
        )
        self.opening_links[response_id] = {
            "evidence_id": "opening-link-" + response_id,
            "link_json": canonical(
                {
                    "format": "finance-daily-opening-instruction-link-v1",
                    "mode": "dependency_answers" if question else "opening_instruction",
                    "target": target,
                    "association_ref": {"evidence_id": origin_id, "sha256": digest(origin)},
                    "question": question,
                    "selections": selections,
                }
            ),
        }

    def deliver_opening_question(self, material, question_id, version=1):
        proposal = {
            k: material["proposal_ref"][k] for k in ("proposal_id", "version", "proposal_sha256")
        }
        delivered = {
            "question_id": question_id,
            "question_version": version,
            "proposal_ref": proposal,
            "list_sha256": material["list_sha256"],
            "subjects": material["subjects"],
        }
        delivery_id = "opening-question-delivery-" + question_id + ":" + str(version)
        self.opening_deliveries[delivery_id] = delivered
        question = {
            **delivered,
            "delivery_ref": {"evidence_id": delivery_id, "sha256": digest(delivered)},
        }
        self.opening_questions[question_id + ":" + str(version)] = question
        self.latest_opening_questions[question_id] = version
        return question

    def opening_instruction_link_v1(self, conn, identity, expected_target):
        # Lookup original relation; expected is never copied into evidence.
        result = self.opening_links[identity]
        value = strict_json(result["link_json"])
        origin = self.opening_origins[value["association_ref"]["evidence_id"]]
        if (
            digest(origin) != value["association_ref"]["sha256"]
            or origin["target"] != value["target"]
            or origin["selections"] != value["selections"]
        ):
            raise LifecycleError("Synthetic independent opening target changed")
        if value["mode"] == "dependency_answers":
            question = value["question"]
            actual_reply = self.opening_reply_associations[identity]
            delivery = self.opening_deliveries[actual_reply["delivery_ref"]["evidence_id"]]
            if (
                self.opening_questions[
                    question["question_id"] + ":" + str(question["question_version"])
                ]
                != question
                or actual_reply["question_id"] != question["question_id"]
                or actual_reply["question_version"] != question["question_version"]
                or actual_reply["current_version_at_reply"] != question["question_version"]
                or actual_reply["delivery_ref"] != question["delivery_ref"]
                or digest(delivery) != question["delivery_ref"]["sha256"]
            ):
                raise LifecycleError("Synthetic original opening question/delivery/reply differs")
        return VerifiedOpeningInstructionLinkV1(**result)

    def opening_proposal_v2(self, conn, identity, expected):
        if identity not in self.opening_observations:
            self.opening_observations[identity] = VerifiedOpeningProposalV2(
                identity,
                expected.source_id,
                "user",
                "chat",
                digest(asdict(expected)),
                canonical(self.commands[identity]),
            )
        return self.opening_observations[identity]


def unknown_time():
    return {
        "format": "finance-daily-as-of-v1",
        "precision": "unknown",
        "timestamp": None,
        "local_date": None,
        "timezone": "Asia/Singapore",
    }


def command(kind="account_create", fields=None, reason_span=None):
    if fields is None:
        fields = {
            "name": "Daily",
            "account_type": "bank",
            "currency": "MYR",
            "opening": {"amount": "12.30", "as_of": unknown_time()},
        }
    return {
        "format": "finance-daily-command-v1",
        "command_kind": kind,
        "fields": fields,
        "reason_span": reason_span,
    }
