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
// A December snapshot must not override January in Moscow.
Date.now = () => Date.parse("2026-12-31T22:30:00Z");
const location = {hash:"#home"};
const nodes = {};
const document = {
  documentElement:{dataset:{theme:"dark"}},
  querySelector:q => nodes[q] ||= {},
  querySelectorAll:() => []
};
render();
assert.equal(month,"2027-01");
assert(nodes.main.innerHTML.toLowerCase().includes("январь"));
month = "2026-12";
render();
assert.equal(month,"2026-12");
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
const confirmed=Date.now();
all.unshift({...row,id:"234",k:'done',at:confirmed});
assert(pollCard(0).includes("Сбросился · 3"));
assert(pollCard(0).includes("vote_111_yes"));
assert(!livePoll(0,confirmed+12*3600000));
all.pop();
assert(pollCard(0).includes("vote_234_yes"));
all.unshift({...row,id:'456',at:confirmed+1});
assert.equal(livePoll(0,confirmed+1).row.id,'456');
all=[{...row,at:Date.now()-48*3600000}];
assert(!pollCard(0));
`,
  { assert, localStorage: {} },
);
console.log("Web poll checks OK");
