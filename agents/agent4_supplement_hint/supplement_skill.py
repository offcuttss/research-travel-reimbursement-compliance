# -*- coding: utf-8 -*-
# 补件提示工具包（Skill 层）：只做确定性工作，不含大模型、不含随机性
# Agent 4 会按固定顺序调用本文件的函数：结构校验 → 合并问题 → 写大白话 → 覆盖率与黑话自检 → 回退模板
# 所有函数的输入输出都是纯 dict / list，方便组长用 JSON 把 4 个 agent 串成一条流水线

import json   # 读取标准清单模板 JSON 文件
import os     # 拼出模板文件所在目录
import re     # 文本空白清理与格式规整

# ==================== 1. 黑话对照表（长词在前，避免被短词先切碎） ====================
JARGON_MAP = [
    ("票据影像描述", "发票照片上的信息"),  # 系统术语 → 申请人能看懂的说法
    ("结构化输出", "整理好的信息"),        # 同上
    ("超标系数", "超出标准的比例"),        # 同上
    ("不符合合规", "不符合报销要求"),      # 先处理长组合，避免"合规"被单独替换后变成双重否定
    ("合规判定", "是不是符合要求"),        # 同上
    ("补工单", "补一份说明"),              # 先处理长组合，否则会被"工单"切成"补待办"
    ("该字段", "这一栏"),                  # 先处理长组合，换成申请人熟悉的说法
    ("字段", "票面上的信息"),              # 同上
    ("校验", "核对"),                      # 同上
    ("判定", "判断"),                      # 同上
    ("命中", "对上了"),                    # 同上
    ("条款", "规定"),                      # 同上
    ("稽核", "复核"),                      # 同上
    ("核减", "减掉"),                      # 同上
    ("工单", "待办"),                      # 同上
    ("阈值", "标准线"),                    # 同上
    ("主体", "报销人"),                    # 同上
    ("合规", "符合要求"),                  # 兜底：句子里单独出现的"合规"（不能翻成"符合规定"，否则自己就含"合规"）
]

# 自检用的黑话名录，直接取对照表的左侧，保证"翻译表"和"检查表"永远一致
JARGON_WORDS = [pair[0] for pair in JARGON_MAP]

# ==================== 2. 每种结论的处理剧本（优先级 + 要做哪几类动作） ====================
PLAYBOOK = {
    "类别不可报": {"priority": 1, "kinds": ["delete"]},     # 这一项本身就不能报，优先级最高
    "超标": {"priority": 2, "kinds": ["fix", "attach"]},    # 超标：先把金额改小，必要时补说明
    "日期不符": {"priority": 3, "kinds": ["attach"]},       # 日期不符：补能证明出差日期的材料
    "缺字段": {"priority": 4, "kinds": ["attach"]},         # 票面缺信息：补发票原件或清晰照片
    "待人工核": {"priority": 5, "kinds": ["explain"]},      # 拿不准：让财务人工确认，申请人只需配合说明
    "合规": {"priority": 99, "kinds": []},                  # 合规：不需要提示
}

# 动作对应的文案，必须是申请人看得懂的大白话（黑话自检会逐句扫描这里生成的文字）
ASK_TEXTS = {
    ("类别不可报", "delete"): "这一项不能报销，直接在报销单里删掉这一行。",                    # 删除类动作
    ("超标", "fix"): "把超过标准的部分改成自费，或者只填标准以内的金额。",                     # 改金额类动作
    ("超标", "attach"): "如果发票不好换，附一张说明，讲清楚这笔为什么贵（比如会议指定酒店）。",  # 补说明类动作
    ("日期不符", "attach"): "补一张能证明出差日期的材料，会议通知、车票或者入住单都行。",        # 补日期证明
    ("缺字段", "attach"): "补一张清楚的发票照片，金额、日期、抬头都要能看清。",                 # 补发票原件
    ("待人工核", "explain"): "这一项财务会自己再看一次，你不用改；财务打电话来把用途说清楚就行。",  # 只需配合说明
}

