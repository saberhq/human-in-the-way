// Run before auth.js: the sign-in page's two tags, a browser that still holds keys under the prefix from another
// launch on this port, one key under another prefix, and an address that can be replaced.
document.head.innerHTML = '<meta name="dashboard-token" content="token-of-the-checks" data-header="X-Demo-Token">' +
  '<meta name="dashboard-prefs" content="' + esc(JSON.stringify({ "board.theme": "dark", "docs.pinned": "[\"docs/a.md\"]" })) + '">';
function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;"); }
window.localStorage.setItem("demo.docs.pinned", JSON.stringify(["docs/other-project-plan.md"]));
window.localStorage.setItem("demo.board.db.tasks", JSON.stringify({ v: 3, q: "words left from another project" }));
window.localStorage.setItem("other.board.theme", "light");
window.location.replace = function (to) { window.location.replaced = to; };
