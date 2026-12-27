/* 科研差旅报销与合规审核系统 — 功能原型
 * 四个 Agent 功能页与端到端预检均通过后端调用真实代码计算。
 */

/* ---------- 角色与权限分级 ---------- */
const ROLES = {
  applicant: { name: "申请人", cls: "role-applicant" },
  finance:   { name: "财务审核", cls: "role-finance" },
  admin:     { name: "系统管理员", cls: "role-admin" },
};

/* ---------- 单据状态（仅合规核定，不触发付款） ---------- */
const STATUS = {
  pending:   { label: "待审核", cls: "tag-blue",  auditable: true },
  supplement:{ label: "待补件", cls: "tag-amber", auditable: true },
  reviewed:  { label: "已核定", cls: "tag-green", auditable: false },
};
const PERM_KEY = "rtc_role_permissions_v1";

/* ---------- 功能/页面定义 ---------- */
const PAGES = [
  { id: "myClaims",  group: "申请通道", title: "我的申请", icon: "▤", roles: ["applicant"] },
  { id: "apply",     group: "申请通道", title: "提交报销申请", icon: "✎", roles: ["applicant"] },
  { id: "supplementChannel", group: "申请通道", title: "补件提示与提交", icon: "✚", roles: ["applicant"] },
  { id: "pipeline",  group: "合规预检", title: "端到端预检", icon: "▶", roles: ["finance", "admin"] },
  { id: "agent1",    group: "业务功能", title: "票据字段提取", num: 1, roles: ["finance", "admin"],
    io: ["票据结构化描述", "字段 + 缺项标记"] },
  { id: "agent2",    group: "业务功能", title: "制度版本匹配", num: 2, roles: ["finance", "admin"],
    io: ["费用发生日 + 制度库", "制度版本 + 条款编号"] },
  { id: "agent3",    group: "业务功能", title: "合规判定", num: 3, roles: ["finance", "admin"],
    io: ["字段 + 适用条款", "合规标记"] },
  { id: "agent4",    group: "业务功能", title: "补件提示", num: 4, roles: ["finance", "admin"],
    io: ["合规标记", "补件清单"] },
  { id: "dashboard", group: "审核工作台", title: "审核工作台", icon: "▦", roles: ["finance", "admin"] },
  { id: "access",    group: "系统管理", title: "权限管理", icon: "⚙", roles: ["admin"] },
];

/* ---------- 示例报销单（演示数据） ---------- */
const CLAIMS = [
  { id: "BX-2024-001", applicant: "张同学", trip: "外地学术调研", date: "2023-06-15", amount: "¥720.00", status: "supplement", reviews: [
      { by: "财务审核", at: "2024-01-11 09:30", decision: "supplement", version: "V2023", note: "退回补件：住宿 720 元超 V2023 上限 500/晚，且发票抬头缺失" }],
    supplement_hint: { version: "V2023", items: [
        "住宿费 720 元。把超过标准的部分改成自费，或者只填标准以内的金额；如果发票不好换，附一张说明，讲清楚这笔为什么贵（比如会议指定酒店）。",
        "发票抬头。补一张清楚的发票照片，金额、日期、抬头都要能看清。"],
      summary: "一共 1 张票、2 处要改好才能继续核定。", generated_at: "2024-01-11 09:30" },
    supplements: [],
    receipt_id: "RCP-20230615-089", submission_date: "2024-01-10",
    receipt_description: { date: "2023-06-15", amount: "720.00 CNY", category: "hotel", nights: 1, header: "(blank)" } },
  { id: "BX-2024-002", applicant: "李同学", trip: "国际会议", date: "2023-12-31", amount: "¥550.00", status: "pending", reviews: [], supplements: [],
    receipt_id: "RCP-20231231-102", submission_date: "2024-01-10",
    receipt_description: { date: "2023-12-31", amount: "550.00 CNY", category: "hotel", nights: 1, header: "Example University" } },
  { id: "BX-2024-003", applicant: "王同学", trip: "实验室交流", date: "2024-03-08", amount: "¥380.00", status: "pending", reviews: [], supplements: [],
    receipt_id: "RCP-20240308-031", submission_date: "2024-03-12",
    receipt_description: { date: "2024-03-08", amount: "380.00 CNY", category: "hotel", nights: 1, header: "Example University" } },
  { id: "BX-2024-004", applicant: "张同学", trip: "暑期实践", date: "2024-05-20", amount: "¥1,260.00", status: "reviewed", reviews: [
      { by: "财务审核", at: "2024-05-26 10:12", decision: "reviewed", version: "V2024", note: "铁路票据符合 V2024 标准，完成合规核定（不触发付款）" }],
    supplements: [],
    receipt_id: "RCP-20240520-054", submission_date: "2024-05-25",
    receipt_description: { date: "2024-05-20", amount: "1260.00 CNY", category: "rail", header: "Example University" } },
];