# 每种结论默认的严重程度：blocking = 必须先改，warning = 等财务确认
SEVERITY_BY_VERDICT = {
    "类别不可报": "blocking",  # 不能报 → 必须先改
    "超标": "blocking",        # 超标 → 必须先改
    "日期不符": "blocking",    # 日期不符 → 必须先补充材料
    "缺字段": "blocking",      # 缺信息 → 必须先补
    "待人工核": "warning",     # 人工核 → 提示但不拦
    "合规": "info",            # 合规 → 只做统计
}

# 严重程度的比较尺子，数字越大越严重
SEVERITY_RANK = {"info": 0, "warning": 1, "blocking": 2}

# 结构校验时必须出现的键，缺一个就说明上游没按约定传数据
REQUIRED_MARK_KEYS = ("mark_id", "ticket_no", "item", "verdict", "severity")


# ==================== 3. 文本层：大白话翻译与黑话自检 ====================
def speak_plain(text):
    # 把一句话翻译成大白话：按对照表逐条替换，再压掉多余空白
    if text is None:  # 传入空值直接返回空串，避免下游出现 "None"
        return ""     # 空串是安全的默认值
    out = str(text)   # 统一转成字符串再处理
    for jargon, plain in JARGON_MAP:  # 按对照表顺序替换（长词已经排在前）
        out = out.replace(jargon, plain)  # 命中就换成大白话
    return re.sub(r"\s+", " ", out).strip()  # 压掉换行和连续空格，去掉首尾空白


def find_jargon(texts):
    # 在一批文本里扫描残留的黑话，返回命中的（词, 原文）清单
    hits = []                              # 命中结果
    for text in texts:                     # 逐句扫描
        content = str(text or "")          # 空值统一当成空串
        for word in JARGON_WORDS:          # 逐词比对黑话名录
            if word and word in content:   # 出现了黑话
                hits.append({"word": word, "text": content})  # 记录下来给日志和回退用
    return hits                            # 空列表表示完全不含黑话


def collect_plain_texts(items):
    # 把清单里所有"申请人会看到的字"收集起来，交给黑话自检
    texts = []                                    # 待检查文本集合
    for item in items:                            # 逐条清单项收集
        texts.append(item.get("headline", ""))    # 标题（大白话）
        texts.append(item.get("why", ""))         # 原因那句话
        texts.append(item.get("note_plain", ""))  # 翻译后的财务备注
        for ask in item.get("asks", []):          # 每一条"要做的事"
            texts.append(ask.get("text", ""))     # 动作文案
    return [text for text in texts if str(text).strip()]  # 去掉空串，减少无效扫描


def rewrite_plain(items):
    # 二次翻译：凡是申请人能看到的字段，全部再过一遍黑话表
    fixed = []                                            # 翻译后的清单项
    for item in items:                                    # 逐条处理
        new_item = dict(item)                             # 复制一份，不改原对象（只读上游的原则）
        new_item["headline"] = speak_plain(item.get("headline", ""))    # 标题再翻译
        new_item["why"] = speak_plain(item.get("why", ""))              # 原因再翻译
        if item.get("note_plain"):                                      # 有备注才处理
            new_item["note_plain"] = speak_plain(item["note_plain"])    # 备注再翻译
        new_item["asks"] = [                                            # 动作文案逐条再翻译
            {"kind": ask.get("kind", ""), "text": speak_plain(ask.get("text", ""))}  # 保留动作类型，只换文字
            for ask in item.get("asks", [])                              # 遍历原动作
        ]
        fixed.append(new_item)                            # 收进结果
    return fixed                                          # 返回二次翻译后的清单


# ==================== 4. 数值与严重程度的小工具 ====================
def money(value):
    # 金额格式化：整数不显示小数位，非整数保留两位，避免出现 "780.0 元"
    if value is None:            # 没金额就直接返回空串
        return ""                # 空串表示"这笔不涉及金额"
    num = float(value)           # 统一转成浮点数
    if num == int(num):          # 是整数（比如 780.0）
        return "%d 元" % int(num)  # 输出 "780 元"
    return "%.2f 元" % num        # 非整数输出 "130.50 元"


def to_number(value):
    # 安全转数字：上游可能给 "1,560 元"、"" 或 None，转不了就返回 None，不能因此整单回退
    if value is None or isinstance(value, bool):   # None 和布尔值都不是金额
        return None                                # 直接返回空
    if isinstance(value, (int, float)):            # 本来就是数字
        return float(value)                        # 统一成浮点数
    text = re.sub(r"[^\d.\-]", "", str(value))     # 去掉"元"、逗号、空格这些字符
    try:                                           # 剩下的可能还不是合法数字
        return float(text)                         # 能转就转
    except ValueError:                             # 例如全是字母
        return None                                # 返回空，让上层给笼统文案


