// Run before the page's scripts: every key the dashboard keeps holds a value of the wrong type or shape, hostile
// text, an object with a `length`, or the name `__proto__`.

var STORED = (function () {
  var bad = HOSTILE.text;
  var put = {
    "board.theme": bad(901),
    "board.fold": '{"__proto__":{"asks":true},"asks":"yes","sessions":{"length":3}}',
    "board.askt": JSON.stringify([bad(902), { length: 2 }, 5, "__proto__"]),
    "board.home": bad(903),
    "board.sessions": "__proto__",
    "board.db.tasks": JSON.stringify({ v: 3, view: { length: 1 }, group: "__proto__", lgroup: {}, sort: bad(904), dir: 5,
      q: { length: 4 }, filters: { flag: [{ length: 1 }, 7] }, shut: [{}, bad(905)], fshut: "x" })
      .replace('"filters":{', '"filters":{"__proto__":["open"],'),
    "board.db.ideas": "[1,2",
    "docs.groups": '{"__proto__":true,"core":{"length":1},"g1":"open","g2":1}',
    "docs.recent": JSON.stringify(["__proto__", { length: 3 }, 7, "tasks/T3.md", bad(906)]),
    "docs.pinned": JSON.stringify({ length: 2, 0: "tasks/T1.md" }),
    "docs.rails": '{"files":0,"side":null,"__proto__":{"files":false}}',
    "docs.pos": JSON.stringify({ "tasks/T3.md": { h: "md-goal", t: bad(907), ts: 1e9 },
      "docs/sensor-drift.md": { h: { length: 1 }, t: { length: 5 }, ts: "9" } })
      .replace(/^\{/, '{"__proto__":{"h":"md-x","t":{"length":3}},')
  };
  Object.keys(put).forEach(function (k) { window.localStorage.setItem("demo." + k, put[k]); });
  return put;
})();
