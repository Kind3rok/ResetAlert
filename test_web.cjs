const fs = require("node:fs");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const script = ["snapshot.js", "schedule.js", "votes.js", "app.js"]
  .map((x) => fs.readFileSync("docs/" + x, "utf8"))
  .join("\n")
  .split("document.addEventListener")[0];
vm.runInNewContext(
  script +
    `
// Fixtures exist only inside this test.
const row={i:0,id:"111",k:"plan",url:"https://x.com/thsottiaux/status/111",date:today(),at:Date.now()-1000};
all=[row];
assert(pollCard(0).includes("https://t.me/GPTResetAlertsBot?start=vote_111_yes"));
assert(!pollCard(1));
community={published:Math.floor(Date.now()/1000),polls:{codex:{event:"222",admin:true,plans:{Plus:[3,2]}}}};
assert(!pollCard(0).includes("Ответы по тарифам"));
community.polls.codex.event="111";
assert(pollCard(0).includes("Сбросился · 3"));
assert(pollCard(0).includes("Пока нет · 2"));
assert(pollCard(0).includes("Подтвердил администратор"));
assert(!isReset(row));
all.unshift({...row,k:'done',at:Date.now()});
assert(!pollCard(0));
all=[{...row,at:Date.now()-48*3600000}];
assert(!pollCard(0));
`,
  { assert, localStorage: {} },
);
console.log("Web poll checks OK");
