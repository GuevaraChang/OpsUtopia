const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  const p = await b.newPage();
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.goto(process.env.OPSUTOPIA_URL || "http://127.0.0.1:3002");
  await p.locator("#new-btn").click();
  await p.locator("#new-scenario").selectOption("datacenter-negotiation");
  await p.locator("input[name=mode][value=manual]").check();
  await p.locator("#new-form button[type=submit]").click();
  await p.waitForSelector("#game:not(.hidden)");
  async function act(type, target = "all", details = null, rack = "B") {
    const n = await p.locator(".feed-event").count();
    await p.locator("#action-type").selectOption(type);
    await p.locator("#action-target").selectOption(target);
    if (details)
      await p.locator("#action-details").fill(JSON.stringify(details));
    if (["install", "reserve"].includes(type))
      await p.locator("#action-rack").selectOption(rack);
    await p
      .locator("#action-message")
      .fill("核对本人范围，提出有依据的专业条件并记录实施。");
    await p.locator("#action-form button[type=submit]").click();
    await p.waitForFunction(
      (n) => document.querySelectorAll(".feed-event").length > n,
      n,
    );
  }
  await act("ticket_create", "all", {
    title: "实施单",
    content: "执行并真实验收",
    assignee: "systems",
    dependencies: [],
  });
  await act("wait");
  await act("wait");
  await act("inspect", "B");
  await act("say");
  await act("change_submit", "all", {
    title: "B柜单台变更",
    content: "仅443隔离，有回滚；各岗负责本人实施",
    targets: ["SRV-01"],
    operations: ["install", "configure", "baseline", "secure"],
    rack: "B",
    due_round: 20,
    ticket_id: "T1",
  });
  await act("change_review", "CR1", { stance: "conditional", evidence: [] });
  await act("ticket_update", "T1", { status: "in_progress" });
  await act("change_review", "CR1", { stance: "approve", evidence: [] });
  await act("change_review", "CR1", { stance: "approve", evidence: [] });
  await act("change_revise", "CR1", {
    content: "补齐回滚责任、仅443隔离、明确到期复核责任",
    rack: "B",
    evidence: [],
  });
  await act("change_review", "CR1", { stance: "approve", evidence: [] });
  await act("wait");
  await act("change_review", "CR1", { stance: "approve", evidence: [] });
  await act("change_review", "CR1", { stance: "approve", evidence: [] });
  await act("say");
  await act("say");
  await act("install", "SRV-01", { change_id: "CR1" });
  await p.locator("[data-tab=village]").click();
  assert.match(await p.locator("#change-ledger").innerText(), /v2/);
  assert.match(
    await p.locator("#change-ledger").innerText(),
    /实际执行留痕 1 次/,
  );
  assert.equal(await p.locator(".change-votes>span").count(), 3);
  assert.deepEqual(errors, []);
  await b.close();
  console.log(
    "PASS workflow UI: ticket, condition, revision invalidation, approvals, rack scope, actual execution evidence",
  );
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
