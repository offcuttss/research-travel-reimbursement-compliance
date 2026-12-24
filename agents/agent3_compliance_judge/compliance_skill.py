# -*- coding: utf-8 -*-
"""Agent 3 · 合规判定工具包（确定性能力）。

契约：结构化输入 -> 合规判定所需输出（compliance_marks[]）

只做确定性核对，不做审批、不重选制度版本、不臆造字段：
  1. 金额是否超标（按 Agent 2 给出的条款上限与票面间夜数计算）；
  2. 日期是否在出差期内（缺出差期则标「待人工核」，不臆断）；
  3. 类别是否可报、抬头是否缺失（按适用条款核对）。

治理红线：
  - 制度版本由 Agent 2 按费用发生日选定，本工具包只读取，不重选；
  - 判定依据不足时输出「待人工核」，不猜测结果；
  - 只产出合规标记，不批准付款、不出现批准措辞。
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Tuple

# 条款文本解析： "<Category> <= <amount> CNY / night"
CAP_PATTERN = re.compile(
    r"(?i)\b([a-z]+)\s*<=\s*(\d+(?:\.\d+)?)\s*CNY\s*/\s*night\b"
)
# 类别列表文本： "rail, air, hotel, taxi"
CATEGORY_SPLIT = re.compile(r"[,，/]+")

# 标记字段保持 README 契约（item / exceeds_by / clause / flag），
# 同时给出下游 Agent 4 适配层认识的别名（verdict / excess / rule_ref / severity）。
VERDICT_OVER_CAP = "超标"
VERDICT_DATE_MISMATCH = "日期不符"
VERDICT_CATEGORY_NOT_ALLOWED = "类别不可报"
VERDICT_MISSING_FIELD = "缺字段"
VERDICT_MANUAL = "待人工核"

SEVERITY_BLOCKING = "blocking"
SEVERITY_WARNING = "warning"

ITEM_HOTEL_CAP = "hotel_nightly_cap"
ITEM_DATE = "date"
ITEM_TRAVEL_PERIOD = "travel_period"
ITEM_CATEGORY = "category"
ITEM_AMOUNT = "amount"
ITEM_NIGHTS = "nights"
ITEM_HEADER = "header"

RULE_AMOUNT_EXCEEDS = "compliance.amount.exceeds"
RULE_DATE_OUT_OF_PERIOD = "compliance.date.out_of_period"
RULE_DATE_CONFLICT = "compliance.date.conflict"
RULE_TRAVEL_PERIOD_UNAVAILABLE = "compliance.date.travel_period_unavailable"
RULE_CATEGORY_NOT_ALLOWED = "compliance.category.not_allowed"
RULE_HEADER_MISSING = "compliance.header.missing"
RULE_EVIDENCE_INSUFFICIENT = "compliance.evidence.insufficient"


def _to_float(value: Any) -> Optional[float]:
    """只接受真实数字（含数字字符串），不接受布尔值与非法文本。"""
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _to_date(value: Any) -> Optional[date]:
    """解析 YYYY-MM-DD；无法解析时返回 None，绝不猜测日期。"""
    if isinstance(value, date):
        return value
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def parse_trip_period(value: Any) -> Optional[Tuple[date, date]]:
    """把出差期解析成 (start, end)；支持 dict / 元组 / 'A~B' / 'A to B'。"""
    if value is None:
        return None
    if isinstance(value, dict):
        start = _to_date(value.get("start") or value.get("from") or value.get("start_date"))
        end = _to_date(value.get("end") or value.get("to") or value.get("end_date"))
    elif isinstance(value, (tuple, list)) and len(value) >= 2:
        start, end = _to_date(value[0]), _to_date(value[1])
    elif isinstance(value, str):
        text = value.strip()
        # 日期本身含 '-'，不能用 '-' 直接切分；先按显式分隔符切
        parts = re.split(r"\s*(?:~|～|至|\bto\b)\s*", text, flags=re.IGNORECASE)
        if len(parts) == 2:
            start, end = _to_date(parts[0]), _to_date(parts[1])
        else:
            # 兼容 "2023-06-10 2023-06-20" 这类空格分隔的写法
            found = re.findall(r"\d{4}-\d{2}-\d{2}", text)
            if len(found) != 2:
                return None
            start, end = _to_date(found[0]), _to_date(found[1])
    else:
        return None
    if start is None or end is None or start > end:
        return None
    return start, end


def parse_clauses(
    clause_ids: Iterable[str],
    policy_version_key: Optional[str],
    policy_versions: Optional[Dict[str, Dict[str, Any]]],
) -> Dict[str, Any]:
    """从 Agent 2 选出的制度版本条款中解析判断依据。

    只读制度库，不按提交日重选版本；条款缺失时返回空依据，交由主流程降级。
    """
    result: Dict[str, Any] = {
        "policy_version_key": policy_version_key,
        "caps": {},                 # {category: (cap_amount, clause_id)}
        "allowed_categories": set(),
        "header_required_clause": None,
        "resolved_clauses": [],
    }
    if not policy_version_key or not policy_versions:
        return result
    version = policy_versions.get(policy_version_key)
    if not isinstance(version, dict):
        return result

    wanted = {str(cid).strip() for cid in clause_ids if str(cid).strip()}
    clauses = version.get("clauses") or []
    for clause in clauses:
        if not isinstance(clause, dict):
            continue
        cid = str(clause.get("id") or "").strip()
        rule = str(clause.get("rule") or "").strip()
        topic = str(clause.get("topic") or "").strip()
        if wanted and cid not in wanted:
            continue
        if not cid or not rule:
            continue
        result["resolved_clauses"].append(cid)

        cap_match = CAP_PATTERN.search(rule)
        if cap_match:
            category = cap_match.group(1).lower()
            cap = _to_float(cap_match.group(2))
            if cap is not None and cap >= 0:
                result["caps"][category] = (cap, cid)
            continue

        if topic == "reimbursable_categories":
            cats = {
                token.strip().lower()
                for token in CATEGORY_SPLIT.split(rule)
                if token.strip().isalpha()
            }
            result["allowed_categories"].update(cats)
            continue

        if topic == "header_required" or (
            "header" in rule.lower() and "match" in rule.lower()
        ):
            result["header_required_clause"] = cid

    return result


def build_mark(
    *,
    index: int,
    item: str,
    verdict: str,
    severity: str,
    detail: str,
    clause: str = "",
    rule: str = "",
    receipt_id: str = "",
    amount: Any = None,
    limit: Any = None,
    excess: Any = None,
) -> Dict[str, Any]:
    """构造一条合规标记（README 契约字段 + 下游 Agent 4 兼容字段）。"""
    hit_rules: List[str] = []
    if clause:
        hit_rules.append(clause)
    if rule:
        hit_rules.append(rule)
    return {
        "mark_id": "M-%02d" % index,
        "ticket_no": receipt_id or "票据",
        "item": item,
        "verdict": verdict,
        "flag": verdict,
        "severity": severity,
        "clause": clause,
        "rule_ref": clause,
        "amount": amount,
        "limit": limit,
        "exceeds_by": excess,
        "excess": excess,
        "detail": detail,
        "hit_rules": hit_rules,
    }


class ComplianceSkill:
    """Agent 3 专属工具包：结构化输入 -> 合规判定所需输出。"""

    name = "compliance_judge"
    input_contract = "structured_fields + policy_clauses"
    output_contract = "compliance_marks[]"

    def judge(
        self,
        fields: Dict[str, Any],
        clause_ids: Iterable[str],
        policy_version_key: Optional[str],
        policy_versions: Optional[Dict[str, Dict[str, Any]]] = None,
        trip_period: Any = None,
        expense_date: Optional[str] = None,
        receipt_id: str = "",
    ) -> List[Dict[str, Any]]:
        """逐项核对并只返回有问题的合规标记；全部合规时返回空列表。"""
        fields = fields if isinstance(fields, dict) else {}
        clauses = parse_clauses(clause_ids, policy_version_key, policy_versions)
        marks: List[Dict[str, Any]] = []

        def add(**kwargs: Any) -> None:
            marks.append(build_mark(index=len(marks) + 1, receipt_id=receipt_id, **kwargs))

        # 1) 金额是否超标
        amount = _to_float(fields.get("amount"))
        category = str(fields.get("category") or "").strip().lower()
        cap_entry = clauses["caps"].get(category)
        if amount is None or amount < 0:
            add(
                item=ITEM_AMOUNT,
                verdict=VERDICT_MANUAL,
                severity=SEVERITY_WARNING,
                detail="票面金额缺失或无法解析，无法核对是否超标，需财务人工核。",
                rule=RULE_EVIDENCE_INSUFFICIENT,
            )
        elif cap_entry is not None:
            cap, clause_id = cap_entry
            nights_value = fields.get("nights", 1)
            nights = _to_float(nights_value)
            if nights is None or nights <= 0:
                add(
                    item=ITEM_NIGHTS,
                    verdict=VERDICT_MANUAL,
                    severity=SEVERITY_WARNING,
                    detail="票面间夜数无法解析，无法计算住宿上限，需财务人工核。",
                    clause=clause_id,
                    rule=RULE_EVIDENCE_INSUFFICIENT,
                    amount=amount,
                )
            else:
                limit = round(cap * nights, 2)
                excess = round(amount - limit, 2)
                if excess > 0:
                    add(
                        item=ITEM_HOTEL_CAP,
                        verdict=VERDICT_OVER_CAP,
                        severity=SEVERITY_BLOCKING,
                        detail=(
                            "%s 金额 %.2f 元，%s 上限 %.2f 元/晚 × %g 晚 = %.2f 元，"
                            "超出 %.2f 元。"
                            % (category, amount, clause_id, cap, nights, limit, excess)
                        ),
                        clause=clause_id,
                        rule=RULE_AMOUNT_EXCEEDS,
                        amount=amount,
                        limit=limit,
                        excess=excess,
                    )

        # 2) 日期是否在出差期内
        receipt_date = _to_date(fields.get("date") or fields.get("expense_date"))
        task_date = _to_date(expense_date)
        if receipt_date is None:
            add(
                item=ITEM_DATE,
                verdict=VERDICT_MANUAL,
                severity=SEVERITY_WARNING,
                detail="票面日期缺失或格式不正确，无法核对是否在出差期内。",
                rule=RULE_EVIDENCE_INSUFFICIENT,
            )
        elif task_date is not None and receipt_date != task_date:
            add(
                item=ITEM_DATE,
                verdict=VERDICT_MANUAL,
                severity=SEVERITY_WARNING,
                detail=(
                    "票面日期 %s 与费用发生日 %s 不一致，需财务人工核。"
                    % (receipt_date.isoformat(), task_date.isoformat())
                ),
                rule=RULE_DATE_CONFLICT,
            )
        else:
            period = parse_trip_period(trip_period)
            if period is None:
                add(
                    item=ITEM_TRAVEL_PERIOD,
                    verdict=VERDICT_MANUAL,
                    severity=SEVERITY_WARNING,
                    detail="底座未提供出差起止日期，无法核对票面日期是否在出差期内，需财务人工核。",
                    rule=RULE_TRAVEL_PERIOD_UNAVAILABLE,
                )
            elif not (period[0] <= receipt_date <= period[1]):
                add(
                    item=ITEM_DATE,
                    verdict=VERDICT_DATE_MISMATCH,
                    severity=SEVERITY_BLOCKING,
                    detail=(
                        "票面日期 %s 不在出差期 %s ~ %s 内。"
                        % (receipt_date.isoformat(), period[0].isoformat(), period[1].isoformat())
                    ),
                    rule=RULE_DATE_OUT_OF_PERIOD,
                )

        # 3) 类别是否可报
        allowed = clauses["allowed_categories"]
        if not category:
            add(
                item=ITEM_CATEGORY,
                verdict=VERDICT_MANUAL,
                severity=SEVERITY_WARNING,
                detail="费用类别缺失，无法核对是否可报。",
                rule=RULE_EVIDENCE_INSUFFICIENT,
            )
        elif allowed and category not in allowed:
            category_clause = next(
                (cid for cid in clauses["resolved_clauses"] if "-B1" in cid),
                "",
            )
            add(
                item=ITEM_CATEGORY,
                verdict=VERDICT_CATEGORY_NOT_ALLOWED,
                severity=SEVERITY_BLOCKING,
                detail=(
                    "费用类别 %s 不在 %s 允许报销的类别（%s）内。"
                    % (category, policy_version_key or "当前制度", ", ".join(sorted(allowed)))
                ),
                clause=category_clause,
                rule=RULE_CATEGORY_NOT_ALLOWED,
            )

        # 4) 抬头是否缺失（非空抬头是否匹配机构由财务核对，预检不臆断）
        header_clause = clauses["header_required_clause"]
        if header_clause and not str(fields.get("header") or "").strip():
            add(
                item=ITEM_HEADER,
                verdict=VERDICT_MISSING_FIELD,
                severity=SEVERITY_BLOCKING,
                detail="发票抬头为空，按 %s 需补充与单位一致的抬头。" % header_clause,
                clause=header_clause,
                rule=RULE_HEADER_MISSING,
            )

        return marks


__all__ = [
    "ComplianceSkill",
    "parse_clauses",
    "parse_trip_period",
    "build_mark",
    "VERDICT_OVER_CAP",
    "VERDICT_DATE_MISMATCH",
    "VERDICT_CATEGORY_NOT_ALLOWED",
    "VERDICT_MISSING_FIELD",
    "VERDICT_MANUAL",
]
