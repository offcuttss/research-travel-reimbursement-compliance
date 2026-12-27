/* 科研差旅报销与合规审核系统 — 功能原型
 * 四个 Agent 功能页与端到端预检均通过后端调用真实代码计算。
 */

/* ---------- 角色与权限分级 ---------- */
const ROLES = {
  applicant: { name: "申请人", cls: "role-applicant" },
  finance:   { name: "财务审核", cls: "role-finance" },
  admin:     { name: "系统管理员", cls: "role-admin" },
};

/* ---------- 功能/页面定义 ---------- */
const PAGES = [
  { id: "myClaims",  group: "申请通道", title: "我的申请", icon: "▤", roles: ["applicant"] },
  { id: "apply",     group: "申请通道", title: "提交报销申请", icon: "✎", roles: ["applicant"] },
  { id: "pipeline",  group: "合规预检", title: "端到端预检", icon: "▶", roles: ["finance", "admin"] },
  { id: "agent1",    group: "业务功能", title: "票据字段提取", num: 1, roles: ["finance", "admin"],
    io: ["票据结构化描述", "字段 + 缺项标记"] },
  { id: "agent2",    group: "业务功能", title: "制度版本匹配", num: 2, roles: ["finance", "admin"],
    io: ["费用发生日 + 制度库", "制度版本 + 条款编号"] },
  { id: "agent3",    group: "业务功能", title: "合规判定", num: 3, roles: ["finance", "admin"],
    io: ["字段 + 适用条款", "合规标记"] },
  { id: "agent4",    group: "业务功能", title: "补件提示", num: 4, roles: ["applicant", "finance", "admin"],
    io: ["合规标记", "补件清单"] },
  { id: "dashboard", group: "审核工作台", title: "审核工作台", icon: "▦", roles: ["finance", "admin"] },
  { id: "access",    group: "系统管理", title: "权限管理", icon: "⚙", roles: ["admin"] },
];

/* ---------- 示例报销单（演示数据） ---------- */
const CLAIMS = [
  { id: "BX-2024-001", applicant: "张同学", trip: "外地学术调研", date: "2023-06-15", amount: "¥720.00", status: "待补件", cls: "tag-amber" },
  { id: "BX-2024-002", applicant: "李同学", trip: "国际会议", date: "2023-12-31", amount: "¥550.00", status: "待审核", cls: "tag-blue" },
  { id: "BX-2024-003", applicant: "王同学", trip: "实验室交流", date: "2024-03-08", amount: "¥380.00", status: "待审核", cls: "tag-blue" },
  { id: "BX-2024-004", applicant: "张同学", trip: "暑期实践", date: "2024-05-20", amount: "¥1,260.00", status: "已通过", cls: "tag-green" },
];

/* ---------- 状态 ---------- */
let state = { user: "", role: "applicant", page: "myClaims", samples: null };
const defaultPageFor = (role) => (role === "applicant" ? "myClaims" : "pipeline");

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const pretty = (o) => esc(JSON.stringify(o, null, 2));

function toast(msg, kind) {
  const el = document.createElement("div");
  el.className = "toast show" + (kind === "err" ? " toast-err" : "");
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => { el.classList.remove("show"); setTimeout(() => el.remove(), 250); }, 2800);
}

async function api(path, body) {
  const r = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json();
  if (!data.ok) throw new Error(data.error || "请求失败");
  return data.result;
}

function visiblePages() { return PAGES.filter((p) => p.roles.includes(state.role)); }

/* ---------- 登录 / 退出 ---------- */
$("loginForm").addEventListener("submit", (e) => {
  e.preventDefault();
  state.user = $("username").value.trim() || "demo";
  state.role = $("roleSelect").value;
  state.page = defaultPageFor(state.role);
  $("loginView").classList.add("hidden");
  $("appView").classList.remove("hidden");
  renderApp();
  ensureSamples();
});
$("logoutBtn").addEventListener("click", () => {
  $("appView").classList.add("hidden");
  $("loginView").classList.remove("hidden");
});
$("quickRole").addEventListener("change", (e) => {
  state.role = e.target.value;
  if (!visiblePages().some((p) => p.id === state.page)) state.page = defaultPageFor(state.role);
  renderApp();
  toast("已切换为「" + ROLES[state.role].name + "」权限");
});

