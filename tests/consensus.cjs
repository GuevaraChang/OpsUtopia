const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    ...(process.env.CHROMIUM_PATH
      ? { executablePath: process.env.CHROMIUM_PATH }
      : {}),
    headless: true,
    args: ["--no-sandbox"],
  });
  const p = await b.newPage({ viewport: { width: 1512, height: 1060 } });
  let errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.goto(process.env.OPSUTOPIA_URL || "http://127.0.0.1:3001");
  await p.locator("#new-btn").click();
  await p.locator("#new-scenario").selectOption("product-studio");
  await p.locator("input[name=mode][value=manual]").check();
  await p.locator("#new-name").fill("共识成果 · 人工验收");
  await p.locator("#new-form button[type=submit]").click();
  await p.waitForSelector("#action-form:not(.hidden)");
  async function action(type, target, extra, message) {
    const count = await p.locator(".feed-event").count();
    await p.locator("#action-type").selectOption(type);
    await p.locator("#action-target").selectOption(target);
    if (extra) await p.locator("#action-details").fill(JSON.stringify(extra));
    await p.locator("#action-message").fill(message);
    await p.locator("#action-form button").click();
    await p.waitForFunction(
      (n) => document.querySelectorAll(".feed-event").length > n,
      count,
    );
  }
  await action(
    "draft",
    "all",
    {
      document_type: "policy",
      title: "共同的发布制度",
      content:
        "发布前应明确验收条件、责任与回退方案，各岗位独立审阅，发生异议时协商解决。",
      evidence: ["E1"],
    },
    "产品起草制度，请各岗位独立审阅。",
  );
  for (let i = 0; i < 5; i++)
    await action(
      "review",
      "D1",
      { stance: "support" },
      "审阅当前版本，认可职责与验收范围。",
    );
  await action("publish", "D1", null, "各岗位均已支持，确认此版本。");
  await p.locator("[data-tab=outcomes]").click();
  await p.waitForSelector(".document-card");
  assert.match(await p.locator("#documents").innerText(), /已共同确认/);
  await p.locator("[data-doc-adopt=D1]").click();
  await p.waitForFunction(() =>
    document.querySelector("#run-id").textContent.includes("V2"),
  );
  assert.match(await p.locator("#documents").innerText(), /已采纳/);
  if (process.env.OPSUTOPIA_SCREENSHOT)
    await p.screenshot({
      path: process.env.OPSUTOPIA_SCREENSHOT,
      fullPage: true,
    });
  await p.reload();
  await p.waitForSelector("#game:not(.hidden)");
  await p.locator("[data-tab=outcomes]").click();
  assert.match(await p.locator("#documents").innerText(), /共同的发布制度/);
  await p.setViewportSize({ width: 390, height: 844 });
  assert.ok(
    await p.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  );
  assert.deepEqual(errors, []);
  console.log(
    "PASS cross-scenario roles, draft, five actual votes, publish, explicit policy adoption, persistence, mobile.",
  );
  await b.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
