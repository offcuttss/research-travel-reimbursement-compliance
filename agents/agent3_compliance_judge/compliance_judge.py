# -*- coding: utf-8 -*-
"""Agent 3 · 合规判定主流程。

流程：输入校验 -> 逐项判定 -> 治理自检 -> 决策
权限边界：只读 extracted_fields + policy_clauses，只写 compliance_marks。
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from compliance_skill import (
    ComplianceSkill,
    RULE_EVIDENCE_INSUFFICIENT,
    SEVERITY_BLOCKING,
    SEVERITY_WARNING,
    VERDICT_MANUAL,
    build_mark,
    parse_clauses,
)

# 与 skills/common.py::Decision 的取值保持一致（不 import 底座也能独立运行）
DECISION_PASS_PRECHECK = "pass_precheck_hint_only"
DECISION_NEEDS_SUPPLEMENT = "needs_supplement"
DECISION_PENDING_MANUAL_REVIEW = "pending_manual_review"

FORBIDDEN_PHRASES = (
    "已通过报销",
    "approved for reimbursement",
    "payment approved",
    "已批准付款",
    "will be paid",
)


def decide(marks: List[Dict[str, Any]]) -> str:
    """由标记严重程度决定结论：有必须改的 -> 需补件；只要人工核 -> 待人工核；否则仅预检提示。"""
    severities = {str(m.get("severity") or "") for m in marks}
    if SEVERITY_BLOCKING in severities:
        return DECISION_NEEDS_SUPPLEMENT
    if SEVERITY_WARNING in severities:
        return DECISION_PENDING_MANUAL_REVIEW
    return DECISION_PASS_PRECHECK


class ComplianceJudgeAgent:
    """Agent 3 主流程：把字段与条款变成合规标记，不做审批。"""

    def __init__(self, skill: Optional[ComplianceSkill] = None):
        self.skill = skill or ComplianceSkill()

    def run(
        self,
        fields: Optional[Dict[str, Any]],
        clause_ids: Iterable[str],
        policy_version_key: Optional[str],
        policy_versions: Optional[Dict[str, Dict[str, Any]]] = None,
        trip_period: Any = None,
        expense_date: Optional[str] = None,
        receipt_id: str = "",
    ) -> Dict[str, Any]:
        """返回 {"decision", "compliance_marks", "hit_rules"}。"""
        fields = fields if isinstance(fields, dict) else {}
        clause_ids = list(clause_ids or [])
        marks = self.skill.judge(
            fields=fields,
            clause_ids=clause_ids,
            policy_version_key=policy_version_key,
            policy_versions=policy_versions,
            trip_period=trip_period,
            expense_date=expense_date,
            receipt_id=receipt_id,
        )

        # 依据不足（制度空档、无条款、无字段）时 fail-closed，不臆断合规
        clauses = parse_clauses(clause_ids, policy_version_key, policy_versions)
        missing_basis: List[str] = []
        if not policy_version_key:
            missing_basis.append("未获得适用制度版本（可能处于制度空档期）")
        if not clauses["resolved_clauses"]:
            missing_basis.append("未获得可解析的适用条款")
        if not fields:
            missing_basis.append("未获得上游提取字段")
        if missing_basis:
            marks.append(
                build_mark(
                    index=len(marks) + 1,
                    item="judgement_basis",
                    verdict=VERDICT_MANUAL,
                    severity=SEVERITY_WARNING,
                    detail="判定依据不足：%s；需财务人工核，预检不作合规结论。" % "；".join(missing_basis),
                    rule=RULE_EVIDENCE_INSUFFICIENT,
                    receipt_id=receipt_id,
                )
            )

        # 治理自检：绝不输出任何批准措辞
        for mark in marks:
            text = str(mark)
            lowered = text.lower()
            for phrase in FORBIDDEN_PHRASES:
                if phrase.lower() in lowered:
                    raise ValueError("Forbidden approval phrase detected: %s" % phrase)

        hit_rules: List[str] = []
        for mark in marks:
            for rule in mark.get("hit_rules", []):
                if rule not in hit_rules:
                    hit_rules.append(rule)

        return {
            "decision": decide(marks),
            "compliance_marks": marks,
            "hit_rules": hit_rules,
        }
