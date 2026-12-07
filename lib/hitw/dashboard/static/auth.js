// Moves the sign-in token from this page into the origin's storage under this port's key, and opens the dashboard.
// While a service worker controls the page, it signs nothing in: it removes every worker and says so.
(function () {
  "use strict";
  var WORKER = "A service worker had taken over this address, so the dashboard did not sign in. " +
    "It has been removed: start the dashboard again.";
  var tag = document.querySelector('meta[name="dashboard-token"]');
  var token = tag ? tag.getAttribute("content") || "" : "";
  var header = tag ? tag.getAttribute("data-header") || "" : "";
  if (tag) tag.parentNode.removeChild(tag);
  var memo = document.querySelector('meta[name="dashboard-prefs"]');
  var kept = memo ? memo.getAttribute("content") || "" : "";
  if (memo) memo.parentNode.removeChild(memo);
  var workers = window.navigator && window.navigator.serviceWorker;
  if (workers && workers.controller) {
    workers.getRegistrations().then(function (all) {
      all.forEach(function (one) { one.unregister(); });
    });
    document.addEventListener("DOMContentLoaded", function () { document.body.textContent = WORKER; });
    return;
  }
  try {
    window.localStorage.setItem("dashboard-token-" + window.location.port, token);
    window.localStorage.setItem("dashboard-header-" + window.location.port, header);
  } catch (refused) {
    // Without storage the page cannot sign its requests; it says so, and the person starts the dashboard again.
  }
  // What the server remembers for the page goes back under the very keys the page reads it by, and nothing else: every
  // key left under the prefix goes first, so the server's file is the only memory a launch starts from.
  // The prefix by the rule kit.js's `prefix` uses: this page loads this file alone.
  var named = /^X-([A-Za-z][A-Za-z0-9]*)-Token$/.exec(header);
  var prefix = (named ? named[1].toLowerCase() : "kit") + ".";
  try {
    var store = window.localStorage, old = [];
    for (var i = 0; i < store.length; i++) {
      var key = store.key(i);
      if (typeof key === "string" && key.indexOf(prefix) === 0) old.push(key);
    }
    old.forEach(function (key) { store.removeItem(key); });
    var held = JSON.parse(kept || "{}");
    Object.keys(held).forEach(function (name) {
      if (/^[a-z][a-z0-9._-]{0,63}$/.test(name) && typeof held[name] === "string") {
        store.setItem(prefix + name, held[name]);
      }
    });
  } catch (refused) {
    // A hand-over that cannot be read is left out; the page then starts from its defaults.
  }
  window.location.replace("/");
})();
