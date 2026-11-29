"""Source-authenticated daily expense proposals without an invented merchant or debit."""

from __future__ import annotations

import json
import re
from datetime import date

from finance_core.money import Money, canonical_money_str
from finance_core.parser_proposals.independent_ai_v2 import (
    MIN_TRANSACTION_YEAR,
    _coverage,
    _evidence,
    _pairs,
    compute_date,
    evidence_texts,
)

_CATEGORIES = {
    "餐饮": ("早餐", "午餐", "晚餐", "午饭", "早饭", "晚饭", "咖啡", "奶茶", "饮料", "外卖"),
    "交通": ("打车", "坐地铁", "坐公交", "车费", "停车", "加油"),
    "购物": ("买菜", "买水果", "买日用品", "买书", "超市购物"),
}
_CATEGORY = {item: category for category, items in _CATEGORIES.items() for item in items}
_CURRENCY = {
    "新币": "SGD",
    "新元": "SGD",
    "令吉": "MYR",
    "马币": "MYR",
    "美元": "USD",
    "人民币": "CNY",
    "SGD": "SGD",
    "MYR": "MYR",
    "USD": "USD",
    "CNY": "CNY",
}
_DIGITS = "零一二三四五六七八九"
_HAN_WHOLE = r"(?:零|[一二两三四五六七八九]|[二三四五六七八九]?十[一二三四五六七八九]?)"
_HAN_AMOUNT = _HAN_WHOLE + r"(?:块[一二三四五六七八九](?:毛)?|块|点[零一二三四五六七八九]{1,2})?"
_STATEMENT = re.compile(
    r" *我?(?P<day>今天|昨天|前天|刚才|[0-9]{4}-[0-9]{2}-[0-9]{2})? *我? *"
    + r"(?P<description>"
    + "|".join(_CATEGORY)
    + r") *(?:花了|付了|花费了?|消费了|用了) *"
    + r"(?P<amount>(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?|"
    + _HAN_AMOUNT
    + r") *"
    + r"(?P<currency>"
    + "|".join(_CURRENCY)
    + r") *[。！!]? *"
)
_FIELDS = {"amount", "currency", "transaction_date", "description"}


def _han_amount(text: str) -> str:
    whole, _, decimal = text.replace("两", "二").partition("点")
    whole, _, jiao = whole.partition("块")
    if "十" in whole:
        tens, _, units = whole.partition("十")
        number = (_DIGITS.index(tens) if tens else 1) * 10 + (_DIGITS.index(units) if units else 0)
    else:
        number = _DIGITS.index(whole)
    fraction = jiao.removesuffix("毛") or decimal
    return str(number) + (
        "." + "".join(str(_DIGITS.index(c)) for c in fraction) if fraction else ""
    )


def _statement(raw: str):
    if type(raw) is not str or len(raw) > 128:
        return None
    match = _STATEMENT.fullmatch(raw)
    if match is None:
        return None
    value = match["amount"]
    currency = _CURRENCY[match["currency"]]
    try:
        amount = Money.from_string(value if value.isascii() else _han_amount(value), currency)
        if match["day"] and match["day"][0].isascii():
            if date.fromisoformat(match["day"]).year < MIN_TRANSACTION_YEAR:
                return None
    except ValueError:
        return None
    return (match, amount) if amount.amount > 0 else None


def supports_daily_expense_text_v1(raw: str) -> bool:
    """Only a complete, single, positive expense statement may leave for interpretation."""
    return _statement(raw) is not None


def validated_daily_expense_v1(raw_response: str, projection: dict) -> dict | None:
    """Check mapped v2 operation values, original spans and source-local business date."""
    if (
        projection["interaction_kind"] != "initial"
        or projection["current_values"]
        or projection["reply_text"]
        or projection["unresolved"]
        or projection["selection"] != {"kind": "text"}
    ):
        return None
    raw = projection["source_text"]
    statement = _statement(raw)
    if statement is None or type(raw_response) is not str or len(raw_response) > 16384:
        return None
    source, amount = statement
    context = projection["interpretation_context"]
    if context["timezone"] != "Asia/Singapore":
        return None
    try:
        if len(raw_response.encode("utf-8")) > 16384:
            return None
        result = json.loads(raw_response, object_pairs_hook=_pairs)
        if (
            set(result) != {"schema", "outcome", "intent", "operations", "coverage", "unresolved"}
            or result["schema"] != "finance-independent-ai-result-v2"
            or result["outcome"] != "proposal"
            or result["intent"] != "personal_expense"
            or result["unresolved"] != []
            or len(result["operations"]) != len(_FIELDS)
        ):
            return None
        texts = evidence_texts(projection)
        source_spans: dict[str, tuple[int, int] | None] = {}
        values = {}
        for op in result["operations"]:
            field = op["field"]
            key = "date_expression" if field == "transaction_date" else "value"
            if (
                set(op) != {"field", "op", "operation_id", "evidence", key}
                or op["op"] != "set"
                or field not in _FIELDS
                or field in values
                or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", op["operation_id"]) is None
                or op["operation_id"] in source_spans
            ):
                return None
            ref = "source"
            if field == "transaction_date":
                day = source["day"]
                offset = {None: 0, "刚才": 0, "今天": 0, "昨天": -1, "前天": -2}
                if day in offset:
                    expression = {"kind": "day_offset", "days": offset[day]}
                else:
                    absolute = date.fromisoformat(day)
                    expression = {
                        "kind": "absolute_date",
                        "year": absolute.year,
                        "month": absolute.month,
                        "day": absolute.day,
                    }
                value = compute_date(expression, context)
                if compute_date(op[key], context) != value or day and op[key] != expression:
                    return None
                a, b = source.span("day")
                if day is None:
                    ref = "source_context"
                    # The authenticated local date appears as a canonical JSON string.
                    a = texts[ref].index('"' + value + '"') + 1
                    b = a + len(value)
            else:
                a, b = source.span(field)
                value = {
                    "description": source["description"],
                    "currency": amount.currency,
                    "amount": canonical_money_str(amount.amount, amount.currency),
                }[field]
                actual = op[key]
                if field == "amount":
                    if (
                        type(actual) is not str
                        or re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,2})?", actual) is None
                    ):
                        return None
                    actual = canonical_money_str(
                        Money.from_string(actual, amount.currency).amount, amount.currency
                    )
                if actual != value:
                    return None
            cites = _evidence(op["evidence"], texts)
            if not all(
                cite["role"] == "replacement_value"
                and cite["ref"] == ref
                and cite["start"] <= a < b <= cite["end"]
                and (ref != "source_context" or cite["quote"] == value)
                for cite in cites
            ):
                return None
            values[field] = value
            source_spans[op["operation_id"]] = (a, b) if ref == "source" else None
        coverage = result["coverage"]
        _coverage(coverage, raw, set(source_spans), set())
        if any(s["label"] not in {"resolved_instruction", "non_instruction"} for s in coverage):
            return None
        for operation, span in source_spans.items():
            indices = {
                i
                for segment in coverage
                if operation in segment["operation_ids"]
                for i in range(segment["start"], segment["end"])
            }
            if span is None:
                # A default date comes from the authenticated clock. Its coverage
                # must also identify an actual field of this particular expense.
                if not any(
                    evidence is not None and all(i in indices for i in range(*evidence))
                    for evidence in source_spans.values()
                ):
                    return None
            elif not all(i in indices for i in range(*span)):
                return None
        return {**values, "category": _CATEGORY[source["description"]]}
    except (KeyError, IndexError, TypeError, ValueError, ArithmeticError, RecursionError):
        return None
