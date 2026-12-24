# -*- coding: utf-8 -*-
# 命令行入口：组长按「顺序式」流水线串联时，直接用这个脚本跑第 4 个环节
# 用法：python run_agent_cli.py --in samples/s1_normal.json --out out/s1.json

import argparse  # 解析命令行参数
import json      # 读写 JSON
import os        # 计算同目录路径
import sys       # 修改模块搜索路径

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 保证能 import 到同目录的模块
import supplement_agent as agent                                # 导入 Agent 4 主流程


def main():
    # 组装命令行参数
    parser = argparse.ArgumentParser(description="Agent 4 补件提示：读合规标记，出补件清单")  # 帮助信息
    parser.add_argument("--in", dest="input_path", required=True, help="上游合规标记 JSON 文件")   # 输入文件
    parser.add_argument("--out", dest="output_path", default="", help="输出草稿 JSON 文件（不填就打印）")  # 输出文件
    args = parser.parse_args()                                             # 解析参数
    with open(args.input_path, "r", encoding="utf-8") as handle:           # 以 UTF-8 读输入
        payload = json.load(handle)                                        # 解析成 dict
    draft = agent.run(payload)                                             # 跑 Agent 4
    text = json.dumps(draft, ensure_ascii=False, indent=2)                  # 中文不转义，缩进两位方便人看
    if args.output_path:                                                   # 指定了输出文件
        folder = os.path.dirname(os.path.abspath(args.output_path))         # 取出目录
        if folder and not os.path.isdir(folder):                           # 目录不存在
            os.makedirs(folder)                                            # 自动创建
        with open(args.output_path, "w", encoding="utf-8") as handle:      # 以 UTF-8 写文件
            handle.write(text + "\n")                                       # 末尾补换行
        print("已写出：%s（模式：%s）" % (args.output_path, draft["mode"]))    # 提示成功
    else:                                                                  # 没指定文件
        print(text)                                                        # 直接打印到终端
    print("一句话结论：" + draft["summary"]["line"])                         # 顺带打印给申请人看的那句话
    return 0                                                               # 正常退出


if __name__ == "__main__":  # 只在本文件被直接运行时执行
    sys.exit(main())        # 用 main 的返回值作为退出码
