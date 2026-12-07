// Run after stored_hostile.js: the place kept for the file read last holds a time far outside the clock's range and a
// heading with the mark that reverses the text after it.
window.localStorage.setItem("demo.docs.recent", JSON.stringify(["tasks/T3.md"]));
window.localStorage.setItem("demo.docs.pos", JSON.stringify({ "tasks/T3.md": { h: "md-goal", t: "‮goal of the fit", ts: -1e13 } }));
