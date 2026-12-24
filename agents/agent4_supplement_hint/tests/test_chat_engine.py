# -*- coding: utf-8 -*-
# 补件提示智能体（对话层）的验收测试：纯规则，不依赖网络和大模型
# 运行：python -m unittest discover -s tests -v

import json      # 造 JSON 输入
import os        # 拼路径
import sys       # 改搜索路径
import unittest  # 标准库测试框架

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # member_c 根目录
sys.path.insert(0, BASE_DIR)                                            # 能 import 到 supplement_*
sys.path.insert(0, os.path.join(BASE_DIR, "chat"))                      # 能 import 到 dialog_engine
import dialog_engine as engine                                          # 被测的对话引擎


class ChatCase(unittest.TestCase):
    # 每个用例换一个新会话，避免互相污染
    def setUp(self):
        self.sid = "test-%s" % self._testMethodName                          # 用用例名当会话编号
        engine.SESSIONS.pop(self.sid, None)                                  # 清掉可能残留的会话

    def say(self, text):
        # 走普通对话分支
        return engine.handle(self.sid, action="ask", text=text)              # 返回引擎的回复

    def run_sample(self, file_name):
        # 走示例分支
        return engine.handle(self.sid, action="sample", file=file_name)      # 返回引擎的回复


class TestBasics(ChatCase):
    # 开场、示例、重置

    def test_hello(self):
        # 第一次说话要有身份说明和能力边界
        data = engine.handle(self.sid, action="hello")                       # 问候
        self.assertIn("补件提示智能体", data["reply"])                        # 报了身份
        self.assertIn("不会替你判断", data["reply"])                          # 说清边界
        self.assertIsNone(data["draft"])                                     # 还没有清单

    def test_sample_runs_agent(self):
        # 点示例要真的跑一遍 Agent 4
        data = self.run_sample("s1_normal.json")                             # 跑常规样例
        self.assertIn("一共 2 张票", data["reply"])                           # 结论句
        self.assertEqual(data["draft"]["mode"], "normal")                    # 正常模式
        self.assertEqual(len(data["draft"]["blocks"]), 2)                    # 两张票
        self.assertTrue(data["suggestions"])                                 # 有建议追问

    def test_unknown_sample(self):
        # 不在白名单的文件不能读
        data = self.run_sample("../supplement_agent.py")                     # 想越权读代码
        self.assertIn("找不到", data["reply"])                                # 直接拒绝
        self.assertIsNone(data["draft"])                                     # 没有草稿

    def test_reset_clears_draft(self):
        # 重新来要清空上一单
        self.run_sample("s1_normal.json")                                    # 先跑一单
        data = self.say("重新来")                                             # 再重置
        self.assertIn("已经清空", data["reply"])                              # 提示清空
        self.assertIsNone(data["draft"])                                     # 草稿没了


