# -*- coding: utf-8 -*-
# 补件提示智能体的对话引擎：纯规则、不接大模型、可离线复现
# 能力边界：只做"把合规标记整理成补件清单"，并按清单回答追问；不重判合规、不生成付款
# 复用的能力全部来自 supplement_agent（Agent 4）+ supplement_skill（工具包）

import json      # 解析用户粘进来的 JSON
import os        # 拼路径
import re        # 从"第 2 条"里抠出序号
import sys       # 改模块搜索路径

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # member_c 根目录
sys.path.insert(0, BASE_DIR)                                            # 保证能 import 到 agent 与 skill
import supplement_agent as agent                                        # 被对话包装的 Agent 4

SAMPLES_DIR = os.path.join(BASE_DIR, "samples")                         # 示例输入目录

# 示例清单：给前端生成快捷入口用（label 是按钮文字，file 是样例文件名）
SAMPLES = [
    {"label": "示例：常规两张票", "file": "s1_normal.json"},
    {"label": "示例：同一笔钱两个问题", "file": "s2_merge.json"},
    {"label": "示例：全部通过", "file": "s3_all_pass.json"},
    {"label": "示例：上游带黑话", "file": "s4_jargon.json"},
    {"label": "示例：上游数据异常", "file": "s5_broken_upstream.json"},
]

# 会话表：sid -> {"draft": 最近一次的草稿, "payload": 最近一次的输入, "turns": 轮数}
SESSIONS = {}

# 意图词表：顺序有讲究，长意图往前放，避免"怎么改"被"怎么办"抢先
INTENTS = [
    ("reset", ("重新来", "重新", "重来", "换一单", "清空", "reset")),        # 重置会话
    ("materials", ("要交什么", "交什么", "材料", "带什么", "补什么", "需要什么")),  # 我要交什么
    ("amount", ("金额", "多少钱", "多出", "差多少", "超标多少")),              # 钱的事
    ("manual", ("人工", "确认", "拿不准")),                                  # 哪些要财务确认
    ("fix", ("怎么改", "怎么补", "怎么弄", "怎么办", "如何改", "如何")),        # 怎么改
    ("why", ("为什么", "原因", "依据", "凭什么")),                            # 为什么
    ("contact", ("找谁", "联系", "电话", "财务老师")),                        # 找谁
    ("help", ("你好", "帮助", "help", "你是谁", "能做什么", "会什么", "怎么用")),  # 能力介绍
]

# 开场白：第一次说话时给用户看
GREETING = (
    "我是补件提示智能体，只做一件事：把你票里的问题整理成一张能照着做的补件清单。\n"
    "你可以直接点下面的示例，或者把上一步的合规标记 JSON 贴进来。\n"
    "我只读这些标记，不会改它们，也不会替你判断这笔钱能不能报。"
)

# 听不懂时的兜底，同时把能力再说一遍
FALLBACK = (
    "这一句我没听懂。我现在能做的是：\n"
    "・「第 2 条为什么」——讲清那一条的原因和依据\n"
    "・「怎么改」——按清单给操作步骤\n"
    "・「我要交什么材料」——把要补的东西列出来\n"
    "・「重新来」——清空上一单"
)


def get_sample_path(file_name):
    # 只允许读 samples 目录下已登记的文件，避免任意路径读取
    for sample in SAMPLES:                                   # 逐个比对登记表
        if sample["file"] == file_name:                      # 命中才放行
            return os.path.join(SAMPLES_DIR, file_name)      # 返回绝对路径
    return None                                              # 没登记就当作不存在


def load_sample(file_name):
    # 读取示例输入，读不到返回 None
    path = get_sample_path(file_name)                        # 先做白名单校验
    if not path or not os.path.isfile(path):                 # 不在白名单或文件不存在
        return None                                          # 返回空
    with open(path, "r", encoding="utf-8") as handle:        # 以 UTF-8 打开
        return json.load(handle)                             # 返回字典


