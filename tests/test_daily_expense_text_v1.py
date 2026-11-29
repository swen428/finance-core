"""A model can only propose the one expense evidenced by the user's original text."""

import json
from datetime import datetime, timezone

import pytest

from finance_core.parser_proposals.daily_expense_text_v1 import (
    supports_daily_expense_text_v1,
    validated_daily_expense_v1,
)
from finance_core.parser_proposals.independent_ai_v2 import canonical_text


def observation(text, day, amount):
    anchor = int(datetime(2026, 11, 28, 18, tzinfo=timezone.utc).timestamp())
    context = {"anchor_timestamp": anchor, "timezone": "Asia/Singapore", "local_date": "2026-11-29"}
    projection = {
        "interaction_kind": "initial",
        "source_text": text,
        "reply_text": "",
        "current_values": {},
        "interpretation_context": context,
        "selection": {"kind": "text"},
        "unresolved": [],
    }
    operations = []
    for field, value, quote in (
        ("description", "午餐", "午餐"),
        ("amount", "12.50", amount),
        ("currency", "SGD", "新币"),
        ("transaction_date", {"kind": "day_offset", "days": -1 if day == "昨天" else 0}, day),
    ):
        ref, original = ("source", text) if quote else ("source_context", canonical_text(context))
        quote = quote or context["local_date"]
        start = original.index(quote)
        operations.append(
            {
                "field": field,
                "operation_id": field,
                "op": "set",
                "date_expression" if field == "transaction_date" else "value": value,
                "evidence": [
                    {
                        "ref": ref,
                        "role": "replacement_value",
                        "quote": quote,
                        "start": start,
                        "end": start + len(quote),
                    }
                ],
            }
        )
    return projection, {
        "schema": "finance-independent-ai-result-v2",
        "intent": "personal_expense",
        "outcome": "proposal",
        "unresolved": [],
        "operations": operations,
        "coverage": [
            {
                "start": 0,
                "end": len(text),
                "label": "resolved_instruction",
                "operation_ids": [op["field"] for op in operations],
                "question_ids": [],
            },
        ],
    }


@pytest.mark.parametrize(
    "day,amount", [("今天", "12.50"), ("刚才", "十二块五"), ("昨天", "十二点五"), ("", "12.5")]
)
def test_exact_local_day_and_money_without_merchant_or_payment(day, amount):
    text = day + "午餐花了" + amount + "新币"
    projection, response = observation(text, day, amount)
    assert supports_daily_expense_text_v1(text)
    assert validated_daily_expense_v1(json.dumps(response), projection) == {
        "description": "午餐",
        "amount": "12.50",
        "currency": "SGD",
        "category": "餐饮",
        "transaction_date": "2026-11-28" if day == "昨天" else "2026-11-29",
    }


@pytest.mark.parametrize(
    "raw",
    [
        "明天午餐花了12.50新币",
        "今天午餐花了12.50",
        "今天午餐花了十二块五",
        "今天午餐花了12.50新币吗",
        "今天午餐花了12.50新币或美元",
        "今天午餐花了十二或十五新币",
        "如果今天午餐花了12.50新币",
        "退款：今天午餐花了12.50新币",
        "今天午餐花了0新币",
        "验证码123456，今天午餐花了12.50新币",
        "今天午餐花了12.501新币",
        "今天午餐花了12.50新币，确认",
        "2026-02-30午餐花了12.50新币",
        "今天午餐花了１２新币",
    ],
)
def test_ambiguous_private_or_nonexpense_never_qualifies(raw):
    assert not supports_daily_expense_text_v1(raw)


def test_explicit_date_must_be_eligible_before_provider_dispatch():
    assert not supports_daily_expense_text_v1("1899-12-31午餐花了12.50新币")
    assert supports_daily_expense_text_v1("1900-01-01午餐花了12.50新币")


def test_coverage_cannot_attach_the_four_operations_only_to_punctuation():
    text = "今天午餐花了12.50新币！"
    projection, response = observation(text, "今天", "12.50")
    whole = response["coverage"][0]
    response["coverage"] = [
        {**whole, "end": len(text) - 1, "label": "non_instruction", "operation_ids": []},
        {**whole, "start": len(text) - 1},
    ]
    assert validated_daily_expense_v1(json.dumps(response), projection) is None


@pytest.mark.parametrize(("end", "valid"), [(1, False), (2, False), (3, True)])
def test_default_day_coverage_identifies_an_expense_field(end, valid):
    text = "我午餐花了12.50新币"
    projection, response = observation(text, "", "12.50")
    whole = response["coverage"][0]
    response["coverage"] = [
        {**whole, "end": end, "operation_ids": ["transaction_date", "description"]},
        {**whole, "start": end, "operation_ids": ["description", "amount", "currency"]},
    ]
    proposal = validated_daily_expense_v1(json.dumps(response), projection)
    assert (proposal is not None) is valid


def test_unencodable_or_unreadable_model_response_has_no_proposal(monkeypatch):
    text = "今天午餐花了12.50新币"
    projection, _ = observation(text, "今天", "12.50")
    assert validated_daily_expense_v1(chr(0xD800), projection) is None

    def decoder_limit(*args, **kwargs):
        raise RecursionError

    monkeypatch.setattr(json, "loads", decoder_limit)
    assert validated_daily_expense_v1("{}", projection) is None


@pytest.mark.parametrize(
    "change", ["currency", "amount", "day", "citation", "coverage", "authority", "merchant"]
)
def test_model_values_and_original_citations_checked_independently(change):
    projection, response = observation("昨天午餐花了十二块五新币", "昨天", "十二块五")
    ops = response["operations"]
    if change == "currency":
        ops[2]["value"] = "USD"
    elif change == "amount":
        ops[1]["value"] = "12.05"
    elif change == "day":
        ops[3]["date_expression"]["days"] = 0
    elif change == "citation":
        ops[1]["evidence"] = ops[0]["evidence"]
    elif change == "coverage":
        response["coverage"][0]["operation_ids"].remove("currency")
    elif change == "authority":
        response["confirm"] = True
    else:
        ops[0]["field"] = "merchant"
    assert validated_daily_expense_v1(json.dumps(response), projection) is None
