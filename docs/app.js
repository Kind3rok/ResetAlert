const $ = (q) => document.querySelector(q),
  providers = ["codex", "claude"],
  brands = ["ChatGPT", "Claude"];
let en = localStorage.lang === "en",
  L = (a, b) => (en ? b : a);
const paths = {
  bell: "M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4",
  moon: "M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z",
  sun: "M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M19 5l-1 1M17 12a5 5 0 1 0-10 0 5 5 0 1 0 10 0",
  refresh: "M20 10a8 8 0 1 0-1 7M20 4v6h-6",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  out: "M6 18 18 6M6 6h12v12",
  right: "M9 5l7 7-7 7",
  left: "M15 5l-7 7 7 7",
  arrow: "M3 12h18m-7-7 7 7-7 7",
  check: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M8 12l3 3 5-6",
  ticket: "M3 5h18v5a2 2 0 1 0 0 4v5H3v-5a2 2 0 0 0 0-4ZM15 5v2m0 4v2m0 4v2",
  tg: "M21 3 2 11l7 3 3 7 9-18ZM9 14 21 3",
};
const icon = (k) =>
  '<svg aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linejoin="round" stroke-linecap="round" viewBox="0 0 24 24"><path d="' +
  paths[k] +
  '"/></svg>';
const logo = (i) =>
  '<span class="logo"><img alt="" src="' +
  (i ? "claude" : "openai") +
  '.svg"></span>';
const routes = ["home", "calendar", "history", "mine"],
  zone = "Europe/Moscow";
const fmt = (d, o) =>
  new Intl.DateTimeFormat(en ? "en-GB" : "ru-RU", {
    timeZone: zone,
    ...o,
  }).format(d);
const key = (d) => new Date(+d + 10800000).toISOString().slice(0, 10),
  day = (d) =>
    fmt(d, { day: "numeric", month: "short", year: "numeric" }).replace(
      " г.",
      "",
    ),
  hm = (d) =>
    fmt(d, { hour: "2-digit", minute: "2-digit" }) + " " + L("МСК", "MSK");
const types = {
  Announced: "plan",
  "Banked reset": "saved",
  "Reset report": "report",
  Completed: "done",
};
const label = (k) =>
  ({
    plan: L("Анонс", "Announced"),
    saved: L("Разовый сброс", "Banked reset"),
    report: L("Сообщение о сбросе", "Reset reported"),
    done: L("Сброс подтверждён", "Reset confirmed"),
  })[k];
const badge = (k) =>
  '<span class="badge ' +
  k +
  '">' +
  icon(k === "plan" ? "clock" : k === "saved" ? "ticket" : "check") +
  label(k) +
  "</span>";
let feeds = { ...snapshot },
  ok = [false, false],
  busy = false,
  checked = 0,
  all = [],
  provider = -1,
  filter = "",
  limit = 8,
  chosen = "",
  month = "",
  range = 0;
function clean(data, i) {
  const seen = new Set(),
    a = [];
  for (const x of data.entries) {
    const m = /^https:\/\/(?:x|twitter)\.com\/(\w+)\/status\/(\d+)$/.exec(
      x.source,
    );
    const k = types[x.label],
      at = Date.parse(x.at);
    if (
      !m ||
      !Object.hasOwn(types, x.label) ||
      !Number.isFinite(at) ||
      seen.has(m[2]) ||
      /no new allocation/i.test(x.scope)
    )
      continue;
    seen.add(m[2]);
    const target = Date.parse(deadline[m[2]] || x.scheduledAt || "");
    a.push({
      i,
      at,
      k,
      url: x.source,
      author: m[1],
      scope: x.scope || "",
      id: m[2],
      target,
      dayOnly: x.dayOnly,
      date: x.dayOnly ? x.at.slice(0, 10) : key(at),
    });
  }
  return a;
}
async function refresh() {
  if (busy) return;
  busy = true;
  render();
  await Promise.all(
    providers.map(async (p, i) => {
      try {
        let r = await fetch(
          "https://retroaitracker.com/api/public/resets/" + p,
          { signal: AbortSignal.timeout(12000) },
        );
        if (!r.ok) throw Error();
        let x = await r.json();
        if (
          x.provider !== p ||
          !clean(x, i).length ||
          !Date.parse(x.generatedAt)
        )
          throw Error();
        feeds[p] = x;
        ok[i] = true;
      } catch {
        ok[i] = false;
      }
    }),
  );
  busy = false;
  checked = Date.now();
  readVotes().then(render);
  render();
  updateTimes(all)
    .then(() => render())
    .catch(() => {});
}
Object.assign(paths, {
  calendar:
    "M5 5h14a2 2 0 012 2v12a2 2 0 01-2 2H5a2 2 0 01-2-2V7a2 2 0 012-2M3 10h18M8 3v4m8-4v4",
  pulse: "M2 12h5l3-8 4 16 3-8h5",
  plus: "M4 12h16M12 4v16",
  down: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
  person: "M16 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M4 21a8 7 0 0 1 16 0",
});
const D = 86400000,
  today = () => key(Date.now()),
  isReset = (x) => ["done", "report"].includes(x.k);
