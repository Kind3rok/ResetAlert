import { DatabaseSync } from "node:sqlite";
import assert from "node:assert/strict";
import worker from "./worker.mjs";
const d = new DatabaseSync(":memory:");
const DB = {
  prepare(q) {
    const stmt = d.prepare(q);
    let params = [];
    return {
      bind(...args) {
        params = args;
        return this;
      },
      all() {
        return { results: stmt.all(...params) };
      },
      first() {
        return stmt.get(...params);
      },
      run() {
        return { meta: stmt.run(...params) };
      },
    };
  },
  async batch(list) {
    d.exec("BEGIN");
    try {
      const results = list.map((s) => s.run());
      d.exec("COMMIT");
      return results;
    } catch (e) {
      d.exec("ROLLBACK");
      throw e;
    }
  },
};
const cfg = {
  admin: "7",
  key: "test",
  channel: "-1001234567890",
  codex: { secret: "c", token: "cod", name: "GPTResetAlertsBot" },
  claude: { secret: "d", token: "cl", name: "ClaudeResetAlertsBot" },
};
const env = { DB, RESET_CONFIG: JSON.stringify(cfg) };
const ctx = { waitUntil() {} };
const get = async (path = "/") =>
  (
    await worker.fetch(new Request("https://example.org" + path), env, ctx)
  ).json();
const post = (path, data, headers) =>
  worker.fetch(
    new Request("https://example.org" + path, {
      method: "POST",
      body: JSON.stringify(data),
      headers,
    }),
    env,
    ctx,
  );
const control = (action, x = {}) =>
  post("/control", { action, ...x }, { Authorization: "Bearer test" });
const now = Math.floor(Date.now() / 1000);
Date.now = () => now * 1000;
const data = {
  users: [
    [7, 1, "Plus", "plan done report saved", now - 8000, 0],
    [11, 0, "Все", "plan done", now - 8000, 0],
    [12, 1, "Pro", "plan done", now - 8000, 0],
  ],
  events: [["123", "plan", now - 30, "thsottiaux", "Plus", "retro", 0]],
  votes: [["123", 7, "Plus", 1]],
  reviews: [["123", 1]],
  since: now - 600,
};
const other = {
  users: [],
  events: [],
  votes: [],
  reviews: [],
  since: now - 600,
};
const tg = [],
  feeds = { codex: [], claude: [] };
function add(p, id, label, at, scope = "Plus") {
  feeds[p].push({
    label,
    at: new Date(at * 1000).toISOString(),
    scope,
    source:
      "https://x.com/" +
      (p === "codex" ? "thsottiaux" : "ClaudeDevs") +
      "/status/" +
      id,
  });
}
add("codex", "123", "Announced", now - 30);
add("claude", "244", "Completed", now - 700);
let failure = 0;
globalThis.fetch = async (url, options) => {
  if (url.startsWith("https://api.telegram.org/")) {
    if (url.endsWith("/getMe"))
      return Response.json({
        ok: true,
        result: {
          username: url.includes("botcod/") ? cfg.codex.name : cfg.claude.name,
        },
      });
    if (failure) {
      const code = failure;
      failure = 0;
      return Response.json({ ok: false, error_code: code });
    }
    tg.push({ url, ...JSON.parse(options.body) });
    return Response.json({ ok: true });
  }
  const provider = url.split("/").pop();
  return Response.json({ provider, entries: feeds[provider] });
};
let uid = 0;
async function cmd(text, id = 7, p = "codex", update_id = ++uid) {
  const a = await post(
    "/tg/" + p,
    { update_id, message: { text, chat: { type: "private", id } } },
    { "X-Telegram-Bot-Api-Secret-Token": cfg[p].secret },
  );
  assert.equal(a.status, 200);
  return tg.at(-1);
}
assert.equal((await get()).mode, "standby");
assert.equal((await post("/control", {}, {})).status, 403);
assert.equal((await control("init")).status, 200);
assert.equal(
  (await control("import", { codex: data, claude: other })).status,
  200,
);
assert.equal(
  (await control("import", { codex: data, claude: other })).status,
  409,
);
await worker.scheduled({}, env);
assert.equal(tg.length, 0);
assert.equal((await control("activate")).status, 200);
assert.equal((await post("/tg/codex", {}, {})).status, 403);
await worker.scheduled({}, env);
assert.equal(tg.length, 0);
assert.equal((await get()).mode, "live");
add("codex", "456", "Completed", now - 1);
await worker.scheduled({}, env);
assert.deepEqual(
  tg.map((x) => x.chat_id),
  [cfg.channel, 7],
);
assert.match(tg[0].reply_markup.inline_keyboard[0][0].url, /vote_123_yes/);
await worker.scheduled({}, env);
assert.equal(tg.length, 2);
assert.deepEqual((await get("/votes.json")).polls.codex, {
  event: "123",
  plans: { Plus: [1, 0] },
  admin: true,
});
await cmd("/start vote_123_no", 44);
await cmd("/vote 123 no Pro", 44);
assert.deepEqual((await get("/votes.json")).polls.codex.plans.Pro, [0, 1]);
assert.equal(
  d.prepare("SELECT count(*) n FROM users WHERE chat=44").get().n,
  0,
);
await cmd("/delete", 44);
assert.equal((await get("/votes.json")).polls.codex.plans.Pro, undefined);
assert.match((await cmd("/history")).text, /456/);
assert.match((await cmd("/settings")).text, /Тариф/);
await cmd("/kind report off");
await cmd("/plan Pro");
await cmd("/start", 50, "claude");
const n = tg.length;
await cmd("/start", 50, "claude", uid);
assert.equal(tg.length, n);
await cmd("/en", 50, "claude");
assert.match((await cmd("/test", 50, "claude")).text, /Private/);
add("claude", "789", "Reset report", now, "Max");
await worker.scheduled({}, env);
assert.match(tg.at(-2).url, /botcod/);
assert.match(
  tg.at(-2).reply_markup.inline_keyboard[0][0].url,
  /ClaudeResetAlertsBot/,
);
assert.match(tg.at(-1).url, /botcl/);
assert.match(tg.at(-1).text, /Reset reported/);
await cmd("/stop", 50, "claude");
await cmd("/delete", 50, "claude");
const confirm = (await cmd("/announce demo")).text.split("\n")[2];
await cmd(confirm);
const count = tg.length;
await worker.scheduled({}, env);
assert.equal(tg.length, count + 2);
assert(!tg.slice(count).some((x) => x.chat_id === cfg.channel));
add("codex", "222", "Banked reset", now - 2, "Plus");
failure = 429;
await worker.scheduled({}, env);
assert.equal(
  d.prepare("SELECT status FROM jobs WHERE chat=0 AND id='222'").get().status,
  "pending",
);
await control("pause");
assert.equal((await get()).mode, "paused");
console.log("Worker tests OK");
