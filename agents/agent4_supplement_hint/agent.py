# -*- coding: utf-8 -*-
"""Agent 4 · 补件提示 —— 与仓库底座的适配层。

底座契约（见 skills/common.py 与 skills/orchestrator.py）：
    run(step, carry) -> {"decision", "input", "output", "hit_rules", "duration_ms"}

本文件只做三件事：
    1. 把 Agent 3 的 compliance_marks 归一成成员C工具包认识的字段（只做词汇映射，不做判断）；
    2. 调用 supplement_agent.run() 生成补件清单；
    3. 把结果翻成底座要的形状，并清洗掉一切批准措辞。

治理红线（不越界）：
    - 只读 carry["compliance_marks"]，只写 output（补件提示草稿）；
    - 不重判合规、不改上游标记、不触发任何支付；
    - 输出里绝不出现「已通过报销」这类措辞，命中即替换成中性说法。
"""

import os          # 拼同目录路径
import re          # 清洗禁用措辞
import sys         # 让同目录模块可 import
import time        # 统计耗时

HERE = os.path.dirname(os.path.abspath(__file__))          # 本文件所在目录
if HERE not in sys.path:                                   # 避免重复插入
    sys.path.insert(0, HERE)                               # 保证能 import 同目录的 supplement_*
import supplement_agent                                    # 成员C 实现的 Agent 4 主流程

# 本 agent 在底座里的编号（对应 skills/common.py 的 AgentId.SUPPLEMENT_HINT）
AGENT_ID = "agent4_supplement_hint"

# 决策值直接返回底座的字符串值，orchestrator 的 _coerce_decision 会自动转成 Decision 枚举
DECISION_NEEDS_SUPPLEMENT = "needs_supplement"                  # 有补件项
DECISION_PASS = "pass_precheck_hint_only"                       # 全部通过（仍然只是提示）
DECISION_FALLBACK = "fallback_standard_checklist"               # 回退标准清单

# 上游结论的中英文归一：成员B 可能写中文，也可能写英文/短代码；认得的统一成工具包的 6 个结论
VERDICT_ALIASES = {
    "超标": "超标", "exceeds": "超标", "over_cap": "超标", "exceed": "超标",
    "日期不符": "日期不符", "date_mismatch": "日期不符", "out_of_period": "日期不符",
    "类别不可报": "类别不可报", "category_not_allowed": "类别不可报", "not_allowed": "类别不可报",
    "缺字段": "缺字段", "missing_field": "缺字段", "missing": "缺字段",
    "待人工核": "待人工核", "pending_manual_review": "待人工核", "manual": "待人工核",
    "合规": "合规", "ok": "合规", "pass": "合规", "compliant": "合规",
}

# 严重程度别名：底座的标记可能写 must_fix / manual，统一成工具包的三档
SEVERITY_ALIASES = {
    "blocking": "blocking", "must_fix": "blocking", "error": "blocking",
    "warning": "warning", "manual": "warning", "review": "warning",
    "info": "info", "notice": "info",
}

# 常见费用项代码 → 申请人看得懂的名字（只覆盖底座样例里出现的，未收录的原样保留）
ITEM_LABELS = {
    "hotel_nightly_cap": "住宿费",
    "hotel": "住宿费",
    "airfare_cap": "机票",
    "airfare": "机票",
    "flight": "机票",
    "rail_cap": "高铁票",
    "rail": "高铁票",
    "train": "高铁票",
    "taxi_cap": "市内交通",
    "taxi": "市内交通",
    "meal_cap": "餐费",
    "meal": "餐费",
    "registration_fee": "会议注册费",
    "registration": "会议注册费",
    "header": "发票抬头",
}

# 与 skills/common.py 的 FORBIDDEN_PHRASES 保持一致：这里先清洗，避免 orchestrator 的守门检查抛异常
FORBIDDEN_PHRASES = (
    "已通过报销",
    "approved for reimbursement",
    "payment approved",
    "已批准付款",
    "will be paid",
)

# 命中的规则名：前半是补件提示的固有规则，后半按实际情况追加
BASE_HIT_RULES = ["hint.merge_issues", "governance.hint_only"]

# 默认严重程度：结论决定申请人要不要动手
DEFAULT_SEVERITY = {"合规": "info", "待人工核": "warning"}      # 其余结论默认 blocking


