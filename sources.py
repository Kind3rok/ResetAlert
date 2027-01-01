"""Public reset records, plus optional direct X search."""

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

AUTHORS = {
    "codex": ["thsottiaux", "OpenAI", "OpenAIDevs", "ChatGPTapp"],
    "claude": [
        "ClaudeDevs",
        "lydiahallie",
        "claudeai",
        "alexalbert__",
        "bcherny",
        "AnthropicAI",
    ],
}
LABELS = {
    "Completed": "done",
    "Reset report": "report",
    "Announced": "plan",
    "Banked reset": "saved",
}
PLANS = {
    "codex": "Go Plus Pro Business Enterprise".split(),
    "claude": "Pro Max Ultra Team Enterprise".split(),
}


def request(url, body=None, bearer=None):
    req = Request(url, headers={"User-Agent": "ResetWatch/1.0"})
    if bearer:
        req.add_header("Authorization", "Bearer " + bearer)
    if body is not None:
        req.add_header("Content-Type", "application/json")
        req.data = json.dumps(body).encode()
    with urlopen(req, timeout=25) as res:
        return json.load(res)


def stamp(raw):
    return int(datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp())


def normalize(p, row):
    kind = LABELS.get(row.get("label"))
    src = re.fullmatch(
        r"https://(?:www\.)?(?:x|twitter)\.com/(\w+)/status/(\d+)(?:\?.*)?",
        row.get("source") or "",
        re.I,
    )
    if not kind or not src or src[1].lower() not in map(str.lower, AUTHORS[p]):
        return
    scope = row.get("scope") or ""
    if re.search("no new allocation|cancelled|no reset", scope, re.I):
        return
    return (
        src[2],
        kind,
        stamp(row["at"]),
        src[1],
        scope[:240],
        "retro",
        bool(row.get("dayOnly")),
    )


def tracker(p, fetch=request):
    data = fetch("https://retroaitracker.com/api/public/resets/" + p)
    if data["provider"] != p or not data["entries"]:
        raise ValueError("Missing feed")
    events = [ev for row in data["entries"] if (ev := normalize(p, row))]
    if not events:
        raise ValueError("Unknown schema")
    return events


def classify(p, author, text):
    """High precision rules for direct X posts only. Ambiguous replies are skipped."""
    s = " ".join(text.lower().replace("’", "'").split())
    if author.lower() not in map(str.lower, AUTHORS[p]):
        return
    if re.search(
        r"\?|https?://\S+/status/|\b(no|not|never|might|maybe|perhaps|could|would|rumor|hope|wish|if|cancelled|canceled|yesterday|password|weekly schedule|every|daily|last week|expected|prediction|reminder|expire[sd]?|without)\b|n't\b|how to|your next|resets? (in \d+ (hours|days) by default|automatically)",
        s,
    ):
        return
    if author.lower() != "thsottiaux" and not re.search(
        r"\b(limits?|usage|quota|codex|chatgpt|claude|banked|saved)\b", s
    ):
        return
    if not re.search(r"\bresets?(?:ting)?\b", s):
        return
    if re.search(r"\b(banked|saved|redeemable) resets?\b|reset for free", s):
        if re.search(
            r"\b(granted|added|loading|loaded|available|giving|issued|sent|rolling out)\b",
            s,
        ):
            return "saved"
        return
    if re.search(
        r"\bwe(?:'ll| will| are going to| plan to) (?:also )?reset\b|(?:today|tomorrow) is a reset\b|\breset (?:is )?(?:planned|coming|tomorrow|today|in the next|at \d)|\bwill be reset\b",
        s,
    ):
        return "plan"
    if re.search(
        r"\bwe(?:'ve| have)? (?:also |just |now |already |gone ahead and )*reset (?:the |all |your |weekly |usage |5-hour |rate |and |for |everyone|limits?|codex|chatgpt)|\blimits? (?:have |has |were |are |now |been |also |just )+reset\b|reset (?:is )?(?:done|complete|completed)\b",
        s,
    ):
        return "report"


def direct(p, token, since, fetch=request, items=None):
    authors = " OR ".join("from:" + a for a in AUTHORS[p])
    query = dict(
        query=f"({authors}) (reset OR resets OR resetting OR (is:reply (PST OR PDT OR PT OR UTC OR GMT))) -is:retweet",
        start_time=datetime.fromtimestamp(since, timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        ),
        max_results=100,
        expansions="author_id",
    )
    query["tweet.fields"] = "created_at,author_id,conversation_id,referenced_tweets"
    events = []
    while True:
        data = fetch(
            "https://api.x.com/2/tweets/search/recent?" + urlencode(query), bearer=token
        )
        if data.get("errors"):
            raise ValueError("X response")
        users = {
            u["id"]: u["username"] for u in data.get("includes", {}).get("users", [])
        }
        for post in data.get("data", []):
            author = users[post["author_id"]]
            if items is not None:
                items.append((post, author))
            kind = classify(p, author, post["text"])
            if kind:
                events.append(
                    (
                        post["id"],
                        kind,
                        stamp(post["created_at"]),
                        author,
                        "",
                        "x",
                        False,
                    )
                )
        if not data["meta"].get("next_token"):
            return events
        query["next_token"] = data["meta"]["next_token"]