def is_actionable(mark):
    # 判断一条标记是否需要申请人动手：合规项和 info 级只记录、不提示
    if str(mark.get("verdict", "")).strip() == "合规":   # 合规项不用提示
        return False                                     # 不进清单
    if str(mark.get("severity", "")).strip() == "info":  # info 级只是记录
        return False                                     # 不进清单
    return True                                          # 其余都要提示


def heavier(left, right):
    # 取两个严重程度里更重的那个，用于同一条清单项合并多结论时
    left_rank = SEVERITY_RANK.get(left, 0)     # 左值的等级
    right_rank = SEVERITY_RANK.get(right, 0)   # 右值的等级
    return left if left_rank >= right_rank else right  # 等级高的胜出


# ==================== 5. 上游结构校验 ====================
def validate_marks(payload):
    # 校验成员B给的合规标记是否可读：缺键、类型不对、结论不认识都算不合格
    errors = []                                     # 收集所有问题，一次说全
    if not isinstance(payload, dict):               # 整份输入必须是对象
        return False, ["输入不是一份结构化数据"]     # 直接判不合格
    marks = payload.get("marks")                    # 取标记列表
    if marks is None:                               # 连 marks 键都没有
        return False, ["缺少 marks 列表"]            # 判不合格
    if not isinstance(marks, list):                 # marks 必须是列表
        return False, ["marks 不是列表"]             # 判不合格
    for index, mark in enumerate(marks, 1):         # 逐条检查标记
        if not isinstance(mark, dict):              # 每条标记必须是对象
            errors.append("第 %d 条标记不是对象" % index)  # 记录下来继续查下一条
            continue                                # 跳过后续字段检查
        verdict = str(mark.get("verdict", "")).strip()  # 先取结论，后面的豁免规则要用
        for key in REQUIRED_MARK_KEYS:              # 逐个检查必需键
            if key == "severity" and verdict == "合规":  # 合规项不写严重程度是无害的，别为此整单回退
                continue                            # 跳过这一项检查
            if not str(mark.get(key, "")).strip():  # 缺失或空字符串都算不合格
                errors.append("第 %d 条标记缺 %s" % (index, key))  # 记录缺失的键名
        if verdict and verdict not in PLAYBOOK:      # 结论不在剧本表里就没法处理
            errors.append("第 %d 条标记的结论「%s」不认识" % (index, verdict))  # 记录陌生结论
        severity = str(mark.get("severity", "")).strip()          # 取出严重程度
        if severity and severity not in SEVERITY_RANK:            # 严重程度只有三档，别的写法会悄悄变成"等确认"
            errors.append("第 %d 条标记的严重程度「%s」不认识" % (index, severity))  # 记录非法取值
    return len(errors) == 0, errors                  # 无错误才算通过


