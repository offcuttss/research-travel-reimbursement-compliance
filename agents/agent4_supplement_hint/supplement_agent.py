# -*- coding: utf-8 -*-
# Agent 4「补件提示」：把成员B的合规标记整理成一张给申请人的补件清单
# 职责边界：只读合规标记（不改上游数据），只写「补件提示草稿」
# 怎么算合格：一次说全（覆盖率 100%）+ 不含黑话；生成异常就回退标准清单模板
# 本文件只负责"流程与决策"，具体能力全部来自 supplement_skill（补件提示工具包）

import os    # 计算同目录路径，保证脚本被别处 import 时也能找到 skill
import sys   # 修改模块搜索路径
from datetime import datetime  # 记录生成时间和日志时间

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 把本文件目录加到搜索路径最前面
import supplement_skill as skill                                # 导入补件提示工具包

AGENT_NAME = "补件提示"  # Agent 展示名，写进输出方便组长和审计日志识别
AGENT_ID = "agent4"      # 流水线里的第四个环节
BOUNDARY = {"read": ["合规标记（只读）", "案件元信息（只读）"], "write": ["补件提示草稿"]}  # 权限边界：读两类、只写草稿，改不了上游任何结论

# 正常输出时的结语，必须是申请人看得懂的话（黑话自检也会扫它）
CLOSING_TEXT = "改好后把这些材料连同这张清单一起重新提交，财务会按你出差那天的制度再看一次。"
# 全部通过时的结语
CLOSING_PASS = "这次没有需要补的材料，直接提交就行。"


def _log(log, step, decision, detail=""):
    # 追加一条执行日志：组长会把 4 个 agent 的日志拼成审计日志
    log.append({
        "seq": len(log) + 1,             # 序号，便于还原执行顺序
        "agent": AGENT_NAME,             # 哪个 agent 记的
        "step": step,                    # 走到哪一步
        "decision": decision,            # 这一步做了什么决定
        "detail": detail,                # 补充细节（命中规则、条数等）
        "at": datetime.now().strftime("%H:%M:%S"),  # 记录时间，精确到秒
    })


def run(payload):
    # 对外主入口：输入上游数据（dict），输出补件提示草稿（dict）
    log = []                                                     # 初始化执行日志
    _log(log, "开始", "读取上一环节（合规判定）的标记", "只读，不修改上游数据")  # 第一步日志
    if not isinstance(payload, dict):                            # 上游传进来的不是一份数据
        return _fallback_output({}, "上游输入不是一份结构化数据", log)  # 直接回退标准模板
    try:                                                         # 主流程整体兜一层异常保护
        return _run_normal(payload, log)                         # 正常流程
    except Exception as error:                                   # 任何意外都不许把流水线打断
        _log(log, "异常", "生成过程出错：%s" % error, "触发回退")   # 记录异常原因
        try:                                                     # 回退这条路本身也要防一手
            return _fallback_output(payload, "生成时出错：%s" % error, log)  # 正常回退
        except Exception as fatal_error:                          # 连回退都出错（例如模板被锁住）
            _log(log, "兜底", "回退也失败：%s" % fatal_error, "直接用内置模板出最小清单")  # 记录
            return _fallback_draft(payload, "生成与回退都失败：%s" % fatal_error, log, skill.MINIMAL_TEMPLATE)  # 最后一道保险