const route = () =>
  location.hash === "#stats"
    ? "calendar"
    : routes.includes(location.hash.slice(1))
      ? location.hash.slice(1)
      : "home";
const telegram = (i) =>
  "https://t.me/" + (i ? "Claude" : "GPT") + "ResetAlertsBot";
const textDate = (s) =>
  fmt(new Date(s + "T10:00Z"), { day: "numeric", month: "long" });

const localTimers = () => {
  try {
    return JSON.parse(localStorage.raTimers || "{}");
  } catch {
    return {};
  }
};
let onlyResets = false,
  statsProvider = -1;
function clock(t) {
  let n = Math.max(0, Math.ceil((t - Date.now()) / 1000)),
    days = Math.floor(n / 86400);
  return (
    (days ? days + L(" д. ", "d ") : "") +
    [Math.floor(n / 3600) % 24, Math.floor(n / 60) % 60, n % 60]
      .map((x) => String(x).padStart(2, "0"))
      .join(":")
  );
}
function countdown(t) {
  return '<time data-until="' + t + '">' + clock(t) + "</time>";
}
function title(i) {
  return i ? "Claude" : "ChatGPT / Codex";
}
function source(x, body) {
  return (
    '<a target="_blank" rel="noopener" href="' +
    x.url +
    '">' +
    body +
    " " +
    icon("out") +
    "</a>"
  );
}
function current(i) {
  return all.find((x) => x.i === i);
}
function pending(i) {
  const x = current(i);
  return x?.k === "plan" && x.target > Date.now() ? x : null;
}
function hero(i) {
  const e = current(i),
    upcoming = pending(i),
    last = all.find((x) => x.i === i && isReset(x)),
    mine = localTimers()[i];
  if (!e) return "";
  const main = upcoming
    ? countdown(e.target)
    : last
      ? textDate(last.date) + " <span>" + last.date.slice(0, 4) + "</span>"
      : "—";
  const info = upcoming
    ? day(e.target) + " · " + hm(e.target)
    : last
      ? (last.dayOnly ? "UTC" : hm(last.at)) +
        " · " +
        L("по данным источника", "as reported")
      : "";
  return (
    '<article class="hero ' +
    providers[i] +
    '"><canvas aria-hidden="true"></canvas><div class="brandline">' +
    logo(i) +
    title(i) +
    '</div><div class="summary"><p>' +
    (upcoming
      ? L("До ожидаемого сброса", "Until expected reset")
      : L("Последний сброс лимитов", "Last limit reset")) +
    '</p><div class="big">' +
    main +
    "</div><small>" +
    info +
    '</small></div><div class="herofoot">' +
    source(
      e,
      icon(e.k === "plan" ? "clock" : e.k === "saved" ? "ticket" : "check") +
        " " +
        (upcoming
          ? L("Анонс", "Announcement")
          : e.k === "plan"
            ? L("Анонс от ", "Announced ") + textDate(e.date)
            : label(e.k)),
    ) +
    '<button data-edit="' +
    i +
    '">' +
    icon(mine ? "clock" : "plus") +
    " " +
    (mine ? L("Мой таймер", "My timer") : L("Добавить таймер", "Add timer")) +
    "</button></div></article>"
  );
}
// Project a family of cross sections onto the card, ordered by depth.
function drawArt(canvas, i) {
  const ctx = canvas.getContext("2d"),
    n = 156,
    tau = 2 * Math.PI;
  canvas.width = 740;
  canvas.height = 600;
  ctx.translate(380, 295);
  ctx.scale(2.4, 2.4);
  const light = document.documentElement.dataset.theme === "light";
  const ink = i ? [255, 138, 88] : [99, 244, 197],
    dark = i ? "#241814" : "#0a211e";
  const curves = [];
  for (let a = 0; a < n; a++) {
    const t = (a * tau) / n,
      ct = Math.cos(t),
      st = Math.sin(t),
      points = [];
    const base = i ? 70 + 13 * Math.cos(8 * t) : 71 + 8 * Math.sin(3 * t),
      z0 = i ? 17 * Math.sin(4 * t) : 31 * Math.cos(3 * t);
    for (let b = 0; b <= 96; b++) {
      let f = (b * tau) / 96,
        twist = (i ? 4 : 1.5) * t;
      const r1 = (i ? 30 : 42) * Math.cos(f),
        r2 = (i ? 14 : 23) * Math.sin(f);
      const r = base + r1 * Math.cos(twist) - r2 * Math.sin(twist);
      const z = z0 + r1 * Math.sin(twist) + r2 * Math.cos(twist),
        x = r * ct,
        y = r * st;
      const yy = 0.78 * y - 0.625 * z;
      points.push([0.89 * x + 0.456 * yy, -0.456 * x + 0.89 * yy]);
    }
    curves.push({ points, z: 0.625 * base * st + 0.78 * z0, t });
  }
  curves.sort((a, b) => a.z - b.z);
  for (let c of curves) {
    const k = 0.48 + 0.43 * Math.cos(c.t * 3 + 0.4);
    ctx.beginPath();
    for (let [x, y] of c.points) ctx.lineTo(x, y);
    ctx.closePath();
    ctx.fillStyle = light ? (i ? "#ffede3" : "#dcf7ee") : dark;
    ctx.fill();
    const g = ctx.createLinearGradient(-90, -100, 85, 110);
    const col = (f) =>
      "rgb(" + ink.map((v) => Math.round(v * f)).join(",") + ")";
    g.addColorStop(0, col(0.42));
    g.addColorStop(0.36, col(0.95));
    g.addColorStop(0.62, col(0.4 + k * 0.45));
    g.addColorStop(1, col(0.92));
    ctx.globalAlpha = light ? 0.88 : 0.97;
    ctx.lineWidth = light ? 0.85 : 0.98;
    ctx.strokeStyle = g;
    ctx.stroke();
    ctx.globalAlpha = 1;
  }
}
function picks(v, attr) {
  return (
    '<div class="switch">' +
    [L("Все", "All"), ...brands]
      .map(
        (s, i) =>
          "<button data-" +
          attr +
          '="' +
          (i - 1) +
          '" aria-pressed="' +
          (v === i - 1) +
          '">' +
          s +
          "</button>",
      )
      .join("") +
    "</div>"
  );
}
function eventRow(x) {
  const desc =
    x.k === "plan" && x.target
      ? (x.target > Date.now()
          ? L("Ожидается", "Expected")
          : L("Ожидалось", "Expected")) +
        " " +
        hm(x.target)
      : "@" + x.author;
  return (
    '<a class="event ' +
    providers[x.i] +
    '" href="' +
    x.url +
    '" target="_blank" rel="noopener">' +
    logo(x.i) +
    '<div class="eventText"><b>' +
    label(x.k) +
    "</b><small>" +
    brands[x.i] +
    " · " +
    desc +
    '</small></div><div class="stamp">' +
    textDate(x.date) +
    (route() === "history" ? " " + x.date.slice(0, 4) : "") +
    "<small>" +
    (x.dayOnly ? "UTC" : hm(x.at)) +
    "</small></div>" +
    icon("out") +
    "</a>"
  );
}
function timeline(rows, head, full = false) {
  return (
    '<section class="panel feed"><div class="row"><h2>' +
    head +
    "</h2>" +
    (chosen
      ? "<button data-clear>" + L("Все даты", "All dates") + " ×</button>"
      : full
        ? "<small>" + rows.length + "</small>"
        : '<a class="accent" href="#history">' +
          L("Все события", "View all") +
          " " +
          icon("arrow") +
          "</a>") +
    "</div>" +
    (full && route() === "history"
      ? '<div class="filters">' +
        picks(provider, "p") +
        '<select id="type" aria-label="Event type">' +
        ["", "plan", "done", "saved"]
          .map(
            (k, i) =>
              '<option value="' +
              k +
              '" ' +
              (filter === k ? "selected" : "") +
              ">" +
              [
                L("Все события", "All types"),
                L("Анонсы", "Announcements"),
                L("Сбросы", "Resets"),
                L("Разовые", "Banked"),
              ][i] +
              "</option>",
          )
          .join("") +
        "</select></div>"
      : "") +
    (rows
      .slice(0, full ? limit : 6)
      .map(eventRow)
      .join("") ||
      '<p class="empty">' +
        L("Нет событий за этот период", "No events in this period") +
        "</p>") +
    (full && rows.length > limit
      ? "<button data-more>" + L("Ещё события", "Show more") + "</button>"
      : "") +
    "</section>"
  );
}
function calendar() {
  const d = new Date(month + "-01T10:00Z"),
    days = new Date(
      Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0),
    ).getUTCDate();
  const monthly = all.filter(
    (x) =>
      x.date.startsWith(month) &&
      (statsProvider === -1 || x.i === statsProvider),
  );
  const rows = monthly.filter((x) => !onlyResets || isReset(x));
  const period = range
    ? all.filter(
        (x) =>
          x.date >= key(Date.now() - (range - 1) * D) &&
          x.date <= today() &&
          (statsProvider === -1 || x.i === statsProvider),
      )
    : monthly;
  const total = new Set(period.filter(isReset).map((x) => x.date)).size;
  let grid = (en ? "Mo Tu We Th Fr Sa Su" : "Пн Вт Ср Чт Пт Сб Вс")
    .split(" ")
    .map((x) => "<small>" + x + "</small>")
    .join("");
  const start = (d.getUTCDay() + 6) % 7;
  for (let j = 1 - start; j <= Math.ceil((start + days) / 7) * 7 - start; j++) {
    const s = month + "-" + String(j).padStart(2, "0"),
      arr = rows.filter((x) => x.date === s);
    if (j <= 0 || j > days) {
      grid += '<span class="blank"></span>';
      continue;
    }
    const cls = arr.some(isReset) ? "reset" : arr.length ? "other" : "";
    const dots = brands
      .map((name, i) =>
        arr.some((x) => x.i === i)
          ? '<i class="' +
            providers[i] +
            (arr.some((x) => x.i === i && isReset(x)) ? " solid" : "") +
            '"></i>'
          : "",
      )
      .join("");
    const tip = arr.map((x) => brands[x.i] + " · " + label(x.k)).join(" / ");
    grid +=
      '<button data-day="' +
      s +
      '" title="' +
      tip +
      '" class="' +
      cls +
      (s === chosen ? " picked" : "") +
      (s === today() ? " now" : "") +
      '" ' +
      (arr.length ? "" : "disabled") +
      ' aria-label="' +
      textDate(s) +
      " " +
      tip +
      '">' +
      j +
      "<span>" +
      dots +
      "</span></button>";
  }
  const heading = chosen
    ? textDate(chosen)
    : route() === "calendar"
      ? L("События месяца", "Events this month")
      : L("Последние события", "Recent events");
  const side = chosen
    ? rows.filter((x) => x.date === chosen)
    : route() === "calendar"
      ? rows
      : all.filter(
          (x) =>
            (statsProvider < 0 || x.i === statsProvider) &&
            (!onlyResets || isReset(x)),
        );
  return (
    '<div class="grid"><section class="panel cal"><div class="row"><h2>' +
    L("Календарь сбросов", "Reset calendar") +
    '</h2><div class="month"><button aria-label="Previous" data-step="-1">' +
    icon("left") +
    "</button><b>" +
    fmt(d, { month: "long", year: "numeric" }).replace(" г.", "") +
    '</b><button aria-label="Next" data-step="1">' +
    icon("right") +
    '</button></div></div><div class="filters">' +
    picks(statsProvider, "stats") +
    '<label><input id="only" type="checkbox" ' +
    (onlyResets ? "checked" : "") +
    ">" +
    L("Только сбросы", "Resets only") +
    '</label></div><div class="days">' +
    grid +
    '</div><div class="legend"><span><i class="codex solid"></i>ChatGPT</span><span><i class="claude solid"></i>Claude</span><span><i></i>' +
    L("Анонс или разовый", "Announcement or banked") +
    '</span></div><div class="period row"><b>' +
    L("Статистика", "Statistics") +
    '</b><select aria-label="Period" id="range">' +
    [0, 7, 30, 90]
      .map(
        (n) =>
          '<option value="' +
          n +
          '" ' +
          (n === range ? "selected" : "") +
          ">" +
          (n
            ? L("Последние ", "Last ") + n + L(" дней", " days")
            : fmt(d, { month: "long", year: "numeric" }).replace(" г.", "")) +
          "</option>",
      )
      .join("") +
    '</select></div><div class="metrics">' +
    [
      [total, L("Дней со сбросами", "Reset days")],
      [
        period.filter((x) => x.k === "plan").length,
        L("Анонсов", "Announcements"),
      ],
      [period.filter((x) => x.k === "saved").length, L("Разовых", "Banked")],
    ]
      .map(
        (v) =>
          "<div><strong>" + v[0] + "</strong><small>" + v[1] + "</small></div>",
      )
      .join("") +
    "</div></section>" +
    timeline(side, heading, route() === "calendar" || !!chosen) +
    "</div>"
  );
}
function mine() {
  return (
    '<div class="cards">' +
    brands
      .map((name, i) => {
        const time = localTimers()[i],
          up = pending(i),
          left = time > Date.now();
        const msg =
          up && left
            ? time > up.target
              ? L(
                  "Общий сброс ожидается раньше личного.",
                  "The announced reset is earlier.",
                )
              : L(
                  "Лимит по твоему таймеру обновится первым.",
                  "Your timer ends first.",
                )
            : L(
                "Нет общего анонса с точным временем.",
                "No public reset with a known time.",
              );
        return (
          '<section class="panel ' +
          providers[i] +
          '"><div class="brandline">' +
          logo(i) +
          name +
          '</div><div class="big">' +
          (left
            ? countdown(time)
            : time
              ? L("Время вышло", "Time elapsed")
              : L("Нет таймера", "No timer")) +
          "</div><p>" +
          (time
            ? day(time) + " · " + hm(time)
            : L(
                "Введи срок из настроек своего аккаунта.",
                "Enter the time shown in your account.",
              )) +
          "</p><p>" +
          (up
            ? L("Общий анонс", "Public announcement") +
              " · " +
              day(up.target) +
              " " +
              hm(up.target) +
              "<br>"
            : "") +
          (left || !up ? msg : "") +
          '</p><div class="actions"><button class="primary" data-edit="' +
          i +
          '">' +
          (time ? L("Изменить", "Edit") : L("Создать таймер", "Set timer")) +
          "</button>" +
          (left
            ? '<button data-ics="' +
              i +
              '">' +
              icon("calendar") +
              L(" В календарь (.ics)", " Calendar (.ics)") +
              "</button>"
            : "") +
          (time
            ? '<button data-remove="' +
              i +
              '">' +
              L("Удалить", "Delete") +
              "</button>"
            : "") +
          "</div></section>"
        );
      })
      .join("") +
    "</div><p>" +
    L(
      "Время вводится вручную и хранится в этом браузере. Файл .ics добавляет событие с напоминанием за 15 минут после импорта в календарь.",
      "Timers are manual and stored in this browser. Import the .ics file for a calendar event with a 15-minute reminder.",
    ) +
    "</p>"
  );
}
function download(i) {
  const t = localTimers()[i],
    iso = (t) =>
      new Date(t).toISOString().replaceAll(/[-:]/g, "").slice(0, 15) + "Z";
  if (!(t > Date.now())) return render();
  const file = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//ResetAlert//Timer//EN",
    "BEGIN:VEVENT",
    "UID:" + i + "-" + t + "@resetalert",
    "DTSTAMP:" + iso(Date.now()),
    "DTSTART:" + iso(t),
    "DTEND:" + iso(t + 600000),
    "SUMMARY:" + brands[i] + L(" — проверить лимит", " — check usage limit"),
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    "DESCRIPTION:ResetAlert " + brands[i],
    "TRIGGER:-PT15M",
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
  ].join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob([file], { type: "text/calendar;charset=utf-8" }),
  );
  a.download = "ResetAlert-" + brands[i] + ".ics";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