async function ensureSamples() {
  if (state.samples) return;
  try { state.samples = await api("/api/samples"); }
  catch (e) { toast("后端未启动，无法运行真实功能：" + e.message, "err"); }
}

/* ---------- 渲染 ---------- */
function renderApp() {
  const role = ROLES[state.role];
  $("sideUser").innerHTML = `当前用户：<b>${esc(state.user)}</b> · ${role.name}`;
  $("roleBadge").className = "role-badge " + role.cls;
  $("roleBadge").textContent = role.name;
  $("quickRole").innerHTML = Object.entries(ROLES)
    .map(([k, v]) => `<option value="${k}" ${k === state.role ? "selected" : ""}>${v.name}</option>`).join("");

  const pages = visiblePages();
  const seen = [];
  $("sideNav").innerHTML = pages.map((p) => {
    let html = "";
    if (!seen.includes(p.group)) { seen.push(p.group); html += `<div class="nav-group">${p.group}</div>`; }
    const badge = p.num ? `<span class="nav-num">${p.num}</span>` : `<span class="nav-num">${p.icon}</span>`;
    return html + `<button class="nav-item ${p.id === state.page ? "active" : ""}" data-page="${p.id}">
      ${badge}<span>${p.title}</span></button>`;
  }).join("");
  $("sideNav").querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => { state.page = btn.dataset.page; renderApp(); });
  });

  const cur = pages.find((p) => p.id === state.page) || pages[0];
  $("pageTitle").textContent = cur.title;
  $("content").innerHTML = renderContent(cur);
  bindContent();
}

function renderContent(page) {
  switch (page.id) {
    case "myClaims":  return renderClaimList("我的申请", "仅显示本人提交的报销单及其审核状态。", CLAIMS.filter((c) => c.applicant === state.user));
    case "dashboard": return renderClaimList("审核工作台", "全部报销单，用于审核与合规处理。", CLAIMS);
    case "apply":     return renderApply();
    case "pipeline":  return renderPipeline();
    case "agent1":    return renderAgent1();
    case "agent2":    return renderAgent2();
    case "agent3":    return renderAgent3();
    case "agent4":    return renderAgent4();
    case "access":    return renderAccess();
    default:          return "";
  }
}

function renderClaimList(title, sub, claims) {
  const rows = claims.map((c) => `<tr>
    <td>${c.id}</td><td>${c.applicant}</td><td>${c.trip}</td>
    <td>${c.date}</td><td>${c.amount}</td>
    <td><span class="tag ${c.cls}">${c.status}</span></td>
  </tr>`).join("");
  return `
    <div class="stat-row">
      <div class="stat t-blue"><div class="stat-num">${claims.length}</div><div class="stat-label">报销单总数</div></div>
      <div class="stat t-amber"><div class="stat-num">${claims.filter(c => c.status === "待补件").length}</div><div class="stat-label">待补件</div></div>
      <div class="stat t-blue"><div class="stat-num">${claims.filter(c => c.status === "待审核").length}</div><div class="stat-label">待审核</div></div>
      <div class="stat t-green"><div class="stat-num">${claims.filter(c => c.status === "已通过").length}</div><div class="stat-label">已通过</div></div>
    </div>
    <div class="card"><h2>${title}</h2><p class="card-sub">${sub}</p>
      <table><thead><tr><th>单据编号</th><th>申请人</th><th>事由</th><th>费用发生日</th><th>金额</th><th>状态</th></tr></thead>
      <tbody>${rows}</tbody></table></div>`;
}