def _run_normal(payload, log):
    # 正常流程：校验 → 合并 → 覆盖率 → 黑话 → 组装
    marks = payload.get("marks")                                           # 取合规标记列表
    count = len(marks) if isinstance(marks, list) else 0                    # 标记条数，日志要用
    _log(log, "读取标记", "收到 %d 条标记" % count, "来源：成员B 合规判定")     # 记录收到多少条
    ok, errors = skill.validate_marks(payload)                              # 先做结构校验，缺东西不硬猜
    if not ok:                                                             # 上游数据不合格
        _log(log, "结构校验", "不通过：%s" % "；".join(errors), "触发回退")     # 记录具体缺什么
        return _fallback_output(payload, "上游标记不完整：%s" % "；".join(errors), log)  # 回退
    _log(log, "结构校验", "通过", "必需键齐全，结论都在可处理范围内")            # 校验通过
    if marks and payload.get("all_pass") is True:                          # 上游自相矛盾：声明全部通过却带着问题标记
        _log(log, "上游校验", "声明全部通过，但仍有不合规标记", "以标记为准，逐条给出提示")  # 只记日志，不擅自改上游结论
    if not marks:                                                          # 一条标记都没有
        if payload.get("all_pass") is True:                                # 但上游明确声明全部通过
            _log(log, "分支", "上游声明全部通过，直接出结论", "不生成补件项")     # 记录分支
            return _pass_output(payload, log)                              # 输出"无需补件"
        _log(log, "分支", "既没有标记也没有全部通过的声明", "触发回退")         # 上游确实异常
        return _fallback_output(payload, "上游没有给出任何检查结果", log)      # 回退
    items = skill.compose_items(marks)                                     # 合并问题并写成大白话
    _log(log, "合并问题", "生成 %d 条清单项" % len(items), "同一张票同一个费用项已合并")  # 记录合并结果
    if not items:                                                          # 所有标记都是合规
        _log(log, "分支", "标记全部合规，无需补件", "输出空清单")              # 记录分支
        return _pass_output(payload, log)                                  # 输出"无需补件"
    expected = skill.count_checkable(marks)                                # 应该被覆盖的标记数
    missing = skill.verify_coverage(marks, items)                          # 先算一次覆盖率
    if missing:                                                            # 有结论没进清单
        _log(log, "覆盖率校验", "%d 条结论没进清单" % len(missing), "先兜底补齐")  # 记录
        items = skill.pad_missing(marks, items, missing)                   # 兜底补成通用提醒
        missing = skill.verify_coverage(marks, items)                      # 补齐后再校验一次
    if missing:                                                            # 补齐后仍不全
        _log(log, "覆盖率校验", "补齐后仍缺：%s" % "、".join(missing), "触发回退")  # 记录
        return _fallback_output(payload, "有检查结论写不进清单：%s" % "、".join(missing), log)  # 回退
    _log(log, "覆盖率校验", "通过 %d/%d" % (expected, expected), "每条结论都有对应的提示")  # 覆盖率达标
    summary = skill.summarize(marks, items)                                # 先算汇总，结论那句话也要过黑话自检
    visible = skill.collect_plain_texts(items) + [summary["line"], CLOSING_TEXT]  # 申请人能看到的全部文字
    hits = skill.find_jargon(visible)                                      # 扫一遍黑话
    if hits:                                                               # 发现黑话
        _log(log, "黑话自检", "发现 %d 处黑话" % len(hits), "二次翻译后复检")    # 记录
        items = skill.rewrite_plain(items)                                 # 再翻译一遍
        visible = skill.collect_plain_texts(items) + [summary["line"], CLOSING_TEXT]  # 重新收集可见文字
        hits = skill.find_jargon(visible)                                  # 复检
    if hits:                                                               # 仍有黑话
        words = "、".join(sorted({hit["word"] for hit in hits}))             # 汇总残留词
        _log(log, "黑话自检", "仍残留：%s" % words, "触发回退")                # 记录
        return _fallback_output(payload, "清单里还有看不懂的行话：%s" % words, log)  # 回退
    _log(log, "黑话自检", "通过，0 处黑话", "清单和结语都可以给申请人看了")        # 自检通过
    for index, item in enumerate(items, 1):                                # 统一编号
        item["item_id"] = "I-%02d" % index                                 # 申请人可以照着编号说
    blocks = _group_blocks(items)                                          # 按票据分块
    _log(log, "输出草稿", "共 %d 块、%d 处待处理" % (len(blocks), len(items)), summary["line"])  # 记录输出
    return {
        "agent": AGENT_NAME,                        # agent 名
        "agent_id": AGENT_ID,                       # agent 编号
        "case_id": payload.get("case_id", ""),      # 案件编号，便于组长归档
        "draft_id": "DRAFT-%s" % (payload.get("case_id") or "NOCASE"),  # 草稿编号
        "mode": "normal",                           # 正常模式
        "fallback_reason": None,                    # 没有回退
        "intro": None,                              # 正常模式不需要额外说明
        "header": _header(payload),                 # 抬头信息（谁、什么时候、按哪版制度）
        "summary": summary,                         # 汇总
        "blocks": blocks,                           # 按票据分好的清单
        "closing": CLOSING_TEXT,                    # 结语
        "boundary": BOUNDARY,                       # 权限边界证据
        "audit": _audit(payload, items),            # 给组长的审计摘要（票据号、制度版本、命中依据）
        "self_check": {                             # 自检结果，验收时直接看这里
            "coverage": "%d/%d" % (expected, expected),  # 覆盖率
            "coverage_pass": True,                       # 一次说全
            "jargon_free": True,                         # 不含黑话
            "jargon_hits": [],                           # 残留黑话（空表示干净）
        },
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 生成时间
        "log": log,                                 # 执行日志
    }


def _header(payload):
    # 清单抬头：告诉申请人这张单子是给谁的、按哪版制度
    return {
        "applicant": payload.get("applicant", ""),          # 申请人
        "travel_period": payload.get("travel_period", ""),  # 出差时间段
        "rule_version": payload.get("rule_version", ""),    # 制度版本（由成员A按费用发生日选好）
        "title": "补件清单",                                 # 清单标题
    }


