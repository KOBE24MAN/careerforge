import assert from "node:assert/strict";
import test from "node:test";

async function render() {
  const workerUrl = new URL("../dist/server/index.js", import.meta.url);
  workerUrl.searchParams.set("test", `${process.pid}-${Date.now()}`);
  const { default: worker } = await import(workerUrl.href);
  return worker.fetch(new Request("http://localhost/", { headers: { accept: "text/html" } }), { ASSETS: { fetch: async () => new Response("Not found", { status: 404 }) } }, { waitUntil() {}, passThroughOnException() {} });
}

test("server-renders CareerForge", async () => {
  const response = await render();
  assert.equal(response.status, 200);
  const html = await response.text();
  assert.match(html, /CareerForge/);
  assert.match(html, /证据约束求职 Agent/);
  assert.match(html, /中文简历/);
  assert.match(html, /English CV/);
  assert.match(html, /生成定制简历/);
  assert.match(html, /虚构示例资料/);
  assert.match(html, /Offline|离线/);
  assert.match(html, /示例同学/);
  assert.doesNotMatch(html, /@gmail\.com|\b1[3-9]\d{9}\b/);
  assert.doesNotMatch(html, /codex-preview/);
});