function renderApply() {
  return `<div class="card"><h2>提交差旅报销申请</h2>
    <p class="card-sub">填写出差与票据信息，提交后生成报销单并进入待审核列表。</p>
    <form id="applyForm" class="apply-form"><div class="form-grid">
      <label class="field"><span>出差事由</span><input name="trip" type="text" placeholder="如：外地学术调研" required /></label>
      <label class="field"><span>费用发生日</span><input name="date" type="date" required /></label>
      <label class="field"><span>票据类别</span><select name="category"><option>交通</option><option>住宿</option><option>餐饮</option><option>其他</option></select></label>
      <label class="field"><span>金额（元）</span><input name="amount" type="number" min="0" step="0.01" placeholder="0.00" required /></label>
      <label class="field"><span>发票抬头</span><input name="header" type="text" placeholder="请输入抬头" required /></label>
      <label class="field"><span>出差起止日期</span><input name="range" type="text" placeholder="如：2023-06-14 至 2023-06-16" /></label>
    </div>
    <label class="field" style="margin-top:14px"><span>票据说明</span><textarea name="desc" rows="3" placeholder="补充票据或出差情况说明"></textarea></label>
    <div class="agent-actions"><button class="btn btn-primary" type="submit">提交申请</button><button class="btn btn-secondary" type="reset">重置</button></div>
    </form></div>`;
}

/* ---------- 端到端预检 ---------- */
function renderPipeline() {
  const cases = [
    { label: "酒店超标+缺抬头（跨版本）", expense_date: "2023-06-15", submission_date: "2024-01-10",
      receipt_description: { date: "2023-06-15", amount: "720.00 CNY", category: "hotel", nights: 1, header: "(blank)" } },
    { label: "550元酒店卡在版本边界", expense_date: "2023-12-31", submission_date: "2024-01-10",
      receipt_description: { date: "2023-12-31", amount: "550.00 CNY", category: "hotel", nights: 1, header: "Example University" } },
    { label: "V2024 出租车合规", expense_date: "2024-06-10", submission_date: "2024-06-15",
      trip_period: { start: "2024-06-08", end: "2024-06-12" },
      receipt_description: { date: "2024-06-10", amount: "35.00 CNY", category: "taxi", header: "Example University" } },
    { label: "制度空档期（2021年）", expense_date: "2021-06-01", submission_date: "2024-01-10",
      receipt_description: { date: "2021-06-01", amount: "300.00 CNY", category: "hotel", nights: 1, header: "Example University" } },
  ];
  return `<div class="card"><h2>端到端合规预检</h2>
    <p class="card-sub">输入一张票据，真实调用编排调度器与四个 Agent，完整跑出提取、选版、判定、补件清单与审计记录。</p>
    <div class="form-grid">
      <label class="field"><span>预置案例</span><select id="plCase">${cases.map((c, i) => `<option value="${i}">${c.label}</option>`).join("")}</select></label>
      <label class="field"><span>票据编号</span><input id="plReceipt" type="text" value="RCP-20230615-089" /></label>
      <label class="field"><span>费用发生日（选版依据）</span><input id="plExpense" type="date" value="2023-06-15" /></label>
      <label class="field"><span>提交日（不参与选版）</span><input id="plSubmit" type="date" value="2024-01-10" /></label>
    </div>
    <label class="field" style="margin-top:14px"><span>票据结构化描述（JSON 或文本）</span>
      <textarea id="plDesc" rows="3">${esc(JSON.stringify(cases[0].receipt_description))}</textarea></label>
    <div class="agent-actions"><button class="btn btn-primary" id="plRun" type="button">运行完整预检</button></div>
    <div id="plOut" class="result-area"></div>
    </div>`;
}

