import assert from "node:assert/strict";
import test from "node:test";
import { runGuard } from "../src/guard.js";
import worker from "../src/index.js";

const env = {
  GITHUB_REPO: "o/r",
  WORKFLOW_FILE: "scan.yml",
  GITHUB_REF: "main",
  GITHUB_TOKEN: "secret-token",
  RESEND_API_KEY: "resend-geheim",
  AH_MAIL_FROM: "van@example.test",
  AH_MAIL_TO: "naar@example.test",
};
const noWait = async () => {};
const at = (hhmm) => Date.parse(`2026-12-30T${hhmm}:00Z`); // wintertijd: Amsterdam = UTC + 1
const run = (id, hhmm, status, conclusion = null) => ({
  id,
  status,
  conclusion,
  created_at: `2026-12-30T${hhmm}:46Z`,
  updated_at: `2026-12-30T${hhmm}:59Z`,
});

/** Nep-GitHub en nep-Resend; bewaart alle aanroepen. */
function fake({ runs = [], list = 200, cancel = 202, mail = 200, dispatch = 204 } = {}) {
  const calls = { list: [], cancel: [], mail: [], dispatch: [] };
  const fn = async (url, init = {}) => {
    if (url.startsWith("https://api.resend.com/")) {
      calls.mail.push({ url, init, body: JSON.parse(init.body) });
      return { status: mail };
    }
    if (url.endsWith("/dispatches")) {
      calls.dispatch.push(url);
      return { status: dispatch };
    }
    if (url.endsWith("/cancel")) {
      calls.cancel.push(url);
      return { status: cancel };
    }
    calls.list.push(url);
    return { status: list, json: async () => ({ workflow_runs: runs }) };
  };
  return { fn, calls };
}

async function quiet(action) {
  const log = console.log;
  const lines = [];
  console.log = (line) => lines.push(line);
  try {
    return { result: await action(), lines };
  } finally {
    console.log = log;
  }
}
const guard = (now, fn, dispatchOk = true, e = env) => quiet(() => runGuard(e, now, dispatchOk, fn, noWait));

test("storing van 30-12-2026: vastloper wordt geannuleerd en er komt een alarm", async () => {
  const { fn, calls } = fake({
    runs: [run(3, "16:40", "pending"), run(2, "16:35", "completed", "cancelled"), run(1, "16:30", "queued")],
  });
  const { result } = await guard(at("16:45"), fn);
  assert.deepEqual(calls.cancel, ["https://api.github.com/repos/o/r/actions/runs/1/cancel"]);
  assert.equal(calls.mail.length, 1);
  assert.deepEqual(result, { cancelled: 1, alarm: "sent" });
  assert.match(calls.mail[0].body.subject, /geen geslaagde scan/);
  assert.match(calls.mail[0].body.text, /17:30/);
});

test("gezonde avond: geen alarm en niets geannuleerd", async () => {
  const { fn, calls } = fake({
    runs: [run(3, "17:00", "queued"), run(2, "16:55", "completed", "success")],
  });
  const { result } = await guard(at("17:01"), fn);
  assert.deepEqual(result, { cancelled: 0, alarm: "none" });
  assert.equal(calls.mail.length + calls.cancel.length, 0);
});

test("alarm pas vanaf 15 minuten zonder succes", async () => {
  const runs = [run(1, "16:59", "completed", "success")]; // klaar om 16:59:59Z
  assert.equal((await guard(at("17:14"), fake({ runs }).fn)).result.alarm, "none");
  assert.equal((await guard(at("17:15"), fake({ runs }).fn)).result.alarm, "sent");
});

test("eerste minuten van de avond: geen enkele aanroep", async () => {
  const { fn, calls } = fake();
  await guard(at("16:35"), fn);
  assert.equal(calls.list.length, 0);
});

