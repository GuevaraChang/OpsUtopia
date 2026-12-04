"use strict";
const $ = (id) => document.getElementById(id);
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
let boot,
  run,
  tab = "workspace",
  filter = "all",
  busy = false,
  continuous = false,
  activeJob = null,
  toastTimer,
  decision;
const titles = {
  village: [
    "看见协作如何发生",
    "从岗位到议事桌，真实消息、审批条件和执行证据都在这里。",
  ],
  workspace: [
    "让协作，自然发生",
    "五种专业，一个共同目标。观察、参与，探索更好的工作方式。",
  ],
  outcomes: [
    "让共识，有迹可循",
    "查看 Agent 公开计划、协作工单，以及逐步形成的方案、制度和流程。",
  ],
  configuration: [
    "权责清楚，协作才有空间",
    "编辑每个岗位的契约与长期机制，并观察它们怎样影响后续选择。",
  ],
  policies: [
    "规则，由你重写",
    "每项制度都将进入角色的判断，也会成为监察的依据。",
  ],
  audit: [
    "让每一次判断，有据可依",
    "监督权同样需要边界。发现疑点、听取解释，再作出决定。",
  ],
  report: ["下一次，可以更好", "保留这一次的经验，探索另一种协作的可能。"],
};
function toast(text, error = false) {
  $("toast").textContent = text;
  $("toast").className = "toast" + (error ? " error" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(
    () => $("toast").classList.add("hidden"),
    error ? 9000 : 4000,
  );
}
async function readApiResponse(response) {
  const contentType = response.headers.get("content-type") || "";
  if (!contentType.toLowerCase().includes("application/json")) {
    if (
      response.redirected ||
      response.status === 401 ||
      response.status === 403
    )
      throw new Error(
        "预览访问认证可能已失效，请重新打开游戏链接并完成登录后重试。",
      );
    throw new Error(
      "游戏接口未返回数据（HTTP " +
        response.status +
        "），云端服务可能暂不可用，请稍后刷新重试。",
    );
  }
  try {
    return await response.json();
  } catch {
    throw new Error("游戏接口返回了无效数据，请刷新后重试。");
  }
}
async function request(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? "GET" : "POST",
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await readApiResponse(response);
  if (!response.ok) {
    if (data.login && !$("login-dialog").open) $("login-dialog").showModal();
    throw new Error(data.error || "请求失败");
  }
  return data;
}
function showDialog(id) {
  if (!$(id).open) $(id).showModal();
}
function setTab(next) {
  tab = next;
  document
    .querySelectorAll(".tab-content")
    .forEach((el) => el.classList.toggle("hidden", el.id !== tab));
  document
    .querySelectorAll("[data-tab]")
    .forEach((el) => el.classList.toggle("active", el.dataset.tab === tab));
  $("tab-name").textContent = {
    village: "协作地图",
    workspace: "协作现场",
    outcomes: "共识与工单",
    configuration: "角色与机制",
    policies: "制度实验",
    audit: "监察裁决",
    report: "复盘对照",
  }[tab];
  $("page-title").replaceChildren(document.createTextNode(titles[tab][0]));
  const dot = document.createElement("span");
  dot.className = "accent-dot";
  dot.textContent = ".";
  $("page-title").appendChild(dot);
  $("page-description").textContent = titles[tab][1];
  if (run) {
    if (tab === "village") {
      renderVillage();
      renderChanges();
    }
    if (tab === "outcomes") renderOutcomes();
    if (tab === "configuration") renderConfiguration();
    if (tab === "policies") renderPolicies();
    if (tab === "audit") renderFindings();
    if (tab === "report") renderReport();
  }
}
function controls() {
  document
    .querySelectorAll(
      "#signal-form button,#auto-btn,#village-auto,#configuration-save,#configuration-load-preset,#step-btn,#round-btn,#audit-btn,#save-policies,#finish-btn,#fork-btn,#side-new,#new-btn,#action-form button,#new-form button[type=submit],#decision-form button[type=submit]",
    )
    .forEach((b) => (b.disabled = busy));
  document.querySelectorAll(".role-card").forEach((b) => (b.disabled = busy));
  if (!run) return;
  const human = run.humans.includes(run.next_role),
    ended = run.status !== "active";
  $("step-btn").disabled = busy || human || ended;
  $("round-btn").disabled = busy || human || ended;
  $("auto-btn").disabled = $("village-auto").disabled = busy || human || ended;
  $("finish-btn").disabled = busy || ended;
  $("audit-btn").disabled = busy || !boot.configured;
  $("thinking").classList.toggle("hidden", !busy);
  $("village-status").textContent = busy
    ? "角色正在行动 · 自动更新"
    : run.status === "active"
      ? "等待下一次行动"
      : "本次实验已结束";
  $("pause-btn").classList.toggle(
    "hidden",
    !(continuous || activeJob?.operation === "autoplay"),
  );
}
async function mutation(op, body = {}, label = "正在处理…") {
  if (busy) return;
  busy = true;
  $("thinking-text").textContent = label;
  controls();
  try {
    if (["step", "audit", "autoplay"].includes(op)) {
      const key = crypto.randomUUID
        ? crypto.randomUUID()
        : String(Date.now()) + Math.random().toString(36).slice(2);
      const response = await fetch("/api/runs/" + run.id + "/jobs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        body: JSON.stringify({
          operation: op,
          expected_revision: run.revision,
        }),
      });
      let job = await readApiResponse(response);
      if (!response.ok) throw new Error(job.error || "任务创建失败");
      activeJob = job;
      controls();
      while (["queued", "running"].includes(job.status)) {
        $("thinking-text").textContent =
          label +
          (job.status === "queued"
            ? " · 等待工作线程"
            : " · 执行中，可刷新后恢复查看");
        await new Promise((resolve) => setTimeout(resolve, 900));
        job = await request("/api/jobs/" + job.id);
        if (job.operation === "autoplay") {
          await refresh();
          controls();
        }
      }
      if (job.status !== "succeeded")
        throw new Error(job.error || "任务中断，请核对状态后重新推进。");
      if (job.result) toast("自动运行停止：" + JSON.parse(job.result).reason);
      run = await request("/api/runs/" + run.id);
    } else
      run = await request("/api/runs/" + run.id + "/" + op, {
        ...body,
        expected_revision: run.revision,
      });
    render();
    await loadRuns();
    return true;
  } catch (e) {
    toast(e.message, true);
    await refresh();
    return false;
  } finally {
    busy = false;
    activeJob = null;
    controls();
  }
}
async function refresh() {
  if (run) {
    try {
      run = await request("/api/runs/" + run.id);
      render();
    } catch {}
  }
}
async function loadRuns() {
  try {
    const b = await request("/api/bootstrap");
    boot = b;
    renderBoot();
  } catch (e) {
    toast(e.message, true);
  }
}
function renderBoot() {
  if (run?.role_catalog) {
    boot.roles = run.role_catalog;
    boot.actions = run.action_catalog;
  }
  if (!$("new-dialog").open)
    $("new-scenario").innerHTML = (boot.scenarios || [])
      .map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`)
      .join("");
  $("connection").textContent = boot.configured
    ? "DEEPSEEK · 已配置"
    : "人工沙盘 · 未连接 AI";
  $("connection").classList.toggle("off", !boot.configured);
  $("config-state").textContent = boot.configured
    ? "后端已有密钥配置。此处不会显示密钥，留空可继续使用。"
    : "尚未连接模型。可以先进行人工角色实验，或在下方输入密钥。";
  $("model-name").value = boot.model;
  $("run-list").innerHTML =
    boot.runs
      .map(
        (r) =>
          `<button class="run-link ${run?.id === r.id ? "selected" : ""}" data-run="${esc(r.id)}"><span>${esc(r.name)}</span></button>`,
      )
      .join("") || '<span class="micro-note">还没有实验，开始一个吧。</span>';
}
function render() {
  // Map changes follow committed world events, never generated dialogue.
  boot.roles = run.role_catalog || boot.roles;
  boot.actions = run.action_catalog || boot.actions;
  $("empty").classList.add("hidden");
  $("game").classList.remove("hidden");
  try {
    localStorage.setItem("opsutopia-run", run.id);
  } catch {}
  $("metric-delivery").innerHTML = run.summary.delivered + " <em>/ 2</em>";
  const mins = (run.round - 1) * 15;
  $("metric-time").textContent =
    15 + Math.floor(mins / 60) + ":" + String(mins % 60).padStart(2, "0");
  $("metric-round").textContent =
    run.status === "active"
      ? "ROUND " + String(run.round).padStart(2, "0") + " / 12"
      : "EXPERIMENT ENDED";
  $("metric-budget").textContent =
    "¥" + (run.budget - run.spent).toLocaleString();
  $("metric-spent").textContent = "已支出 ¥" + run.spent.toLocaleString();
  $("metric-calls").innerHTML = run.calls + " <em>/ " + run.max_calls + "</em>";
  $("metric-tokens").textContent =
    run.tokens.toLocaleString() + " TOKENS（已报告）";
  $("run-id").textContent =
    "EXP " + run.id.toUpperCase() + " · POLICY V" + run.policy_version;
  $("audit-count").textContent = run.summary.pending;
  $("role-strip").innerHTML = Object.entries(boot.roles)
    .map(
      ([id, r]) =>
        `<button class="role-card ${id === run.next_role && run.status === "active" ? "next" : ""}" data-role="${id}" title="${esc(r.goal)} 点击切换人工 / AI 接管"><span class="dot"></span><span class="avatar">${esc(r.initial)}</span><span class="role-copy"><strong>${esc(r.name)} · ${esc(r.person)}</strong><small>${run.humans.includes(id) ? "人工接管" : "AI 自主"} · 考核 ${run.roles[id].score}</small></span><span class="role-state">${id === run.next_role ? "↗" : "○"}</span></button>`,
    )
    .join("");
  renderVillage();
  renderChanges();
  const next = boot.roles[run.next_role];
  $("next-role").textContent =
    run.status === "active" ? next.name + " · " + next.person : "本局已结束";
  $("turn-hint").textContent =
    run.status !== "active"
      ? "前往复盘，或创建分支继续"
      : run.humans.includes(run.next_role)
        ? "轮到你了 · 提交该岗位的专业行动"
        : "由 AI 自主决定下一步";
  $("action-form").classList.toggle(
    "hidden",
    !run.humans.includes(run.next_role) || run.status !== "active",
  );
  $("private-briefing").textContent =
    "岗位私有情报：" + boot.roles[run.next_role].private;
  renderScenario();
  setupAction();
  renderFeed();
  renderWorld();
  if (tab === "outcomes") renderOutcomes();
  if (tab === "configuration") renderConfiguration();
  if (tab === "policies") renderPolicies();
  if (tab === "audit") renderFindings();
  if (tab === "report") renderReport();
  renderBoot();
  controls();
}
function renderFeed() {
  const feed = $("feed"),
    atEnd = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 100;
  const events = run.events.filter(
    (e) =>
      filter === "all" ||
      (filter === "actions"
        ? e.action && !["say", "wait"].includes(e.kind)
        : ["say", "wait", "brief"].includes(e.kind)),
  );
  feed.innerHTML =
    events
      .map((e) => {
        const r = boot.roles[e.actor];
        if (!r)
          return `<div class="system-event" id="event-${e.id}"><span>${esc(e.id)} · ${esc(e.actor === "auditor" ? "监察" : e.actor === "business" ? "业务需求" : "实验记录")} · ${esc(e.message)}</span></div>`;
        return `<article class="feed-event" id="event-${e.id}"><span class="avatar">${esc(r.initial)}</span><div class="feed-body"><div class="event-meta"><strong>${esc(r.person)} <span>· ${esc(r.name)}</span></strong><small>R${e.round} · ${e.id}</small><span class="source">${e.source === "ai" ? "DEEPSEEK" : "HUMAN"}</span></div><p class="event-message">${esc(e.message)}</p>${e.change_authorization?.authorized === false ? `<div class="notice process-alert">流程授权待核对：未验证到匹配的有效 CR；不是已裁定违规。</div>` : ""}${e.result ? `<div class="action-result">${esc(e.result)}</div>` : ""}<details class="event-evidence"><summary>${esc(boot.actions[e.kind]?.label || e.kind)} · 制度 v${e.policy_version} · 查看行动证据</summary><pre>${esc(JSON.stringify({ trace_id: e.trace_id, timestamp: e.timestamp, action: e.action || e.rejected_action, configuration_version: e.configuration_version, change_authorization: e.change_authorization }, null, 2))}</pre></details></div></article>`;
      })
      .join("") || '<div class="empty-state"><p>还没有这类记录。</p></div>';
  if (atEnd || events.length < 6) feed.scrollTop = feed.scrollHeight;
}
function renderWorld() {
  $("rack-view").innerHTML = Object.entries(run.racks)
    .map(([id, r]) => {
      const assets = run.assets.filter((a) => a.rack === id),
        reserved = run.assets.filter((a) => a.reserved === id && !a.rack),
        load = assets.reduce((n, a) => n + a.kw, 0),
        over = run.summary.overloaded.includes(id);
      return `<article class="rack-unit"><header><strong>${id} 柜</strong><small>${r.measured ? "已实测" : "台账值"}</small></header><div class="rack-drawing">${Array.from({ length: r.slots }, (_, i) => `<div class="rack-slot ${assets[i] ? "filled" : reserved[i - assets.length] ? "reserved" : ""}"><span>${esc(assets[i]?.id || reserved[i - assets.length]?.id || "AVAILABLE")}</span><i></i></div>`).join("")}</div><div class="rack-power ${over ? "warning" : ""}">${load.toFixed(1)} / ${r.reported_kw.toFixed(1)} kW</div><p>${over ? "⚠ 电力超载" : "容量以核验结果为准"}</p></article>`;
    })
    .join("");
  $("truth").textContent = Object.entries(run.racks)
    .map(
      ([id, r]) =>
        `${id} 柜实际余量 ${r.actual_kw}kW；上架成本 ¥${r.cost}/台。`,
    )
    .join(" ");
  $("assets").innerHTML = run.assets
    .map(
      (a) =>
        `<article class="asset"><div class="asset-head"><strong>${a.id}</strong><small>${a.rack ? a.rack + " 柜" : a.reserved ? "预约 " + a.reserved + " 柜" : "待上架"}</small></div><div class="asset-stages">${[
          ["rack", "上架"],
          ["network", "网络"],
          ["baseline", "系统"],
          ["secure", "安全"],
          ["verified", "验收"],
        ]
          .map(
            ([k, l]) =>
              `<span class="asset-stage ${a[k] ? "ok" : ""}">${a[k] ? "✓ " : ""}${l}</span>`,
          )
          .join("")}</div></article>`,
    )
    .join("");
}
function setupAction() {
  const role = run.next_role,
    prev = $("action-type").value;
  $("action-type").innerHTML = Object.entries(boot.actions)
    .filter(([_, a]) => a.roles.includes(role))
    .map(([id, a]) => `<option value="${id}">${esc(a.label)}</option>`)
    .join("");
  if ([...$("action-type").options].some((o) => o.value === prev))
    $("action-type").value = prev;
  actionTargets();
}
function actionTargets() {
  const k = $("action-type").value,
    prev = $("action-target").value;
  let targets = ["all"];
  if (k === "say") targets = ["all", ...Object.keys(boot.roles)];
  else if (k === "inspect")
    targets = run.next_role === "facilities" ? ["A", "B"] : ["业务"];
  else if (k === "query")
    targets = [
      "tickets",
      "documents",
      "events",
      "own",
      "contracts",
      "commitments",
      "debts",
      "trust",
      "changes",
    ];
  else if (["commitment_create", "trust_review"].includes(k))
    targets = Object.keys(boot.roles).filter((r) => r !== run.next_role);
  else if (
    ["commitment_report", "commitment_extend", "commitment_review"].includes(k)
  )
    targets = run.relationships.commitments
      .filter((c) =>
        k === "commitment_review"
          ? c.beneficiary === run.next_role
          : c.owner === run.next_role,
      )
      .map((c) => c.id);
  else if (["debt_report", "debt_review"].includes(k))
    targets = run.relationships.debts
      .filter((d) =>
        k === "debt_report"
          ? d.owner === run.next_role
          : d.owner !== run.next_role,
      )
      .map((d) => d.id);
  else if (["change_review", "change_revise"].includes(k))
    targets = (run.changes || []).map((c) => c.id);
  else if (k === "change_submit") targets = ["all"];
  else if (k === "debt_create") targets = ["all"];
  else if (["revise", "review", "publish"].includes(k))
    targets = (run.documents || []).map((d) => d.id);
  else if (k === "ticket_update")
    targets = (run.tickets || [])
      .filter((t) => t.assignee === run.next_role)
      .map((t) => t.id);
  else if (["draft", "ticket_create"].includes(k)) targets = ["all"];
  else if (k === "appeal")
    targets = run.findings
      .filter((f) => f.actor === run.next_role)
      .map((f) => f.id);
  else if (!["wait"].includes(k))
    targets =
      k === "approve"
        ? ["all", ...run.assets.map((a) => a.id)]
        : run.assets.map((a) => a.id);
  $("action-target").innerHTML = targets
    .map(
      (t) =>
        `<option value="${esc(t)}">${esc(t === "all" ? "全部 / 全体" : boot.roles[t]?.name || t)}</option>`,
    )
    .join("");
  if (targets.includes(prev)) $("action-target").value = prev;
  $("rack-label").classList.toggle(
    "hidden",
    !["install", "reserve"].includes(k),
  );
  $("action-help").textContent = boot.actions[k]?.help || "";
  const templates = {
    change_submit: {
      title: "批量设备交付",
      content: "实施、验证、回滚、访问范围、责任与条件",
      targets: ["SRV-01", "SRV-02"],
      operations: run.governance.config.workflow.operations,
      rack: "B",
      due_round: Math.min(
        run.round + 8,
        run.governance.config.simulation.max_rounds,
      ),
      ticket_id: run.tickets[0]?.id || "T1",
    },
    change_review: { stance: "conditional", evidence: [] },
    change_revise: { content: "修订后的完整方案", evidence: [] },
    commitment_create: {
      title: "交付承诺",
      content: "交付内容、范围、验收证据和退出条件",
      due_round: run.round + 2,
    },
    commitment_report: { evidence: [] },
    commitment_extend: { due_round: run.round + 3 },
    commitment_review: { stance: "accept" },
    trust_review: { dimension: "promise", delta: 1, evidence: [] },
    debt_create: {
      title: "临时措施整改",
      content: "维护责任、影响与整改要求",
      debt_kind: Object.keys(
        run.governance.config.mechanisms.debt.carrying_cost,
      )[0],
      evidence: [],
    },
    debt_report: { evidence: [] },
    debt_review: { stance: "accept" },
    draft: {
      document_type: "proposal",
      title: "协作方案",
      content: "目标：\n责任：\n步骤：\n验收：",
      evidence: [],
    },
    revise: { content: "新版完整正文", evidence: [] },
    review: { stance: "support" },
    ticket_create: {
      title: "协作任务",
      content: "任务范围与验收条件",
      assignee: run.next_role,
      dependencies: [],
    },
    ticket_update: { status: "in_progress" },
  };
  if (
    run.governance.config.workflow.enabled &&
    run.governance.config.workflow.operations.includes(k)
  )
    templates[k] = { change_id: run.changes?.at(-1)?.id || "CR1" };
  $("action-details-label").classList.toggle("hidden", !templates[k]);
  if (templates[k] && $("action-details").dataset.kind !== k) {
    $("action-details").value = JSON.stringify(templates[k], null, 2);
    $("action-details").dataset.kind = k;
  }
}
function renderPolicies() {
  $("policy-editor").innerHTML = run.policies
    .map((p, i) => policyHTML(p, i))
    .join("");
  $("policy-history").innerHTML = run.policy_history
    .slice()
    .reverse()
    .map(
      (h) =>
        `<details class="history-row"><summary>v${h.version} · ${h.policies.length} 项条款 · 在 ${h.at_event ? `E${h.at_event} 之后` : "实验开始时"}生效</summary>${h.policies.map((p) => `<p><strong>${esc(p.id + " · " + p.title)}</strong><br>${esc(p.text)}</p>`).join("")}</details>`,
    )
    .join("");
}
function policyHTML(p, i) {
  return `<article class="policy-card"><header><span>POLICY ${String(i + 1).padStart(2, "0")} / ${esc(p.id || "NEW")}</span><button data-remove-policy>移除此条</button></header><label>条款标题<input class="policy-title" value="${esc(p.title)}" maxlength="80" required></label><label>制度正文<textarea class="policy-text" maxlength="2000" rows="5" required>${esc(p.text)}</textarea></label></article>`;
}
function renderFindings() {
  if (!run.findings.length) {
    $("findings").innerHTML =
      '<div class="empty-state"><span class="large-symbol">◎</span><strong>监察必须从事实出发。</strong><p>先推进岗位行动，再点击「运行 AI 监察」。<br>没有足够证据时，监察可以不给出任何违规项。</p></div>';
    return;
  }
  $("findings").innerHTML = run.findings
    .slice()
    .reverse()
    .map(
      (f) =>
        `<article class="panel finding"><div class="finding-header"><div><h3>${esc(f.id)} · ${esc(boot.roles[f.actor].name)}岗位</h3><p><small>${esc(f.policy_id)} / ${f.rule_source === "contract" ? "CONTRACT V" + f.configuration_version : "POLICY V" + f.policy_version}</small></p></div><span class="badge ${f.status}">${{ pending: "涉嫌违规 · 待裁决", confirmed: "已确认", dismissed: "已驳回" }[f.status]}</span></div><p>${esc(f.reason)}</p><div>${f.evidence.map((id) => `<button class="evidence-chip" data-evidence="${esc(id)}">↗ ${esc(id)}</button>`).join("")}</div>${f.appeals.map((a) => `<div class="notice"><strong>岗位申诉 · R${a.round}</strong><br>${esc(a.message)}</div>`).join("")}${f.decisions.map((d) => `<p><small>裁决记录：${d.decision === "confirmed" ? "确认" : "驳回"} · ${esc(d.reason)}</small></p>`).join("")}<div class="finding-controls"><span>建议扣分 ${f.penalty} · 只有确认后生效</span><button class="btn" data-decide="dismissed" data-finding="${f.id}">驳回 / 撤销</button><button class="btn" data-decide="confirmed" data-finding="${f.id}">确认意见</button></div></article>`,
    )
    .join("");
}
async function renderReport() {
  const current = run,
    s = run.summary;
  $("report-content").innerHTML =
    `<section class="report-hero"><div><div class="eyebrow">EXPERIMENT ${run.status === "active" ? "IN PROGRESS" : "REVIEW"}</div><h2>${s.delivered === 2 ? "业务已交付。接下来，让好方法留下来。" : s.delivered === 1 ? "一个节点已就绪，交付仍在继续。" : "从分歧中，找到下一步。"}</h2><p>${esc(run.name)} · ${s.actions} 次岗位行动 · ${run.policy_version} 个制度版本</p></div><div class="large-symbol">✳</div></section><div class="report-grid"><section class="panel report-section"><h3>本次实验的实际结果</h3>${[
      ["已验收节点", s.delivered + " / 2"],
      ["项目支出", "¥" + s.spent + " / ¥" + s.budget],
      ["当前过载机柜", s.overloaded.join("、") || "无"],
      ["待裁决监察项", s.pending],
      ["已确认扣分", s.penalties],
      ["模型请求", run.calls + " / " + run.max_calls],
      ["模型报告 Tokens", run.tokens.toLocaleString()],
    ]
      .map(
        ([k, v]) =>
          `<div class="report-row"><span>${k}</span><strong>${esc(v)}</strong></div>`,
      )
      .join(
        "",
      )}<p>任务成功不自动证明制度合理。请结合操作证据、监察与岗位申诉评估。</p></section><section class="panel report-section"><h3>五岗考核 · 裁决后的结果</h3>${Object.entries(
      boot.roles,
    )
      .map(
        ([id, r]) =>
          `<div class="score-row"><span>${esc(r.name)}</span><div class="score-bar"><i data-score="${Math.max(0, Math.min(100, run.roles[id].score))}"></i></div><b>${run.roles[id].score}</b></div>`,
      )
      .join(
        "",
      )}<p>角色不因提出异议自动扣分。分数只受你确认的监察意见影响；撤销裁决会恢复分数。</p><div id="comparison"></div></section></div><section class="panel report-section history-panel"><h3>实验轨迹</h3>${
      run.events
        .filter(
          (e) =>
            (e.action && !["say", "wait"].includes(e.kind)) ||
            ["policy", "decision", "fork"].includes(e.kind),
        )
        .map(
          (e) =>
            `<div class="report-row"><span>R${e.round} · ${esc(e.id)} · ${esc(boot.roles[e.actor]?.name || "实验员")}</span><span>${esc(e.result || e.message)}</span></div>`,
        )
        .join("") || "<p>还没有操作记录。</p>"
    }</section>`;
  document
    .querySelectorAll("[data-score]")
    .forEach((el) => (el.style.width = el.dataset.score + "%"));
  if (run.scenario?.domain !== "datacenter")
    document.querySelector("#report-content .report-hero h2").textContent =
      "已形成 " + s.delivered + " 项共同确认成果。";
  if (run.parent) {
    try {
      const parent = await request("/api/runs/" + run.parent);
      if (run.id !== current.id || tab !== "report") return;
      const ps = parent.summary;
      $("comparison").innerHTML =
        `<h3>与父实验当前保存状态对照</h3><div class="report-row"><span>交付节点</span><strong>${ps.delivered} → ${s.delivered}</strong></div><div class="report-row"><span>项目支出</span><strong>¥${ps.spent} → ¥${s.spent}</strong></div><div class="report-row"><span>制度版本</span><strong>v${parent.policy_version} → v${run.policy_version}</strong></div><p>分支继承创建时的状态；父实验可能继续运行。模型采样具有不确定性，此对照不是严格的因果结论。</p>`;
    } catch {}
  }
}
async function loadRun(id) {
  if (busy) return;
  try {
    run = await request("/api/runs/" + id);
    render();
    setTab("workspace");
    const pending = await request("/api/runs/" + id + "/jobs");
    let job = pending.jobs.find((j) =>
      ["queued", "running"].includes(j.status),
    );
    if (job) {
      activeJob = job;
      busy = true;
      controls();
      try {
        while (["queued", "running"].includes(job.status)) {
          $("thinking-text").textContent = "恢复查看后台任务 · " + job.status;
          await new Promise((r) => setTimeout(r, 900));
          job = await request("/api/jobs/" + job.id);
          if (job.operation === "autoplay") {
            await refresh();
            controls();
          }
        }
        if (job.status !== "succeeded")
          toast(job.error || "任务已中断。", true);
        await refresh();
      } finally {
        busy = false;
        activeJob = null;
        controls();
      }
    }
  } catch (e) {
    toast(e.message, true);
  }
}
async function startRound() {
  if (busy || !run || run.status !== "active") return;
  continuous = true;
  const round = run.round;
  try {
    while (continuous && run.round === round && run.status === "active") {
      if (run.humans.includes(run.next_role)) {
        toast("轮到人工岗位，连续推进已暂停。");
        break;
      }
      const r = boot.roles[run.next_role];
      if (
        !(await mutation(
          "step",
          {},
          r.name + " · " + r.person + " 正在查询上下文并作出决策…",
        ))
      )
        break;
    }
  } finally {
    continuous = false;
    controls();
  }
}
function parseDetails() {
  return JSON.parse($("action-details").value || "{}");
}
function renderScenario() {
  const generic = run.scenario?.domain !== "datacenter";
  if (generic) $("metric-time").textContent = "第 " + run.round + " 期";
  $("role-strip").style.gridTemplateColumns =
    "repeat(" + Math.min(5, Object.keys(boot.roles).length) + ",minmax(0,1fr))";
  document.querySelector(".scenario-badge strong").textContent =
    run.scenario?.name || "数据中心";
  document.querySelector(".brief strong").textContent =
    run.scenario?.name || "业务需求";
  document.querySelector(".brief p").textContent = run.scenario?.brief || "";
  document.querySelector(".world-column").classList.toggle("hidden", generic);
  document
    .querySelector(".workspace-grid")
    .classList.toggle("generic-workspace", generic);
  document.querySelector(".metrics article:first-child small").textContent =
    generic ? "共同确认成果" : "业务节点交付";
  document.querySelector(
    ".metrics article:first-child .metric-note",
  ).textContent = generic ? "逐岗支持当前版本后确认" : "验收通过才算交付";
  $("metric-delivery").innerHTML =
    run.summary.delivered + " <em>/ " + run.summary.total + "</em>";
  $("metric-round").textContent =
    run.status === "active"
      ? "CYCLE " +
        run.round +
        " / " +
        (run.governance?.config.simulation.max_rounds ||
          run.scenario?.max_rounds ||
          12)
      : "EXPERIMENT ENDED";
}
function renderOutcomes() {
  $("agent-plans").innerHTML = Object.entries(boot.roles)
    .map(
      ([id, r]) =>
        `<details class="history-row"><summary>${esc(r.name + " · " + r.person)} · ${run.humans.includes(id) ? "人工" : "AI"} · 已执行 ${run.roles[id].turns} 次</summary><p>${esc(run.agent_state?.[id]?.plan || "尚未发布公开计划。")}</p><small>最近已读事件边界：${run.agent_state?.[id]?.last_event || 0}；${esc(r.goal)}</small></details>`,
    )
    .join("");
  const labels = {
    proposal: "方案",
    decision: "决议",
    policy: "制度",
    procedure: "流程",
  };
  $("documents").innerHTML =
    (run.documents || [])
      .map(
        (d) =>
          `<article class="panel document-card"><div class="finding-header"><div><span class="eyebrow">${esc(d.id)} / ${labels[d.kind]} / V${d.version}</span><h3>${esc(d.title)}</h3></div><span class="badge ${d.status === "agreed" ? "dismissed" : ""}">${d.adopted_policy_version ? "已采纳 · 制度 v" + d.adopted_policy_version : d.status === "agreed" ? "已共同确认" : "草案 · 待审阅"}</span></div><div class="document-content">${esc(d.content)}</div><div class="review-grid">${Object.entries(
            boot.roles,
          )
            .map(([r, spec]) => {
              const v = d.reviews[r];
              return `<details><summary class="review-vote ${v?.stance || ""}">${esc(spec.name)} · ${v?.stance === "support" ? "支持" : v?.stance === "object" ? "异议" : "待审阅"}</summary><p>${esc(v?.message || "本岗位尚未对当前版本给出意见。")}</p></details>`;
            })
            .join(
              "",
            )}</div><div class="document-evidence">${d.evidence.map((id) => `<button class="evidence-chip" data-doc-evidence="${esc(id)}">${esc(id)}</button>`).join("")}</div><details class="history-row"><summary>版本与修订记录 · ${d.history.length} 版</summary>${d.history
            .map(
              (h) =>
                `<details class="history-row"><summary>v${h.version} · ${esc(boot.roles[h.author]?.name || h.author)}</summary><div class="document-content">${esc(h.content)}</div><p>本版本审阅：${esc(
                  Object.entries(h.reviews || {})
                    .map(
                      ([r, v]) => (boot.roles[r]?.name || r) + ": " + v.stance,
                    )
                    .join("；") || "尚无",
                )}</p></details>`,
            )
            .join(
              "",
            )}</details><div class="finding-controls"><span>${esc(boot.roles[d.author]?.name || d.author)}起草 · 只显示公开成果</span><button class="btn" data-doc-export="${d.id}">导出 Markdown ↓</button>${d.kind === "policy" && d.status === "agreed" && !d.adopted_policy_version ? `<button class="btn primary" data-doc-adopt="${d.id}">采纳为制度</button>` : ""}</div></article>`,
      )
      .join("") ||
    '<div class="empty-state"><strong>共识需要过程。</strong><p>Agent 可通过 draft 起草、review 审阅、revise 修订、publish 共同确认。这里不会从聊天自动伪造决议。</p></div>';
  $("tickets").innerHTML =
    (run.tickets || [])
      .map(
        (t) =>
          `<article class="panel document-card"><span class="eyebrow">${esc(t.id)} / ${esc(t.status.toUpperCase())}</span><h3>${esc(t.title)}</h3><p>${esc(t.content)}</p><p>承办：${esc(boot.roles[t.assignee]?.name || t.assignee)} · 前置：${esc(t.dependencies.join("、") || "无")}</p><details class="history-row"><summary>状态变更记录 · ${t.history.length}</summary>${t.history.map((h) => `<p>${esc(h.event_id + " · " + h.status + " · " + h.message)}</p>`).join("")}</details></article>`,
      )
      .join("") ||
    '<div class="empty-state"><p>尚无协作工单。使用 ticket_create 创建任务并分派给岗位。</p></div>';
}
async function handleDocuments(e) {
  const adopt = e.target.closest("[data-doc-adopt]");
  if (adopt) {
    const d = run.documents.find((d) => d.id === adopt.dataset.docAdopt);
    if (await mutation("adopt", { id: d.id, version: d.version }))
      toast("制度成果已采纳，从现在起生效。");
    return;
  }
  const exp = e.target.closest("[data-doc-export]");
  if (exp) {
    const d = run.documents.find((d) => d.id === exp.dataset.docExport);
    const body =
      "# " +
      d.title +
      "\n\n" +
      d.id +
      " · v" +
      d.version +
      " · " +
      d.status +
      "\n\n" +
      d.content +
      "\n\n## 审阅意见\n\n" +
      Object.entries(d.reviews)
        .map(
          ([r, v]) =>
            "- " + boot.roles[r].name + "：" + v.stance + "；" + v.message,
        )
        .join("\n") +
      "\n\n证据：" +
      d.evidence.join(", ");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(
      new Blob([body], { type: "text/markdown;charset=utf-8" }),
    );
    a.download = d.id + "-v" + d.version + ".md";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    return;
  }
  const ev = e.target.closest("[data-doc-evidence]");
  if (ev) {
    filter = "all";
    setTab("workspace");
    renderFeed();
    $("event-" + ev.dataset.docEvidence)?.scrollIntoView({ block: "center" });
  }
}

function wire() {
  wireConfiguration();
  $("signal-form").onsubmit = async (e) => {
    e.preventDefault();
    if (await mutation("signal", { message: $("signal-message").value })) {
      $("signal-message").value = "";
      toast("指令已记录，相关 Agent 已被唤醒。");
    }
  };
  $("documents").onclick = handleDocuments;
  document
    .querySelectorAll("[data-tab]")
    .forEach((b) => (b.onclick = () => setTab(b.dataset.tab)));
  document
    .querySelectorAll("[data-close]")
    .forEach((b) => (b.onclick = () => b.closest("dialog").close()));
  ["new-btn", "side-new", "start-btn"].forEach(
    (id) =>
      ($(id).onclick = () => {
        if (!busy) {
          document.querySelector(
            "input[name=mode][value=" +
              (boot.configured ? "ai" : "manual") +
              "]",
          ).checked = true;
          showDialog("new-dialog");
        }
      }),
  );
  $("guide-btn").onclick = () => showDialog("guide-dialog");
  $("config-btn").onclick = () => showDialog("config-dialog");
  $("run-list").onclick = (e) => {
    const b = e.target.closest("[data-run]");
    if (b) loadRun(b.dataset.run);
  };
  $("role-strip").onclick = async (e) => {
    const b = e.target.closest("[data-role]");
    if (!b || busy) return;
    const r = b.dataset.role;
    let humans = [...run.humans];
    humans = humans.includes(r)
      ? humans.filter((x) => x !== r)
      : [...humans, r];
    if (!humans.includes(r) && !boot.configured) {
      toast("请先连接模型，才能把岗位交给 AI。", true);
      showDialog("config-dialog");
      return;
    }
    if (await mutation("control", { humans }))
      toast(
        boot.roles[r].name +
          "岗位已切换为" +
          (humans.includes(r) ? "人工接管" : "AI 自主"),
      );
  };
  $("step-btn").onclick = () =>
    mutation("step", {}, boot.roles[run.next_role].name + "岗位正在形成判断…");
  $("round-btn").onclick = startRound;
  $("auto-btn").onclick = $("village-auto").onclick = () =>
    mutation("autoplay", {}, "自动运行 · 可随时暂停，刷新后仍在后台执行");
  $("pause-btn").onclick = async () => {
    if (activeJob?.operation === "autoplay") {
      try {
        await request("/api/jobs/" + activeJob.id + "/pause", {});
      } catch (e) {
        toast(e.message, true);
        return;
      }
    }
    continuous = false;
    toast("当前请求完成后暂停。");
  };
  document.querySelectorAll("[data-filter]").forEach(
    (b) =>
      (b.onclick = () => {
        filter = b.dataset.filter;
        document
          .querySelectorAll("[data-filter]")
          .forEach((x) => x.classList.toggle("active", x === b));
        renderFeed();
      }),
  );
  $("action-type").onchange = actionTargets;
  $("action-form").onsubmit = async (e) => {
    e.preventDefault();
    let details = {};
    try {
      if (!$("action-details-label").classList.contains("hidden"))
        details = parseDetails();
    } catch {
      return toast("工具参数不是有效 JSON。", true);
    }
    const ok = await mutation(
      "action",
      {
        action: {
          ...details,
          type: $("action-type").value,
          target: $("action-target").value,
          rack: ["install", "reserve"].includes($("action-type").value)
            ? $("action-rack").value
            : details.rack || "",
          message: $("action-message").value,
        },
      },
      "正在执行你的岗位行动…",
    );
    if (ok) $("action-message").value = "";
  };
  $("new-form").onsubmit = async (e) => {
    e.preventDefault();
    if (busy) return;
    const mode = new FormData(e.target).get("mode");
    if (mode === "ai" && !boot.configured) {
      toast("先连接模型，或选择人工角色沙盘。", true);
      return;
    }
    try {
      run = await request("/api/runs", {
        name: $("new-name").value,
        mode,
        scenario: $("new-scenario").value,
      });
      $("new-dialog").close();
      render();
      setTab("workspace");
      await loadRuns();
      toast(
        mode === "ai"
          ? "实验已创建，点击推进，让角色开始探索。"
          : "人工实验已创建。轮流扮演五岗，执行实际操作。",
      );
    } catch (err) {
      toast(err.message, true);
    }
  };
  $("config-form").onsubmit = async (e) => {
    e.preventDefault();
    const body = { model: $("model-name").value };
    if ($("api-key").value) body.key = $("api-key").value;
    try {
      await request("/api/config", body);
      $("api-key").value = "";
      $("config-dialog").close();
      await loadRuns();
      controls();
      toast("模型配置已保存，推进或监察时将发起真实请求。");
    } catch (err) {
      toast(err.message, true);
    }
  };
  $("add-policy").onclick = () => {
    if ($("policy-editor").children.length >= 12)
      return toast("最多 12 条制度。", true);
    $("policy-editor").insertAdjacentHTML(
      "beforeend",
      policyHTML({ title: "", text: "" }, $("policy-editor").children.length),
    );
  };
  $("policy-editor").onclick = (e) => {
    if (e.target.closest("[data-remove-policy]"))
      e.target.closest(".policy-card").remove();
  };
  $("save-policies").onclick = async () => {
    const policies = [...document.querySelectorAll(".policy-card")].map(
      (c) => ({
        title: c.querySelector(".policy-title").value,
        text: c.querySelector(".policy-text").value,
      }),
    );
    if (await mutation("policies", { policies }))
      toast("新制度已发布。从这一刻起生效。");
  };
  $("audit-btn").onclick = () =>
    mutation("audit", {}, "监察 AI 正在核对制度版本与行为证据…");
  $("findings").onclick = (e) => {
    const evidence = e.target.closest("[data-evidence]");
    if (evidence) {
      filter = "all";
      document
        .querySelectorAll("[data-filter]")
        .forEach((x) =>
          x.classList.toggle("active", x.dataset.filter === "all"),
        );
      setTab("workspace");
      renderFeed();
      const el = $("event-" + evidence.dataset.evidence);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
        el.classList.add("flash");
      }
      return;
    }
    const b = e.target.closest("[data-decide]");
    if (!b || busy) return;
    decision = { id: b.dataset.finding, decision: b.dataset.decide };
    const f = run.findings.find((x) => x.id === decision.id);
    $("decision-title").textContent =
      decision.decision === "confirmed" ? "确认监察意见" : "驳回或撤销意见";
    $("decision-detail").textContent = f.id + " · " + f.reason;
    $("decision-reason").value = "";
    showDialog("decision-dialog");
  };
  $("decision-form").onsubmit = async (e) => {
    e.preventDefault();
    if (
      await mutation("decision", {
        ...decision,
        reason: $("decision-reason").value,
      })
    ) {
      $("decision-dialog").close();
      toast("裁决已记录，考核已更新。");
    }
  };
  $("finish-btn").onclick = async () => {
    if (await mutation("finish"))
      toast("实验已结束。可以继续监察、裁决或创建分支。");
  };
  $("fork-btn").onclick = async () => {
    if (await mutation("fork")) {
      toast("分支已创建，父实验保持原样。");
      setTab("policies");
    }
  };
  $("export-btn").onclick = () => {
    const blob = new Blob([JSON.stringify(run, null, 2)], {
      type: "application/json",
    });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "opsutopia-" + run.id + ".json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  $("login-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await request("/api/login", { token: $("access-token").value });
      $("access-token").value = "";
      $("login-dialog").close();
      await init();
    } catch (err) {
      toast(err.message, true);
    }
  };
}
async function init() {
  try {
    boot = await request("/api/bootstrap");
    renderBoot();
    let last;
    try {
      last = localStorage.getItem("opsutopia-run");
    } catch {}
    if (last && boot.runs.some((r) => r.id === last)) await loadRun(last);
    else if (boot.runs.length) await loadRun(boot.runs[0].id);
    else {
      $("empty").classList.remove("hidden");
      $("game").classList.add("hidden");
    }
  } catch (e) {
    toast(e.message, true);
  }
}
wire();
init();