/* ---------- Agent 1 票据字段提取 ---------- */
function renderAgent1() {
  const samples = [
    { label: "酒店 720 元（缺抬头）", desc: { date: "2023-06-15", amount: "720.00 CNY", category: "hotel", nights: 1, header: "(blank)" } },
    { label: "酒店 550 元（字段齐全）", desc: "Structured receipt description: date=2023-12-31, amount=550.00 CNY, category=hotel, nights=1, header=Example University" },
    { label: "中文铁路电子发票", desc: "电子发票（铁路）｜费用发生日期：2026年3月12日｜金额：¥553.00｜类别：高铁票｜抬头：上海杉达学院" },
  ];
  return `<div class="card"><div class="agent-head"><div><h2>票据字段提取</h2><p class="card-sub">从票据描述中抽取字段并标出缺项，不做合规判断、不触发支付。</p></div></div>
    <div class="io-bar"><span>输入：</span><code>票据结构化描述</code><span class="io-arrow">→</span><span>输出：</span><code>字段 + 缺项标记</code></div>
    <label class="field"><span>预置样例</span><select id="a1Sample">${samples.map((c, i) => `<option value="${i}">${c.label}</option>`).join("")}</select></label>
    <label class="field" style="margin-top:12px"><span>票据描述</span><textarea id="a1Desc" rows="3">${esc(JSON.stringify(samples[0].desc))}</textarea></label>
    <div class="agent-actions"><button class="btn btn-primary" id="a1Run" type="button">运行字段提取</button></div>
    <div id="a1Out" class="result-area"></div></div>`;
}

/* ---------- Agent 2 制度版本匹配 ---------- */
function renderAgent2() {
  return `<div class="card"><div class="agent-head"><div><h2>制度版本匹配</h2><p class="card-sub">只按费用发生日选制度版本并列出条款，提交日不参与选版。</p></div></div>
    <div class="io-bar"><span>输入：</span><code>费用发生日 + 制度库</code><span class="io-arrow">→</span><span>输出：</span><code>制度版本 + 条款编号</code></div>
    <div class="form-grid">
      <label class="field"><span>费用发生日</span><input id="a2Date" type="date" value="2023-12-31" /></label>
      <label class="field"><span>提交日（仅对照，不参与选版）</span><input id="a2Submit" type="date" value="2024-01-10" /></label>
    </div>
    <div class="ver-hint">制度库：V2023（2022-01-01 ~ 2023-12-31，住宿上限 500/晚）、V2024（2024-01-01 起长期有效，住宿上限 600/晚，出租车可报）</div>
    <div class="agent-actions"><button class="btn btn-primary" id="a2Run" type="button">运行版本匹配</button></div>
    <div id="a2Out" class="result-area"></div></div>`;
}

/* ---------- Agent 3 合规判定 ---------- */
function renderAgent3() {
  return `<div class="card"><div class="agent-head"><div><h2>合规判定</h2><p class="card-sub">按提取字段与适用条款给出合规标记，只标记、不批准付款。</p></div></div>
    <div class="io-bar"><span>输入：</span><code>字段 + 适用条款</code><span class="io-arrow">→</span><span>输出：</span><code>合规标记</code></div>
    <label class="field"><span>预置样例</span><select id="a3Sample"><option value="">加载中…</option></select></label>
    <div class="agent-actions"><button class="btn btn-primary" id="a3Run" type="button">运行合规判定</button></div>
    <div id="a3Out" class="result-area"></div></div>`;
}

/* ---------- Agent 4 补件提示 ---------- */
function renderAgent4() {
  return `<div class="card"><div class="agent-head"><div><h2>补件提示</h2><p class="card-sub">把合规标记整理成申请人看得懂的补件清单，一次说全、不含黑话、只提示不付款。</p></div></div>
    <div class="io-bar"><span>输入：</span><code>合规标记</code><span class="io-arrow">→</span><span>输出：</span><code>补件清单</code></div>
    <label class="field"><span>预置样例</span><select id="a4Sample"><option value="">加载中…</option></select></label>
    <div class="agent-actions"><button class="btn btn-primary" id="a4Run" type="button">生成补件清单</button></div>
    <div id="a4Out" class="result-area"></div></div>`;
}