# ==================== 6. 合并问题：同一张票同一费用项只出一条 ====================
def compose_items(marks):
    # 把多条合规标记合并成一条条"给申请人看的"清单项
    items = []      # 输出顺序与输入一致
    index = {}      # 合并键 -> 已经建好的清单项
    for mark in marks:                                                  # 逐条读标记
        if not is_actionable(mark):                                     # 合规项、info 级只记录不提示
            continue                                                    # 直接跳过，和覆盖率校验同一套口径
        raw_name = str(mark.get("item", "")).strip() or "这笔费用"        # 费用项名称，实在没有就写"这笔费用"
        name = speak_plain(raw_name)                                    # 费用项名称也翻译成大白话
        ticket_no = str(mark.get("ticket_no", "")).strip()               # 所属票据号
        key = (ticket_no, name)                                         # 合并键：同一张票 + 同一个费用项
        item = index.get(key)                                           # 看这个键有没有建过
        if item is None:                                                # 第一次遇到这个键
            item = {                                                    # 新建一条清单项
                "item_id": "",                                          # 编号最后统一分配
                "ticket_no": ticket_no,                                 # 记住属于哪张票
                "name": name,                                           # 大白话费用项名称
                "headline": "",                                         # 大白话标题
                "why": "",                                              # 一句话讲清为什么
                "asks": [],                                             # 需要申请人做的事
                "note_plain": "",                                       # 翻译后的财务备注
                "raw_note": "",                                         # 财务原话，用于演示"翻译前后"
                "rule_ref": "",                                         # 给财务看的依据，原样保留
                "severity": None,                                       # 上游给的严重程度，没给就保持 None
                "amount": None,                                         # 涉及金额
                "limit": None,                                          # 制度允许的标准线
                "excess": None,                                         # 超出标准的金额
                "verdicts": [],                                         # 命中的结论集合
                "from_marks": [],                                       # 由哪些标记合并而来
            }
            index[key] = item                                           # 放进索引，后面的同键标记合并到这条
            items.append(item)                                          # 保持输入顺序
        item["from_marks"].append(str(mark.get("mark_id", "")))          # 记录来源标记，覆盖率校验要用
        verdict = str(mark.get("verdict", "")).strip()                  # 本条标记的结论
        if verdict and verdict not in item["verdicts"]:                 # 同一结论只记一次
            item["verdicts"].append(verdict)
        amount = to_number(mark.get("amount"))                           # 金额可能是字符串，统一安全转数字
        if amount is not None and item["amount"] is None:                # 金额取第一条能转成数字的
            item["amount"] = amount                                      # 记下来，标题和差额都要用
        excess = to_number(mark.get("excess"))                           # 超标差额同样容错
        if excess is not None and item["excess"] is None:                # 上游直接给了差额就用上游的
            item["excess"] = excess                                      # 记下差额
        limit = to_number(mark.get("limit"))                             # 标准线也容错
        if limit is not None and item["limit"] is None:                  # 第一条有值的为准
            item["limit"] = limit                                        # 记下标准线，后面算差额要用
        if not item["rule_ref"] and str(mark.get("rule_ref", "")).strip():  # 依据只留第一条
            item["rule_ref"] = str(mark.get("rule_ref", "")).strip()
        if str(mark.get("severity", "")).strip():                        # 上游写了严重程度
            item["severity"] = heavier(item["severity"], str(mark["severity"]).strip())  # 取最重的那条
        if not item["raw_note"] and str(mark.get("note", "")).strip():    # 财务备注只留第一条
            item["raw_note"] = str(mark.get("note", "")).strip()
    finalized = []                                    # 最终输出的清单项
    for item in items:                                # 逐条补全文案
        full = _finalize(item)                        # 生成标题、原因和动作
        if full is not None:                          # None 表示全是合规项，不需要提示
            finalized.append(full)                    # 收进结果
    return finalized                                  # 返回可以直接展示的清单项


def _finalize(item):
    # 把一条合并后的清单项补成"申请人能照着做"的样子
    verdicts = list(item["verdicts"])                                  # 这条上命中的所有结论
    if not verdicts:                                                   # 没有结论就没法写提示
        return None                                                    # 跳过
    if all(verdict == "合规" for verdict in verdicts):                  # 全部合规
        return None                                                    # 不需要进补件清单
    if "类别不可报" in verdicts:                                       # 只要有一项不能报
        ask_verdicts = ["类别不可报"]                                   # 其他动作都不用写了，直接删
    else:                                                              # 否则按优先级排序
        ask_verdicts = sorted(verdicts, key=lambda v: PLAYBOOK.get(v, {}).get("priority", 99))  # 优先级小的先做
    asks = []                                                          # 收集动作
    seen = set()                                                       # 文案去重
    for verdict in ask_verdicts:                                       # 逐个结论取动作
        for kind in PLAYBOOK.get(verdict, {}).get("kinds", []):         # 按剧本取动作类型
            text = speak_plain(ASK_TEXTS.get((verdict, kind), ""))      # 取对应的大白话文案
            if not text or text in seen:                                # 空文案或重复文案就跳过
                continue                                               # 继续下一个动作
            seen.add(text)                                             # 记下已出现的文案
            asks.append({"kind": kind, "text": text})                   # 收进动作列表
    if not asks:                                                       # 剧本没覆盖到的罕见结论
        asks = [{"kind": "explain", "text": speak_plain("这一项请和财务说明一下情况。")}]  # 给一条通用提醒
    new_item = dict(item)                                              # 复制一份，不改原对象
    new_item["asks"] = asks                                            # 写入动作
    new_item["headline"] = _headline(item)                             # 生成标题
    new_item["why"] = _why(item)                                       # 生成原因
    new_item["note_plain"] = speak_plain(item.get("raw_note", ""))      # 财务原话翻译成大白话
    severity = item.get("severity")                                    # 上游写了就尊重，不越权重判
    if severity not in SEVERITY_RANK:                                  # 上游没写或写法不认识
        severity = "info"                                              # 先按最低算
        for verdict in verdicts:                                       # 按结论取默认严重程度
            severity = heavier(severity, SEVERITY_BY_VERDICT.get(verdict, "info"))  # 取最重的那条
    new_item["severity"] = severity                                    # 写入严重程度
    return new_item                                                    # 返回补全后的清单项