def sanitize(value):
    """递归清洗：任何字符串里出现批准措辞都换成中性说法，保证输出不会让底座守门检查抛错。"""
    if isinstance(value, str):                                             # 字符串才需要清洗
        text = value                                                       # 保留原值
        for phrase in FORBIDDEN_PHRASES:                                   # 逐条禁用措辞
            text = re.sub(re.escape(phrase), "需财务审核", text, flags=re.IGNORECASE)  # 替换成中性说法
        return text                                                        # 返回清洗后的文本
    if isinstance(value, list):                                            # 列表逐项递归
        return [sanitize(entry) for entry in value]                        # 保持顺序
    if isinstance(value, dict):                                            # 字典逐值递归
        return {key: sanitize(entry) for key, entry in value.items()}      # 保持键不变
    return value                                                           # 其它类型原样返回


def normalize_marks(marks, carry):
    """把上游标记归一成工具包认识的字段；不做任何合规判断，只补缺省值。"""
    task = carry.get("task")                                               # 底座任务对象（可能没有）
    receipt_id = str(getattr(task, "receipt_id", "") or "")                # 票据号兜底用
    version = str(carry.get("policy_version_key") or "")                   # 制度版本（成员A 选好的）
    normalized = []                                                        # 归一后的标记
    for index, mark in enumerate(marks or [], 1):                          # 逐条处理
        if not isinstance(mark, dict):                                     # 非对象数据跳过，不参与提示
            continue                                                       # 继续下一条
        raw_verdict = str(mark.get("verdict") or mark.get("flag") or "").strip()  # 结论可能叫 verdict 或 flag
        verdict = VERDICT_ALIASES.get(raw_verdict, raw_verdict)            # 认得的归一，不认得的交给工具包判断
        if not verdict:                                                    # 连结论都没写
            verdict = "待人工核"                                            # 按"拿不准"处理，让财务看一眼
        raw_item = str(mark.get("item") or mark.get("field") or mark.get("category") or "").strip()  # 费用项
        item_name = ITEM_LABELS.get(raw_item, raw_item) or "票据"           # 代码换成人话，空值给通用名
        raw_severity = str(mark.get("severity") or "").strip()              # 上游可能给了严重程度
        severity = SEVERITY_ALIASES.get(raw_severity, raw_severity)         # 别名归一
        if not severity:                                                   # 没给就按结论给默认值
            severity = DEFAULT_SEVERITY.get(verdict, "blocking")           # 超标/缺件等默认必须先改
        excess = mark.get("excess")                                        # 差额字段可能叫 excess
        if excess is None:                                                 # 也可能叫 exceeds_by
            excess = mark.get("exceeds_by")                                # 取另一个名字
        normalized.append({
            "mark_id": str(mark.get("mark_id") or "M-%02d" % index),        # 缺编号就按序号补
            "ticket_no": str(mark.get("ticket_no") or receipt_id or "票据"),  # 缺票号就用任务票据号
            "item": item_name,                                             # 费用项人话名
            "verdict": verdict,                                            # 归一后的结论
            "severity": severity,                                          # 归一后的严重程度
            "rule_ref": str(mark.get("rule_ref") or mark.get("clause") or ("%s 相关条款" % version if version else "制度条款")),  # 依据
            "detail": str(mark.get("detail") or ""),                       # 细节说明
            "note": str(mark.get("note") or ""),                           # 财务原话（可能带黑话，由工具包翻译）
            "amount": mark.get("amount"),                                  # 金额（数字或字符串都收）
            "limit": mark.get("limit"),                                    # 标准线
            "excess": excess,                                              # 超出金额
        })
    return normalized                                                      # 返回归一后的标记


def build_payload(carry):
    """组装成员C 工具包要的输入；字段缺失就给空串，不编造内容。"""
    marks = normalize_marks(carry.get("compliance_marks") or [], carry)     # 归一上游标记
    task = carry.get("task")                                                # 底座任务
    return {
        "case_id": str(getattr(task, "task_id", "") or ""),                 # 任务编号
        "applicant": "",                                                    # 底座没有申请人字段
        "travel_period": "",                                                # 底座没有出差期间字段
        "rule_version": str(carry.get("policy_version_key") or ""),         # 制度版本
        "all_pass": not marks,                                              # 没有可提示的标记就等于全部通过
        "marks": marks,                                                     # 归一后的标记
    }