def _audit(payload, items):
    # 给组长审计日志器准备的扁平摘要：票据编号、制度版本、命中依据、补件项数
    marks = payload.get("marks") if isinstance(payload, dict) else []  # 上游标记
    tickets = []                                             # 涉及哪些票
    for item in items:                                       # 逐条清单项
        ticket_no = item.get("ticket_no", "")                # 取票据号
        if ticket_no and ticket_no not in tickets:           # 只记一次
            tickets.append(ticket_no)                        # 收进列表
    if not tickets:                                          # 回退时清单项里没有票号
        for mark in (marks if isinstance(marks, list) else []):  # 退一步用上游标记里的票号
            if not isinstance(mark, dict):                   # 非对象的数据跳过
                continue                                     # 继续下一条
            ticket_no = str(mark.get("ticket_no", "")).strip()  # 取票号
            if ticket_no and ticket_no not in tickets:       # 只记一次
                tickets.append(ticket_no)                    # 收进列表
    refs = []                                                # 命中了哪些制度依据
    for item in items:                                       # 逐条清单项
        ref = item.get("rule_ref", "")                       # 取依据
        if ref and ref not in refs:                          # 只记一次
            refs.append(ref)                                 # 收进列表
    return {
        "ticket_nos": tickets,                               # 本次涉及的票据编号
        "rule_version": payload.get("rule_version", "") if isinstance(payload, dict) else "",  # 制度版本
        "rule_refs": refs,                                   # 命中的条款依据
        "supplement_items": len(items),                      # 补件项数量
        "upstream_mark_ids": [                               # 对应的上游标记编号，方便倒查
            str(mark.get("mark_id", "")) for mark in (marks or []) if isinstance(mark, dict)
        ],
    }


def _group_blocks(items):
    # 把清单项按票据分块：一张票一个卡片，申请人好对票
    order = []      # 票据出现顺序
    blocks = {}     # 票据号 -> 卡片
    for item in items:                                                  # 逐条清单项
        ticket_no = item.get("ticket_no", "")                           # 所属票据
        if ticket_no not in blocks:                                     # 第一次见到这张票
            blocks[ticket_no] = {"ticket_no": ticket_no, "title": "", "items": []}  # 建卡片
            order.append(ticket_no)                                     # 记顺序
        blocks[ticket_no]["items"].append(item)                         # 放进卡片
    result = []                                                         # 输出列表
    for index, ticket_no in enumerate(order, 1):                        # 按顺序生成标题
        block = blocks[ticket_no]                                       # 取出卡片
        block["title"] = "第 %d 张票" % index + (" · %s" % ticket_no if ticket_no else "")  # 卡片标题
        result.append(block)                                            # 收进结果
    return result                                                       # 返回按票分组的结果


def _pass_output(payload, log):
    # 全部通过：不需要补件，但也要给出一份正式结论
    marks = payload.get("marks") or []                       # 没有标记时用空列表
    summary = skill.summarize(marks if isinstance(marks, list) else [], [])  # 汇总（问题数为 0）
    _log(log, "输出草稿", "无需补件的结论", summary["line"])     # 记录输出
    return {
        "agent": AGENT_NAME,                        # agent 名
        "agent_id": AGENT_ID,                       # agent 编号
        "case_id": payload.get("case_id", ""),      # 案件编号
        "draft_id": "DRAFT-%s" % (payload.get("case_id") or "NOCASE"),  # 草稿编号
        "mode": "normal",                           # 正常模式
        "fallback_reason": None,                    # 没有回退
        "intro": None,                              # 正常模式不需要说明
        "header": _header(payload),                 # 抬头信息
        "summary": summary,                         # 汇总
        "blocks": [],                               # 没有补件项
        "closing": CLOSING_PASS,                    # "直接提交就行"
        "boundary": BOUNDARY,                       # 权限边界
        "audit": _audit(payload, []),               # 审计摘要（这里没有补件项）
        "self_check": {                             # 自检结果
            "coverage": "0/0",                      # 没有需要覆盖的结论
            "coverage_pass": True,                  # 通过
            "jargon_free": True,                    # 通过
            "jargon_hits": [],                      # 无残留
        },
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 生成时间
        "log": log,                                 # 执行日志
    }


def _fallback_output(payload, reason, log):
    # 回退：生成异常时退到标准清单模板，申请人照样有单子可照做
    _log(log, "回退", reason, "改用标准清单模板，不让流程中断")     # 记录回退原因
    template = skill.load_standard_template()                   # 读标准模板（文件缺失时 skill 会用内置模板兜底）
    return _fallback_draft(payload, reason, log, template)       # 交给统一的草稿拼装


