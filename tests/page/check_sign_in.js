// world: page/sign_in.js auth.js
// The sign-in starts the browser's memory from the server's file alone: every key under the prefix goes, then the
// handed-over ones are written.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  var keys = Object.keys(localStorage.items).sort();
  var under = keys.filter(function (k) { return k.indexOf("demo.") === 0; });
  check("the sign-in keeps the token and the header's name under this port's keys",
    localStorage.getItem("dashboard-token-4800") === "token-of-the-checks" &&
    localStorage.getItem("dashboard-header-4800") === "X-Demo-Token");
  check("every key under the prefix is the server's: a key left from another launch is gone",
    under.join(" ") === "demo.board.theme demo.docs.pinned" && localStorage.getItem("demo.board.db.tasks") === null, under.join(" "));
  check("a handed-over value replaces the one left behind", localStorage.getItem("demo.docs.pinned") === '["docs/a.md"]' &&
    localStorage.getItem("demo.board.theme") === "dark");
  check("a key under another prefix is left alone", localStorage.getItem("other.board.theme") === "light");
  check("the tags are taken out and the dashboard opens", document.querySelector("meta") === null &&
    window.location.replaced === "/");
  var failed = results.filter(function (r) { return !r.ok; }).length;
  say(failed ? "failed " + failed : "ok " + results.length);
  return Promise.resolve(failed);
})();
