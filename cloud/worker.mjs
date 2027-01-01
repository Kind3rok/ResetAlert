// ResetAlert 2.0 · Cloudflare Workers + D1
const providers = ["codex", "claude"];
const names = { codex: "ChatGPT / Codex", claude: "Claude" };
const authors = {
  codex: ["thsottiaux", "openai", "openaidevs", "chatgptapp"],
  claude: [
    "claudedevs",
    "lydiahallie",
    "claudeai",
    "alexalbert__",
    "bcherny",
    "anthropicai",
  ],
};
const plans = {
  codex: ["Go", "Plus", "Pro", "Business", "Enterprise"],
  claude: ["Pro", "Max", "Ultra", "Team", "Enterprise"],
};
const labels = new Map([
  ["Completed", "done"],
  ["Reset report", "report"],
  ["Announced", "plan"],
  ["Banked reset", "saved"],
]);
const titles = {
  done: ["✅ Сброс подтверждён", "✅ Reset confirmed"],
  report: ["📣 Сообщили о сбросе", "📣 Reset reported"],
  plan: ["🕓 Сброс анонсирован", "🕓 Reset announced"],
  saved: ["🎟 Разовый сброс", "🎟 Banked reset"],
};
const site = "https://kind3rok.github.io/ResetAlert/";
const now = () => Math.floor(Date.now() / 1000);
const time = (t) => {
  const d = new Date((t + 10800) * 1000).toISOString();
  return (
    d.slice(0, 10).split("-").reverse().join(".") +
    " · " +
    d.slice(11, 16) +
    " MSK"
  );
};
const sql = (db, q, ...a) =>
  a.length ? db.prepare(q).bind(...a) : db.prepare(q);
const rows = async (...a) => (await sql(...a).all()).results;
const one = (...a) => sql(...a).first();
const run = (...a) => sql(...a).run();
const json = (x, status = 200) =>
  Response.json(x, {
    status,
    headers: {
      "Cache-Control": "no-store",
      "Access-Control-Allow-Origin": "*",
    },
  });
const schema = [
  "meta(k TEXT PRIMARY KEY,v TEXT)",
  "users(p TEXT,chat INTEGER,active INTEGER,plan TEXT,kinds TEXT,joined INTEGER,en INTEGER,PRIMARY KEY(p,chat))",
  "events(p TEXT,id TEXT,k TEXT,t INTEGER,author TEXT,scope TEXT,origin TEXT,day INTEGER,PRIMARY KEY(p,id,k))",
  "votes(p TEXT,id TEXT,chat INTEGER,plan TEXT,answer INTEGER,PRIMARY KEY(p,id,chat))",
  "reviews(p TEXT,id TEXT,approved INTEGER,PRIMARY KEY(p,id))",
  "jobs(p TEXT,id TEXT,k TEXT,chat INTEGER,due INTEGER,status TEXT,PRIMARY KEY(p,id,k,chat))",
  "seen(p TEXT,id INTEGER,t INTEGER,PRIMARY KEY(p,id))",
  "drafts(p TEXT PRIMARY KEY, code TEXT,body TEXT,expires INTEGER)",
];
const meta = async (db, key) =>
  (await one(db, "SELECT v FROM meta WHERE k=?", key))?.v;
const put = (db, key, v) =>
  sql(db, "INSERT OR REPLACE INTO meta VALUES (?,?)", key, String(v));
async function init(db) {
  await db.batch([
    ...schema.map((t) => sql(db, "CREATE TABLE IF NOT EXISTS " + t)),
  ]);
  await db.batch([
    sql(db, "CREATE INDEX IF NOT EXISTS pending_jobs ON jobs(status,due)"),
    sql(db, "CREATE INDEX IF NOT EXISTS events_time ON events(p,t)"),
    sql(db, "CREATE INDEX IF NOT EXISTS expire_updates ON seen(t)"),
    sql(db, "CREATE INDEX IF NOT EXISTS expire_jobs ON jobs(due)"),
    sql(db, "CREATE INDEX IF NOT EXISTS event_kind ON events(k,t)"),
  ]);
}
async function tg(token, method, data = {}) {
  const r = await fetch("https://api.telegram.org/bot" + token + "/" + method, {
    method: "POST",
    redirect: "error",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
    signal: AbortSignal.timeout(9000),
  });
  const b = await r.json();
  if (!b.ok)
    throw Object.assign(Error("telegram"), {
      code: b.error_code,
      delay: b.parameters?.retry_after,
    });
  return b.result;
}
const send = (token, chat, text, keyboard) =>
  tg(token, "sendMessage", {
    chat_id: chat,
    text,
    link_preview_options: { is_disabled: true },
    reply_markup: keyboard,
  });