/* ---------- 权限管理 ---------- */
function renderAccess() {
  const fnIds = ["myClaims", "apply", "pipeline", "agent1", "agent2", "agent3", "agent4", "dashboard", "access"];
  const fnMap = Object.fromEntries(PAGES.map((p) => [p.id, p.title]));
  const head = Object.entries(ROLES).map(([k, v]) => `<th>${v.name}</th>`).join("");
  const rows = fnIds.map((id) => {
    const cells = Object.keys(ROLES).map((rk) => {
      const ok = PAGES.find((p) => p.id === id).roles.includes(rk);
      return `<td><span class="${ok ? "yes" : "no"}">${ok ? "✓" : "—"}</span></td>`;
    }).join("");
    return `<tr><td>${fnMap[id]}</td>${cells}</tr>`;
  }).join("");
  return `<div class="card"><h2>角色权限矩阵</h2><p class="card-sub">不同角色仅可见并行使对应功能。</p>
      <table class="matrix"><thead><tr><th>功能</th>${head}</tr></thead><tbody>${rows}</tbody></table></div>
    <div class="card"><h2>角色说明</h2><table><thead><tr><th>角色</th><th>可访问功能</th></tr></thead><tbody>
      <tr><td>申请人</td><td>我的申请、提交报销申请、补件提示</td></tr>
      <tr><td>财务审核</td><td>端到端预检、票据字段提取、制度版本匹配、合规判定、补件提示、审核工作台</td></tr>
      <tr><td>系统管理员</td><td>全部功能 + 权限管理</td></tr>
    </tbody></table></div>`;
}

/* ---------- 结果渲染辅助 ---------- */
const DECISION_LABEL = {
  needs_supplement: "需补件", pass_precheck_hint_only: "预检通过（仅提示）",
  pending_finance_version: "待财务确认版本", pending_manual_review: "待人工核",
  fallback_standard_checklist: "回退标准清单",
};
const badge = (dec) => `<span class="decision ${dec && dec.includes("needs") ? "dec-amber" : dec && dec.includes("pending") ? "dec-blue" : "dec-green"}">${DECISION_LABEL[dec] || esc(dec)}</span>`;

function markRow(m) {
  return `<tr><td>${esc(m.mark_id)}</td><td>${esc(m.item)}</td><td>${esc(m.verdict)}</td>
    <td>${esc(m.clause || m.rule_ref || "")}</td><td>${m.amount != null ? "¥" + m.amount : ""}</td>
    <td>${m.limit != null ? "¥" + m.limit : ""}</td><td>${esc(m.detail)}</td></tr>`;
}

function renderDraft(draft) {
  const head = draft.header || {};
  const sum = draft.summary || {};
  let html = `<div class="draft-head">
      <div><b>${esc(head.title || "补件清单")}</b> · 申请人 ${esc(head.applicant || "")} · ${esc(head.travel_period || "")}</div>
      <div class="draft-ver">${esc(head.rule_version || "")}</div></div>`;
  if (sum.line) html += `<div class="draft-summary">${esc(sum.line)}</div>`;
  if (draft.mode === "fallback") html += `<div class="draft-fallback">已回退标准清单：${esc(draft.fallback_reason || "")}</div>`;
  (draft.blocks || []).forEach((b) => {
    html += `<div class="draft-block"><div class="draft-block-title">${esc(b.title || ("第 " + b.ticket_no + " 张票"))}</div>`;
    (b.items || []).forEach((it) => {
      html += `<div class="draft-item"><div class="draft-item-name">${esc(it.headline || it.name)}</div>`;
      if (it.why) html += `<div class="draft-item-why">${esc(it.why)}</div>`;
      if (it.note_plain) html += `<div class="draft-item-note">说明：${esc(it.note_plain)}</div>`;
      if ((it.asks || []).length) {
        html += `<ul class="draft-asks">${it.asks.map(a => `<li>${esc(a.text)}</li>`).join("")}</ul>`;
      }
      if (it.rule_ref) html += `<div class="draft-rule">依据：${esc(it.rule_ref)}</div>`;
      html += `</div>`;
    });
    html += `</div>`;
  });
  if (draft.closing) html += `<div class="draft-closing">${esc(draft.closing)}</div>`;
  const sc = draft.self_check;
  if (sc) html += `<div class="draft-check">自检：覆盖率 ${esc(sc.coverage != null ? sc.coverage : "—")} · 黑话 ${esc(sc.jargon_count != null ? sc.jargon_count : "—")}</div>`;
  return html;
}

