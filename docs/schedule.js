// Confirmed post times, keyed by X post ID. Never derive a reset from a post timestamp alone.
const deadline = { "2138759663550452084": "2027-01-01T01:00:00Z" };

function parsePacific(text, posted) {
  const m = text
    .trim()
    .match(
      /^(?:(?:reset|today|tomorrow|at) +){0,3}(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(am|pm)\s+(PST|PDT)[.!]?$/i,
    );
  if (!m) return;
  const offset = m[4].toUpperCase() === "PST" ? 8 : 7;
  const local = new Date(posted - offset * 3600000);
  local.setUTCHours(
    (+m[1] % 12) + (m[3].toLowerCase() === "pm" ? 12 : 0),
    Number(m[2] || 0),
    0,
    0,
  );
  const target =
    +local + offset * 3600000 + (/tomorrow/i.test(text) ? 86400000 : 0);
  if (target > posted && target - posted < 172800000)
    return new Date(target).toISOString();
}

// Only match a time to an already classified announcement from the same post.
async function updateTimes(events) {
  const recent = events.filter(
    (e) =>
      e.k === "plan" &&
      !e.dayOnly &&
      !e.target &&
      e.at > Date.now() - 172800000 &&
      e.url.startsWith("https://x.com/thsottiaux/"),
  );
  if (!recent.length) return;
  const r = await fetch(
    "https://raw.githubusercontent.com/PengZoneLab/thsottiaux-Tibo-x-monitor/master/latest.md",
    { signal: AbortSignal.timeout(6000) },
  );
  if (!r.ok) return;
  for (const block of (await r.text()).split("**Time**:")) {
    const id = block.match(
      /\*\*Link\*\*:\s*https:\/\/x\.com\/thsottiaux\/status\/(\d+)/,
    )?.[1];
    const text = block.match(/\*\*Content\*\*:\s*([^\n]+)/)?.[1];
    const event = recent.find((e) => e.id === id);
    if (event && text) {
      const t = parsePacific(text, event.at);
      if (t) deadline[id] = t;
    }
  }
}
