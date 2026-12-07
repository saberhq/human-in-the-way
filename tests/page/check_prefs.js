// world: kit.js core.js home.js start.js
// The server's copy of this tab's keys: asked once, each change sent once, nothing outside the limits, a refusal
// silent and not sent again until the value changes, and a last send when the tab is left.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function gets() { return DOM.requests.filter(function (r) { return r.url === "/api/prefs" && r.method === "GET"; }).length; }
  function sent() {
    return DOM.requests.filter(function (r) { return r.url === "/api/prefs" && r.method === "POST"; })
      .map(function (r) { var b = JSON.parse(r.body); b.keepalive = r.keepalive; return b; });
  }
  function names(list) { return list.map(function (b) { return b.name + "=" + b.value; }).join("|"); }
  async function tick() { DOM.advance(0); await DOM.settle(); DOM.advance(0); await DOM.settle(); }
  async function again() { await refresh(true); await tick(); }

  async function run() {
    await DOM.settle();
    await tick();
    var pre = Kit.prefix();
    check("the keys are kept under the kit's prefix, worked out from the sign-in's header", pre === "demo.");
    check("the server's copy is asked once, after the first draw", gets() === 1);
    await again();
    await again();
    check("and never again on a refresh", gets() === 1);

    var before = sent().length;
    localStorage.setItem(pre + "board.sessions", "all");
    await again();
    var now = sent().slice(before);
    check("a changed key is sent once, its prefix taken off", names(now) === "board.sessions=all" && now[0].keepalive === false,
      names(now));
    await again();
    check("and not again while it stands still", sent().length === before + 1);

    before = sent().length;
    localStorage.setItem("other.board.sessions", "all");
    localStorage.setItem(pre + "Board Theme", "dark");
    localStorage.setItem(pre + "a" + new Array(70).join("b"), "x");
    localStorage.setItem(pre + "board.big", new Array(8194).join("y"));
    localStorage.setItem(pre + "board.lone", "half \uD800 a pair");
    await again();
    check("nothing is sent of a key outside the prefix, a name outside the pattern, a value over 8192 characters or a lone half of a pair",
      sent().length === before, names(sent().slice(before)));
    localStorage.removeItem(pre + "board.big");
    localStorage.removeItem(pre + "board.lone");

    var answered = el("ans-A7") || document.querySelector(".ansin");
    if (answered) { answered.value = "a word not sent"; DOM.fire(answered, "input"); }
    await again();
    check("a word typed and not sent stays in the tab: no key holds it and nothing sends it",
      sent().slice(before).every(function (b) { return b.value.indexOf("a word not sent") < 0; }) &&
      Object.keys(localStorage.items || {}).every(function (k) { return String(localStorage.getItem(k)).indexOf("a word not sent") < 0; }));

    before = sent().length;
    localStorage.removeItem(pre + "board.sessions");
    await again();
    check("a key taken away is sent empty, once", names(sent().slice(before)) === "board.sessions=");
    await again();
    check("and the empty value is not sent again", sent().length === before + 1);

    DOM.posts["/api/prefs"] = { refuse: "prefs-full" };
    before = sent().length;
    var downBefore = el("down").textContent;
    localStorage.setItem(pre + "board.askt", "[\"T1\"]");
    await again();
    check("a refused value is sent once and shows nothing",
      names(sent().slice(before)) === "board.askt=[\"T1\"]" && !el("toast").classList.contains("on") &&
      el("down").textContent === downBefore && DOM.errors.length === 0, names(sent().slice(before)));
    await again();
    await again();
    check("and is not sent again while it stands still", sent().length === before + 1);
    localStorage.setItem(pre + "board.askt", "[\"T2\"]");
    await again();
    check("a refused key whose value changes is sent again", names(sent().slice(before + 1)) === "board.askt=[\"T2\"]");
    DOM.posts["/api/prefs"] = FIXTURES["writes.json"]["/api/prefs"].answer;

    before = sent().length;
    localStorage.setItem(pre + "board.sessions", "archived");
    DOM.fire("window", "pagehide");
    await DOM.settle();
    var left = sent().slice(before);
    check("leaving the tab sends what changed, held open past the page",
      left.length >= 1 && left.every(function (b) { return b.keepalive === true; }) &&
      left.some(function (b) { return b.name === "board.sessions" && b.value === "archived"; }), JSON.stringify(left));
    before = sent().length;
    localStorage.setItem(pre + "board.sessions", "active");
    document.visibilityState = "hidden";
    DOM.fire("document", "visibilitychange");
    await DOM.settle();
    document.visibilityState = "visible";
    left = sent().slice(before);
    check("so does hiding it", left.length === 1 && left[0].keepalive === true && left[0].value === "active", JSON.stringify(left));
    check("the copy was asked once in all", gets() === 1);
    check("no script error", DOM.errors.length === 0, DOM.errors.join(" | "));
    return results.filter(function (r) { return !r.ok; }).length;
  }

  return run().then(function (failed) { say(failed ? "failed " + failed : "ok " + results.length); return failed; });
})();
