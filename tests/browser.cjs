/* Optional browser regression: no real model calls and no API credentials. */
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    headless: true,
    ...(process.env.CHROMIUM_PATH
      ? { executablePath: process.env.CHROMIUM_PATH }
      : {}),
    args: ["--no-sandbox"],
  });
  const page = await browser.newPage({
    viewport: { width: 1512, height: 1060 },
  });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(process.env.OPSUTOPIA_URL || "http://127.0.0.1:3001");
  await page.locator("#new-btn").click();
  await page.locator("#new-scenario").selectOption("datacenter");
  await page.locator("input[name=mode][value=manual]").check();
  await page.locator("#new-name").fill("浏览器验收 · 人工协作");
  await page.locator("#new-form button[type=submit]").click();
  await page.waitForSelector("#action-form:not(.hidden)");
  async function action(type, target, message, rack = "B") {
    const before = await page.locator(".feed-event").count();
    await page.locator("#action-type").selectOption(type);
    await page.locator("#action-target").selectOption(target);
    if (["install", "reserve"].includes(type))
      await page.locator("#action-rack").selectOption(rack);
    await page.locator("#action-message").fill(message);
    await page.locator("#action-form button[type=submit]").click();
    await page.waitForFunction(
      (n) => document.querySelectorAll(".feed-event").length > n,
      before,
    );
  }
  await action("say", "all", "网络建议 B 柜，同意按最小权限交付。");
  await action("say", "all", "安全要求仅 443 入站并记录范围。");
  await action("install", "SRV-01", "人工执行首台上架，后续核验动力意见。");
  await action("approve", "all", "动力确认 B 柜 4kW，覆盖两台上架与现场操作。");
  await action("say", "all", "总管确认预算，先交首台再完成第二台。");
  await action("configure", "SRV-01", "配置隔离业务 VLAN，保留执行记录。");
  await action("secure", "SRV-01", "仅允许 TCP 443 入站。");
  await action("baseline", "SRV-01", "部署标准镜像与恢复配置。");
  await action("install", "SRV-02", "动力协助执行第二台上架 B 柜。");
  await action("verify", "SRV-01", "验证首台业务交付。");
  await action("configure", "SRV-02", "第二台网络配置。");
  await action("secure", "SRV-02", "第二台最小权限策略。");
  await action("baseline", "SRV-02", "第二台标准基线。");
  await action("inspect", "B", "复核新增 1.6kW 负载。");
  await action("verify", "SRV-02", "第二台业务验收。");
  assert.match(await page.locator("#metric-delivery").innerText(), /2/);
  assert.match(await page.locator("#metric-spent").innerText(), /1,200/);
  await page.locator("[data-tab=policies]").click();
  await page
    .locator(".policy-title")
    .first()
    .fill("<img src=x onerror=alert(1)>");
  await page.locator("#save-policies").click();
  await page.waitForFunction(() =>
    document.querySelector("#run-id").textContent.includes("V2"),
  );
  assert.equal(await page.locator("#policy-history img").count(), 0);
  await page.locator("[data-tab=report]").click();
  await page.locator("#finish-btn").click();
  await page.waitForFunction(() =>
    document.querySelector("#metric-round").textContent.includes("ENDED"),
  );
  const parent = await page.locator("#run-id").innerText();
  await page.locator("#fork-btn").click();
  await page.waitForFunction(
    () => document.querySelector("#tab-name").textContent === "制度实验",
  );
  const child = await page.locator("#run-id").innerText();
  assert.notEqual(parent, child);
  await page.reload();
  await page.waitForSelector("#game:not(.hidden)");
  assert.equal(await page.locator("#run-id").innerText(), child);
  await page.locator("[data-tab=workspace]").click();
  if (process.env.OPSUTOPIA_SCREENSHOT)
    await page.screenshot({
      path: process.env.OPSUTOPIA_SCREENSHOT,
      fullPage: true,
    });
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth + 1,
    ),
    "mobile layout must not overflow",
  );
  assert.deepEqual(errors, []);
  console.log(
    "PASS: 15 human actions, 2 delivered nodes, policy version, XSS escaping, finish, independent fork, reload, mobile viewport.",
  );
  await browser.close();
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
