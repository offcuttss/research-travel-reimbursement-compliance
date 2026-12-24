# -*- coding: utf-8 -*-
# Agent 4「补件提示」的验收测试：覆盖合并、一次说全、不含黑话、回退四条验收线
# 运行方式：在 member_c 目录下执行 python -m unittest discover -s tests -v

import json                                    # 读样例 JSON
import os                                      # 拼路径
import sys                                     # 改搜索路径
import unittest                                # 标准库测试框架

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # member_c 根目录
sys.path.insert(0, BASE_DIR)                                            # 保证能 import 到被测模块
import supplement_agent as agent                                        # 被验收的 Agent 4
import supplement_skill as skill                                        # 被验收的工具包


def load_sample(name):
    # 读取 samples 目录下的样例输入
    path = os.path.join(BASE_DIR, "samples", name)                      # 样例文件路径
    with open(path, "r", encoding="utf-8") as handle:                   # 以 UTF-8 打开
        return json.load(handle)                                        # 返回解析后的字典


def all_items(draft):
    # 把草稿里所有清单项摊平，断言时好遍历
    items = []                                                          # 收集容器
    for block in draft.get("blocks", []):                               # 遍历每个卡片
        items.extend(block.get("items", []))                            # 收进卡片里的条目
    return items                                                        # 返回摊平结果


class TestNormalDraft(unittest.TestCase):
    # 场景1：常规两版问题合并
    def setUp(self):
        self.draft = agent.run(load_sample("s1_normal.json"))            # 跑场景1

    def test_mode_is_normal(self):
        # 正常情况下不能走回退
        self.assertEqual(self.draft["mode"], "normal")                  # 模式必须是 normal

    def test_coverage_and_jargon(self):
        # 怎么算合格：一次说全 + 不含黑话
        check = self.draft["self_check"]                                # 取自检结果
        self.assertTrue(check["coverage_pass"])                         # 覆盖率必须通过
        self.assertTrue(check["jargon_free"])                           # 不能有黑话
        self.assertEqual(check["jargon_hits"], [])                      # 残留列表必须为空

    def test_compliant_mark_not_in_checklist(self):
        # 合规标记不该出现在补件清单里
        covered = set()                                                 # 被覆盖的标记编号
        for item in all_items(self.draft):                              # 遍历清单项
            covered.update(item["from_marks"])                          # 收集来源
        self.assertNotIn("M-04", covered)                               # 合规的高铁票不进清单

    def test_blocks_grouped_by_ticket(self):
        # 一张票一个卡片，两张有问题的票就是两个卡片
        self.assertEqual(len(self.draft["blocks"]), 2)                  # 卡片数量

    def test_summary_counts(self):
        # 汇总数字要自洽：票数只算有问题的票，和清单卡片数一致
        summary = self.draft["summary"]                                 # 取汇总
        self.assertEqual(summary["issue_count"], 3)                     # 三处问题
        self.assertEqual(summary["ticket_count"], 2)                    # 两张票有问题
        self.assertEqual(summary["clean_ticket_count"], 1)               # 高铁票没问题
        self.assertEqual(summary["must_fix"], 2)                        # 两处必须先改
        self.assertEqual(summary["need_manual"], 1)                     # 一处等财务确认
        self.assertEqual(len(self.draft["blocks"]), summary["ticket_count"])  # 卡片数与票数一致

    def test_boundary_declared(self):
        # 权限边界要写进输出，验收可查：读两类、只写草稿
        self.assertEqual(self.draft["boundary"]["read"], ["合规标记（只读）", "案件元信息（只读）"])  # 读的是哪两类
        self.assertEqual(self.draft["boundary"]["write"], ["补件提示草稿"])  # 只写草稿

    def test_log_not_empty(self):
        # 执行日志要能还原每一步
        self.assertGreaterEqual(len(self.draft["log"]), 5)              # 至少五步
        self.assertTrue(all("step" in entry for entry in self.draft["log"]))  # 每条都有步骤名


