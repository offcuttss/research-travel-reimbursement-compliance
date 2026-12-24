# -*- coding: utf-8 -*-
# 补件提示智能体的本地服务：只用 Python 标准库，不装任何依赖
# 启动：python chat_server.py   然后打开 http://127.0.0.1:8130
# 路由：GET /（聊天页）  GET /api/samples（示例清单）  POST /api/chat（对话）

import json      # 读写 JSON
import os        # 拼静态文件路径
import sys       # 支持 python chat_server.py 直接运行
import webbrowser  # 启动后自动打开浏览器
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # 标准库 HTTP 服务

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # 让自己所在目录可被 import
import dialog_engine as engine                                   # 对话引擎

HOST = "127.0.0.1"                                               # 只监听本机，别人访问不到
PORT = 8130                                                      # 端口，被占用时可以改这里
UI_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chat_ui.html")  # 聊天页文件


class Handler(BaseHTTPRequestHandler):
    # 每个请求都走这里；只实现 GET 和 POST 两条
    server_version = "SupplementChat/1.0"                        # 版本串，方便排查

    def _send(self, code, body, content_type="application/json; charset=utf-8"):
        # 统一输出：先写状态码和头，再写内容
        data = body.encode("utf-8") if isinstance(body, str) else body  # 字符串转字节
        self.send_response(code)                                 # 状态码
        self.send_header("Content-Type", content_type)            # 内容类型
        self.send_header("Content-Length", str(len(data)))        # 长度，浏览器才知道什么时候读完
        self.send_header("Cache-Control", "no-store")             # 不要缓存，改了页面立刻生效
        self.end_headers()                                       # 头结束
        self.wfile.write(data)                                   # 写正文

    def _send_json(self, code, payload):
        # 输出 JSON
        self._send(code, json.dumps(payload, ensure_ascii=False))  # 中文不转义

    def do_GET(self):
        # GET：聊天页、示例清单、健康检查
        path = self.path.split("?")[0]                            # 去掉查询串
        if path in ("/", "/index.html"):                          # 首页
            if not os.path.isfile(UI_FILE):                        # 页面文件丢了
                self._send(500, "找不到 chat_ui.html", "text/plain; charset=utf-8")  # 明确报错
                return                                            # 结束
            with open(UI_FILE, "rb") as handle:                    # 以二进制读页面
                self._send(200, handle.read(), "text/html; charset=utf-8")  # 原样返回
            return                                                # 结束
        if path == "/api/samples":                                # 示例清单
            self._send_json(200, {"samples": engine.SAMPLES})      # 前端用它生成按钮
            return                                                # 结束
        if path == "/api/health":                                 # 健康检查
            self._send_json(200, {"ok": True})                    # 活着就回 ok
            return                                                # 结束
        self._send(404, "没有这个页面", "text/plain; charset=utf-8")  # 其它路径一律 404

    def do_POST(self):
        # POST：只有 /api/chat 一个接口
        path = self.path.split("?")[0]                            # 去掉查询串
        if path != "/api/chat":                                   # 不是对话接口
            self._send(404, "没有这个接口", "text/plain; charset=utf-8")  # 404
            return                                                # 结束
        length = int(self.headers.get("Content-Length") or 0)      # 取请求体长度
        raw = self.rfile.read(length) if length else b"{}"         # 读请求体
        try:                                                      # 解析可能失败
            payload = json.loads(raw.decode("utf-8"))             # 转成字典
        except ValueError:                                        # 前端传了坏 JSON
            self._send_json(400, {"reply": "请求格式不对，刷新页面重试。"})  # 告诉用户
            return                                                # 结束
        sid = str(payload.get("sid") or "default")                # 会话编号，前端生成
        try:                                                      # 引擎里也要防一手
            result = engine.handle(                              # 交给对话引擎
                sid,                                              # 会话编号
                action=str(payload.get("action") or "ask"),       # 动作：hello/sample/ask/explain_item/reset
                text=str(payload.get("text") or ""),              # 用户这句话
                file=str(payload.get("file") or ""),              # 示例文件名
                item_id=str(payload.get("item_id") or ""),        # 被点的那条清单项
            )
        except Exception as error:                                # 引擎异常不能让服务挂掉
            self._send_json(200, {"reply": "我这边处理出错了：%s\n换个说法或者刷新页面重试。" % error,
                                  "draft": None, "suggestions": ["重新来"]})
            return                                                # 结束
        self._send_json(200, result)                              # 正常返回

    def log_message(self, format, *args):
        # 精简日志：只留一行，不要打印整段请求头
        sys.stderr.write("[chat] %s\n" % (format % args))          # 写到标准错误


def main():
    # 启动服务
    quiet = "--no-browser" in sys.argv                             # 带这个参数就不自动开浏览器
    server = ThreadingHTTPServer((HOST, PORT), Handler)            # 多线程，浏览器并发请求不互相卡
    url = "http://%s:%d" % (HOST, PORT)                            # 页面地址
    print("补件提示智能体已启动：%s" % url)                          # 告诉用户
    print("按 Ctrl+C 停止。")                                      # 提示怎么停
    if not quiet:                                                  # 没要求静默才开浏览器
        try:                                                       # 自动开浏览器可能失败
            webbrowser.open(url)                                   # 打开聊天页
        except Exception:                                          # 打不开也不影响服务
            pass                                                   # 忽略
    try:                                                          # 阻塞在这里等请求
        server.serve_forever()                                    # 一直跑
    except KeyboardInterrupt:                                     # 用户按了 Ctrl+C
        print("\n已停止。")                                        # 提示
    finally:                                                      # 无论如何
        server.server_close()                                     # 关掉监听
    return 0                                                      # 正常退出


if __name__ == "__main__":  # 只在直接运行时启动
    sys.exit(main())        # 用返回值作为退出码
