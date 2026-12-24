/* 科研差旅报销与合规审核系统 — 功能原型
 * 组长负责：登录 + 权限分级（RBAC）+ 页面框架
 * 组员负责：4 个独立 Agent 功能（页面位置已预留，见各功能页）
 */

/* ---------- 角色与权限分级 ---------- */
const ROLES = {
  applicant: { name: "申请人", cls: "role-applicant" },
  finance:   { name: "财务审核", cls: "role-finance" },
  admin:     { name: "系统管理员", cls: "role-admin" },
};

/* ---------- 功能/页面定义（4 个 Agent 各自独立功能页） ---------- */
const PAGES = [
  { id: "myClaims", group: "申请通道", title: "我的申请", icon: "▤", roles: ["applicant"] },
  { id: "apply", group: "申请通道", title: "提交报销申请", icon: "✎", roles: ["applicant"] },
  { id: "dashboard", group: "审核工作台", title: "审核工作台", icon: "▦", roles: ["finance", "admin"] },
  { id: "agent1", group: "业务功能", title: "票据字段提取", num: 1, roles: ["finance", "admin"],
    owner: "组员 1", branch: "agent-m1-field-extractor",
    io: ["票据结构化描述", "字段 + 缺项标记"] },
  { id: "agent2", group: "业务功能", title: "制度版本匹配", num: 2, roles: ["finance", "admin"],
    owner: "组员 2", branch: "agent-m2-policy-matcher",
    io: ["费用发生日 + 制度库", "制度版本 + 条款编号"] },
  { id: "agent3", group: "业务功能", title: "合规判定", num: 3, roles: ["finance", "admin"],
    owner: "组员 3", branch: "agent-m3-compliance-judge",
    io: ["字段 + 适用条款", "合规标记"] },
  { id: "agent4", group: "业务功能", title: "补件提示", num: 4, roles: ["applicant", "finance", "admin"],
    owner: "组员 4", branch: "agent-m4-supplement-hint",
    io: ["合规标记", "补件清单"] },
  { id: "access", group: "系统管理", title: "权限管理", icon: "⚙", roles: ["admin"] },
];

/* ---------- 示例报销单（演示数据） ---------- */
const CLAIMS = [
  { id: "BX-2024-001", applicant: "张同学", trip: "外地学术调研", date: "2023-06-15", amount: "¥720.00", status: "待补件", cls: "tag-amber" },
  { id: "BX-2024-002", applicant: "李同学", trip: "国际会议", date: "2023-12-31", amount: "¥550.00", status: "待审核", cls: "tag-blue" },
  { id: "BX-2024-003", applicant: "王同学", trip: "实验室交流", date: "2024-03-08", amount: "¥380.00", status: "待审核", cls: "tag-blue" },
  { id: "BX-2024-004", applicant: "张同学", trip: "暑期实践", date: "2024-05-20", amount: "¥1,260.00", status: "已通过", cls: "tag-green" },
];

/* ---------- 状态 ---------- */
let state = { user: "", role: "applicant", page: "myClaims" };
const defaultPageFor = (role) => (role === "applicant" ? "myClaims" : "dashboard");

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast show";
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => { el.classList.remove("show"); setTimeout(() => el.remove(), 250); }, 2600);
}

function visiblePages() {
  return PAGES.filter((p) => p.roles.includes(state.role));
}

