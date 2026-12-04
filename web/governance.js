"use strict";
let configurationDraft = null,
  configurationRun = null,
  configurationVersion = null,
  editingRole = null;
const mechanismLabels = {
  enabled: "启用机制",
  initial: "新关系的初始信任",
  completion_bonus: "核验履约后的信任增加",
  overdue_loss: "自动超期信任减少值",
  auto_overdue_loss: "超期时自动减信任（不判断免责，默认关闭）",
  review_delta_limit: "单次专业评价最大增减",
  require_evidence: "专业评价必须引用证据",
  minimum_capacity: "债务占用后保留的最低工作点",
  max_open_per_role: "每岗最多未结承诺",
  max_horizon: "承诺最远期限（周期）",
  max_rounds: "实验周期上限",
  max_penalty: "单项监察建议最高扣分",
};
const roleFieldLabels = {
  name: "岗位名称",
  person: "角色姓名",
  goal: "岗位目标",
  bottom_lines: "专业底线（每行一条）",
  negotiable: "可谈判条件（每行一条）",
  autonomous_scope: "自主决定范围",
  long_term: "长期收益与代价",
  resource_scope: "可操作资源 ID（每行一项，* 为全部）",
  rack_scope: "可操作机柜 ID（每行一项，* 为全部）",
  capacity: "每周期基础工作点",
};
function resetConfiguration(value) {
  configurationDraft = structuredClone(value || run.governance.config);
  configurationRun = run.id;
  configurationVersion = run.governance.version;
  editingRole = Object.keys(configurationDraft.roles)[0];
}
function renderConfiguration() {
  if (
    !configurationDraft ||
    configurationRun !== run.id ||
    configurationVersion !== run.governance.version
  )
    resetConfiguration();
  $("configuration-version").textContent =
    "已发布 v" +
    run.governance.version +
    " · 表单修改为草稿，发布后才影响后续行动";
  $("configuration-presets").innerHTML = run.governance_presets
    .map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`)
    .join("");
  $("contract-role").innerHTML = Object.entries(configurationDraft.roles)
    .map(
      ([id, c]) =>
        `<option value="${esc(id)}">${esc(c.name + " · " + c.person)}</option>`,
    )
    .join("");
  $("contract-role").value = editingRole;
  renderContractRole();
  renderMechanisms();
  renderConfigurationHistory();
  renderRelationshipLedger();
}
function renderContractRole() {
  const c = configurationDraft.roles[editingRole];
  $("contract-fields").innerHTML = Object.entries(roleFieldLabels)
    .map(
      ([key, label]) =>
        `<label>${label}${key === "capacity" ? `<input type="number" min="0" max="24" data-contract-field="${key}" value="${c[key]}">` : ["name", "person"].includes(key) ? `<input maxlength="40" data-contract-field="${key}" value="${esc(c[key])}">` : `<textarea rows="${["bottom_lines", "negotiable"].includes(key) ? 4 : 3}" maxlength="4000" data-contract-field="${key}">${esc(Array.isArray(c[key]) ? c[key].join("\n") : c[key])}</textarea>`}</label>`,
    )
    .join("");
  $("contract-tools").innerHTML = Object.entries(run.action_catalog)
    .map(
      ([id, t]) =>
        `<label><input type="checkbox" data-tool="${esc(id)}" ${c.allowed_tools.includes(id) ? "checked" : ""}><span>${esc(t.label)}<small>${esc(id)}</small></span></label>`,
    )
    .join("");
}
function captureConfiguration() {
  if (!configurationDraft || !editingRole) return;
  const c = configurationDraft.roles[editingRole];
  document.querySelectorAll("[data-contract-field]").forEach((el) => {
    const key = el.dataset.contractField;
    c[key] = [
      "bottom_lines",
      "negotiable",
      "resource_scope",
      "rack_scope",
    ].includes(key)
      ? el.value
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean)
      : key === "capacity"
        ? Number(el.value)
        : el.value.trim();
  });
  c.allowed_tools = [...document.querySelectorAll("[data-tool]:checked")].map(
    (el) => el.dataset.tool,
  );
  document.querySelectorAll("[data-mechanism]").forEach((el) => {
    const [section, key] = el.dataset.mechanism.split(".");
    let parent =
      section === "root"
        ? configurationDraft.mechanisms
        : section === "simulation"
          ? configurationDraft.simulation
          : configurationDraft.mechanisms[section];
    parent[key] = el.type === "checkbox" ? el.checked : Number(el.value);
  });
  document
    .querySelectorAll("[data-tool-cost]")
    .forEach(
      (el) =>
        (configurationDraft.mechanisms.capacity.costs[el.dataset.toolCost] =
          Number(el.value)),
    );
  configurationDraft.workflow = {
    enabled: $("workflow-enabled").checked,
    enforce: $("workflow-enforce").checked,
    reviewers: $("workflow-reviewers")
      .value.split(",")
      .map((x) => x.trim())
      .filter(Boolean),
    operations: $("workflow-operations")
      .value.split(",")
      .map((x) => x.trim())
      .filter(Boolean),
  };
  configurationDraft.mechanisms.debt.carrying_cost = JSON.parse(
    $("debt-kind-costs").value,
  );
}
function renderMechanisms() {
  const flow = configurationDraft.workflow || {
    enabled: false,
    enforce: false,
    reviewers: [],
    operations: [],
  };
  $("workflow-editor").className = "workflow-editor";
  $("workflow-editor").innerHTML =
    `<h3>变更审批流程</h3><label><input id="workflow-enabled" type="checkbox" ${flow.enabled ? "checked" : ""}>启用正式变更工单</label><label><input id="workflow-enforce" type="checkbox" ${flow.enforce ? "checked" : ""}>未审批时阻止执行（关闭则留痕供监察）</label><label>审批岗位 ID，英文逗号分隔<input id="workflow-reviewers" value="${esc(flow.reviewers.join(","))}" placeholder="facilities,security,director"></label><label>纳入流程的工具 ID，英文逗号分隔<input id="workflow-operations" value="${esc(flow.operations.join(","))}" placeholder="install,configure,baseline,secure"></label><small>修订后旧审批失效。审批约束可以改，但物理容量仍需真实验证。</small>`;

  const m = {
    ...configurationDraft.mechanisms,
    simulation: configurationDraft.simulation,
  };
  $("mechanism-fields").innerHTML =
    Object.entries({
      trust: "定向信任",
      capacity: "工作容量",
      debt: "维护债务",
      commitments: "承诺账本",
      simulation: "实验时间（不改变业务承诺）",
    })
      .map(
        ([group, title]) =>
          `<section class="mechanism-section"><h3>${title}</h3><div class="mechanism-grid">${Object.entries(
            m[group],
          )
            .filter(([_, v]) => typeof v !== "object")
            .map(
              ([key, value]) =>
                `<label>${mechanismLabels[key] || esc(key)}<input data-mechanism="${group}.${key}" type="${typeof value === "boolean" ? "checkbox" : "number"}" ${typeof value === "boolean" ? (value ? "checked" : "") : `value="${value}" min="0" max="100"`}></label>`,
            )
            .join("")}</div></section>`,
      )
      .join("") +
    `<label>单项监察建议最高扣分<input type="number" min="0" max="30" value="${m.max_penalty}" data-mechanism="root.max_penalty"></label>`;
  $("tool-costs").innerHTML = Object.entries(run.action_catalog)
    .map(
      ([id, t]) =>
        `<label>${esc(t.label)}<input type="number" min="0" max="24" data-tool-cost="${esc(id)}" value="${m.capacity.costs[id] || 0}"></label>`,
    )
    .join("");
  $("debt-kind-costs").value = JSON.stringify(m.debt.carrying_cost, null, 2);
}
function renderConfigurationHistory() {
  $("configuration-history").innerHTML = run.governance.history
    .slice()
    .reverse()
    .map(
      (h) =>
        `<details class="history-row"><summary>配置 v${h.version} · E${h.at_event} 之后生效</summary><button class="btn" data-configuration-history="${h.version}">载入此版为草稿</button><pre>${esc(JSON.stringify(h.config, null, 2))}</pre></details>`,
    )
    .join("");
}
function renderRelationshipLedger() {
  const r = run.relationships,
    m = run.governance.config.mechanisms;
  $("capacity-ledger").innerHTML = Object.entries(run.governance.config.roles)
    .map(([id, c]) => {
      const usage = r.capacity_usage[id];
      const used = usage?.round === run.round ? usage.used : 0;
      const burden = m.debt.enabled
        ? r.debts
            .filter((d) => d.owner === id && d.status !== "resolved")
            .reduce((s, d) => s + (m.debt.carrying_cost[d.kind] || 0), 0)
        : 0;
      const effective = Math.max(
        Math.min(c.capacity, m.debt.minimum_capacity),
        c.capacity - burden,
      );
      return `<div class="report-row"><span>${esc(c.name)}</span><strong>已用 ${used} / 可用 ${effective} · 债务负担 ${burden}${m.capacity.enabled ? "" : "（容量检查关闭）"}</strong></div>`;
    })
    .join("");
  $("commitment-ledger").innerHTML =
    r.commitments
      .map(
        (c) =>
          `<details class="history-row"><summary>${esc(c.id + " · " + c.title + " · " + c.status)} · 周期 ${c.due_round}</summary><p>${esc(boot.roles[c.owner]?.name)} → ${esc(boot.roles[c.beneficiary]?.name)}<br>${esc(c.content)}</p><p>证据：${esc(c.evidence.join("、") || "尚未提交")}</p>${c.extension ? `<p>待确认延期：${c.extension.due_round} · ${esc(c.extension.reason)}</p>` : ""}<pre>${esc(JSON.stringify(c.history, null, 2))}</pre></details>`,
      )
      .join("") ||
    "<p>暂无承诺。角色可用 commitment_create 明确本人承诺及期限。</p>";
  $("debt-ledger").innerHTML =
    r.debts
      .map(
        (d) =>
          `<details class="history-row"><summary>${esc(d.id + " · " + d.title + " · " + d.status)}</summary><p>责任：${esc(boot.roles[d.owner]?.name)} · 类型：${esc(d.kind)} · 当前每周期负担 ${m.debt.carrying_cost[d.kind] || 0}<br>${esc(d.content)}</p><p>登记证据：${esc(d.evidence.join("、"))}<br>整改证据：${esc(d.resolution_evidence.join("、") || "待提交")}</p><pre>${esc(JSON.stringify(d.history, null, 2))}</pre></details>`,
      )
      .join("") ||
    "<p>暂无显式维护债务。临时措施可登记，整改需其他岗位核验。</p>";
  $("trust-ledger").innerHTML =
    Object.entries(r.trust)
      .map(([key, s]) => {
        const [a, b] = key.split(">");
        return `<div class="report-row"><span>${esc(boot.roles[a]?.name)} → ${esc(boot.roles[b]?.name)}</span><strong>事实 ${s.facts} · 履约 ${s.promise} · 专业 ${s.competence}</strong></div>`;
      })
      .join("") ||
    "<p>尚无关系评价。新关系使用当前初始信任，修改初始值不会重置旧关系。</p>";
  $("trust-history").textContent = JSON.stringify(r.trust_history, null, 2);
}
function wireConfiguration() {
  $("contract-role").onchange = () => {
    try {
      captureConfiguration();
      editingRole = $("contract-role").value;
      renderContractRole();
    } catch (e) {
      toast("参数 JSON 无效，请先修正：" + e.message, true);
      $("contract-role").value = editingRole;
    }
  };
  $("configuration-load-preset").onclick = () => {
    const p = run.governance_presets.find(
      (p) => p.id === $("configuration-presets").value,
    );
    resetConfiguration(p.config);
    renderConfiguration();
    toast("已载入预设草稿，检查后发布才会生效。");
  };
  $("configuration-reset").onclick = () => {
    resetConfiguration();
    renderConfiguration();
  };
  $("configuration-save").onclick = async () => {
    try {
      captureConfiguration();
      if (await mutation("configuration", { config: configurationDraft })) {
        resetConfiguration();
        renderConfiguration();
        toast("新配置已发布，后续行为使用新版本。");
      }
    } catch (e) {
      toast("配置参数无效：" + e.message, true);
    }
  };
  $("configuration-export").onclick = () => {
    try {
      captureConfiguration();
      const link = document.createElement("a");
      link.href = URL.createObjectURL(
        new Blob([JSON.stringify(configurationDraft, null, 2)], {
          type: "application/json",
        }),
      );
      link.download = "opsutopia-configuration-draft.json";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    } catch (e) {
      toast(e.message, true);
    }
  };
  $("configuration-import").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      if (f.size > 262144) throw new Error("导入配置超过 256KB。");
      const value = JSON.parse(await f.text());
      if (
        !value.roles ||
        !value.mechanisms ||
        Object.keys(value.roles).sort().join() !==
          Object.keys(run.governance.config.roles).sort().join()
      )
        throw new Error("配置必须包含当前场景的相同岗位 ID。");
      const checked = await request(
        "/api/runs/" + run.id + "/configuration_validate",
        { config: value },
      );
      resetConfiguration(checked.config);
      renderConfiguration();
      toast("已导入草稿，发布时将进行服务端完整校验。");
    } catch (err) {
      toast("导入失败：" + err.message, true);
    } finally {
      e.target.value = "";
    }
  };
  $("configuration-history").onclick = (e) => {
    const b = e.target.closest("[data-configuration-history]");
    if (b) {
      resetConfiguration(
        run.governance.history.find(
          (h) => h.version === Number(b.dataset.configurationHistory),
        ).config,
      );
      renderConfiguration();
      toast("历史版本已作为新草稿载入；发布不会改写旧历史。");
    }
  };
}