def flat_items(draft):
    # 把草稿里的清单项摊平，追问时要按序号找
    items = []                                               # 收集结果
    for block in (draft or {}).get("blocks", []):            # 遍历每个票据卡片
        items.extend(block.get("items", []))                 # 收进卡片里的条目
    return items                                             # 返回摊平后的列表


def new_session(sid):
    # 初始化或取出一个会话
    if sid not in SESSIONS:                                  # 没见过的 sid
        SESSIONS[sid] = {"draft": None, "payload": None, "turns": 0}  # 建一条空会话
    return SESSIONS[sid]                                     # 返回会话对象


def reply(text, draft=None, suggestions=None):
    # 统一回复结构：文字 + 可选清单草稿 + 建议追问
    return {
        "reply": text,                                       # 回复正文（换行分隔）
        "draft": draft,                                      # 清单草稿，前端渲染成卡片
        "suggestions": suggestions or default_suggestions(),  # 建议追问
    }


def default_suggestions():
    # 默认的快捷追问：新用户不用想说什么
    return ["第 1 条为什么", "怎么改", "我要交什么材料", "重新来"]


def pick_item(draft, text):
    # 从"第 2 条""I-02""2"里定位清单项，定位不到就取第一条必须先改的
    items = flat_items(draft)                                            # 摊平清单项
    if not items:                                                        # 没有清单项
        return None                                                     # 直接返回空
    match = re.search(r"第\s*(\d+)\s*条", text)                           # 匹配"第 2 条"
    if not match:                                                        # 没写第几条
        match = re.search(r"[Ii]-?0*(\d+)", text)                        # 匹配" I-02 "
    if not match:                                                        # 还是没写
        match = re.search(r"(?<!\d)(\d{1,2})(?!\d)", text)                # 单独的数字也算
    if match:                                                            # 抓到序号
        index = int(match.group(1))                                      # 转成整数
        if 1 <= index <= len(items):                                     # 在范围内
            return items[index - 1]                                      # 返回对应条目
    for item in items:                                                   # 没指定就找第一条必须改的
        if item.get("severity") == "blocking":                            # 优先必须先改
            return item                                                  # 返回
    return items[0]                                                      # 兜底取第一条


def describe_item(item):
    # 把一条清单项讲清楚：是什么、为什么、依据什么、要做什么
    lines = ["%s %s" % (item.get("item_id", ""), item.get("headline", ""))]  # 标题行
    if item.get("why"):                                                      # 有原因就讲原因
        lines.append("为什么：%s" % item["why"])                              # 加一行原因
    if item.get("note_plain"):                                               # 有财务备注
        lines.append("财务备注：%s" % item["note_plain"])                      # 加一行备注
    if item.get("rule_ref"):                                                 # 有依据
        lines.append("依据：%s" % item["rule_ref"])                           # 加一行依据
    asks = item.get("asks", [])                                              # 要做的事
    if asks:                                                                 # 有动作才写
        lines.append("要做的事：")                                             # 小标题
        for ask in asks:                                                     # 逐条列
            lines.append("・%s" % ask.get("text", ""))                         # 动作文案
    return "\n".join(lines)                                                  # 拼成一段话


def steps_for(items):
    # 把多条清单项的动作汇总成"怎么做"的步骤
    lines = []                                                               # 收集步骤
    for index, item in enumerate(items, 1):                                  # 逐条清单项
        lines.append("%d. %s" % (index, item.get("headline", "")))            # 条目标题
        for ask in item.get("asks", []):                                     # 逐条动作
            lines.append("   ― %s" % ask.get("text", ""))                     # 缩进列出
    return "\n".join(lines)                                                  # 拼成一段话