def _headline(item):
    # 生成大白话标题，例如 "住宿费 780 元"
    name = item.get("name", "") or "这笔费用"      # 费用项名称
    amount = money(item.get("amount"))            # 有金额就带上金额
    return ("%s %s" % (name, amount)).strip()     # 拼成一句看得懂的话


def _why(item):
    # 用一句大白话讲清"为什么这条要处理"
    verdicts = item["verdicts"]                                     # 命中的结论
    if "类别不可报" in verdicts:                                    # 不能报的情况说得最直白
        return "这一类费用按规定不能报。"                             # 直接说明
    parts = []                                                      # 其他情况可能叠加多条原因
    if "超标" in verdicts:                                          # 超标
        excess = item.get("excess")                                 # 优先用上游给的差额
        if excess is None and item.get("amount") is not None:       # 上游没给差额就自己算
            limit = item.get("limit")                               # 标准线
            if limit is not None:                                   # 有标准线才算得出来
                excess = round(float(item["amount"]) - float(limit), 2)  # 票面金额减标准
        if excess is not None and excess > 0:                       # 只有正数差额才写"多出多少"（上游给反了也不能写出负数）
            parts.append("这笔比标准多出 %s。" % money(excess))        # 写明多出多少
        else:                                                       # 算不出差额或差额不是正数
            parts.append("这笔比能报的标准高。")                      # 给一句笼统说明
    if "日期不符" in verdicts:                                      # 日期对不上
        parts.append("这天的日期不在你登记的出差时间里。")             # 提醒申请人核对日期
    if "缺字段" in verdicts:                                        # 票面缺信息
        parts.append("这张票缺了要紧的信息，财务没法核对。")           # 提醒补发票
    if "待人工核" in verdicts:                                      # 需要人工确认
        parts.append("这一项拿不准，财务要人工确认。")                 # 说明不用自己改
    return "".join(parts) or "这一项需要处理。"                       # 拼起来，实在没有就给通用句


# ==================== 7. 「一次说全」覆盖率校验 ====================
def count_checkable(marks):
    # 统计"必须进清单"的标记数：与 is_actionable 用同一套口径，避免清单条数和覆盖率对不上
    total = 0                                            # 计数器
    for mark in marks:                                   # 逐条统计
        if is_actionable(mark):                          # 需要申请人动手的才计数
            total += 1                                   # 计入待覆盖数量
    return total                                         # 返回总数


def verify_coverage(marks, items):
    # 校验"一次说全"：每条该提示的标记都必须出现在某条清单项的 from_marks 里
    covered = set()                                      # 已经被清单覆盖的标记编号
    for item in items:                                   # 遍历生成的清单项
        covered.update(item.get("from_marks", []))       # 收齐来源标记
    missing = []                                         # 遗漏的标记编号
    for mark in marks:                                   # 逐条核对
        if not is_actionable(mark):                      # 合规项、info 级不需要覆盖
            continue                                     # 跳过
        mark_id = str(mark.get("mark_id", ""))           # 取标记编号
        if mark_id not in covered:                       # 没被任何清单项提到
            missing.append(mark_id)                      # 记为遗漏
    return missing                                       # 空列表表示一次说全


