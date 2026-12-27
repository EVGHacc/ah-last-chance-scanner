import assert from "node:assert/strict";
import test from "node:test";
import worker from "../src/index.js";
import { handleBakery, sign } from "../src/bakery.js";

const env = {
  GITHUB_REPO: "o/r",
  GITHUB_REF: "main",
  GITHUB_TOKEN: "secret-token",
  BAKERY_WORKFLOW_FILE: "bakkerij.yml",
  BAKERY_LINK_SECRET: "geheim",
};
const noWait = async () => {};

function recorder(status = 204) {
  const calls = [];
  const fn = async (url, init) => {
    calls.push({ url, init });
    return { status };
  };
  fn.calls = calls;
  return fn;
}

async function link(p, d, t, secret = "geheim") {
  const s = await sign(secret, p, d, t);
  const q = new URLSearchParams({ p: String(p), d, t, s });
  return `https://w.example/bakkerij?${q}`;
}

test("handtekening gelijk aan Python (zelfde testvector)", async () => {
  assert.equal(
    await sign("geheim", 123, "ja", "AH Brood"),
    "acb5c4312d99465a04982b841eb50f85ec4f97c5e666c2e52642a7e39a3ab25f",
  );
});

test("GET toont alleen een bevestigingspagina en start niets (linkscanners)", async () => {
  const f = recorder();
  const res = await handleBakery(new Request(await link(9, "ja", "AH <Tijger>")), env, f, noWait);
  assert.equal(res.status, 200);
  const html = await res.text();
  assert.match(html, /<form method="post"/);
  assert.match(html, /AH &lt;Tijger&gt;/); // ge-escaped
  assert.equal(f.calls.length, 0);
});

test("POST met geldige handtekening start de workflow met de beslissing", async () => {
  const f = recorder();
  const res = await handleBakery(new Request(await link(9, "nee", "AH Tijger"), { method: "POST" }), env, f, noWait);
  assert.equal(res.status, 200);
  assert.match(await res.text(), /volgende scan/);
  assert.equal(f.calls[0].url, "https://api.github.com/repos/o/r/actions/workflows/bakkerij.yml/dispatches");
  assert.deepEqual(JSON.parse(f.calls[0].init.body), {
    ref: "main",
    inputs: { product_id: "9", decision: "nee", title: "AH Tijger" },
  });
});

test("verkeerde of ontbrekende handtekening wordt geweigerd", async () => {
  const f = recorder();
  const forged = (await link(9, "ja", "AH Tijger", "fout")).replace("https://w.example", "https://w.example");
  for (const url of [forged, "https://w.example/bakkerij?p=9&d=ja&t=x"]) {
    const res = await handleBakery(new Request(url, { method: "POST" }), env, f, noWait);
    assert.equal(res.status, 403);
  }
  const tampered = (await link(9, "ja", "AH Tijger")).replace("d=ja", "d=nee");
  assert.equal((await handleBakery(new Request(tampered, { method: "POST" }), env, f, noWait)).status, 403);
  assert.equal(f.calls.length, 0);
});

test("ongeldige invoer en ontbrekend geheim", async () => {
  const f = recorder();
  const bad = await link("9x", "ja", "t");
  assert.equal((await handleBakery(new Request(bad, { method: "POST" }), env, f, noWait)).status, 400);
  const noSecret = { ...env, BAKERY_LINK_SECRET: "" };
  const ok = await link(9, "ja", "t");
  assert.equal((await handleBakery(new Request(ok, { method: "POST" }), noSecret, f, noWait)).status, 503);
  assert.equal(f.calls.length, 0);
});

test("mislukte dispatch geeft een foutpagina", async () => {
  const f = recorder(403);
  const res = await handleBakery(new Request(await link(9, "ja", "t"), { method: "POST" }), env, f, noWait);
  assert.equal(res.status, 502);
});

test("fetch-handler: alleen /bakkerij, rest 404", async () => {
  const res = await worker.fetch(new Request("https://w.example/iets"), env);
  assert.equal(res.status, 404);
});
