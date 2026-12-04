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
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.goto(process.env.OPSUTOPIA_URL || "http://127.0.0.1:3001");
  await p.locator("#new-btn").click();
  await p.locator("#new-scenario").selectOption("datacenter");
  await p.locator("input[name=mode][value=manual]").check();
  await p.locator("#new-form button[type=submit]").click();
  await p.waitForSelector("#game:not(.hidden)");
  await p.locator("[data-tab=configuration]").click();
  await p.waitForSelector("[data-contract-field=goal]");
  assert.match(
    await p.locator("[data-contract-field=bottom_lines]").inputValue(),
    /冗余/,
  );
  await p
    .locator("[data-contract-field=goal]")
    .fill("配置测试：先共享真实拓扑，再交付。");
  await p.getByText("工具授权（实际生效）", { exact: true }).click();
  await p.locator("[data-tool=configure]").uncheck();
  await p.locator('[data-mechanism="trust.overdue_loss"]').fill("7");
  await p.locator('[data-mechanism="simulation.max_rounds"]').fill("24");
  await p.locator("#configuration-save").click();
  await p.waitForFunction(() =>
    document.getElementById("configuration-version").textContent.includes("v2"),
  );
  await p.locator("[data-tab=workspace]").click();
  assert.equal(
    await p.locator("#action-type option[value=configure]").count(),
    0,
  );
  await p.locator("[data-tab=configuration]").click();
  assert.equal(
    await p.locator("[data-contract-field=goal]").inputValue(),
    "配置测试：先共享真实拓扑，再交付。",
  );
  await p.locator("#contract-role").selectOption("security");
  await p
    .locator("[data-contract-field=long_term]")
    .fill("安全例外必须整改，保留专业判断。");
  await p.locator("#configuration-save").click();
  await p.waitForFunction(() =>
    document.getElementById("configuration-version").textContent.includes("v3"),
  );
  await p.reload();
  await p.waitForSelector("#game:not(.hidden)");
  await p.locator("[data-tab=configuration]").click();
  assert.equal(
    await p.locator('[data-mechanism="trust.overdue_loss"]').inputValue(),
    "7",
  );
  assert.equal(
    await p.locator('[data-mechanism="simulation.max_rounds"]').inputValue(),
    "24",
  );
  assert.equal(await p.locator("[data-tool=configure]").isChecked(), false);
  await p.locator("#configuration-presets").selectOption("scarce");
  await p.locator("#configuration-load-preset").click();
  assert.equal(
    await p.locator("[data-contract-field=capacity]").inputValue(),
    "3",
  );
  assert.match(await p.locator("#configuration-version").innerText(), /v3/);
  await p.locator("#configuration-reset").click();
  assert.equal(
    await p.locator("[data-contract-field=capacity]").inputValue(),
    "12",
  );
  const downloadWait = p.waitForEvent("download");
  await p.locator("#configuration-export").click();
  const download = await downloadWait;
  const stream = await download.createReadStream();
  const chunks = [];
  for await (const chunk of stream) chunks.push(chunk);
  const exported = JSON.parse(Buffer.concat(chunks).toString());
  assert.ok(exported.roles.network);
  assert.ok(exported.mechanisms.trust);
  exported.roles.network.goal = "从 JSON 导入的网络目标。";
  await p.locator("#configuration-import").setInputFiles({
    name: "configuration.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(exported)),
  });
  await p.waitForFunction(
    () =>
      document.querySelector("[data-contract-field=goal]").value ===
      "从 JSON 导入的网络目标。",
  );
  assert.match(await p.locator("#configuration-version").innerText(), /v3/);
  await p.locator("#configuration-save").click();
  await p.waitForFunction(() =>
    document.getElementById("configuration-version").textContent.includes("v4"),
  );
  const invalid = structuredClone(exported);
  invalid.mechanisms.trust.initial = -1;
  const rejected = p.waitForResponse(
    (r) => r.url().endsWith("/configuration_validate") && r.status() === 400,
  );
  await p.locator("#configuration-import").setInputFiles({
    name: "invalid.json",
    mimeType: "application/json",
    buffer: Buffer.from(JSON.stringify(invalid)),
  });
  await rejected;
  assert.equal(
    await p.locator("[data-contract-field=goal]").inputValue(),
    "从 JSON 导入的网络目标。",
  );
  await p
    .locator("[data-contract-field=goal]")
    .fill("<img src=x onerror=alert(1)>");
  await p.locator("#configuration-save").click();

  await p.waitForFunction(() =>
    document.getElementById("configuration-version").textContent.includes("v5"),
  );
  assert.equal(
    await p
      .locator("#configuration img, #role-strip img, #role-strip svg")
      .count(),
    0,
  );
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
  console.log(
    "PASS: network presets, editable role text, real tool revocation, trust/cycle parameters, role switching, versioned save/reload, preview/reset preset, JSON export/import, invalid import isolation, XSS and mobile.",
  );
  await b.close();
})();