class TestFollowUps(ChatCase):
    # 追问：为什么、怎么改、材料、金额、人工

    def setUp(self):
        super().setUp()                                                      # 先建会话
        self.run_sample("s1_normal.json")                                    # 统一先跑常规样例

    def test_why_by_index(self):
        # 指定第几条就讲第几条
        data = self.say("第 2 条为什么")                                       # 问第 2 条
        self.assertIn("I-02", data["reply"])                                 # 命中的是 I-02
        self.assertIn("会议注册费", data["reply"])                            # 标题对得上
        self.assertIn("依据：", data["reply"])                                # 讲了依据

    def test_why_defaults_to_blocking(self):
        # 不指定就讲第一条必须先改的
        data = self.say("为什么")                                             # 不指定条目
        self.assertIn("I-01", data["reply"])                                 # 默认第一条 blocking

    def test_fix_all(self):
        # 怎么改：不给序号就把所有条目的动作按顺序列出来
        data = self.say("怎么改")                                             # 问全部
        self.assertIn("照这个顺序处理", data["reply"])                         # 有引导语
        self.assertIn("1. ", data["reply"])                                  # 有编号
        self.assertIn("3. ", data["reply"])                                  # 三条都列了

    def test_fix_one_item(self):
        # 指定某一条时只回应那一条，而且等人工确认的条目要说"不用你改"
        data = self.say("第 3 条怎么改")                                       # 问第 3 条
        self.assertIn("市内交通", data["reply"])                              # 讲的是它
        self.assertIn("不用你改", data["reply"])                               # 等确认的条目不该让用户白改
        self.assertNotIn("2. ", data["reply"])                               # 不再列全部条目

    def test_fix_one_blocking_item(self):
        # 指定必须先改的条目时，给出可操作的步骤
        data = self.say("第 1 条怎么改")                                       # 问第 1 条
        self.assertIn("照这一步做就行", data["reply"])                          # 单条引导语
        self.assertIn("自费", data["reply"])                                  # 有具体做法
        self.assertIn("住宿费", data["reply"])                                # 讲的是住宿费

    def test_materials(self):
        # 要交什么材料：只列 attach 类动作
        data = self.say("我要交什么材料")                                      # 问材料
        self.assertIn("要补的是这些", data["reply"])                           # 有引导语
        self.assertIn("发票照片", data["reply"])                               # 缺件那条的材料
        self.assertNotIn("删掉这一行", data["reply"])                          # 不该混进删除动作

    def test_amount(self):
        # 金额问题只列有金额的条目
        data = self.say("涉及多少金额")                                        # 问金额
        self.assertIn("涉及金额的是", data["reply"])                           # 有引导语
        self.assertIn("住宿费", data["reply"])                                # 含住宿费

    def test_manual(self):
        # 哪些要财务人工确认
        data = self.say("哪些要人工确认")                                      # 问人工
        self.assertIn("财务会人工看", data["reply"])                            # 有引导语
        self.assertIn("市内交通", data["reply"])                              # 命中 warning 那条

    def test_item_button_action(self):
        # 点卡片上的"这一条为什么"
        data = engine.handle(self.sid, action="explain_item", item_id="I-03")  # 指定条目
        self.assertIn("I-03", data["reply"])                                 # 讲的是 I-03
        self.assertIn("市内交通", data["reply"])                              # 标题对得上


class TestInputs(ChatCase):
    # 直接贴 JSON、坏数据、听不懂

    def test_paste_json(self):
        # 用户贴一段合规标记，要能跑出清单
        payload = {"case_id": "T-1", "marks": [
            {"mark_id": "M-01", "ticket_no": "FP-1", "item": "住宿费",
             "verdict": "超标", "severity": "blocking", "amount": 780, "limit": 650},
        ]}
        data = self.say(json.dumps(payload, ensure_ascii=False))              # 贴进去
        self.assertIsNotNone(data["draft"])                                  # 出了草稿
        self.assertEqual(data["draft"]["mode"], "normal")                    # 正常模式
        self.assertIn("住宿费", data["reply"])                                # 结论里提到住宿费

    def test_bad_json(self):
        # JSON 写坏了要友好提示
        data = self.say("{marks: 这不是标准 JSON")                             # 语法错误
        self.assertIn("没解析出来", data["reply"])                             # 明确说解析失败

    def test_json_without_marks(self):
        # 结构不对也要说清缺什么
        data = self.say('{"foo": 1}')                                         # 没有 marks
        self.assertIn("没有 marks 列表", data["reply"])                        # 指出问题

    def test_unknown_intent(self):
        # 听不懂就把能力再说一遍，不能乱答
        data = self.say("今天天气怎么样")                                       # 与业务无关
        self.assertIn("没听懂", data["reply"])                                 # 兜底话术
        self.assertIsNone(data["draft"])                                     # 不带草稿

    def test_follow_up_before_any_draft(self):
        # 还没给数据就问为什么，要引导先给数据
        data = self.say("为什么")                                              # 空会话追问
        self.assertIn("先把这一单", data["reply"])                             # 引导给数据

    def test_pass_scenario_follow_up(self):
        # 全部通过的一单被追问时，不能凭空编问题
        self.run_sample("s3_all_pass.json")                                  # 全通过样例
        data = self.say("我要交什么材料")                                       # 追问材料
        self.assertIn("没有需要补的材料", data["reply"])                         # 如实说不用补


if __name__ == "__main__":  # 支持直接运行
    unittest.main(verbosity=2)  # 详细输出