/* ---------- 权限配置（管理员可实时调整并持久化） ---------- */
const DEFAULT_ROLES = Object.fromEntries(PAGES.map((p) => [p.id, [...p.roles]]));
function loadPerms() {
  try {
    const saved = JSON.parse(localStorage.getItem(PERM_KEY) || "null");
    if (!saved) return;
    PAGES.forEach((p) => { if (Array.isArray(saved[p.id])) p.roles = saved[p.id]; });
    // 管理员始终保留权限管理入口，避免把自己锁在外面
    const access = PAGES.find((p) => p.id === "access");
    if (access && !access.roles.includes("admin")) access.roles.push("admin");
  } catch (_) { /* 忽略损坏的本地配置 */ }
}
function savePerms() {
  try { localStorage.setItem(PERM_KEY, JSON.stringify(Object.fromEntries(PAGES.map((p) => [p.id, p.roles])))); }
  catch (_) {}
}
function resetPerms() {
  PAGES.forEach((p) => { p.roles = [...DEFAULT_ROLES[p.id]]; });
  try { localStorage.removeItem(PERM_KEY); } catch (_) {}
}
loadPerms();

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
    case "myClaims":  return renderClaimList("我的申请", "仅显示本人提交的报销单及其审核状态；待补件的单据可进入补件通道提交补件。", CLAIMS.filter((c) => c.applicant === state.user), false, true);
    case "dashboard": return renderClaimList("审核工作台", "全部报销单，用于审核与合规处理。", CLAIMS, true, false);
    case "apply":     return renderApply();
    case "supplementChannel": return renderSupplementChannel();
    case "pipeline":  return renderPipeline();
    case "agent1":    return renderAgent1();
    case "agent2":    return renderAgent2();
    case "agent3":    return renderAgent3();
    case "agent4":    return renderAgent4();
    case "access":    return renderAccess();
    default:          return "";
  }
}

const statusCount = (claims, key) => claims.filter((c) => c.status === key).length;

function renderClaimList(title, sub, claims, auditable, applicantView) {
  const rows = claims.map((c) => {
    const st = STATUS[c.status] || STATUS.pending;
    const canAudit = auditable && st.auditable;
    const canSupplement = applicantView && c.status === "supplement";
    let action = "";
    if (canAudit) action = `<button class="btn btn-primary btn-sm" data-audit="${esc(c.id)}" type="button">审核</button>`;
    else if (canSupplement) action = `<button class="btn btn-secondary btn-sm" data-go-supplement="${esc(c.id)}" type="button">去补件</button>`;
    else action = `<span class="muted-cell">${st.label === "已核定" ? "已核定" : "—"}</span>`;
    return `<tr>
      <td>${c.id}</td><td>${c.applicant}</td><td>${c.trip}</td>
      <td>${c.date}</td><td>${c.amount}</td>
      <td><span class="tag ${st.cls}">${st.label}</span></td>
      ${(auditable || applicantView) ? `<td>${action}</td>` : ""}
    </tr>`;
  }).join("");
  const showAction = auditable || applicantView;
  return `
    <div class="stat-row">
      <div class="stat t-blue"><div class="stat-num">${claims.length}</div><div class="stat-label">报销单总数</div></div>
      <div class="stat t-amber"><div class="stat-num">${statusCount(claims, "supplement")}</div><div class="stat-label">待补件</div></div>
      <div class="stat t-blue"><div class="stat-num">${statusCount(claims, "pending")}</div><div class="stat-label">待审核</div></div>
      <div class="stat t-green"><div class="stat-num">${statusCount(claims, "reviewed")}</div><div class="stat-label">已核定</div></div>
    </div>
    <div class="card"><h2>${title}</h2><p class="card-sub">${sub}</p>
      <table><thead><tr><th>单据编号</th><th>申请人</th><th>事由</th><th>费用发生日</th><th>金额</th><th>状态</th>${showAction ? "<th>操作</th>" : ""}</tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${auditable ? `<div id="auditPanel" class="card audit-panel" style="display:none"></div>` : ""}`;
}