test("mislukte scans tellen niet als succes", async () => {
  const runs = [run(2, "16:40", "completed", "failure"), run(1, "16:35", "completed", "failure")];
  assert.equal((await guard(at("16:45"), fake({ runs }).fn)).result.alarm, "sent");
});

test("een lopende scan en een wachtende van minder dan 10 minuten blijven staan", async () => {
  const { fn, calls } = fake({ runs: [run(2, "16:36", "pending"), run(1, "16:30", "in_progress")] });
  await guard(at("16:45"), fn);
  assert.equal(calls.cancel.length, 0);
});

test("een mail per storing: zelfde sleutel en inhoud tot er weer een scan slaagt", async () => {
  const send = async (now, runs) => {
    const f = fake({ runs });
    await guard(now, f.fn);
    const { init } = f.calls.mail[0];
    return { key: init.headers["Idempotency-Key"], body: init.body };
  };
  const first = await send(at("16:45"), []);
  assert.deepEqual(await send(at("16:50"), []), first);
  const later = await send(at("18:00"), [run(9, "17:30", "completed", "success")]);
  assert.notEqual(later.key, first.key);
});

test("409 van Resend (al verstuurd) is geen fout", async () => {
  assert.equal((await guard(at("16:45"), fake({ mail: 409 }).fn)).result.alarm, "sent");
});

test("mail mislukt of niet ingesteld: foutregel zonder geheimen", async () => {
  const failed = await guard(at("16:45"), fake({ mail: 403 }).fn);
  assert.equal(failed.result.alarm, "failed");
  const { fn, calls } = fake();
  const missing = await guard(at("16:45"), fn, true, { ...env, RESEND_API_KEY: undefined });
  assert.equal(missing.result.alarm, "missing-config");
  assert.equal(calls.mail.length, 0);
  for (const line of [...failed.lines, ...missing.lines]) {
    assert.ok(!/resend-geheim|secret-token|example\.test/.test(line));
  }
});

test("runs niet leesbaar: alleen alarm als ook de aanvraag mislukte", async () => {
  assert.equal((await guard(at("16:45"), fake({ list: 401 }).fn, true)).result.alarm, "unknown");
  const { fn, calls } = fake({ list: 401 });
  assert.equal((await guard(at("16:45"), fn, false)).result.alarm, "sent");
  assert.match(calls.mail[0].body.text, /GITHUB_TOKEN/);
});

test("mislukte annulering houdt het alarm niet tegen", async () => {
  const { fn } = fake({ runs: [run(1, "16:30", "queued")], cancel: 500 });
  assert.deepEqual((await guard(at("16:45"), fn)).result, { cancelled: 0, alarm: "sent" });
});

test("zomertijd: 17:45 Amsterdam is 15:45Z", async () => {
  const { fn } = fake();
  assert.equal((await guard(Date.parse("2027-07-05T15:45:00Z"), fn)).result.alarm, "sent");
});

async function scheduled(f, iso) {
  const original = globalThis.fetch;
  globalThis.fetch = f.fn;
  try {
    return await quiet(() =>
      worker.scheduled({ cron: "*/5 15-21 * * *", scheduledTime: Date.parse(iso) }, env),
    );
  } finally {
    globalThis.fetch = original;
  }
}

test("scheduled: de bewaking draait ook als de aanvraag wordt geweigerd", async () => {
  const f = fake({ dispatch: 401, list: 401 });
  await assert.rejects(scheduled(f, "2026-12-30T16:45:00Z"), /scan dispatch failed/);
  assert.equal(f.calls.mail.length, 1);
});

test("scheduled: een fout in de bewaking houdt de scan niet tegen", async () => {
  const f = fake();
  const broken = { calls: f.calls, fn: (url, init) => (/runs\?/.test(url) ? Promise.reject(new Error("stuk")) : f.fn(url, init)) };
  await scheduled(broken, "2026-12-30T16:40:00Z");
  assert.equal(f.calls.dispatch.length, 1);
});