const btn = (text, callback_data) => ({ text, callback_data });
const inline = (...a) => ({ inline_keyboard: a });
const link = (e) => "https://x.com/" + e.author + "/status/" + e.id;
function description(p, e, en = 0) {
  if (e.k === "manual") return "📢 " + e.scope;
  const scope =
    e.scope && !/^(Not stated|Eligibility)/i.test(e.scope)
      ? e.scope
      : en
        ? "Plans unspecified"
        : "Тарифы не указаны";
  return [
    titles[e.k][en] + " · " + names[p],
    e.day
      ? new Date(e.t * 1000).toISOString().slice(0, 10) + " UTC"
      : time(e.t),
    scope,
    e.origin === "retro"
      ? (en ? "Adapted from " : "Данные адаптированы · ") +
        "Retro AI Tracker · CC BY 4.0"
      : "",
  ]
    .filter(Boolean)
    .join("\n");
}
async function poll(db, p) {
  const [a, b] = await rows(
    db,
    "SELECT id,k,t FROM events WHERE p=? AND day=0 AND k IN ('plan','done','report') AND t<=? ORDER BY t DESC,k='plan',id DESC LIMIT 2",
    p,
    now(),
  );
  if (!a || now() - a.t >= (a.k === "plan" ? 48 : 12) * 3600) return null;
  return {
    latest: a.id,
    k: a.k,
    id: a.k !== "plan" && b?.k === "plan" && a.t - b.t < 172800 ? b.id : a.id,
  };
}
async function summary(db, p) {
  const a = await poll(db, p);
  if (!a) return null;
  const counts = await rows(
    db,
    "SELECT plan,sum(answer) y,count(*)-sum(answer) n FROM votes WHERE p=? AND id=? GROUP BY plan",
    p,
    a.id,
  );
  return {
    event: a.id,
    plans: Object.fromEntries(counts.map((x) => [x.plan, [x.y, x.n]])),
    admin: !!(
      await one(db, "SELECT approved FROM reviews WHERE p=? AND id=?", p, a.id)
    )?.approved,
  };
}
async function command(db, c, p, chat, raw) {
  const u = await one(db, "SELECT * FROM users WHERE p=? AND chat=?", p, chat);
  const en = u?.en || 0,
    tr = (a, b) => (en ? b : a);
  const reply = (text, kb) => send(c[p].token, chat, text, kb);
  const menu = {
    keyboard: en
      ? [
          ["/latest", "/history"],
          ["/settings", "/sources"],
          ["/stop", "/start"],
          ["/test", "/ru"],
        ]
      : [
          ["🕓 Последнее", "📋 История"],
          ["⚙ Настройки", "🔎 Источники"],
          ["🔕 Пауза", "🔔 Включить"],
          ["/vote", "/results"],
        ],
    resize_keyboard: true,
  };
  const alias = new Map([
    ["🕓 Последнее", "/latest"],
    ["📋 История", "/history"],
    ["⚙ Настройки", "/settings"],
    ["🔎 Источники", "/sources"],
    ["🔕 Пауза", "/stop"],
    ["🔔 Включить", "/start"],
  ]);
  let text = alias.get(raw) || raw;
  if (text.startsWith("/start vote_"))
    text = "/vote " + text.slice(12).replaceAll("_", " ");
  const [cmd, id, answer, plan] = text.split(/\s+/);
  const pair = [p, chat],
    owner = String(chat) === String(c.admin);
  if (cmd === "/id") return reply(String(chat));
  if (cmd === "/delete" || cmd === "/stop") {
    const qs = [sql(db, "DELETE FROM jobs WHERE p=? AND chat=?", ...pair)];
    if (cmd === "/delete")
      qs.push(
        ...["users", "votes"].map((t) =>
          sql(db, "DELETE FROM " + t + " WHERE p=? AND chat=?", ...pair),
        ),
      );
    else
      qs.push(
        sql(db, "UPDATE users SET active=0 WHERE p=? AND chat=?", ...pair),
      );
    if (owner) qs.push(sql(db, "DELETE FROM drafts WHERE p=?", p));
    await db.batch(qs);
    return reply(
      cmd === "/stop"
        ? tr("Пауза · /start", "Paused · /start")
        : tr("Данные удалены", "Deleted"),
      { remove_keyboard: true },
    );
  }
  if (cmd === "/start" || cmd === "/en" || cmd === "/ru") {
    const start = cmd === "/start",
      lang = start ? en : Number(cmd === "/en");
    await run(
      db,
      "INSERT INTO users VALUES(?,?,?,'Все','plan done report saved',?,?) ON CONFLICT(p,chat) DO UPDATE SET " +
        (start
          ? "active=1,joined=CASE WHEN active=1 THEN joined ELSE excluded.joined END"
          : "en=excluded.en"),
      ...pair,
      +start,
      now(),
      lang,
    );
    return reply(
      start
        ? names[p] +
            tr(
              " · Подписка включена. Храню ID чата и настройки. /settings · /stop · /delete · /en",
              " · Alerts on. Chat ID and preferences stored. /settings · /stop · /delete · /ru",
            )
        : lang
          ? "English · /start · /ru"
          : "Русский · /start · /en",
      start ? menu : { remove_keyboard: true },
    );
  }
  if (cmd === "/test")
    return reply(
      "🧪 " +
        names[p] +
        " · Cloudflare · " +
        tr("Личный тест. Это не сброс.", "Private test only."),
      menu,
    );
  if (cmd === "/sources")
    return reply(
      "Retro AI Tracker · " +
        ((await meta(db, p + ":check")) || "—") +
        "\n@" +
        authors[p].join(" · @"),
    );
  if (cmd === "/latest" || cmd === "/history") {
    const events = await rows(
      db,
      "SELECT * FROM events WHERE p=? AND k!='manual' ORDER BY t DESC LIMIT ?",
      p,
      cmd === "/latest" ? 1 : 5,
    );
    return reply(
      events
        .map(
          (e) =>
            description(p, e, en) +
            "\n" +
            link(e) +
            (e.origin === "retro"
              ? "\nhttps://retroaitracker.com/" + p + "-resets"
              : ""),
        )
        .join("\n\n") || "—",
      menu,
    );
  }
  if (cmd === "/unvote") {
    await run(db, "DELETE FROM votes WHERE p=? AND chat=?", ...pair);
    return reply(tr("Ответы удалены", "Votes deleted"));
  }
  if (cmd === "/vote" || cmd === "/results" || (cmd === "/review" && owner)) {
    const a = await poll(db, p);
    if (!a || (id && id !== a.id))
      return reply(
        tr("Опрос закрыт. Актуальный опрос — /vote", "Poll closed. Try /vote"),
      );
    const key = a.id;
    if (cmd === "/review") {
      if (!["yes", "no"].includes(answer))
        return reply(
          "Отметка администратора",
          inline([
            btn("Подтвердить", "/review " + key + " yes"),
            btn("Снять", "/review " + key + " no"),
          ]),
        );
      await run(
        db,
        "INSERT OR REPLACE INTO reviews VALUES(?,?,?)",
        p,
        key,
        +(answer === "yes"),
      );
    }
    if (cmd === "/vote") {
      const prefix = "/vote " + key + " ";
      if (!["yes", "no"].includes(answer))
        return reply(
          tr("Лимит сбросился?", "Did your limit reset?"),
          inline([
            btn(tr("✅ Да", "✅ Yes"), prefix + "yes"),
            btn(tr("Пока нет", "Not yet"), prefix + "no"),
          ]),
        );
      const options = [...plans[p], "Other"];
      if (!options.includes(plan))
        return reply(
          tr(
            "Выбери тариф. Публичны только итоги. Удалить ответы — /unvote",
            "Choose plan. Only totals are public. /unvote",
          ),
          inline(...options.map((x) => [btn(x, prefix + answer + " " + x)])),
        );
      await run(
        db,
        "INSERT OR REPLACE INTO votes VALUES(?,?,?,?,?)",
        p,
        key,
        chat,
        plan,
        +(answer === "yes"),
      );
    }
    const s = await summary(db, p);
    return reply(
      [
        tr("Сбросился / пока нет", "Reset / not yet"),
        ...Object.entries(s?.plans || {}).map(
          ([k, v]) => k + " · " + v.join(" / "),
        ),
        s?.admin ? tr("Подтвердил администратор", "Admin confirmed") : "",
        "/vote · /unvote",
      ]
        .filter(Boolean)
        .join("\n"),
    );
  }
  if (owner) {
    if (cmd === "/admin") {
      const n = await one(
        db,
        "SELECT count(*) n,sum(active) a FROM users WHERE p=?",
        p,
      );
      return reply(
        names[p] +
          " · " +
          (n.a || 0) +
          "/" +
          n.n +
          " активных\n/channel · /delivery · /review · /announce",
      );
    }
    if (cmd === "/delivery" || cmd === "/channel") {
      const counts = await rows(
        db,
        "SELECT status,count(*) n FROM jobs WHERE p=? AND " +
          (cmd === "/channel" ? "chat=0" : "chat>0") +
          " GROUP BY status",
        p,
      );
      return reply(
        names[p] +
          " · Cloudflare\n" +
          (counts.map((r) => r.status + " · " + r.n).join("\n") || "Пусто"),
      );
    }
    if (cmd === "/cancel") {
      await run(db, "DELETE FROM drafts WHERE p=?", p);
      return reply("Отменено");
    }
    if (cmd === "/announce") {
      const body = text.slice(10).trim(),
        code = crypto.randomUUID().slice(0, 8);
      if (!body || body.length > 1500) return reply("1–1500 символов");
      await run(
        db,
        "INSERT OR REPLACE INTO drafts VALUES(?,?,?,?)",
        p,
        code,
        body,
        now() + 300,
      );
      return reply(
        "Всем активным подписчикам " +
          names[p] +
          "\n" +
          body +
          "\n/confirm " +
          code +
          "\n/cancel",
      );
    }
    if (cmd === "/confirm" && id) {
      const e = await one(
        db,
        "DELETE FROM drafts WHERE p=? AND code=? AND expires>? RETURNING body",
        p,
        id,
        now(),
      );
      if (!e) return reply("Нет черновика");
      await db.batch([
        sql(
          db,
          "INSERT INTO events VALUES(?,?,'manual',?,'',?,'admin',0)",
          p,
          id,
          now(),
          e.body,
        ),
        sql(
          db,
          "INSERT INTO jobs SELECT ?,?,'manual',chat,?,'pending' FROM users WHERE p=? AND active",
          p,
          id,
          now(),
          p,
        ),
      ]);
      return reply("В очереди");
    }
  }
  if (cmd === "/settings" || cmd === "/plan" || cmd === "/kind") {
    if (!u) return reply("/start");
    let selected = u.plan,
      kinds = new Set(u.kinds.split(" ").filter(Boolean));
    if (cmd === "/plan" && ["Все", ...plans[p]].includes(id)) selected = id;
    if (cmd === "/kind" && ["plan", "report", "saved"].includes(id)) {
      for (const k of id === "report" ? ["report", "done"] : [id])
        answer === "on" ? kinds.add(k) : kinds.delete(k);
    }
    await run(
      db,
      "UPDATE users SET plan=?,kinds=? WHERE p=? AND chat=?",
      selected,
      [...kinds].join(" "),
      ...pair,
    );
    const opts = ["Все", ...plans[p]].map((x) =>
      btn(
        (x === selected ? "✓ " : "") + (x === "Все" ? tr("Все", "All") : x),
        "/plan " + x,
      ),
    );
    return reply(
      tr("Тариф и события", "Plan and events") +
        " · " +
        (u.active ? "🔔" : "🔕"),
      inline(
        opts.slice(0, 3),
        opts.slice(3),
        ...["plan", "report", "saved"].map((k) => [
          btn(
            (kinds.has(k) ? "✓ " : "○ ") +
              (k === "report"
                ? tr("Сбросы и подтверждения", "Reports and confirmations")
                : titles[k][en]),
            "/kind " + k + " " + (kinds.has(k) ? "off" : "on"),
          ),
        ]),
      ),
    );
  }
  return reply("/start · /settings · /history · /vote · /en · /ru", menu);
}
function normalize(p, x) {
  const k = labels.get(x.label),
    m =
      /^https:\/\/(?:www\.)?(?:x|twitter)\.com\/(\w+)\/status\/(\d{1,22})(?:\?.*)?$/i.exec(
        x.source,
      );
  const t = Math.floor(Date.parse(x.at) / 1000),
    scope = String(x.scope || "").slice(0, 240);
  if (
    !k ||
    !m ||
    !authors[p].includes(m[1].toLowerCase()) ||
    !Number.isFinite(t) ||
    t > now() ||
    /no new allocation|cancelled|no reset/i.test(scope)
  )
    return;
  return [m[2], k, t, m[1], scope, "retro", +!!x.dayOnly];
}
function matches(p, u, e) {
  if (!u?.active) return false;
  if (e.k === "manual") return true;
  if (u.joined > e.t || !u.kinds.split(" ").includes(e.k)) return false;
  const known = plans[p].filter((x) =>
    new RegExp("\\b" + x + "\\b", "i").test(e.scope),
  );
  return (
    u.plan === "Все" ||
    !known.length ||
    known.includes(u.plan) ||
    e.scope.startsWith("Not stated")
  );
}
async function scan(db, p, since) {
  const resp = await fetch(
    "https://retroaitracker.com/api/public/resets/" + p,
    { signal: AbortSignal.timeout(12000) },
  );
  if (!resp.ok) throw Error("feed");
  const data = await resp.json();
  if (data.provider !== p || !Array.isArray(data.entries))
    throw Error("provider");
  const list = data.entries
    .map((x) => normalize(p, x))
    .filter(Boolean)
    .sort((a, b) => a[2] - b[2]);
  if (!list.length) throw Error("empty");
  // A single transaction makes the event ledger and outbox advance together.
  const recent = list.filter(
    (e) => !e[6] && e[2] >= Math.max(since, now() - 86400),
  );
  const statements = [];
  const known = await rows(
    db,
    "SELECT id,k FROM events WHERE p=? AND t>=?",
    p,
    now() - 172800,
  );
  const unseen = recent.filter(
    (e) =>
      !known.some(
        (x) =>
          x.id === e[0] &&
          (x.k === e[1] ||
            (["done", "report"].includes(x.k) &&
              ["done", "report"].includes(e[1]))),
      ),
  );
  for (const [id, k, t, author, scope, origin, day] of unseen.slice(0, 2)) {
    const missing =
      "NOT EXISTS(SELECT 1 FROM events WHERE p=? AND id=? AND " +
      (["done", "report"].includes(k) ? "k IN ('done','report')" : "k=?") +
      ")";
    const args = ["done", "report"].includes(k) ? [p, id] : [p, id, k];
    statements.push(
      sql(
        db,
        "INSERT OR IGNORE INTO jobs SELECT ?,?,?,chat,?,'pending' FROM (SELECT chat FROM users WHERE p=? AND active AND joined<=? UNION ALL SELECT 0) WHERE " +
          missing,
        p,
        id,
        k,
        now(),
        p,
        t,
        ...args,
      ),
      sql(
        db,
        "INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?)",
        p,
        id,
        k,
        t,
        author,
        scope,
        origin,
        day,
      ),
    );
  }
  statements.push(put(db, p + ":check", new Date().toISOString()));
  await db.batch(statements);
}
async function drain(db, c) {
  const batch = await rows(
    db,
    `SELECT j.chat,e.* FROM jobs j JOIN events e USING(p,id,k)
 WHERE j.status='pending' AND j.due<=? ORDER BY j.chat=0 DESC,e.t LIMIT 6`,
    now(),
  );
  for (const e of batch) {
    const { p, id, k, chat } = e;
    const stream = chat === 0;
    const u = stream
      ? null
      : await one(db, "SELECT * FROM users WHERE p=? AND chat=?", p, chat);
    const mark = (status, due = now(), old = "sending") =>
      run(
        db,
        "UPDATE jobs SET status=?,due=? WHERE p=? AND id=? AND k=? AND chat=? AND status=?",
        status,
        due,
        p,
        id,
        k,
        chat,
        old,
      );
    if (now() - e.t > 86400 || (!stream && !matches(p, u, e))) {
      await mark("skipped", now(), "pending");
      continue;
    }
    const en = u?.en || 0;
    const keyboard = [];
    if (k !== "manual") {
      const a = await poll(db, p);
      if (a && a.latest === id && a.k === k) {
        const prefix =
          "https://t.me/" + c[p].name + "?start=vote_" + a.id + "_";
        keyboard.push(
          stream
            ? [
                { text: "✅ Сбросился", url: prefix + "yes" },
                { text: "⏳ Пока нет", url: prefix + "no" },
              ]
            : [btn(en ? "Vote" : "Голосовать", "/vote " + a.id)],
        );
      }
      keyboard.push([
        { text: "@" + e.author, url: link(e) },
        { text: "ResetAlert", url: site },
      ]);
      if (e.origin === "retro")
        keyboard.push([
          {
            text: "Retro AI Tracker",
            url: "https://retroaitracker.com/" + p + "-resets",
          },
        ]);
    }
    if (!(await mark("sending", now(), "pending")).meta.changes) continue;
    try {
      await send(
        stream ? c.codex.token : c[p].token,
        stream ? c.channel : chat,
        description(p, e, en),
        keyboard.length ? inline(...keyboard) : undefined,
      );
    } catch (err) {
      if (err.code === 429) {
        await mark("pending", now() + Number(err.delay || 60) + 1);
        break;
      }
      if (!stream && err.code === 403)
        await run(
          db,
          "UPDATE users SET active=0 WHERE p=? AND chat=?",
          p,
          chat,
        );
      await mark(err.code ? "HTTP " + err.code : "unknown");
      continue;
    }
    await mark("sent");
  }
}
async function control(db, c, x) {
  if (x.action === "init") {
    for (const p of providers) {
      const me = await tg(c[p].token, "getMe");
      if (me.username.toLowerCase() !== c[p].name.toLowerCase())
        return json({ error: "bot" }, 409);
    }
    await init(db);
    return json({ version: 2, state: (await meta(db, "state")) || "empty" });
  }
  const state = await meta(db, "state");
  if (x.action === "pause") {
    await put(db, "state", "paused").run();
    return json({ paused: true });
  }
  if (x.action === "activate") {
    if (!(await meta(db, "imported"))) return json({ error: "import" }, 409);
    await put(db, "state", "live").run();
    return json({ live: true });
  }
  if (x.action !== "import" || state === "live" || (await meta(db, "imported")))
    return json({ error: "locked" }, 409);
  const statements = [
    sql(db, "INSERT INTO meta VALUES('imported',?)", String(now())),
  ];
  const sizes = { users: 6, events: 7, votes: 4, reviews: 2 };
  for (const p of providers) {
    for (const [table, n] of Object.entries(sizes)) {
      const values = x[p][table];
      if (!Array.isArray(values) || values.some((a) => a.length !== n))
        return json({ error: "shape" }, 400);
      const cols = Array.from(
        { length: n },
        (_, i) => "json_extract(value,'$[" + i + "]')",
      ).join(",");
      statements.push(
        sql(
          db,
          "INSERT INTO " + table + " SELECT ?," + cols + " FROM json_each(?)",
          p,
          JSON.stringify(values),
        ),
      );
    }
    statements.push(put(db, p + ":since", x[p].since));
  }
  statements.push(put(db, "state", "ready"));
  await db.batch(statements);
  return json({ imported: true });
}
async function http(req, env, ctx) {
  const db = env.DB,
    path = new URL(req.url).pathname;
  if (!db) return json({ database: false }, 503);
  const c = env.RESET_CONFIG ? JSON.parse(env.RESET_CONFIG) : null;
  if (req.method === "GET" && path === "/") {
    const ready = !!(await one(
      db,
      "SELECT 1 FROM sqlite_master WHERE type='table' AND name='meta'",
    ));
    const state = ready ? await meta(db, "state") : null;
    const checked = {};
    if (ready)
      for (const p of providers)
        checked[p] = (await meta(db, p + ":check")) || null;
    return json({
      version: 2,
      database: true,
      configured: !!c,
      mode: state || "standby",
      checked,
    });
  }
  if (
    req.method === "GET" &&
    path === "/votes.json" &&
    c &&
    (await meta(db, "state")) === "live"
  ) {
    const polls = {};
    for (const p of providers) polls[p] = await summary(db, p);
    return json({ published: now(), polls });
  }
  if (req.method !== "POST" || !c) return json({}, 404);
  if (
    path === "/control" &&
    c.key &&
    req.headers.get("Authorization") === "Bearer " + c.key
  )
    return control(db, c, await req.json());
  const p = providers.find((p) => path === "/tg/" + p);
  if (
    !p ||
    !c[p].secret ||
    req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== c[p].secret
  )
    return json({}, 403);
  if ((await meta(db, "state")) !== "live") return json({}, 503);
  const data = await req.json(),
    cb = data.callback_query,
    msg = cb?.message || data.message,
    chat = msg?.chat?.id;
  if (
    msg?.chat?.type !== "private" ||
    !Number.isSafeInteger(chat) ||
    chat <= 0 ||
    !Number.isSafeInteger(data.update_id) ||
    (cb && cb.from?.id !== chat)
  )
    return json({});
  const raw = cb ? cb.data : msg.text;
  if (
    typeof raw !== "string" ||
    (cb && !/^\/(vote|review|plan|kind) /.test(raw))
  )
    return json({});
  if (
    !(
      await run(
        db,
        "INSERT OR IGNORE INTO seen VALUES(?,?,?)",
        p,
        data.update_id,
        now(),
      )
    ).meta.changes
  )
    return json({});
  if (cb)
    ctx.waitUntil(
      tg(c[p].token, "answerCallbackQuery", { callback_query_id: cb.id }).catch(
        () => {},
      ),
    );
  try {
    await command(db, c, p, chat, raw.trim());
  } catch (e) {
    if (e.code === 403)
      await run(db, "UPDATE users SET active=0 WHERE p=? AND chat=?", p, chat);
    else console.warn("command failed", p, e.code || "internal");
  }
  return json({ ok: true });
}
export default {
  async fetch(req, env, ctx) {
    try {
      return await http(req, env, ctx);
    } catch {
      return json({ error: "internal" }, 500);
    }
  },
  async scheduled(event, env) {
    const db = env.DB;
    if (
      !env.RESET_CONFIG ||
      !db ||
      !(await one(db, "SELECT 1 FROM sqlite_master WHERE name='meta'")) ||
      (await meta(db, "state")) !== "live"
    )
      return;
    const c = JSON.parse(env.RESET_CONFIG);
    for (const p of providers) {
      try {
        await scan(db, p, Number(await meta(db, p + ":since")));
      } catch {
        console.warn("feed failed", p);
      }
    }
    await drain(db, c);
    await db.batch([
      sql(db, "DELETE FROM seen WHERE t<?", now() - 172800),
      sql(db, "DELETE FROM jobs WHERE due<?", now() - 604800),
      sql(db, "DELETE FROM events WHERE k='manual' AND t<?", now() - 86400),
      sql(db, "DELETE FROM drafts WHERE expires<?", now()),
    ]);
  },
};