class TestMergeRules(unittest.TestCase):
    # 场景2：同一笔钱命中两个结论时只出一条
    def setUp(self):
        self.draft = agent.run(load_sample("s2_merge.json"))            # 跑场景2
        self.items = all_items(self.draft)                              # 摊平清单项

    def test_unreportable_wins(self):
        # 类别不可报 + 超标 → 只留"删掉这一行"
        souvenir = None                                                 # 存放纪念品那条
        for item in self.items:                                         # 遍历清单项
            if "纪念品" in item["headline"]:                            # 找到纪念品
                souvenir = item                                         # 记下来
                break                                                   # 找到就停
        self.assertIsNotNone(souvenir)                                  # 必须存在
        self.assertEqual(len(souvenir["asks"]), 1)                      # 只给一条动作
        self.assertEqual(souvenir["asks"][0]["kind"], "delete")         # 动作是删除

    def test_same_item_merged_once(self):
        # 住宿费的两条标记要合成一条，不能重复提示
        lodging = []                                                    # 所有住宿费条目
        for item in self.items:                                         # 遍历清单项
            if "住宿费" in item["headline"]:                            # 命中住宿费
                lodging.append(item)                                    # 收进列表
        self.assertEqual(len(lodging), 1)                               # 只允许一条
        self.assertEqual(sorted(lodging[0]["from_marks"]), ["M-03", "M-04"])  # 两条标记都记上了

    def test_asks_deduped(self):
        # 合并后的动作不能有重复文案
        for item in self.items:                                         # 遍历每条清单项
            texts = [ask["text"] for ask in item["asks"]]               # 取出所有文案
            self.assertEqual(len(texts), len(set(texts)))              # 文案数等于去重后的数量


class TestPassAndFallback(unittest.TestCase):
    # 场景3/5：全部通过与上游异常回退
    def test_all_pass_needs_nothing(self):
        # 全部合规 → 空清单 + 直接提交
        draft = agent.run(load_sample("s3_all_pass.json"))               # 跑场景3
        self.assertEqual(draft["mode"], "normal")                       # 正常模式
        self.assertEqual(draft["blocks"], [])                           # 没有补件项
        self.assertEqual(draft["summary"]["issue_count"], 0)            # 问题数为 0
        self.assertIn("不用补材料", draft["summary"]["line"])            # 结论是"不用补"

    def test_all_pass_flag_with_empty_marks(self):
        # 上游没有标记但声明全部通过
        draft = agent.run({"case_id": "T-1", "all_pass": True, "marks": []})  # 跑空标记
        self.assertEqual(draft["mode"], "normal")                       # 正常模式
        self.assertEqual(draft["blocks"], [])                           # 没有补件项

    def test_empty_marks_without_flag_falls_back(self):
        # 既没有标记也没声明通过 → 上游异常，必须回退
        draft = agent.run({"case_id": "T-2", "marks": []})               # 跑空标记
        self.assertEqual(draft["mode"], "fallback")                     # 回退模式
        self.assertTrue(draft["fallback_reason"])                       # 要写清原因

    def test_missing_key_falls_back(self):
        # 标记缺必需键 → 回退
        payload = {"marks": [{"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费"}]}  # 缺 verdict / severity
        draft = agent.run(payload)                                      # 跑一遍
        self.assertEqual(draft["mode"], "fallback")                     # 必须回退
        self.assertIn("verdict", draft["fallback_reason"])               # 原因里点出缺哪个键

    def test_broken_upstream_falls_back(self):
        # 场景5：结论为空 + 结论不认识 → 回退
        draft = agent.run(load_sample("s5_broken_upstream.json"))       # 跑场景5
        self.assertEqual(draft["mode"], "fallback")                     # 回退模式
        self.assertIn("疑似超标", draft["fallback_reason"])               # 原因里点出陌生结论

    def test_fallback_uses_standard_template(self):
        # 回退必须真的用上标准清单模板
        draft = agent.run(load_sample("s5_broken_upstream.json"))       # 跑场景5
        items = all_items(draft)                                        # 摊平条目
        self.assertEqual(len(items), 6)                                 # 模板有 6 条
        self.assertTrue(items[0]["item_id"].startswith("STD-"))          # 编号来自模板
        self.assertTrue(draft["intro"])                                 # 模板说明要带上

    def test_non_dict_payload_falls_back(self):
        # 上游传了不是字典的东西
        draft = agent.run(["不是字典"])                                   # 传个列表进去
        self.assertEqual(draft["mode"], "fallback")                     # 必须回退


