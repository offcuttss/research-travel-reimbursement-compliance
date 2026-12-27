# -*- coding: utf-8 -*-
"""科研差旅报销与合规审核系统 — 本地后端服务。

直接加载并调用仓库里真实的底座 skills/ 与四个组员 agents/ 代码，
把网页的输入交给真实逻辑计算，返回真实结果（不是静态假数据）。

启动：python web/server.py  （默认 http://127.0.0.1:8765）
"""
from __future__ import annotations

import importlib.util
import json
import mimetypes
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SKILLS = ROOT / "skills"
AGENTS = {
    1: ROOT / "agents/agent1_field_extractor",
    2: ROOT / "agents/agent2_policy_matcher",
    3: ROOT / "agents/agent3_compliance_judge",
    4: ROOT / "agents/agent4_supplement_hint",
}
DATA = ROOT / "data"

# 让各 agent 目录与 skills 目录可被内部 import 找到
for p in [str(SKILLS)] + [str(x) for x in AGENTS.values()]:
    if p not in sys.path:
        sys.path.insert(0, p)


def load_module(unique_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(unique_name, str(file_path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = mod
    spec.loader.exec_module(mod)
    return mod


# 真实模块
common = load_module("wb_common", SKILLS / "common.py")
orchestrator = load_module("wb_orchestrator", SKILLS / "orchestrator.py")
audit_logger = load_module("wb_audit_logger", SKILLS / "audit_logger.py")
contract_validator = load_module("wb_contract_validator", SKILLS / "contract_validator.py")

A1 = load_module("wb_a1_agent", AGENTS[1] / "agent.py")
A1_SKILL = load_module("wb_Agent1", AGENTS[1] / "Agent1.py")
A2 = load_module("wb_a2_agent", AGENTS[2] / "agent.py")
A2_SKILL = load_module("wb_policy_matcher", AGENTS[2] / "policy_matcher.py")
A3 = load_module("wb_a3_agent", AGENTS[3] / "agent.py")
A3_JUDGE = load_module("wb_compliance_judge", AGENTS[3] / "compliance_judge.py")
A4 = load_module("wb_a4_agent", AGENTS[4] / "agent.py")
A4_AGENT = load_module("wb_supplement_agent", AGENTS[4] / "supplement_agent.py")

ORCH = orchestrator.OrchestratorSkill()
AUDIT = audit_logger.AuditLoggerSkill()

POLICY_LIB = json.loads((DATA / "policies.json").read_text(encoding="utf-8"))
POLICY_VERSIONS = POLICY_LIB["versions"]
AGENT_ID = common.AgentId


def dispatch(step, carry):
    """按底座统一入口把每一步派给对应真实 agent。"""
    aid = getattr(step.agent_id, "value", step.agent_id)
    return {
        AGENT_ID.FIELD_EXTRACTOR.value: A1.run,
        AGENT_ID.POLICY_MATCHER.value: A2.run,
        AGENT_ID.COMPLIANCE_JUDGE.value: A3.run,
        AGENT_ID.SUPPLEMENT_HINT.value: A4.run,
    }[aid](step, carry)


def run_pipeline(body: dict) -> dict:
    """端到端：真实编排调度器 + 四个真实 agent + 审计日志。"""
    t0 = time.perf_counter()
    expense_date = body.get("expense_date", "")
    submission_date = body.get("submission_date", "")
    desc = body.get("receipt_description") or {}
    if isinstance(desc, str):
        desc = {"description": desc}
    task = common.Task(
        task_id=body.get("task_id") or "TASK-DEMO-001",
        receipt_id=body.get("receipt_id") or "RCP-DEMO-001",
        receipt_description=desc,
        expense_date=expense_date,
        submission_date=submission_date,
        policy_versions=POLICY_VERSIONS,
    )
    extra = {}
    if body.get("trip_period"):
        extra["trip_period"] = body["trip_period"]

    def runner(step, carry):
        for k, v in extra.items():
            carry.setdefault(k, v)
        return dispatch(step, carry)

    trace = ORCH.run(task, runner)
    audit = AUDIT.build(trace)
    return {
        "task_id": trace.task_id,
        "receipt_id": trace.receipt_id,
        "expense_date": trace.expense_date,
        "submission_date": trace.submission_date,
        "policy_version_key": trace.policy_version_key,
        "policy_version_selection_basis": trace.policy_version_selection_basis,
        "steps": [
            {
                "order": s.order,
                "agent_id": s.agent_id.value if hasattr(s.agent_id, "value") else str(s.agent_id),
                "decision": s.decision.value if hasattr(s.decision, "value") else str(s.decision),
                "input_data": s.input_data,
                "output_data": s.output_data,
                "hit_rules": s.hit_rules,
                "duration_ms": s.duration_ms,
            }
            for s in trace.steps
        ],
        "audit": audit.to_dicts(),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


def run_agent1(body: dict) -> dict:
    desc = body.get("receipt_description", "")
    if isinstance(desc, str):
        try:
            desc = json.loads(desc)
        except Exception:
            pass
    return A1_SKILL.extract_receipt_fields(desc)


def run_agent2(body: dict) -> dict:
    expense_date = body.get("expense_date", "")
    carry = {"expense_date": expense_date, "policy_library": POLICY_LIB}
    return A2_SKILL.PolicyMatcherAgent().match(carry)


def run_agent3(body: dict) -> dict:
    return A3_JUDGE.ComplianceJudgeAgent().run(
        fields=body.get("fields") or {},
        clause_ids=body.get("clause_ids") or [],
        policy_version_key=body.get("policy_version_key"),
        policy_versions=POLICY_VERSIONS,
        trip_period=body.get("trip_period"),
        expense_date=body.get("expense_date"),
        receipt_id=body.get("receipt_id", ""),
    )


def run_agent4(body: dict) -> dict:
    """输入合规标记 payload，返回真实补件清单草稿。"""
    return A4_AGENT.run(body)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, data, ctype="application/json; charset=utf-8"):
        payload = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if not length:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/meta":
            self._send(200, {"ok": True, "result": {
                "policy_versions": POLICY_VERSIONS,
                "boundary_test_cases": POLICY_LIB.get("boundary_test_cases", []),
                "supplement_samples": sorted(p.name for p in (AGENTS[4] / "samples").glob("*.json")),
            }})
            return
        if path == "/api/samples":
            def load_dir(d):
                return {p.name: json.loads(p.read_text(encoding="utf-8"))
                        for p in sorted(d.glob("*.json"))}
            self._send(200, {"ok": True, "result": {
                "receipts": json.loads((DATA / "sample_receipts.json").read_text(encoding="utf-8"))["receipts"],
                "agent3": load_dir(AGENTS[3] / "samples"),
                "agent4": load_dir(AGENTS[4] / "samples"),
            }})
            return
        if path.startswith("/api/"):
            self._send(404, {"ok": False, "error": "unknown api"})
            return
        # 静态文件
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        fp = (HERE / rel).resolve()
        if not str(fp).startswith(str(HERE)) or not fp.is_file():
            self._send(404, {"error": "not found"})
            return
        ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        self._send(200, fp.read_bytes(), ctype)

    def do_POST(self):
        path = urlparse(self.path).path
        routes = {
            "/api/pipeline": run_pipeline,
            "/api/agent1": run_agent1,
            "/api/agent2": run_agent2,
            "/api/agent3": run_agent3,
            "/api/agent4": run_agent4,
        }
        fn = routes.get(path)
        if not fn:
            self._send(404, {"error": "unknown api"})
            return
        try:
            body = self._body()
            result = fn(body)
            self._send(200, {"ok": True, "result": result})
        except Exception as exc:  # noqa: BLE001
            self._send(200, {"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)})

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (self.log_date_time_string(), fmt % args))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print("Serving on http://127.0.0.1:%d" % port, flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