def to_items(draft):
    """把清单项拼成一句句大白话：先说问题，再说怎么改。"""
    sentences = []                                                          # 收集句子
    for block in draft.get("blocks", []):                                   # 逐张票
        for item in block.get("items", []):                                 # 逐条清单项
            asks = "；".join(                                              # 把动作连成一句
                ask.get("text", "") for ask in item.get("asks", []) if ask.get("text")
            )
            headline = item.get("headline", "")                             # 问题标题
            sentences.append("%s。%s" % (headline, asks) if asks else "%s。" % headline)  # 拼成完整句子
    return sentences                                                        # 返回句子列表


def to_notes(draft):
    """财务原话的翻译版本：只收真的翻译过的，去重后返回。"""
    notes = []                                                              # 收集备注
    for block in draft.get("blocks", []):                                   # 逐张票
        for item in block.get("items", []):                                 # 逐条清单项
            note = item.get("note_plain")                                   # 翻译后的备注
            if note and note not in notes:                                  # 有内容且没重复
                notes.append(note)                                          # 收进列表
    return notes                                                            # 返回备注列表


def collect_rule_refs(draft):
    """收集这次命中的依据条款，供审计倒查。"""
    refs = []                                                               # 收集依据
    for block in draft.get("blocks", []):                                   # 逐张票
        for item in block.get("items", []):                                 # 逐条清单项
            ref = item.get("rule_ref")                                      # 取依据
            if ref and ref not in refs:                                     # 去重
                refs.append(ref)                                            # 收进列表
    return refs                                                             # 返回依据列表


def run(step, carry):
    """底座统一入口：一个 PlanStep + carry，返回 StepTrace 需要的内容。"""
    started = time.perf_counter()                                           # 开始计时
    step_agent = getattr(step, "agent_id", None)                            # 取步骤的 agent 编号
    step_agent = getattr(step_agent, "value", step_agent)                   # 枚举取 value
    if step_agent not in (None, AGENT_ID):                                  # 被错派给别的 agent
        raise ValueError("本适配层只处理 %s，收到 %s" % (AGENT_ID, step_agent))  # 明确报错
    carry = carry or {}                                                     # carry 可能是空
    payload = build_payload(carry)                                          # 组装输入（只读上游）
    draft = supplement_agent.run(payload)                                   # 调用成员C 的 Agent 4
    items = to_items(draft)                                                 # 拼成大白话句子
    notes = to_notes(draft)                                                 # 财务原话翻译
    rule_refs = collect_rule_refs(draft)                                    # 命中依据
    if draft.get("mode") == "fallback":                                     # 回退到标准清单
        decision = DECISION_FALLBACK                                        # 决策标回退
        hit_rules = BASE_HIT_RULES + ["hint.fallback.standard_checklist"]   # 追加回退规则
    elif items:                                                             # 有补件项
        decision = DECISION_NEEDS_SUPPLEMENT                                # 需要补件
        hit_rules = list(BASE_HIT_RULES)                                    # 固有规则
    else:                                                                   # 一条都没有
        decision = DECISION_PASS                                            # 全部通过（仍只是提示）
        hit_rules = list(BASE_HIT_RULES)                                    # 固有规则
    output = sanitize({
        "items": items,                                                     # 申请人照着做的清单
        "plain_language_notes": notes,                                      # 财务原话翻译
        "mode": draft.get("mode", ""),                                      # normal / fallback
        "fallback_reason": draft.get("fallback_reason", ""),                # 回退原因（审计要记）
        "summary": draft.get("summary", {}),                                # 一句话结论与计数
        "self_check": draft.get("self_check", {}),                          # 覆盖率与黑话自检
        "audit": draft.get("audit", {}),                                    # 票据号/版本/条款
        "boundary": draft.get("boundary", {}),                              # 只读与只写声明
        "draft": draft,                                                     # 完整草稿，前端和审计都能用
    })
    return {
        "decision": decision,                                               # 决策
        "input": {                                                          # 只记录读到的上游数据
            "compliance_marks": carry.get("compliance_marks", []),          # 上游原始标记
            "policy_version_key": carry.get("policy_version_key"),          # 本次用的制度版本
        },
        "output": output,                                                   # 补件提示草稿
        "hit_rules": hit_rules + rule_refs,                                 # 规则与命中条款
        "duration_ms": round((time.perf_counter() - started) * 1000, 2),    # 耗时（毫秒）
    }