class TestJargon(unittest.TestCase):
    # 场景4：上游原话带黑话，Agent 负责翻译
    def setUp(self):
        self.draft = agent.run(load_sample("s4_jargon.json"))            # 跑场景4
        self.items = all_items(self.draft)                              # 摊平条目

    def test_translated_notes_are_plain(self):
        # 翻译后的备注不能再有黑话
        for item in self.items:                                         # 遍历清单项
            for word in skill.JARGON_WORDS:                             # 逐词检查
                self.assertNotIn(word, item["note_plain"])               # 不能出现黑话

    def test_raw_note_kept_for_audit(self):
        # 财务原话要保留，审计时能对照
        self.assertTrue(any(item["raw_note"] for item in self.items))    # 至少一条带原话

    def test_jargon_map_translates(self):
        # 对照表本身要能正确替换
        self.assertEqual(skill.speak_plain("该字段命中超标阈值"), "这一栏对上了超标标准线")  # 一句典型黑话
        self.assertEqual(skill.speak_plain("主体需补工单"), "报销人需补一份说明")            # 另一句
        self.assertEqual(skill.find_jargon(["这一句没有黑话"]), [])                          # 干净的话不报警


class TestRobustness(unittest.TestCase):
    # 补充边界：覆盖率兜底、模板缺失兜底、审计字段、非法严重程度

    def test_severity_value_is_validated(self):
        # 严重程度写了奇怪的值，会被悄悄当成"等确认"，所以要判上游不合格
        payload = {"marks": [{"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费",
                              "verdict": "超标", "severity": "high"}]}     # high 不在三档里
        draft = agent.run(payload)                                        # 跑一遍
        self.assertEqual(draft["mode"], "fallback")                       # 必须回退
        self.assertIn("high", draft["fallback_reason"])                   # 原因里点出非法取值

    def test_load_template_falls_back_to_builtin(self):
        # 模板文件被误删时，不能抛异常，要用内置模板顶上
        template = skill.load_standard_template(os.path.join(BASE_DIR, "templates", "not-exist.json"))  # 故意给错路径
        self.assertTrue(template.get("items"))                            # 必须有条目
        self.assertEqual(template["template_id"], "STD-BUILTIN")           # 用的是内置兜底模板

    def test_agent_survives_missing_template_file(self):
        # 整个 agent 在模板文件缺失时也要出草稿，不能把流水线打断
        original = skill.default_template_path                            # 记下原函数
        skill.default_template_path = lambda: os.path.join(BASE_DIR, "templates", "not-exist.json")  # 替换成坏路径
        try:
            draft = agent.run(load_sample("s5_broken_upstream.json"))      # 用必然回退的场景跑
        finally:
            skill.default_template_path = original                         # 恢复原函数
        self.assertEqual(draft["mode"], "fallback")                       # 仍然是回退
        self.assertGreaterEqual(len(draft["blocks"][0]["items"]), 5)       # 内置模板有条目

    def test_pad_missing_covers_leftovers(self):
        # 覆盖率兜底：故意给一条没被剧本覆盖的清单项，补齐后必须覆盖
        marks = [{"mark_id": "M-09", "ticket_no": "FP-9", "item": "杂费",
                  "verdict": "缺字段", "severity": "blocking"}]           # 一条待覆盖标记
        padded = skill.pad_missing(marks, [], ["M-09"])                   # 直接走兜底补齐
        self.assertEqual(len(padded), 1)                                  # 补出了一条
        self.assertEqual(padded[0]["from_marks"], ["M-09"])                # 来源标记写对了
        self.assertEqual(skill.verify_coverage(marks, padded), [])         # 覆盖率不再有缺口

    def test_audit_summary_present(self):
        # 组长审计日志器要的字段必须齐
        draft = agent.run(load_sample("s1_normal.json"))                  # 跑场景1
        audit = draft["audit"]                                            # 取审计摘要
        self.assertEqual(len(audit["ticket_nos"]), 2)                     # 两张有问题的票
        self.assertTrue(audit["rule_refs"])                               # 命中依据非空
        self.assertEqual(audit["supplement_items"], 3)                    # 三个补件项
        self.assertEqual(audit["rule_version"], "2024版（按费用发生日选定）")  # 制度版本带上

    def test_compliant_mark_without_severity_is_ok(self):
        # 合规项没写严重程度是无害缺失，不该因此整单回退
        payload = {"marks": [{"mark_id": "M-01", "ticket_no": "FP-1", "item": "高铁票", "verdict": "合规"}]}
        draft = agent.run(payload)                                        # 跑一遍
        self.assertEqual(draft["mode"], "normal")                         # 仍然是正常模式
        self.assertEqual(draft["blocks"], [])                             # 没有补件项

    def test_all_pass_conflict_is_logged(self):
        # 声明全部通过却带着问题标记：以标记为准，并在日志里留痕
        payload = {"all_pass": True, "marks": [
            {"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费",
             "verdict": "超标", "severity": "blocking", "amount": 900, "limit": 650},
        ]}
        draft = agent.run(payload)                                        # 跑一遍
        self.assertEqual(draft["mode"], "normal")                         # 以标记为准，照常出清单
        steps = " ".join(entry["step"] for entry in draft["log"])          # 所有步骤名
        self.assertIn("上游校验", steps)                                   # 冲突这件事被记下来了

    def test_summary_and_closing_have_no_jargon(self):
        # 一句话结论和结语也是申请人看的文字，同样不许有黑话
        draft = agent.run(load_sample("s1_normal.json"))                  # 跑场景1
        visible = [draft["summary"]["line"], draft["closing"]]             # 这两句
        self.assertEqual(skill.find_jargon(visible), [])                  # 一句黑话都不能有