def summarize_draft(draft):
    # 跑完一单后先说结论，再列清单
    summary = draft.get("summary", {})                                        # 取汇总
    lines = [summary.get("line", "清单已经生成。")]                            # 第一句是结论
    if draft.get("mode") == "fallback":                                       # 回退要主动说明
        lines.append("这次上游数据有问题，我先回了标准清单模板，原因：%s" % draft.get("fallback_reason", ""))
    items = flat_items(draft)                                                 # 摊平清单项
    if items:                                                                 # 有条目就列出来
        lines.append("")                                                      # 空一行
        for item in items:                                                    # 逐条列
            flag = "必须先改" if item.get("severity") == "blocking" else "等财务确认"  # 严重程度
            lines.append("・%s %s（%s）" % (item.get("item_id", ""), item.get("headline", ""), flag))
        lines.append("")                                                      # 空一行
        lines.append("想细问哪一条，就说「第 2 条为什么」或者「怎么改」。")        # 引导追问
    return "\n".join(lines)                                                   # 拼成一段话


def run_payload(sid, payload):
    # 真正干活：把上游数据交给 Agent 4，并把草稿记进会话
    session = new_session(sid)                                                # 取出会话
    draft = agent.run(payload)                                                # 只调用 Agent 4，不自己判断
    session["draft"] = draft                                                  # 记住这一单，后面追问要用
    session["payload"] = payload                                              # 记住输入，方便解释
    return draft                                                              # 返回草稿


def handle(sid, action="ask", text="", file="", item_id=""):
    # 统一入口：前端只能通过这里跟我说话
    session = new_session(sid)                                                # 取出会话
    session["turns"] += 1                                                     # 记一轮
    if action == "hello":                                                     # 打开页面时的问候
        return reply(GREETING)                                                # 只回开场白
    if action == "reset":                                                     # 主动重置
        SESSIONS[sid] = {"draft": None, "payload": None, "turns": 0}           # 清空会话
        return reply("已经清空。把新的合规标记贴进来，或者点个示例。", None, ["示例：常规两张票", "第 1 条为什么"])
    if action == "sample":                                                    # 点示例按钮
        payload = load_sample(file)                                           # 读样例
        if payload is None:                                                   # 文件不在白名单
            return reply("这个示例找不到，换一个试试。")                        # 提示换一个
        draft = run_payload(sid, payload)                                     # 跑 Agent 4
        return reply(summarize_draft(draft), draft)                           # 回结论 + 清单
    if action == "explain_item":                                              # 点清单条目的"为什么"
        item = None                                                           # 先置空
        for candidate in flat_items(session["draft"]):                        # 在草稿里找
            if candidate.get("item_id") == item_id:                           # 编号一致
                item = candidate                                              # 记下来
                break                                                         # 找到就停
        if item is None:                                                      # 找不到
            return reply("这一条不在当前清单里，可能你已经换了新的一单。")        # 提示
        return reply(describe_item(item), session["draft"])                    # 讲清楚这一条
    text = (text or "").strip()                                               # 去掉首尾空白
    if not text:                                                              # 空输入
        return reply(FALLBACK)                                                # 直接兜底
    if "{" in text:                                                           # 用户贴了 JSON
        return handle_json(sid, text)                                         # 走 JSON 分支
    for intent, words in INTENTS:                                             # 逐条匹配意图
        if any(word in text for word in words):                               # 命中关键词
            return handle_intent(sid, intent, text)                           # 按意图回答
    return reply(FALLBACK)                                                    # 都没命中就兜底


def handle_json(sid, text):
    # 用户把上游标记直接贴进来：解析 → 校验 → 跑 Agent 4
    start = text.find("{")                                                    # 找第一个左花括号
    end = text.rfind("}")                                                     # 找最后一个右花括号
    snippet = text[start:end + 1] if start >= 0 and end > start else text       # 抠出 JSON 片段
    try:                                                                      # 解析可能失败
        payload = json.loads(snippet)                                         # 转成字典
    except ValueError as error:                                               # JSON 语法错误
        return reply("这段 JSON 没解析出来：%s\n确认是上游的合规标记（带 marks 列表）再贴一次。" % error)
    if not isinstance(payload, dict) or "marks" not in payload:                # 不是约定的结构
        return reply("这段数据里没有 marks 列表，我看不出票里的问题。请贴上游合规判定的输出。")
    draft = run_payload(sid, payload)                                         # 跑 Agent 4
    return reply(summarize_draft(draft), draft)                               # 回结论 + 清单


