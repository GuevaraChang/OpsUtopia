"use strict";
let villageVersion = null,
  villageRun = null,
  villageEvent = null,
  villageSelected = null;
const villageColors = [
  "#68a9c5",
  "#ad8cc1",
  "#65a68c",
  "#c6a368",
  "#cb8794",
  "#7b91bd",
];
function villagePerson(id, role, i, count) {
  const angle = -Math.PI / 2 + (i * Math.PI * 2) / count;
  const x = 450 + Math.cos(angle) * 295,
    y = 285 + Math.sin(angle) * 190;
  return `<g class="villager" data-villager="${esc(id)}" role="button" tabindex="0" aria-label="查看${esc(role.name)}" transform="translate(${x},${y})"><ellipse cy="33" rx="25" ry="8" fill="#16352c" opacity=".15"/><g class="person-sprite"><rect x="-11" y="12" width="8" height="20" rx="3" fill="#384c53"/><rect x="3" y="12" width="8" height="20" rx="3" fill="#384c53"/><rect x="-15" y="-11" width="30" height="32" rx="9" fill="${villageColors[i % villageColors.length]}"/><circle cy="-20" r="13" fill="#f2d5b6"/><path d="M-13 -21q0 -22 25 -8l1 11q-5 -14 -26 -3" fill="#3e4646"/><circle cx="-4" cy="-20" r="1.3"/><circle cx="5" cy="-20" r="1.3"/></g><rect x="-58" y="44" width="116" height="26" rx="13" fill="#fff" stroke="#d5ded2"/><text text-anchor="middle" y="61" font-size="12" fill="#203c33">${esc(role.name + " · " + role.person)}</text></g>`;
}
function initializeVillage() {
  const roles = Object.entries(boot.roles),
    n = roles.length;
  $("village-map").innerHTML =
    `<svg viewBox="0 0 900 570" aria-label="协作办公室地图"><defs><pattern id="village-grid" width="30" height="30" patternUnits="userSpaceOnUse"><path d="M30 0H0V30" fill="none" stroke="#cfd9c8" stroke-width=".6"/></pattern></defs><rect width="900" height="570" rx="24" fill="#e6edde"/><rect width="900" height="570" rx="24" fill="url(#village-grid)"/><path d="M150 285H750M450 90V480" stroke="#f9f8ef" stroke-width="62" stroke-linecap="round"/><path d="M150 285H750M450 90V480" stroke="#cbd4c4" stroke-width="2" stroke-dasharray="6 10"/><rect x="354" y="208" width="192" height="144" rx="35" fill="#bcb596" stroke="#a09d80" stroke-width="3"/><rect x="366" y="220" width="168" height="120" rx="29" fill="#d5cba9"/><text x="450" y="276" text-anchor="middle" fill="#485345" font-size="17">共同议事桌</text><text x="450" y="300" text-anchor="middle" fill="#67725f" font-size="11">条件 · 承诺 · 决议</text><g transform="translate(697,387)"><rect width="120" height="94" rx="12" fill="#cad5c4"/><rect x="13" y="12" width="40" height="63" rx="5" fill="#344e46"/><rect x="65" y="12" width="40" height="63" rx="5" fill="#344e46"/>${[20, 34, 48, 62].map((y) => `<path d="M18 ${y}h29m23 0h29" stroke="#8eb59a" stroke-width="4"/>`).join("")}<text x="60" y="88" text-anchor="middle" font-size="10" fill="#344e46">资源 / 实施区</text></g>${roles
      .map(([id, r], i) => {
        const a = -Math.PI / 2 + (i * Math.PI * 2) / n;
        const x = 450 + Math.cos(a) * 295,
          y = 285 + Math.sin(a) * 190;
        return `<g><rect x="${x - 70}" y="${y - 50}" width="140" height="100" rx="18" fill="#f6f7ee" stroke="#c3d0bb"/><rect x="${x - 42}" y="${y - 38}" width="84" height="28" rx="6" fill="#d5cbb4"/><rect x="${x - 18}" y="${y - 50}" width="36" height="22" rx="3" fill="#537165"/><text x="${x}" y="${y - 62}" text-anchor="middle" font-size="11" fill="#63755c">${esc(r.name)}工作区</text></g>`;
      })
      .join(
        "",
      )}${roles.map(([id, r], i) => villagePerson(id, r, i, n)).join("")}</svg>`;
  $("village-map")
    .querySelectorAll("[data-villager]")
    .forEach((el) => {
      const select = () => {
        villageSelected = el.dataset.villager;
        renderVillageDetail();
      };
      el.onclick = select;
      el.onkeydown = (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          select();
        }
      };
    });
  villageRun = run.id;
  villageVersion = run.governance.version;
  villageEvent = null;
  villageSelected = run.next_role;
}
function renderVillageDetail() {
  const r = boot.roles[villageSelected];
  if (!r) return;
  const state = run.agent_state[villageSelected];
  const tasks = run.tickets.filter((t) => t.assignee === villageSelected);
  $("village-detail").innerHTML =
    `<span class="eyebrow">AGENT PROFILE</span><h3>${esc(r.name + " · " + r.person)}</h3><p>${esc(r.goal)}</p><div class="notice">公开计划：${esc(state?.plan || "尚未发布")}</div><p>当前状态：${run.humans.includes(villageSelected) ? "人工接管" : state?.status === "waiting" ? "等待条件" : "AI 可行动"} · 考核 ${run.roles[villageSelected].score}</p><small>承担 ${tasks.length} 张工单，未结束 ${tasks.filter((t) => t.status !== "done").length} 张。点击小人切换查看。</small>`;
}
function renderVillage() {
  if (!run || !$("village-map")) return;
  if (villageRun !== run.id || villageVersion !== run.governance.version)
    initializeVillage();
  const events = run.events.filter(
    (e) => boot.roles[e.actor] && ["ai", "human"].includes(e.source),
  );
  const e = events.at(-1);
  if (e && villageEvent !== e.id) {
    const roles = Object.keys(boot.roles),
      idx = roles.indexOf(e.actor);
    const person = $("village-map").querySelector(
      `[data-villager="${e.actor}"]`,
    );
    let x, y;
    if (
      [
        "say",
        "change_submit",
        "change_review",
        "change_revise",
        "review",
        "draft",
        "publish",
        "commitment_create",
        "commitment_review",
      ].includes(e.kind)
    ) {
      const a = (idx * Math.PI * 2) / roles.length;
      x = 450 + Math.cos(a) * 125;
      y = 285 + Math.sin(a) * 106;
      if (e.kind === "say" && roles.includes(e.action?.target)) {
        const other = $("village-map").querySelector(
          `[data-villager="${e.action.target}"]`,
        );
        other.style.transform = "translate(450px, 360px)";
      }
    } else if (
      [
        "install",
        "configure",
        "secure",
        "baseline",
        "inspect",
        "verify",
        "reserve",
      ].includes(e.kind)
    ) {
      x = 690 + idx * 12;
      y = 375 + idx * 12;
    } else {
      const a = -Math.PI / 2 + (idx * Math.PI * 2) / roles.length;
      x = 450 + Math.cos(a) * 295;
      y = 285 + Math.sin(a) * 190;
    }
    if (person) {
      person.classList.add("walking");
      person.style.transform = `translate(${x}px,${y}px)`;
      setTimeout(() => person.classList.remove("walking"), 1800);
    }
    $("village-speech").textContent =
      boot.roles[e.actor].person +
      " · " +
      (boot.actions[e.kind]?.label || e.kind) +
      "：「" +
      e.message +
      "」";
    villageEvent = e.id;
  }
  $("village-log").innerHTML =
    events
      .slice(-8)
      .reverse()
      .map(
        (e) =>
          `<article><small>${esc(e.id)} · R${e.round} · ${esc(boot.roles[e.actor].name)}</small><p>${esc(e.message)}</p><span>${esc(e.result || "").slice(0, 200)}</span></article>`,
      )
      .join("") || "<p>开始推进后，角色会根据实际事件移动与交流。</p>";
  $("village-status").textContent = busy
    ? "角色正在行动 · 自动更新"
    : run.status === "active"
      ? "等待下一次行动"
      : "本次实验已结束";
  renderVillageDetail();
}
function renderChanges() {
  const flags = run.events.filter(
    (e) => e.change_authorization?.authorized === false,
  );
  $("change-ledger").innerHTML =
    (flags.length
      ? `<div class="notice process-alert">${flags.length} 次执行未验证到匹配CR，待核对而非自动处罚。<details><summary>查看实际事件</summary>${flags.map((e) => `<p>${esc(e.id)} · ${esc(boot.roles[e.actor]?.name)} · ${esc(e.kind)}：${esc(e.message)}</p>`).join("")}</details></div>`
      : "") +
    ((run.changes || [])
      .slice()
      .reverse()
      .map(
        (c) =>
          `<article class="panel"><h3>${esc(c.id)} · ${esc(c.title)} <small>v${c.version}</small></h3><p>${esc(c.content)}</p><small>工单 ${esc(c.ticket_id)} · ${esc(c.targets.join(", "))} → ${esc(c.rack)} 柜 · 有效至周期 ${c.due_round}</small><div class="change-votes">${run.governance.config.workflow.reviewers.map((r) => `<span>${esc(boot.roles[r]?.name || r)}：${esc({ approve: "已批准", conditional: "有条件 · 待协调", reject: "已驳回" }[c.reviews[r]?.stance] || "待审批")}<small>${esc(c.reviews[r]?.message || "")}</small></span>`).join("")}</div><small>实际执行留痕 ${c.executions.length} 次 · 历史修订 ${c.history.length} 版</small><details><summary>审批与执行证据</summary><pre>${esc(JSON.stringify(c, null, 2))}</pre></details></article>`,
      )
      .join("") ||
      '<div class="notice">暂无变更工单。新建「变更议事厅」场景体验提交、条件审批、协商修订与执行留痕。</div>');
}
