// Starts the dashboard once every script is in: the sign-in, the first draw, the tab the address names, the refresh loop.
(function () {
  "use strict";
  if (Kit.refuseWorker()) return;
  if (!Kit.signedIn()) {
    Kit.signOut();
    return;
  }
  refresh(true).then(function () {
    if (typeof railTo === "function") railTo();
    startTabs();
    startLoop();
    var tick = setInterval(function () { if (CURRENT) tickAge(CURRENT); }, 30e3);
    Kit.onStop(function () { clearInterval(tick); });
  });
})();
