// Only aggregate counters cross the boundary between the bots and Pages.
let community = null;
async function readVotes() {
  try {
    const response = await fetch(
      "https://raw.githubusercontent.com/Kind3rok/ResetAlert/resetalert-data/votes.json",
      { cache: "no-store", signal: AbortSignal.timeout(6000) },
    );
    if (!response.ok) throw Error();
    const data = await response.json();
    if (!Number.isSafeInteger(data.published) || !data.polls) throw Error();
    community = data;
  } catch {
    community = null;
  }
}
function livePoll(i, now = Date.now()) {
  const [last, prev] = all
    .filter(x => x.i === i && !x.dayOnly && ["plan","done","report"].includes(x.k) && x.at <= now)
    .sort((a,b) => b.at - a.at || Number(a.k === "plan") - Number(b.k === "plan") || b.id.localeCompare(a.id));
  if (!last) return null;
  const hour = 3600000;
  const closes = last.at + (last.k === "plan" ? 48 : 12) * hour;
  if (now >= closes) return null;
  const paired = last.k !== "plan" && prev?.k === "plan" && last.at - prev.at < 48 * hour;
  return {row: paired ? prev : last, last, closes};
}
function pollCard(i) {
  const active = livePoll(i);
  if (!active) return "";
  const {row, last, closes} = active;
  const poll = community?.polls?.[providers[i]];
  const valid = poll?.event === row.id && poll.plans;
  const plans = valid
    ? Object.entries(poll.plans).filter(
        ([plan, pair]) =>
          /^(Go|Plus|Pro|Business|Enterprise|Max|Ultra|Team|Other)$/.test(
            plan,
          ) &&
          Array.isArray(pair) &&
          pair.length === 2 &&
          pair.every((n) => Number.isSafeInteger(n) && n >= 0),
      )
    : [];
  const yes = plans.reduce((n, x) => n + x[1][0], 0),
    no = plans.reduce((n, x) => n + x[1][1], 0);
  const target = telegram(i) + "?start=vote_" + row.id + "_";
  const lang = L("Пока нет", "Not yet"),
    done = L("Сбросился", "Reset");
  const results = valid
    ? '<div class="answers"><div class="row"><b>' +
      done +
      " · " +
      yes +
      "</b><span>" +
      lang +
      " · " +
      no +
      '</span></div><div class="meter"><div style="width:' +
      (yes + no ? (100 * yes) / (yes + no) : 0) +
      '%"></div></div>' +
      (plans.length
        ? "<details><summary>" +
          L("Ответы по тарифам", "Results by plan") +
          "</summary>" +
          plans
            .map(
              ([p, [a, b]]) =>
                '<div class="row"><span>' +
                (p === "Other" ? L("Другой", "Other") : p) +
                "</span><span>" +
                a +
                " / " +
                b +
                "</span></div>",
            )
            .join("") +
          "</details>"
        : "") +
      "<small>" +
      L("Сводка от ", "Results as of ") +
      day(community.published * 1000) +
      " · " +
      hm(community.published * 1000) +
      "</small></div>"
    : "<p>" +
      L(
        "Сводки на сайте пока нет. В боте доступна команда /results.",
        "Site summary unavailable. Use /results in Telegram.",
      ) +
      "</p>";
  const approved = valid && poll.admin === true;
  return (
    '<section class="panel poll ' +
    providers[i] +
    '"><div class="row"><div class="brandline">' +
    logo(i) +
    title(i) +
    "</div>" +
    source(last, L("Публикация от ", "Posted ") + textDate(last.date)) +
    "</div><h2>" +
    L("У тебя сбросился лимит?", "Did your limit reset?") +
    "</h2><p>" +
    (last.k === "plan" ? L("Ждём подтверждения.", "Awaiting confirmation.")
      : last.k === "done" ? L("Источник подтвердил сброс.", "Source confirmed the reset.")
      : L("Появилось сообщение о сбросе.", "Reset reported.")) +
    L(" Опрос до ", " Vote until ") + day(closes) + " · " + hm(closes) +
    "</p>" +
    (approved
      ? '<b class="approved">' +
        icon("check") +
        " " +
        L(
          "Подтвердил администратор ResetAlert",
          "Confirmed by ResetAlert admin",
        ) +
        "</b>"
      : "") +
    '<div class="pollgrid"><div><div class="choices"><a href="' +
    target +
    'yes" target="_blank" rel="noopener">' +
    icon("check") +
    done +
    '</a><a href="' +
    target +
    'no" target="_blank" rel="noopener">' +
    icon("clock") +
    lang +
    "</a></div><small>" +
    L(
      "В Telegram нажми «Старт» и выбери тариф. Ответ можно изменить.",
      "In Telegram, press Start and choose a plan. You can change your vote.",
    ) +
    "</small></div>" +
    results +
    "</div></section>"
  );
}