class TestContractEdges(unittest.TestCase):
    # 契约边界：info 级标记、上游严重程度、脏金额

    def test_info_mark_not_in_checklist(self):
        # info 级只记录不提示，而且不能被算成"遗漏"，否则覆盖率会假失败
        payload = {"marks": [
            {"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费", "verdict": "超标",
             "severity": "info", "amount": 780, "limit": 650},              # info 级：只记录
            {"mark_id": "M-02", "ticket_no": "FP-2", "item": "会议注册费", "verdict": "缺字段",
             "severity": "blocking"},                                        # blocking：必须提示
        ]}
        draft = agent.run(payload)                                           # 跑一遍
        items = all_items(draft)                                             # 摊平清单项
        self.assertEqual(len(items), 1)                                      # 只提示缺件那一条
        self.assertEqual(items[0]["from_marks"], ["M-02"])                   # info 那条不在清单里
        self.assertEqual(draft["self_check"]["coverage"], "1/1")              # 覆盖率口径一致，不误判

    def test_upstream_severity_is_respected(self):
        # 上游把超标标成 warning，就不能被我们擅自升级成"必须先改"
        payload = {"marks": [
            {"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费", "verdict": "超标",
             "severity": "warning", "amount": 780, "limit": 650},
        ]}
        draft = agent.run(payload)                                           # 跑一遍
        summary = draft["summary"]                                           # 取汇总
        self.assertEqual(summary["must_fix"], 0)                             # 不算必须先改
        self.assertEqual(summary["need_manual"], 1)                          # 算等财务确认
        self.assertEqual(all_items(draft)[0]["severity"], "warning")          # 严重程度原样保留

    def test_dirty_amount_is_tolerated(self):
        # 上游给 "1,560 元" 这种字符串金额，也要能算出差额，不能整单回退
        payload = {"marks": [
            {"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费", "verdict": "超标",
             "severity": "blocking", "amount": "1,560 元", "limit": "1300"},
        ]}
        draft = agent.run(payload)                                           # 跑一遍
        self.assertEqual(draft["mode"], "normal")                            # 不该回退
        self.assertIn("260 元", all_items(draft)[0]["why"])                   # 差额算得出来

    def test_negative_excess_never_shown(self):
        # 上游差额给反了（负数）时，不能写出"比标准多出 -50 元"
        payload = {"marks": [
            {"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费", "verdict": "超标",
             "severity": "blocking", "amount": 600, "limit": 650},
        ]}
        why = all_items(agent.run(payload))[0]["why"]                        # 取原因那句话
        self.assertNotIn("-", why)                                           # 不出现负号
        self.assertIn("比能报的标准高", why)                                   # 走笼统说法

    def test_to_number(self):
        # 数字转换的三类输入
        self.assertEqual(skill.to_number("1,560 元"), 1560.0)                 # 带单位和逗号
        self.assertEqual(skill.to_number(780), 780.0)                        # 原生数字
        self.assertIsNone(skill.to_number("待财务确认"))                       # 转不了就返回 None
        self.assertIsNone(skill.to_number(None))                             # 空值


