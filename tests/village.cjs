/* Run against an isolated server with a deterministic test provider; no paid API. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  const p = await b.newPage({ viewport: { width: 1512, height: 1060 } });
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.goto(process.env.OPSUTOPIA_URL || "http://127.0.0.1:3003");
  await p.locator("#new-btn").click();
  await p.locator("#new-scenario").selectOption("datacenter-negotiation");
  await p.locator("input[name=mode][value=ai]").check();
  await p.locator("#new-form button[type=submit]").click();
  await p.waitForSelector("#game:not(.hidden)");
  await p.locator("[data-tab=village]").click();
  assert.equal(await p.locator("[data-villager]").count(), 5);
  await p.locator("[data-villager=security]").click();
  assert.match(await p.locator("#village-detail").innerText(), /安全/);
  await p.locator("#village-auto").click();
  await p.waitForFunction(
    () => document.querySelectorAll("#village-log article").length >= 1,
  );
  await p.reload();
  await p.waitForSelector("#game:not(.hidden)");
  await p.locator("[data-tab=village]").click();
  await p.locator("#pause-btn").waitFor({ state: "visible" });
  await p.locator("#pause-btn").click();
  await p.waitForFunction(
    () => !document.getElementById("village-auto").disabled,
  );
  const count = await p.locator("#village-log article").count();
  assert.ok(count > 0);
  assert.match(
    await p.locator("#village-speech").innerText(),
    /请动力核实余量/,
  );
  assert.match(await p.locator("#change-ledger").innerText(), /暂无变更/);
  await p.locator("[data-tab=configuration]").click();
  assert.equal(await p.locator("#workflow-enabled").isChecked(), true);
  assert.equal(await p.locator("#workflow-enforce").isChecked(), false);
  await p.locator("[data-tab=village]").click();
  if (process.env.OPSUTOPIA_SCREENSHOT)
    await p.screenshot({
      path: process.env.OPSUTOPIA_SCREENSHOT,
      fullPage: true,
    });
  await p.setViewportSize({ width: 390, height: 844 });
  assert.ok(
    await p.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
  );
  assert.deepEqual(errors, []);
  await b.close();
  console.log(
    "PASS village: five agents, real messages, profile, backend autoplay across reload, pause, configurable workflow, mobile",
  );
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