function renderStep(s) {
  const out = s.output_data || {};
  let body = "";
  if (s.agent_id.includes("field_extractor")) {
    const f = out.fields || {};
    body = `<table class="mini-table"><tbody>
      ${Object.entries(f).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join("")}
      <tr><td>缺项标记</td><td>${esc((out.missing_fields || []).join("、") || "无")}</td></tr></tbody></table>`;
  } else if (s.agent_id.includes("policy_matcher")) {
    body = `<div>制度版本：<b>${esc(out.policy_version_key || "无（待财务确认）")}</b> · 选版依据：${esc(out.selection_basis || "")}</div>
      <div class="rule-line">条款：${esc((out.clause_ids || []).join("、") || "无")}</div>`;
  } else if (s.agent_id.includes("compliance_judge")) {
    const marks = out.compliance_marks || [];
    body = marks.length ? `<table class="mini-table"><thead><tr><th>编号</th><th>项目</th><th>结论</th><th>条款</th><th>金额</th><th>上限</th><th>说明</th></tr></thead><tbody>${marks.map(markRow).join("")}</tbody></table>`
      : `<div>无合规标记（全部通过）</div>`;
  } else if (s.agent_id.includes("supplement_hint")) {
    const items = out.items || [];
    body = items.length ? `<ol class="hint-list">${items.map(t => `<li>${esc(t)}</li>`).join("")}</ol>` : `<div>无需补件</div>`;
    if (out.mode === "fallback") body += `<div class="draft-fallback">回退原因：${esc(out.fallback_reason)}</div>`;
  } else {
    body = `<pre class="json-view">${pretty(out)}</pre>`;
  }
  return `<div class="step-card"><div class="step-head"><span class="step-num">${s.order}</span><b>${esc(s.agent_id)}</b>${badge(s.decision)}<span class="step-ms">${s.duration_ms} ms</span></div>
    ${body}<div class="rule-line">命中规则：${esc((s.hit_rules || []).join("、") || "无")}</div></div>`;
}