def pad_missing(marks, items, missing):
    # 兜底补齐：极端情况下（剧本没覆盖某种结论）也要保证每条结论都有回应
    padded = [dict(item) for item in items]              # 复制现有清单项
    for mark_id in missing:                              # 逐个补
        source = None                                    # 找到对应的原始标记
        for mark in marks:                               # 遍历标记
            if str(mark.get("mark_id", "")) == mark_id:  # 编号一致
                source = mark                            # 记下来
                break                                    # 找到就停
        if source is None:                               # 找不到就跳过（正常不会发生）
            continue                                     # 继续补下一条
        padded.append({                                                          # 补一条通用清单项
            "item_id": "",                                                       # 编号最后分配
            "ticket_no": str(source.get("ticket_no", "")).strip(),                # 归属票据
            "name": speak_plain(str(source.get("item", "")).strip() or "这笔费用"),  # 费用项名称
            "headline": speak_plain("%s 需要一点补充说明" % (str(source.get("item", "")).strip() or "这笔费用")),  # 标题
            "why": "这一项的情况比较特别，财务想听你说明一下。",                       # 原因
            "asks": [{"kind": "explain", "text": speak_plain("这一项请和财务说明一下情况。")}],  # 动作
            "note_plain": speak_plain(str(source.get("note", "")).strip()),        # 翻译备注
            "raw_note": str(source.get("note", "")).strip(),                      # 财务原话
            "rule_ref": str(source.get("rule_ref", "")).strip(),                  # 依据
            "severity": str(source.get("severity", "")).strip() or "blocking",      # 严重程度沿用上游，没写按必须先改
            "amount": to_number(source.get("amount")),                             # 金额安全转数字
            "limit": to_number(source.get("limit")),                               # 标准线安全转数字
            "excess": to_number(source.get("excess")),                             # 差额安全转数字
            "verdicts": [str(source.get("verdict", ""))],                          # 结论
            "from_marks": [mark_id],                                              # 关键的来源标记，覆盖率靠它
        })
    return padded                                        # 返回补齐后的清单


# ==================== 8. 汇总：给申请人看的一句话 ====================
def summarize(marks, items):
    # 汇总票数、问题数、必须改的数量，并拼一句大白话结论
    all_tickets = []                                      # 上游出现的全部票据号
    for mark in marks:                                    # 遍历标记
        ticket_no = str(mark.get("ticket_no", "")).strip()  # 取票据号
        if ticket_no and ticket_no not in all_tickets:    # 只记一次
            all_tickets.append(ticket_no)                 # 收进列表
    problem_tickets = []                                  # 真正进清单（有问题）的票据号
    for item in items:                                    # 遍历清单项
        ticket_no = str(item.get("ticket_no", "")).strip()  # 取票据号
        if ticket_no and ticket_no not in problem_tickets:  # 只记一次
            problem_tickets.append(ticket_no)             # 收进列表
    clean_count = len([t for t in all_tickets if t not in problem_tickets])  # 没有问题、不需要提示的票数
    must_fix = 0                                          # 必须先改的数量
    need_manual = 0                                       # 等财务确认的数量
    ask_count = 0                                         # 需要做的事总数
    for item in items:                                    # 遍历清单项
        ask_count += len(item.get("asks", []))            # 累计动作数
        if item.get("severity") == "blocking":            # 必须先改
            must_fix += 1                                 # 计数
        else:                                             # 其余都是等确认
            need_manual += 1                              # 计数
    if not items:                                                       # 没有要处理的
        if all_tickets:                                                 # 有票，而且全都没问题
            line = "%d 张票都没有问题，不用补材料。" % len(all_tickets)     # 一句话结论
        else:                                                           # 一条标记也没有（上游声明全部通过）
            line = "本次没有需要补的材料，直接提交就行。"                    # 别写成"0 张票"
    else:                                                               # 有要处理的
        line = "一共 %d 张票、%d 处要处理：%d 处改好才能继续报销" % (len(problem_tickets), len(items), must_fix)  # 前半句
        if need_manual:                                                 # 有需要人工确认的
            line += "，%d 处财务会再确认。" % need_manual                  # 补后半句
        else:                                                           # 全都必须改
            line += "。"                                                # 句号收尾
        if clean_count:                                                 # 还有没问题的票
            line += "另有 %d 张票没有问题，不用动。" % clean_count          # 让申请人心里有数
    return {                                          # 结构化汇总，前端和演示页直接读
        "ticket_count": len(problem_tickets),         # 有问题的票数（和清单里的卡片数一致）
        "clean_ticket_count": clean_count,            # 没问题的票数
        "issue_count": len(items),                    # 问题处数
        "must_fix": must_fix,                         # 必须先改
        "need_manual": need_manual,                   # 等财务确认
        "ask_count": ask_count,                       # 要做的事总数
        "line": line,                                 # 大白话结论
    }