def _fallback_draft(payload, reason, log, template):
    # 按给定模板拼出回退草稿：正常回退和"最后一道兜底"共用这一段
    items = skill.build_fallback_items(template)                # 模板条目转成统一结构
    if not items:                                                # 模板里一条都没有（文件被换成空对象）
        template = skill.MINIMAL_TEMPLATE                        # 换成内置模板
        items = skill.build_fallback_items(template)             # 重新构造条目
    intro = skill.speak_plain(template.get("intro", ""))         # 模板说明也翻译成大白话
    closing = skill.speak_plain(template.get("closing", CLOSING_TEXT))  # 模板结语同样处理
    hits = skill.find_jargon(skill.collect_plain_texts(items) + [intro, closing])  # 模板全文过黑话自检
    if hits:                                                    # 模板里不该有黑话
        items = skill.rewrite_plain(items)                      # 万一有就翻译掉
        intro = skill.speak_plain(intro)                        # 说明二次翻译
        closing = skill.speak_plain(closing)                    # 结语二次翻译
        hits = skill.find_jargon(skill.collect_plain_texts(items) + [intro, closing])  # 复检
    _log(log, "黑话自检", "模板 %d 处残留" % len(hits), "回退文案也要能看懂")  # 记录模板自检结果
    block = {                                                   # 模板清单只有一个卡片
        "ticket_no": "",                                        # 不属于某张票
        "title": template.get("title", "标准补件清单"),           # 模板标题
        "items": items,                                         # 模板条目
    }
    _log(log, "输出草稿", "已回退标准模板", "共 %d 条自查项" % len(items))  # 记录输出
    return {
        "agent": AGENT_NAME,                        # agent 名
        "agent_id": AGENT_ID,                       # agent 编号
        "case_id": (payload.get("case_id", "") if isinstance(payload, dict) else ""),  # 案件编号
        "draft_id": "DRAFT-%s" % ((payload.get("case_id") if isinstance(payload, dict) else "") or "NOCASE"),  # 草稿编号
        "mode": "fallback",                         # 回退模式，前端要用醒目样式
        "fallback_reason": reason,                  # 回退原因，验收时要看这一句
        "intro": intro,                             # 模板自带的说明（已翻译成大白话）
        "header": _header(payload if isinstance(payload, dict) else {}),  # 抬头信息
        "summary": {                                # 回退时没有逐项汇总，只给条目数
            "ticket_count": 0,                      # 没统计出票数
            "clean_ticket_count": 0,                # 回退时无法判断哪些票没问题
            "issue_count": len(items),              # 自查条目数
            "must_fix": len(items),                 # 都按"必须自查"处理
            "need_manual": 0,                       # 不涉及人工核
            "ask_count": len(items),                # 动作数
            "line": "这次没能自动整理你的票，请对照下面 %d 条自查一遍。" % len(items),  # 大白话结论
        },
        "blocks": [block],                          # 模板卡片
        "closing": closing,                         # 模板结语（已翻译成大白话）
        "boundary": BOUNDARY,                       # 权限边界
        "audit": _audit(payload, items),            # 审计摘要：回退时也要留下痕迹
        "self_check": {                             # 自检结果
            "coverage": "未校验（已回退）",            # 回退状态下不做覆盖率承诺
            "coverage_pass": False,                 # 明确告诉验收方没过覆盖率
            "jargon_free": len(hits) == 0,          # 模板文案的黑话自检结果（如实填写）
            "jargon_hits": sorted({hit["word"] for hit in hits}),  # 残留黑话词表
        },
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),  # 生成时间
        "log": log,                                 # 执行日志
    }


if __name__ == "__main__":  # 直接运行本文件时给一个最简单的自测
    demo_marks = [          # 造两条假标记
        {"mark_id": "M-01", "ticket_no": "FP-001", "item": "住宿费", "verdict": "超标",  # 超标一条
         "rule_ref": "2024版 §3.2", "amount": 780, "limit": 650, "excess": 130, "severity": "blocking"},  # 金额信息
        {"mark_id": "M-02", "ticket_no": "FP-002", "item": "会议注册费", "verdict": "缺字段",  # 缺件一条
         "rule_ref": "2024版 §4.1", "severity": "blocking"},  # 结论信息
    ]
    result = run({"case_id": "SELFTEST", "marks": demo_marks})  # 跑一遍
    print(result["summary"]["line"])                            # 打印一句话结论
    print("模式：", result["mode"], "自检：", result["self_check"])  # 打印模式和自检