/* ---------- 登录 / 退出 ---------- */
$("loginForm").addEventListener("submit", (e) => {
  e.preventDefault();
  state.user = $("username").value.trim() || "demo";
  state.role = $("roleSelect").value;
  state.page = defaultPageFor(state.role);
  $("loginView").classList.add("hidden");
  $("appView").classList.remove("hidden");
  renderApp();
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

/* ---------- 渲染 ---------- */
function renderApp() {
  const role = ROLES[state.role];
  $("sideUser").innerHTML = `当前用户：<b>${esc(state.user)}</b> · ${role.name}`;
  $("roleBadge").className = "role-badge " + role.cls;
  $("roleBadge").textContent = role.name;

  $("quickRole").innerHTML = Object.entries(ROLES)
    .map(([k, v]) => `<option value="${k}" ${k === state.role ? "selected" : ""}>${v.name}</option>`)
    .join("");

  const pages = visiblePages();
  const seen = [];
  $("sideNav").innerHTML = pages.map((p) => {
    let html = "";
    if (!seen.includes(p.group)) {
      seen.push(p.group);
      html += `<div class="nav-group">${p.group}</div>`;
    }
    const badge = p.num ? `<span class="nav-num">${p.num}</span>` : `<span class="nav-num">${p.icon}</span>`;
    const dot = p.num ? `<span class="nav-dot" title="待组员接入"></span>` : "";
    return html + `<button class="nav-item ${p.id === state.page ? "active" : ""}" data-page="${p.id}">
      ${badge}<span>${p.title}</span>${dot}</button>`;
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
    case "access":    return renderAccess();
    default:          return renderAgentPage(page);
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
    <div class="card">
      <h2>${title}</h2>
      <p class="card-sub">${sub}</p>
      <table>
        <thead><tr><th>单据编号</th><th>申请人</th><th>事由</th><th>费用发生日</th><th>金额</th><th>状态</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
}

function renderApply() {
  return `
    <div class="card">
      <h2>提交差旅报销申请</h2>
      <p class="card-sub">填写出差与票据信息，提交后生成报销单并进入待审核列表。</p>
      <form id="applyForm" class="apply-form">
        <div class="form-grid">
          <label class="field"><span>出差事由</span><input name="trip" type="text" placeholder="如：外地学术调研" required /></label>
          <label class="field"><span>费用发生日</span><input name="date" type="date" required /></label>
          <label class="field"><span>票据类别</span>
            <select name="category">
              <option>交通</option><option>住宿</option><option>餐饮</option><option>其他</option>
            </select>
          </label>
          <label class="field"><span>金额（元）</span><input name="amount" type="number" min="0" step="0.01" placeholder="0.00" required /></label>
          <label class="field"><span>发票抬头</span><input name="header" type="text" placeholder="请输入抬头" required /></label>
          <label class="field"><span>出差起止日期</span><input name="range" type="text" placeholder="如：2023-06-14 至 2023-06-16" /></label>
        </div>
        <label class="field" style="margin-top:14px"><span>票据说明</span>
          <textarea name="desc" rows="3" placeholder="补充票据或出差情况说明"></textarea>
        </label>
        <div class="agent-actions">
          <button class="btn btn-primary" type="submit">提交申请</button>
          <button class="btn btn-secondary" type="reset">重置</button>
        </div>
      </form>
    </div>`;
}

function renderAgentPage(p) {
  return `
    <div class="card">
      <div class="agent-head">
        <div>
          <h2>${p.title}</h2>
          <p class="card-sub">Agent ${p.num} · 独立功能页面</p>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <span class="owner-tag">${p.owner}</span>
          <span class="slot-tag">待组员接入</span>
        </div>
      </div>
      <div class="io-bar">
        <span>输入：</span><code>${p.io[0]}</code>
        <span class="io-arrow">→</span>
        <span>输出：</span><code>${p.io[1]}</code>
      </div>
      <div class="module-grid">
        <div class="module-box">
          <h3><span class="mini">输入</span> 功能输入区</h3>
          <div class="panel-placeholder">由 ${p.owner} 实现输入表单与数据接入</div>
        </div>
        <div class="module-box">
          <h3><span class="mini">输出</span> 功能结果区</h3>
          <div class="panel-placeholder">由 ${p.owner} 实现结果展示</div>
        </div>
      </div>
      <div class="agent-actions">
        <button class="btn btn-primary" data-run="${p.id}" type="button">运行 ${p.title}</button>
      </div>
      <div class="agent-foot">
        功能负责人：<b>${p.owner}</b>
      </div>
    </div>`;
}

function renderAccess() {
  const fnIds = ["myClaims", "apply", "dashboard", "agent1", "agent2", "agent3", "agent4", "access"];
  const fnMap = Object.fromEntries(PAGES.map((p) => [p.id, p.title]));
  const head = Object.entries(ROLES).map(([k, v]) => `<th>${v.name}</th>`).join("");
  const rows = fnIds.map((id) => {
    const cells = Object.keys(ROLES).map((rk) => {
      const ok = PAGES.find((p) => p.id === id).roles.includes(rk);
      return `<td><span class="${ok ? "yes" : "no"}">${ok ? "✓" : "—"}</span></td>`;
    }).join("");
    return `<tr><td>${fnMap[id]}</td>${cells}</tr>`;
  }).join("");
  return `
    <div class="card">
      <h2>角色权限矩阵</h2>
      <p class="card-sub">登录 + 权限分级由组长实现；不同角色仅可见并行使对应功能。</p>
      <table class="matrix">
        <thead><tr><th>功能</th>${head}</tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>
    <div class="card">
      <h2>角色说明</h2>
      <table>
        <thead><tr><th>角色</th><th>可访问功能</th></tr></thead>
        <tbody>
          <tr><td>申请人</td><td>我的申请、提交报销申请、补件提示</td></tr>
          <tr><td>财务审核</td><td>审核工作台、票据字段提取、制度版本匹配、合规判定、补件提示</td></tr>
          <tr><td>系统管理员</td><td>全部功能 + 权限管理</td></tr>
        </tbody>
      </table>
    </div>`;
}

function bindContent() {
  $("content").querySelectorAll("[data-run]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = PAGES.find((x) => x.id === btn.dataset.run);
      toast(`「${p.title}」由${p.owner}实现，功能尚未接入`);
    });
  });

  const applyForm = $("applyForm");
  if (applyForm) {
    applyForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const f = new FormData(applyForm);
      const id = "BX-2024-" + String(CLAIMS.length + 1).padStart(3, "0");
      CLAIMS.unshift({
        id,
        applicant: state.user,
        trip: f.get("trip").trim(),
        date: f.get("date"),
        amount: "¥" + Number(f.get("amount")).toFixed(2),
        status: "待审核",
        cls: "tag-blue",
      });
      state.page = "myClaims";
      renderApp();
      toast(`申请 ${id} 已提交，可在「我的申请」查看状态`);
    });
  }
}
