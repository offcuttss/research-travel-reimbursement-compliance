# -*- coding: utf-8 -*-
# 命令行入口：单独运行 Agent 2「制度版本匹配」，便于演示与验收
# 用法：
#   python run_agent_cli.py --expense-date 2023-12-31 --submission-date 2024-01-10
#   python run_agent_cli.py --comparison
#   python run_agent_cli.py --boundary-cases
#   python run_agent_cli.py --expense-date 2021-06-01        # 制度空档期降级演示

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import policy_matcher_skill as skill  # noqa: E402
from policy_matcher import PolicyMatcherAgent, load_default_policy_library  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Agent 2 制度版本匹配：按费用发生日选制度版本与条款")
    parser.add_argument("--expense-date", help="费用发生日 YYYY-MM-DD（唯一选版依据）")
    parser.add_argument(
        "--submission-date",
        help="提交日（仅用于演示：本 Agent 明确忽略，不参与选版）",
    )
    parser.add_argument("--library", help="制度库 JSON 路径（默认 data/policies.json）")
    parser.add_argument("--comparison", action="store_true", help="打印两版制度版本对照表")
    parser.add_argument("--boundary-cases", action="store_true", help="执行跨版本边界测试用例")
    args = parser.parse_args()

    library = (
        json.load(open(args.library, "r", encoding="utf-8"))
        if args.library
        else load_default_policy_library()
    )
    output = {}
    if args.comparison:
        output["version_comparison"] = skill.build_version_comparison_table(library)
    if args.boundary_cases:
        output["boundary_test_cases"] = skill.run_boundary_test_cases(library)
    if args.expense_date:
        output["match"] = PolicyMatcherAgent().match_by_date(args.expense_date, library)

    if not output:
        parser.print_help()
        return 0

    if args.submission_date:
        output["note"] = "submission_date 已忽略：制度版本只按费用发生日选择"

    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
