const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("web/app.js", "utf8");
const start = source.indexOf("async function readApiResponse(");
const end = source.indexOf("async function request(", start);
const read = vm.runInNewContext(source.slice(start, end) + "; readApiResponse");
(async () => {
  assert.deepEqual(
    JSON.parse(
      JSON.stringify(
        await read(
          new Response('{"ok":true}', {
            headers: { "content-type": "application/json" },
          }),
        ),
      ),
    ),
    { ok: true },
  );
  for (const status of [200, 502, 503])
    await assert.rejects(
      read(
        new Response("<!DOCTYPE html><html>gateway</html>", {
          status,
          headers: { "content-type": "text/html" },
        }),
      ),
      /游戏接口未返回数据/,
    );
  await assert.rejects(
    read(
      new Response("<html>login</html>", {
        status: 401,
        headers: { "content-type": "text/html" },
      }),
    ),
    /认证可能已失效/,
  );
  await assert.rejects(
    read(
      new Response("{", { headers: { "content-type": "application/json" } }),
    ),
    /无效数据/,
  );
  console.log(
    "PASS API response handling: JSON, HTML gateway, expired auth, malformed JSON",
  );
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
