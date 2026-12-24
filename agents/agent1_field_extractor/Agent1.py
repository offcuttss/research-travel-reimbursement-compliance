# -*- coding: utf-8 -*-
"""Agent 1 · 票据字段提取工具包（确定性能力）。

契约：结构化输入 -> 票据字段提取所需输出（fields + missing_fields + 票面证据）

职责（与底座 AUTHORITY_WHITELIST 一致）：
  read : receipt_structured_description
  write: extracted_fields, missing_fields_marker

治理红线：
  - 只写字段、不改金额、不臆造字段；
  - 不做任何合规判断、不选择制度版本、不触发支付；
  - 不输出「已通过报销」等批准措辞。
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional


TOOL_SPEC = {
    "tool_name": "receipt_field_extract",
    "owner": "组员 1",
    "serves_agent": "agent1_field_extractor",
    "description": "从票据影像结构化描述里抽出日期、金额、类别、抬头这些字段",
    "deterministic": True,
    "side_effects": False,
    "input": "receipt_structured_description（结构化 dict 或描述文本）",
    "output": "fields{date,amount,category,header} + missing_fields[] + 票面证据",
    "allowed": ["read:receipt_structured_description", "write:extracted_fields", "write:missing_fields_marker"],
    "forbidden": ["modify:amount", "judge:compliance", "select:policy_version", "generate:payment"],
}

KEY_FIELDS = ("date", "amount", "category", "header")
FIELD_LABELS = {
    "date": "日期",
    "amount": "金额",
    "category": "类别",
    "header": "抬头",
}

BLANK_MARKERS = {"", "(blank)", "blank", "null", "none", "n/a", "na", "-", "空", "无", "缺失", "未填写"}

# 类别归一化表：与下游 Agent 3 的条款类别（rail / air / hotel / taxi / meal / conference）对齐
CATEGORY_MAP = {
    "hotel": "hotel", "lodging": "hotel", "住宿": "hotel", "酒店": "hotel", "房费": "hotel",
    "rail": "rail", "train": "rail", "高铁": "rail", "动车": "rail", "火车票": "rail", "车票": "rail",
    "air": "air", "flight": "air", "机票": "air", "飞机票": "air", "航空": "air",
    "taxi": "taxi", "local_transport": "taxi", "市内交通": "taxi", "出租车": "taxi", "网约车": "taxi", "打车": "taxi", "地铁": "taxi", "公交": "taxi",
    "meal": "meal", "dining": "meal", "餐饮": "meal", "餐费": "meal", "就餐": "meal",
    "conference": "conference", "会议费": "conference", "会务费": "conference", "会议注册费": "conference",
}

# "key=value" / "key：value" 结构化描述文本
KV_PATTERN = re.compile(
    r"(?i)\b(date|expense_date|amount|category|header|title|nights|"
    r"费用发生日期|金额|类别|抬头|间夜数)\s*[:=]\s*([^,，;；\n｜|]+)"
)
DATE_PATTERN = re.compile(r"(?P<y>\d{4})\s*[-/年]\s*(?P<m>\d{1,2})\s*[-/月]\s*(?P<d>\d{1,2})\s*日?")
AMOUNT_PATTERN = re.compile(
    r"(?:金额|合计|价税合计|实付|票价|总额|amount|￥|¥|RMB|CNY)?\s*[:：]?\s*"
    r"(?P<num>\d{1,3}(?:,\d{3})*(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)"
)
TITLE_PATTERN = re.compile(
    r"(?:抬头|开票抬头|购买方名称|付款单位|header)\s*[:：=]\s*([^｜|，,。;；\s\n（）()]+)"
)
CATEGORY_LABEL_PATTERN = re.compile(
    r"(?:类别|费用类型|票据类型|category)\s*[:：=]\s*([^\s，,。;；\n｜|]+)"
)


def _is_blank(value: Any) -> bool:
    if value is None:
        return True
    return str(value).strip().lower() in BLANK_MARKERS


def _parse_date(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    m = DATE_PATTERN.search(text)
    if not m:
        return None
    y, mo, d = int(m["y"]), int(m["m"]), int(m["d"])
    # 只做格式校验，不判断日期是否与会议通知/出差期匹配（那是合规判定的职责）
    if not (1 <= mo <= 12 and 1 <= d <= 31):
        return None
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _parse_amount(value: Any) -> Optional[float]:
    """金额原样提取：不换算、不四舍五入、不改动，仅转成下游可用的数值。"""
    if isinstance(value, bool) or value is None:
        return None
    text = str(value).strip()
    if not text or _is_blank(text):
        return None
    m = AMOUNT_PATTERN.search(text)
    if not m:
        return None
    raw_num = m["num"].replace(",", "")
    try:
        amount = Decimal(raw_num)  # 精确十进制，不做任何算术修改
    except InvalidOperation:
        return None
    return float(amount)


def _parse_category(value: Any) -> Optional[str]:
    if _is_blank(value):
        return None
    token = str(value).strip().lower()
    if token in CATEGORY_MAP:
        return CATEGORY_MAP[token]
    # 兼容「高铁票」「住宿费」等票面写法：按关键词长度降序匹配，更长更具体优先
    for keyword in sorted(CATEGORY_MAP, key=len, reverse=True):
        if keyword in token:
            return CATEGORY_MAP[keyword]
    return token


def _parse_header(value: Any) -> Optional[str]:
    if _is_blank(value):
        return None
    return str(value).strip().rstrip("）)")


def _normalize_description(description: Any) -> Dict[str, Any]:
    """把 dict / 结构化文本 / 中文票据描述统一成只读的原始字段字典。"""
    raw: Dict[str, Any] = {}
    if isinstance(description, dict):
        raw.update(description)
    elif isinstance(description, str):
        for key, value in KV_PATTERN.findall(description):
            raw[key.strip().lower()] = value.strip()
        if "date" not in raw and "expense_date" not in raw:
            m = DATE_PATTERN.search(description)
            if m:
                raw["date"] = m.group(0)
        if "amount" not in raw:
            m = re.search(r"(?:金额|合计|价税合计|￥|¥|RMB|CNY)\s*[:：]?\s*[\d,]+(?:\.\d{1,2})?", description)
            if m:
                raw["amount"] = m.group(0)
        if "category" not in raw:
            m = CATEGORY_LABEL_PATTERN.search(description)
            if m:
                raw["category"] = m.group(1)
            else:
                for keyword, canonical in CATEGORY_MAP.items():
                    if keyword in description:
                        raw["category"] = canonical
                        break
        if "header" not in raw and "title" not in raw:
            m = TITLE_PATTERN.search(description)
            if m:
                raw["header"] = m.group(1)
    return raw


def extract_receipt_fields(receipt_description: Any) -> Dict[str, Any]:
    """
    票据字段提取工具包的唯一入口。

    结构化输入  -> receipt_structured_description
    提取所需输出 -> {"fields", "missing_fields", "raw_fields", "hit_rules", "evidence"}
    """
    raw = _normalize_description(receipt_description)
    date_raw = raw.get("date") if raw.get("date") is not None else raw.get("expense_date")
    header_raw = raw.get("header") if raw.get("header") is not None else raw.get("title")

    parsed_date = _parse_date(date_raw)
    parsed_amount = _parse_amount(raw.get("amount"))
    parsed_category = _parse_category(raw.get("category"))
    parsed_header = _parse_header(header_raw)

    values = {
        "date": parsed_date,
        "amount": parsed_amount,
        "category": parsed_category,
        "header": parsed_header,
    }

    fields: Dict[str, Any] = {}
    missing: List[str] = []
    hit_rules: List[str] = []
    evidence: Dict[str, Any] = {}
    for key in KEY_FIELDS:
        if values[key] is None:
            missing.append(key)
            hit_rules.append(f"extract.{key}.missing")
        else:
            fields[key] = values[key]
            evidence[key] = str(raw.get(key, "")) if key != "header" else str(header_raw or "")

    # nights 为票面可选字段，仅供下游按「上限 × 间夜数」计算；缺则不臆造
    nights = _parse_amount(raw.get("nights"))
    if nights is not None:
        fields["nights"] = int(nights) if float(nights).is_integer() else nights

    if not missing:
        hit_rules.append("extract.fields.complete")

    return {
        "tool": TOOL_SPEC["tool_name"],
        "fields": fields,
        "missing_fields": missing,
        "raw_fields": {k: v for k, v in raw.items()},
        "evidence": evidence,
        "hit_rules": hit_rules,
    }


__all__ = ["TOOL_SPEC", "KEY_FIELDS", "FIELD_LABELS", "extract_receipt_fields"]