def handle_intent(sid, intent, text):
    # 按意图回答；所有回答都基于当前这单草稿，不凭空编
    session = new_session(sid)                                                # 取出会话
    draft = session["draft"]                                                  # 当前草稿
    items = flat_items(draft)                                                 # 当前清单项
    if intent == "reset":                                                     # 重新来
        SESSIONS[sid] = {"draft": None, "payload": None, "turns": 0}           # 清空
        return reply("已经清空。把新的合规标记贴进来，或者点个示例。", None)      # 回一句
    if intent == "help":                                                       # 自我介绍
        return reply(GREETING)                                                # 复用开场白
    if draft is None:                                                         # 还没跑过任何一单
        return reply("先把这一单的合规标记给我：贴 JSON，或者点下面的示例。", None)  # 引导给数据
    if not items:                                                             # 这一单没有要处理的
        return reply("这一单没有需要补的材料，直接提交就行。", draft, ["重新来"])  # 直接给结论
    if intent == "why":                                                       # 为什么
        return reply(describe_item(pick_item(draft, text)), draft)            # 讲清那一条
    if intent == "fix":                                                       # 怎么改
        target = pick_item(draft, text)                                       # 先定位条目
        if target.get("severity") == "warning":                               # 等财务确认的条目
            return reply("%s %s 这条不用你改，财务会人工确认；财务联系你时把用途说清楚就行。"
                         % (target.get("item_id", ""), target.get("headline", "")), draft)
        if re.search(r"第\s*\d+\s*条|[Ii]-?\d+", text):                        # 用户指定了某一条
            return reply("照这一步做就行：\n%s" % steps_for([target]), draft)  # 只讲这一条
        return reply("照这个顺序处理：\n%s" % steps_for(items), draft)         # 全部条目按顺序
    if intent == "materials":                                                 # 要交什么材料
        attach = []                                                           # 需要补交的东西
        for item in items:                                                    # 逐条清单项
            for ask in item.get("asks", []):                                  # 逐条动作
                if ask.get("kind") == "attach":                               # 只挑"补材料"类
                    attach.append("・%s：%s" % (item.get("headline", ""), ask.get("text", "")))
        if not attach:                                                        # 没有要补的材料
            return reply("这一单不用补材料，按清单改金额就行。", draft)          # 说明
        return reply("要补的是这些：\n%s" % "\n".join(attach), draft)           # 列出材料
    if intent == "amount":                                                    # 金额相关
        money_items = []                                                      # 涉及金额的条目
        for item in items:                                                    # 逐条清单项
            if item.get("amount") is not None:                                # 有金额才提
                money_items.append("・%s %s" % (item.get("item_id", ""), item.get("headline", "")))
        if not money_items:                                                   # 都没写金额
            return reply("这一单上游没给金额，你可以看每条后面的依据条款。", draft)  # 如实说
        return reply("涉及金额的是：\n%s" % "\n".join(money_items), draft)       # 列出来
    if intent == "manual":                                                    # 要人工确认的
        manual = [item for item in items if item.get("severity") == "warning"]  # 挑 warning
        if not manual:                                                        # 没有
            return reply("这一单没有要等财务确认的，都是你自己改好就能提交的。", draft)
        lines = ["这几条财务会人工看："]                                        # 小标题
        for item in manual:                                                   # 逐条列
            lines.append("・%s %s" % (item.get("item_id", ""), item.get("headline", "")))
        lines.append("你不用改，财务打电话来把用途说清楚就行。")                  # 说明
        return reply("\n".join(lines), draft)                                 # 拼起来
    if intent == "contact":                                                   # 找谁
        return reply("清单里每一条都带了依据条款，财务按你出差那天的制度核对。\n有争议直接把「依据」那一行发给学院财务老师。", draft)
    return reply(FALLBACK)                                                    # 理论上到不了这里