# ==================== 9. 标准清单模板与回退 ====================
# 内置最小模板：templates 目录被误删、文件损坏时的最后一道兜底
MINIMAL_TEMPLATE = {
    "template_id": "STD-BUILTIN",                                     # 标明这是代码里的兜底模板
    "title": "标准补件清单（内置兜底）",                                 # 卡片标题
    "intro": "这次没能自动整理你的票，请先对着下面几项自查一遍。",           # 给申请人的说明
    "items": [                                                        # 5 条最关键的通用自查项
        {"item_id": "STD-01", "label": "发票原件", "text": "每张发票都要有原件或者清楚的照片，金额、日期、抬头要能看清。", "kind": "attach"},
        {"item_id": "STD-02", "label": "出差日期", "text": "票上的日期要和会议通知、车票、入住单对得上。", "kind": "fix"},
        {"item_id": "STD-03", "label": "超标准部分", "text": "住宿或者机票超过标准的，把超出的那部分改成自费。", "kind": "fix"},
        {"item_id": "STD-04", "label": "不能报的项目", "text": "个人购物、烟酒、洗衣这类不能报的，直接在报销单里删掉。", "kind": "delete"},
        {"item_id": "STD-05", "label": "发票抬头", "text": "抬头要写单位全称和税号，写成个人抬头财务不收。", "kind": "fix"},
    ],
    "closing": "补齐以后把材料和单据一起交给财务，他们会按你出差那天的制度核对。",  # 结语
}


def default_template_path():
    # 模板文件固定放在 skill 同级的 templates 目录下
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "templates", "standard_checklist_template.json")


def load_standard_template(path=None):
    # 读取标准清单模板；文件缺失或损坏时用内置的最小模板顶上，保证回退这条路本身不会断
    template_path = path or default_template_path()          # 没传路径就用默认路径
    try:                                                     # 读文件可能出现各种意外
        with open(template_path, "r", encoding="utf-8") as handle:  # 以 UTF-8 打开，保证中文不乱码
            template = json.load(handle)                     # 解析成字典
        if isinstance(template, dict) and template.get("items"):  # 必须是对象且带条目（防止文件被写成数组）
            return template                                  # 正常返回
    except (OSError, ValueError):                             # 文件不存在、没权限、JSON 坏了都走兜底
        pass                                                 # 不抛异常，交给下面的内置模板
    return dict(MINIMAL_TEMPLATE)                            # 返回内置最小模板（浅拷贝，避免调用方改到常量）


def build_fallback_items(template):
    # 把标准模板的条目转换成和正常清单一样的结构，前端不用写两套渲染
    items = []                                                        # 转换后的清单项
    for index, entry in enumerate(template.get("items", []), 1):      # 逐条读取模板条目
        items.append({                                                # 组装成统一结构
            "item_id": entry.get("item_id", "STD-%02d" % index),      # 模板自带的编号
            "ticket_no": "",                                          # 模板条目不属于某张票
            "name": entry.get("label", ""),                           # 小标签
            "headline": speak_plain(entry.get("label", "")),          # 大白话标题
            "why": "",                                                # 模板条目不需要额外原因
            "asks": [                                                 # 动作直接取模板里的那句话
                {"kind": entry.get("kind", "fix"), "text": speak_plain(entry.get("text", ""))}
            ],
            "note_plain": "",                                         # 没有财务备注
            "raw_note": "",                                           # 没有财务原话
            "rule_ref": "标准清单模板 %s" % template.get("template_id", ""),  # 标明来自模板
            "severity": "blocking",                                   # 模板条目都按"必须自查"处理
            "amount": None,                                           # 不涉及金额
            "excess": None,                                           # 不涉及差额
            "verdicts": [],                                           # 没有上游结论
            "from_marks": [],                                         # 没有来源标记
        })
    return items                                                      # 返回可直接渲染的清单项