/* ---------- 事件绑定 ---------- */
async function bindContent() {
  const f = $("applyForm");
  if (f) f.addEventListener("submit", (e) => {
    e.preventDefault();
    const fd = new FormData(f);
    const id = "BX-2024-" + String(CLAIMS.length + 1).padStart(3, "0");
    CLAIMS.unshift({ id, applicant: state.user, trip: fd.get("trip").trim(),
      date: fd.get("date"), amount: "¥" + Number(fd.get("amount")).toFixed(2), status: "待审核", cls: "tag-blue" });
    state.page = "myClaims"; renderApp();
    toast(`申请 ${id} 已提交，可在「我的申请」查看状态`);
  });

  // 端到端预检
  const plCase = $("plCase");
  if (plCase) {
    const cases = [
      { expense_date: "2023-06-15", submission_date: "2024-01-10", receipt_id: "RCP-20230615-089",
        receipt_description: { date: "2023-06-15", amount: "720.00 CNY", category: "hotel", nights: 1, header: "(blank)" } },
      { expense_date: "2023-12-31", submission_date: "2024-01-10", receipt_id: "RCP-20231231-102",
        receipt_description: { date: "2023-12-31", amount: "550.00 CNY", category: "hotel", nights: 1, header: "Example University" } },
      { expense_date: "2024-06-10", submission_date: "2024-06-15", receipt_id: "RCP-20240610-017",
        trip_period: { start: "2024-06-08", end: "2024-06-12" },
        receipt_description: { date: "2024-06-10", amount: "35.00 CNY", category: "taxi", header: "Example University" } },
      { expense_date: "2021-06-01", submission_date: "2024-01-10", receipt_id: "RCP-20210601-002",
        receipt_description: { date: "2021-06-01", amount: "300.00 CNY", category: "hotel", nights: 1, header: "Example University" } },
    ];
    plCase.addEventListener("change", () => {
      const c = cases[Number(plCase.value)];
      $("plExpense").value = c.expense_date; $("plSubmit").value = c.submission_date;
      $("plReceipt").value = c.receipt_id; $("plDesc").value = JSON.stringify(c.receipt_description);
    });
    $("plRun").addEventListener("click", async () => {
      const out = $("plOut"); out.innerHTML = `<div class="loading">正在真实调用编排调度器与四个 Agent…</div>`;
      try {
        const c = cases[Number(plCase.value)];
        let desc;
        try { desc = JSON.parse($("plDesc").value); } catch (_) { desc = $("plDesc").value; }
        const body = { receipt_id: $("plReceipt").value, expense_date: $("plExpense").value,
          submission_date: $("plSubmit").value, receipt_description: desc };
        if (c.trip_period) body.trip_period = c.trip_period;
        const r = await api("/api/pipeline", body);
        let html = `<div class="result-banner">制度版本：<b>${esc(r.policy_version_key || "无（待财务确认）")}</b>
          · 选版依据：${esc(r.policy_version_selection_basis)} · 耗时 ${r.elapsed_ms} ms</div>`;
        html += r.steps.map(renderStep).join("");
        const last = r.steps[r.steps.length - 1] || {};
        if (last.output_data && last.output_data.draft) {
          html += `<div class="card sub-card"><h3>给申请人的补件清单</h3>${renderDraft(last.output_data.draft)}</div>`;
        }
        html += `<details class="audit-box"><summary>审计记录（${r.audit.length} 条，可按 agent / 规则 / 版本倒查）</summary>
          <pre class="json-view">${pretty(r.audit.map(a => ({ agent_id: a.agent_id, decision: a.decision,
            policy_version_key: a.policy_version_key, hit_rules: a.hit_rules })))}</pre></details>`;
        out.innerHTML = html;
      } catch (err) { out.innerHTML = `<div class="draft-fallback">运行失败：${esc(err.message)}</div>`; }
    });
  }

  // Agent 1
  if ($("a1Run")) {
    const samples = [
      { date: "2023-06-15", amount: "720.00 CNY", category: "hotel", nights: 1, header: "(blank)" },
      "Structured receipt description: date=2023-12-31, amount=550.00 CNY, category=hotel, nights=1, header=Example University",
      "电子发票（铁路）｜费用发生日期：2026年3月12日｜金额：¥553.00｜类别：高铁票｜抬头：上海杉达学院",
    ];
    $("a1Sample").addEventListener("change", () => {
      const s = samples[Number($("a1Sample").value)];
      $("a1Desc").value = typeof s === "string" ? s : JSON.stringify(s);
    });
    $("a1Run").addEventListener("click", async () => {
      const out = $("a1Out"); out.innerHTML = `<div class="loading">运行中…</div>`;
      try {
        const raw = $("a1Desc").value;
        let desc; try { desc = JSON.parse(raw); } catch (_) { desc = raw; }
        const r = await api("/api/agent1", { receipt_description: desc });
        const f = r.fields || {};
        out.innerHTML = `<div class="result-banner">缺项标记：<b>${esc((r.missing_fields || []).join("、") || "无")}</b></div>
          <table class="mini-table"><thead><tr><th>字段</th><th>提取值</th></tr></thead><tbody>
          ${Object.entries(f).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v)}</td></tr>`).join("")}</tbody></table>
          <div class="rule-line">命中规则：${esc((r.hit_rules || []).join("、"))}</div>`;
      } catch (err) { out.innerHTML = `<div class="draft-fallback">运行失败：${esc(err.message)}</div>`; }
    });
  }

  // Agent 2
  if ($("a2Run")) {
    $("a2Run").addEventListener("click", async () => {
      const out = $("a2Out"); out.innerHTML = `<div class="loading">运行中…</div>`;
      try {
        const r = await api("/api/agent2", { expense_date: $("a2Date").value });
        const o = r.output || {};
        out.innerHTML = `<div class="result-banner">制度版本：<b>${esc(o.policy_version_key || "无（待财务确认版本）")}</b>
          · 选版依据：${esc(o.selection_basis || "expense_date")}</div>
          <div class="rule-line">决策：${badge(r.decision)} · 提交日不参与选版</div>
          <div class="rule-line">适用条款：${esc((o.clause_ids || []).join("、") || "无")}</div>
          <div class="rule-line">命中规则：${esc((r.hit_rules || []).join("、"))}</div>`;
      } catch (err) { out.innerHTML = `<div class="draft-fallback">运行失败：${esc(err.message)}</div>`; }
    });
  }

  // 加载 agent3 / agent4 样例下拉
  await ensureSamples();
  if ($("a3Sample") && state.samples) {
    const sel = $("a3Sample");
    const keys = Object.keys(state.samples.agent3 || {});
    sel.innerHTML = keys.map((k, i) => `<option value="${esc(k)}">${esc(state.samples.agent3[k].case || k)}</option>`).join("");
    $("a3Run").addEventListener("click", async () => {
      const out = $("a3Out"); out.innerHTML = `<div class="loading">运行中…</div>`;
      try {
        const s = state.samples.agent3[sel.value];
        const r = await api("/api/agent3", {
          fields: s.extracted_fields, clause_ids: s.clause_ids,
          policy_version_key: s.policy_version_key, expense_date: s.expense_date, receipt_id: s.receipt_id,
        });
        const marks = r.compliance_marks || [];
        out.innerHTML = `<div class="result-banner">决策：${badge(r.decision)} · 合规标记 ${marks.length} 条</div>
          ${marks.length ? `<table class="mini-table"><thead><tr><th>编号</th><th>项目</th><th>结论</th><th>条款</th><th>金额</th><th>上限</th><th>说明</th></tr></thead><tbody>${marks.map(markRow).join("")}</tbody></table>` : "<div>全部通过，无合规标记</div>"}
          <div class="rule-line">命中规则：${esc((r.hit_rules || []).join("、"))}</div>`;
      } catch (err) { out.innerHTML = `<div class="draft-fallback">运行失败：${esc(err.message)}</div>`; }
    });
  }
  if ($("a4Sample") && state.samples) {
    const sel = $("a4Sample");
    const keys = Object.keys(state.samples.agent4 || {});
    sel.innerHTML = keys.map((k) => `<option value="${esc(k)}">${esc(k)}</option>`).join("");
    $("a4Run").addEventListener("click", async () => {
      const out = $("a4Out"); out.innerHTML = `<div class="loading">生成中…</div>`;
      try {
        const payload = state.samples.agent4[sel.value];
        const draft = await api("/api/agent4", payload);
        out.innerHTML = renderDraft(draft);
      } catch (err) { out.innerHTML = `<div class="draft-fallback">运行失败：${esc(err.message)}</div>`; }
    });
    // 进入补件页即自动跑第一个样例，直接看到效果
    if (state.page === "agent4") $("a4Run").click();
  }
}