function renderApply() {
  return `<div class="card"><h2>提交差旅报销申请</h2>
    <p class="card-sub">填写出差与票据信息，提交后生成报销单进入财务待审核；若被退回补件，可在「补件提示与提交」按清单补件后重新进入审核。</p>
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

/* ---------- 申请人补件通道 ---------- */
function renderSupplementChannel() {
  const mine = CLAIMS.filter((c) => c.applicant === state.user);
  const pending = mine.filter((c) => c.status === "supplement");
  const other = mine.filter((c) => c.status !== "supplement");
  if (!pending.length) {
    return `<div class="card"><h2>补件提示与提交</h2>
      <p class="card-sub">当财务审核退回补件时，这里会列出需要补齐的内容与提交通道。</p>
      <div class="empty-hint">当前没有待补件的单据。${other.length ? "你名下的申请：" + other.map((c) => `${c.id}（${STATUS[c.status].label}）`).join("、") : "可在「提交报销申请」发起一笔新申请。"}</div>
      </div>`;
  }
  const cards = pending.map((c) => {
    const hint = c.supplement_hint || { version: "—", items: ["财务已退回补件，请联系财务获取补件清单。"], summary: "" };
    const history = (c.supplements || []).map((s) =>
      `<div class="review-item">${esc(s.at)} · 已提交补件：${esc(s.note)}（状态已回到待审核）</div>`).join("");
    return `<div class="card sub-card supplement-card">
      <h2>${esc(c.id)} · ${esc(c.trip)}</h2>
      <p class="card-sub">费用发生日 ${esc(c.date)} · ${esc(c.amount)} · 制度版本 ${esc(hint.version)} · ${hint.generated_at ? "补件提示生成于 " + esc(hint.generated_at) : ""}</p>
      ${hint.summary ? `<div class="draft-summary">${esc(hint.summary)}</div>` : ""}
      <h3>需要补齐的内容</h3>
      <ol class="hint-list">${hint.items.map((t) => `<li>${esc(t)}</li>`).join("")}</ol>
      ${history ? `<div class="review-log"><h3>补件记录</h3>${history}</div>` : ""}
      <form class="supplement-form" data-supplement-form="${esc(c.id)}">
        <div class="form-grid">
          <label class="field"><span>补齐后的发票抬头</span><input name="header" type="text" placeholder="如：Example University" value="${esc(c.supplement_header || "")}" /></label>
          <label class="field"><span>本次申请报销金额（元，超标部分自费后）</span><input name="amount" type="number" min="0" step="0.01" placeholder="留空则保持 ¥720.00" /></label>
        </div>
        <label class="field" style="margin-top:12px"><span>补件说明（说明补了哪些内容）</span>
          <textarea name="note" rows="3" placeholder="例如：已换开抬头为「Example University」的发票，720 元中超标的 220 元改为自费" required></textarea></label>
        <div class="agent-actions"><button class="btn btn-primary btn-sm" type="submit">提交补件</button>
          <span class="rule-line" style="margin:0">提交后单据回到「待审核」，由财务按补齐后的票据再次审核。</span></div>
      </form>
    </div>`;
  }).join("");
  return `<div class="card"><h2>补件提示与提交</h2>
    <p class="card-sub">以下单据被财务退回补件，按清单补齐后提交，单据会重新进入财务审核。</p></div>
    ${cards}`;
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

/* ---------- 权限管理（管理员可点击切换，实时生效） ---------- */
function renderAccess() {
  const head = Object.entries(ROLES).map(([k, v]) => `<th>${v.name}</th>`).join("");
  const rows = PAGES.map((p) => {
    const cells = Object.keys(ROLES).map((rk) => {
      const ok = p.roles.includes(rk);
      const locked = p.id === "access" && rk === "admin";
      return `<td><button class="perm-cell ${ok ? "yes" : "no"} ${locked ? "locked" : ""}"
        data-perm="${esc(p.id)}" data-role="${rk}" type="button" ${locked ? "disabled" : ""}
        title="${locked ? "管理员始终保有权限管理入口" : "点击切换该角色是否可访问此功能"}">${ok ? "✓" : "—"}</button></td>`;
    }).join("");
    return `<tr><td>${p.title}</td>${cells}</tr>`;
  }).join("");
  return `<div class="card"><h2>角色权限配置</h2>
      <p class="card-sub">点击单元格即可开关某角色对该功能的访问权限，改动实时生效并保存在本机；管理员始终保留权限管理入口。</p>
      <table class="matrix"><thead><tr><th>功能</th>${head}</tr></thead><tbody>${rows}</tbody></table>
      <div class="agent-actions"><button class="btn btn-secondary btn-sm" id="permReset" type="button">恢复默认权限</button></div></div>
    <div class="card"><h2>角色职责</h2><table><thead><tr><th>角色</th><th>职责与默认权限</th></tr></thead><tbody>
      <tr><td>申请人</td><td>提交报销申请、查看本人单据与审核状态；被退回补件时按补件清单在「补件提示与提交」补件，补件后重新进入审核；不进入审核工作台与业务 Agent。</td></tr>
      <tr><td>财务审核</td><td>使用四个业务 Agent 与端到端预检，在审核工作台对待审单据作出「退回补件 / 完成核定」处置并留痕；退回补件会附上真实补件清单，申请人补件后再次审核；只作合规核定，不触发付款。</td></tr>
      <tr><td>系统管理员</td><td>拥有财务审核全部能力，并额外负责配置各角色的功能访问权限（上方矩阵即时生效）。</td></tr>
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
  // 审核工作台：点击「审核」→ 真实预检作依据 → 财务作出处置决定并留痕
  const auditBtns = document.querySelectorAll("[data-audit]");
  if (auditBtns.length) {
    auditBtns.forEach((btn) => btn.addEventListener("click", async () => {
      const claim = CLAIMS.find((c) => c.id === btn.dataset.audit);
      const panel = $("auditPanel");
      if (!claim || !panel || !STATUS[claim.status] || !STATUS[claim.status].auditable) return;
      panel.style.display = "block";
      panel.innerHTML = `<h2>合规审核 · ${esc(claim.id)}</h2>
        <p class="card-sub">申请人 ${esc(claim.applicant)} · ${esc(claim.trip)} · 费用发生日 ${esc(claim.date)} · ${esc(claim.amount)}</p>
        <div class="loading">正在依据真实制度库与四个 Agent 生成审核依据…</div>`;
      panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
      try {
        const body = {
          receipt_id: claim.receipt_id || claim.id,
          expense_date: claim.date,
          submission_date: claim.submission_date || claim.date,
          receipt_description: claim.receipt_description || {
            date: claim.date, amount: String(Number(String(claim.amount).replace(/[^\d.]/g, ""))) + " CNY",
            category: "other", header: "(blank)",
          },
        };
        const r = await api("/api/pipeline", body);
        const marks = (r.steps.find((s) => s.agent_id.includes("compliance_judge"))?.output_data?.compliance_marks) || [];
        const hintStep = r.steps.find((s) => s.agent_id.includes("supplement_hint"))?.output_data || {};
        const draft = hintStep.draft;
        const supplementItems = hintStep.items || [];
        const mustFix = hintStep.summary?.must_fix;
        // 只有存在「申请人必须改好」的项才需退回补件；仅剩财务自核项则可完成核定
        const needsSupplement = mustFix != null ? mustFix > 0 : marks.length > 0;
        const priorSupplements = claim.supplements || [];

        let html = `<div class="result-banner">审核依据：制度版本 <b>${esc(r.policy_version_key || "无（待财务确认）")}</b>
          · 选版依据 ${esc(r.policy_version_selection_basis)} · 合规标记 ${marks.length} 条 · 耗时 ${r.elapsed_ms} ms</div>`;
        if (priorSupplements.length) {
          html += `<div class="draft-summary">申请人已提交补件：${priorSupplements.map((s) => esc(s.at) + "「" + esc(s.note) + "」").join("；")}</div>`;
        }
        html += `<details class="audit-box" open><summary>展开完整合规预检依据（四步 + 补件清单）</summary>
          ${r.steps.map(renderStep).join("")}
          ${draft ? `<div class="card sub-card"><h3>给申请人的补件清单</h3>${renderDraft(draft)}</div>` : ""}
        </details>`;

        // 处置决定区：审核本身即人工步骤，只有「退回补件」与「完成核定」两个真实动作
        const opts = [
          { key: "supplement", label: "退回补件", desc: "把真实补件清单发给申请人，状态转为「待补件」，补件后回到待审核", cls: "btn-secondary", rec: needsSupplement },
          { key: "reviewed", label: "完成核定", desc: "确认合规无阻断项，状态转为「已核定」（仅合规核定，不触发付款）", cls: "btn-primary", rec: !needsSupplement },
        ];
        html += `<div class="decide-box"><h3>审核处置</h3>
          <p class="card-sub">依据以上预检结论作出处置，提交后单据状态与审核留痕立即更新。</p>
          ${opts.map((o) => `<div class="decide-row">
            <button class="btn ${o.cls} btn-sm" data-decide="${o.key}" data-claim="${esc(claim.id)}" type="button">${o.label}${o.rec ? "（推荐）" : ""}</button>
            <span class="decide-desc">${o.desc}</span></div>`).join("")}
          <div class="rule-line">审核红线：仅作合规核定与补件提示，不批准付款、不直接通过报销。</div>
        </div>`;
        if ((claim.reviews || []).length) {
          html += `<div class="review-log"><h3>审核留痕</h3>${claim.reviews.map((v) =>
            `<div class="review-item">${esc(v.at)} · ${esc(v.by)} · <b>${STATUS[v.decision]?.label || esc(v.decision)}</b>
              · 版本 ${esc(v.version || "—")} · ${esc(v.note || "")}</div>`).join("")}</div>`;
        }
        panel.innerHTML = `<h2>合规审核 · ${esc(claim.id)}</h2>
          <p class="card-sub">申请人 ${esc(claim.applicant)} · ${esc(claim.trip)} · 费用发生日 ${esc(claim.date)} · ${esc(claim.amount)}</p>` + html;
        panel.querySelectorAll("[data-decide]").forEach((db) => db.addEventListener("click", () => {
          const decision = db.dataset.decide;
          const st = STATUS[decision];
          const now = new Date();
          const stamp = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")} ${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
          claim.status = decision;
          claim.reviews = claim.reviews || [];
          claim.reviews.push({
            by: ROLES[state.role].name, at: stamp, decision, version: r.policy_version_key || "待确认",
            note: `${decision === "supplement" ? "退回补件，已生成补件清单" : "完成合规核定"}：合规标记 ${marks.length} 条（仅合规核定，不触发付款）`,
          });
          if (decision === "supplement") {
            claim.supplement_hint = {
              version: r.policy_version_key || "—",
              items: supplementItems.length ? supplementItems : ["请按审核依据补齐票据抬头、超标说明等材料。"],
              summary: hintStep.summary?.line || "",
              generated_at: stamp,
            };
          }
          const panel2 = $("auditPanel");
          if (panel2) panel2.style.display = "none";
          renderApp();
          toast(decision === "supplement"
            ? `${claim.id} 已退回补件，申请人可在「补件提示与提交」查看清单并补件`
            : `${claim.id} 已完成核定`);
        }));
      } catch (err) {
        panel.innerHTML += `<div class="draft-fallback">审核依据加载失败：${esc(err.message)}</div>`;
      }
    }));
  }

  // 申请人：待补件单据「去补件」→ 进入补件通道并定位到该单据
  document.querySelectorAll("[data-go-supplement]").forEach((btn) => btn.addEventListener("click", () => {
    state.page = "supplementChannel";
    renderApp();
    const card = document.querySelector(`[data-supplement-form="${btn.dataset.goSupplement}"]`);
    if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
  }));

  // 申请人：提交补件 → 状态回到待审核，记入补件留痕，等待财务再次审核
  document.querySelectorAll("[data-supplement-form]").forEach((form) => form.addEventListener("submit", (e) => {
    e.preventDefault();
    const claim = CLAIMS.find((c) => c.id === form.dataset.supplementForm);
    if (!claim || claim.status !== "supplement") return;
    const fd = new FormData(form);
    const note = fd.get("note").trim();
    if (!note) return;
    const header = fd.get("header").trim();
    const amountRaw = fd.get("amount");
    const now = new Date();
    const stamp = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")} ${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
    claim.supplements = claim.supplements || [];
    claim.supplements.push({ by: state.user, at: stamp, note });
    // 补件同步更新票据描述，财务再次审核时后端按补齐后的票据重算
    claim.receipt_description = claim.receipt_description || {};
    if (header) {
      claim.receipt_description.header = header;
      claim.supplement_header = header;
    }
    if (amountRaw !== "" && !Number.isNaN(Number(amountRaw))) {
      const amt = Number(amountRaw);
      claim.receipt_description.amount = amt.toFixed(2) + " CNY";
      claim.amount = "¥" + amt.toFixed(2);
    }
    claim.status = "pending";
    renderApp();
    toast(`${claim.id} 补件已提交，状态回到「待审核」，等待财务再次审核`);
  }));

  // 权限矩阵：点击单元格实时切换角色权限
  const permCells = document.querySelectorAll("[data-perm]");
  if (permCells.length) {
    permCells.forEach((cell) => cell.addEventListener("click", () => {
      const p = PAGES.find((x) => x.id === cell.dataset.perm);
      const rk = cell.dataset.role;
      if (!p || (p.id === "access" && rk === "admin")) return;
      const idx = p.roles.indexOf(rk);
      if (idx >= 0) {
        // 避免把当前登录角色从自己正在用的页面踢出导致困惑
        if (state.role === rk && state.page === p.id) { toast("已在此页面，请先切换到其他页面再取消该权限"); return; }
        p.roles.splice(idx, 1);
      } else {
        p.roles.push(rk);
      }
      savePerms();
      if (!visiblePages().some((x) => x.id === state.page)) state.page = defaultPageFor(state.role);
      renderApp();
      toast(`${ROLES[rk].name}对「${p.title}」的权限已${p.roles.includes(rk) ? "开启" : "关闭"}，实时生效`);
    }));
    const permReset = $("permReset");
    if (permReset) permReset.addEventListener("click", () => {
      resetPerms();
      state.page = defaultPageFor(state.role);
      renderApp();
      toast("已恢复默认权限配置");
    });
  }

  const f = $("applyForm");
  if (f) f.addEventListener("submit", (e) => {
    e.preventDefault();
    const fd = new FormData(f);
    const id = "BX-2024-" + String(CLAIMS.length + 1).padStart(3, "0");
    const catMap = { "交通": "rail", "住宿": "hotel", "餐饮": "meal", "其他": "other" };
    const date = fd.get("date");
    CLAIMS.unshift({ id, applicant: state.user, trip: fd.get("trip").trim(),
      date, amount: "¥" + Number(fd.get("amount")).toFixed(2), status: "pending", reviews: [],
      receipt_id: "RCP-" + date.replace(/-/g, "") + "-" + id.slice(-3),
      submission_date: new Date().toISOString().slice(0, 10),
      receipt_description: { date, amount: Number(fd.get("amount")).toFixed(2) + " CNY",
        category: catMap[fd.get("category")] || "other", header: fd.get("header") || "(blank)" } });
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