function modal(body) {
  $("dialog section").innerHTML = body;
  $("dialog").showModal();
}
function edit(i) {
  const existing = localTimers()[i],
    tz = new Date(
      (existing > Date.now() ? existing : Date.now() + 3600000) + 10800000,
    )
      .toISOString()
      .slice(0, 16);
  modal(
    "<h2>" +
      brands[i] +
      " · " +
      L("Мой таймер", "My timer") +
      "</h2><p>" +
      L(
        "Когда обновится твой лимит? Укажи дату и время по Москве.",
        "When does your limit reset? Use Moscow time.",
      ) +
      '</p><form><input type="datetime-local" required value="' +
      tz +
      '"><small></small><button class="primary">' +
      L("Сохранить", "Save") +
      "</button></form>",
  );
  $("form").onsubmit = (e) => {
    e.preventDefault();
    const time = Date.parse($("form input").value + ":00+03:00");
    if (!(time > Date.now())) {
      $("form small").textContent = L(
        "Выбери время в будущем",
        "Choose a future time",
      );
      return;
    }
    localStorage.raTimers = JSON.stringify({ ...localTimers(), [i]: time });
    $("dialog").close();
    location.hash = "mine";
    render();
  };
}
function render() {
  all = providers
    .flatMap((p, i) => clean(feeds[p], i))
    .sort((a, b) => b.at - a.at);
  if (!month)
    month = today().slice(0, 7);
  const page = route(),
    idx = routes.indexOf(page),
    labels = en
      ? ["Overview", "Calendar", "History", "My limits"]
      : ["Обзор", "Календарь", "История", "Мои лимиты"];
  document.documentElement.lang = en ? "en" : "ru";
  $("nav").innerHTML = routes
    .map(
      (r, i) =>
        '<a class="' +
        (page === r ? "on" : "") +
        '" href="#' +
        r +
        '">' +
        (i === 3 ? icon("person") : "") +
        labels[i] +
        "</a>",
    )
    .join("");
  $("#theme").innerHTML = icon(
    document.documentElement.dataset.theme === "dark" ? "sun" : "moon",
  );
  $("#theme").ariaLabel = L("Сменить тему", "Switch theme");
  $("#lang").textContent = en ? "RU" : "EN";
  $("#alerts").innerHTML =
    icon("bell") + "<span>" + L("Уведомления", "Notifications") + "</span>";
  $("#alerts").ariaLabel = L("Уведомления", "Notifications");
  const live = ok.every(Boolean),
    status = busy
      ? L("Проверяем…", "Checking…")
      : live
        ? L("Обновлено в ", "Updated at ") + hm(checked)
        : L("Архив от ", "Snapshot ") +
          day(
            Math.min(
              ...Object.values(feeds).map((x) => Date.parse(x.generatedAt)),
            ),
          );
  const rows = all.filter(
    (x) =>
      (provider < 0 || x.i === provider) &&
      (!filter || filter === x.k || (filter === "done" && isReset(x))),
  );
  $("main").innerHTML =
    '<div class="title row"><h1>' +
    (idx ? labels[idx] : L("Сбросы лимитов", "Limit resets")) +
    '</h1><div class="meta"><i class="' +
    (live ? "solid" : "") +
    '"></i>' +
    status +
    '<button id="refresh" aria-label="Refresh" ' +
    (busy ? "disabled" : "") +
    ">" +
    icon("refresh") +
    "</button></div></div>" +
    (page === "mine"
      ? mine()
      : idx === 2
        ? timeline(rows, L("Все публикации", "All posts"), true)
        : (idx === 0
            ? '<div class="cards">' +
              hero(0) +
              hero(1) +
              "</div>" +
              pollCard(0) +
              pollCard(1)
            : "") + calendar());
  document.querySelectorAll("canvas").forEach((el, i) => drawArt(el, i));
  $("footer").innerHTML =
    "<span>ResetAlert · " +
    L("Независимый проект", "Independent project") +
    "</span><span>" +
    L("Данные", "Data") +
    ' · <a href="https://retroaitracker.com/api">Retro AI Tracker</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>) · <a href="https://github.com/PengZoneLab/thsottiaux-Tibo-x-monitor">Tibo Monitor</a></span>';
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("button");
  if (!b || b.closest("form")) return;
  const d = b.dataset;
  if (b.id === "alerts")
    return modal(
      "<h2>" +
        L("Уведомления в Telegram", "Telegram alerts") +
        "</h2><p>" +
        L(
          "Все сбросы ChatGPT, Codex и Claude в одном канале.",
          "Reset announcements for ChatGPT, Codex and Claude in one channel.",
        ) +
        '</p><a class="row channel-link" href="https://t.me/ResetAlertAI" target="_blank" rel="noopener"><span class="brandline">' +
        icon("bell") + "@ResetAlertAI</span>" + icon("out") +
        "</a><p>" + L(
          "Для уведомлений по тарифу открой бота, нажми «Старт» и выбери /settings.",
          "For plan alerts, open a bot, press Start and use /settings.",
        ) +
        "</p>" +
        brands
          .map(
            (name, i) =>
              '<a class="row ' +
              providers[i] +
              '" href="' +
              telegram(i) +
              '" target="_blank" rel="noopener"><span class="brandline">' +
              logo(i) +
              name +
              "</span>" +
              icon("out") +
              "</a>",
          )
          .join(""),
    );
  if (b.classList.contains("close")) return $("dialog").close();
  if (b.id === "refresh") return refresh();
  if (d.edit != null) return edit(+d.edit);
  if (d.ics != null) return download(+d.ics);
  if (d.remove != null) {
    let v = localTimers();
    delete v[d.remove];
    localStorage.raTimers = JSON.stringify(v);
  }
  if (b.id === "theme")
    document.documentElement.dataset.theme = localStorage.alertTheme =
      document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  if (b.id === "lang") {
    en = !en;
    localStorage.lang = en ? "en" : "ru";
  }
  if (d.p != null) {
    provider = +d.p;
    limit = 8;
  }
  if (d.stats != null) {
    statsProvider = +d.stats;
    chosen = "";
    limit = 8;
  }
  if (d.more != null) limit += 12;
  if (d.step) {
    range = 0;
    const dt = new Date(month + "-01");
    dt.setUTCMonth(dt.getUTCMonth() + Number(d.step));
    month = dt.toISOString().slice(0, 7);
    chosen = "";
    limit = 8;
  }
  if (d.clear != null) chosen = "";
  if (d.day) chosen = chosen === d.day ? "" : d.day;
  render();
  if (d.day && innerWidth < 930)
    $(".feed").scrollIntoView({ behavior: "smooth" });
});
document.addEventListener("change", (ev) => {
  if (ev.target.id === "type") filter = ev.target.value;
  else if (ev.target.id === "range") range = +ev.target.value;
  else if (ev.target.id === "only") {
    onlyResets = ev.target.checked;
    chosen = "";
  } else return;
  limit = 8;
  render();
});
onhashchange = () => {
  chosen = filter = "";
  provider = -1;
  limit = 8;
  render();
  scrollTo(0, 0);
};
setInterval(
  () =>
    document.querySelectorAll("[data-until]").forEach((x) => {
      if (+x.dataset.until <= Date.now()) render();
      else x.textContent = clock(+x.dataset.until);
    }),
  1000,
);
refresh();
setInterval(() => {
  if (!document.hidden) refresh();
}, 180000);
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && Date.now() - checked > 180000) refresh();
});