class TestFallbackChain(unittest.TestCase):
    # 回退链路本身要有兜底，不能让组长那边崩

    def test_second_chance_when_fallback_breaks(self):
        # 连读模板都抛异常时，也要用内置模板出最小清单
        original = skill.load_standard_template                     # 记下原函数
        skill.load_standard_template = lambda *args, **kwargs: (_ for _ in ()).throw(OSError("模板被锁住"))  # 故意让回退失败
        try:
            draft = agent.run(load_sample("s5_broken_upstream.json"))  # 跑必然回退的场景
        finally:
            skill.load_standard_template = original                  # 恢复原函数
        self.assertEqual(draft["mode"], "fallback")                  # 仍然是回退
        self.assertIn("生成与回退都失败", draft["fallback_reason"])     # 原因说清楚走到最后一道保险
        self.assertGreaterEqual(len(draft["blocks"][0]["items"]), 5)  # 内置模板给出了条目

    def test_template_file_with_wrong_shape(self):
        # 模板文件被写成数组或空对象时，都要回落到内置模板，不能抛异常
        import tempfile                                              # 需要临时文件
        for content in ("[]", "{}"):                                 # 两种错误形态
            handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")  # 建临时文件
            handle.write(content)                                    # 写入错误内容
            handle.close()                                           # 关闭才能读
            try:
                template = skill.load_standard_template(handle.name)  # 读它
            finally:
                os.unlink(handle.name)                               # 删掉临时文件
            self.assertEqual(template["template_id"], "STD-BUILTIN")  # 必须回落到内置模板

    def test_agent_with_empty_template_object(self):
        # 模板对象存在但没有条目时，agent 也要补出可用清单
        original = skill.load_standard_template                      # 记下原函数
        skill.load_standard_template = lambda *args, **kwargs: {"title": "空模板", "items": []}  # 返回空模板
        try:
            draft = agent.run(load_sample("s5_broken_upstream.json"))  # 跑必然回退的场景
        finally:
            skill.load_standard_template = original                   # 恢复原函数
        self.assertGreaterEqual(len(draft["blocks"][0]["items"]), 5)   # 用内置条目顶上

    def test_fallback_audit_keeps_ticket_numbers(self):
        # 回退时清单项没有票号，审计摘要要用上游的票号补上
        draft = agent.run(load_sample("s5_broken_upstream.json"))     # 跑场景5
        self.assertEqual(draft["audit"]["ticket_nos"], ["FP-0928-401", "FP-0929-402"])  # 上游两张票都在
        self.assertEqual(len(draft["audit"]["upstream_mark_ids"]), 2)  # 上游标记编号也在

    def test_empty_marks_line_is_readable(self):
        # 零票时不能写出"0 张票都没有问题"
        draft = agent.run({"case_id": "T-3", "all_pass": True, "marks": []})  # 空标记 + 全部通过
        self.assertNotIn("0 张票", draft["summary"]["line"])            # 不出现生硬的 0 张票
        self.assertIn("没有需要补的材料", draft["summary"]["line"])       # 说人话


if __name__ == "__main__":  # 支持直接运行本文件
    unittest.main(verbosity=2)  # 打开详细输出
