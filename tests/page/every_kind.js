// The /api/doc answer for tests/fixtures/docs/every-kind.md laid into the demo's docs/, written by `python3 -m tests.test_markdown --every-kind`.
var EVERY_KIND = {
 "v": 1,
 "doc": {
  "path": "docs/every-kind.md",
  "kind": "doc",
  "title": "Every kind of name",
  "html": "<h1 id=\"md-every-kind-of-name\">Every kind of name <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-every-kind-of-name\" aria-label=\"Link to this heading\">#</a></h1>\n<p>A made-up page that names each kind of thing the reader links, once as it resolves and once as it does not.</p>\n<h2 id=\"md-tasks-and-questions\">Tasks and questions <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-tasks-and-questions\" aria-label=\"Link to this heading\">#</a></h2>\n<ul>\n<li>In prose: <a class=\"d-ref\" href=\"#/task/T3\">T3</a> and <a class=\"d-ref\" href=\"#/ask/A7\">A7</a>. Not on record: <span class=\"d-broken\">T77</span> and <span class=\"d-broken\">A77</span>.</li>\n<li>In code: <a class=\"d-ref\" href=\"#/task/T3\"><code>T3</code></a> and <a class=\"d-ref\" href=\"#/ask/A7\"><code>A7</code></a>. Not on record: <code>T77</code> and <code>A77</code>.</li>\n</ul>\n<h2 id=\"md-ideas\">Ideas <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-ideas\" aria-label=\"Link to this heading\">#</a></h2>\n<ul>\n<li>A wiki reference: <a class=\"d-ref\" href=\"#/idea/canopy-threshold\">[[canopy-threshold]]</a>. One with no file: <span class=\"d-broken\">[[no-such-idea]]</span>.</li>\n<li>In code: <a class=\"d-ref\" href=\"#/idea/canopy-threshold\"><code>canopy-threshold</code></a>. One with no file: <code>no-such-idea</code>.</li>\n<li>A reading note by its slug, in code: <a class=\"d-ref\" href=\"#/doc/reading/2026-03-03-urban-heat-review.md\"><code>urban-heat-review</code></a>.</li>\n<li>A bare slug in prose stays a word: canopy-threshold.</li>\n</ul>\n<h2 id=\"md-files\">Files <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-files\" aria-label=\"Link to this heading\">#</a></h2>\n<ul>\n<li>A Markdown link: <a class=\"d-ref\" href=\"#/doc/docs/sensor-drift.md\">the drift rules</a>. One to a missing file: <span class=\"d-broken\">gone</span>.</li>\n<li>A bare path in prose: <a class=\"d-ref\" href=\"#/doc/tasks/T3.md\">tasks/T3.md</a>. One that is missing: tasks/T77.md.</li>\n<li>In code, from the root: <a class=\"d-ref\" href=\"#/doc/tasks/T3.md\"><code>tasks/T3.md</code></a> and <a class=\"d-ref\" href=\"#/doc/handoffs/2026-03-09-t2-canopy-map.md\"><code>handoffs/2026-03-09-t2-canopy-map.md</code></a>.</li>\n<li>In code, from this page&#x27;s folder, at a heading: <a class=\"d-ref\" href=\"#/doc/docs/first-fit.md#md-the-result\"><code>first-fit.md#the-result</code></a>.</li>\n<li>In code, not a listed file: <code>CLAUDE.md</code>, <code>scripts/fit.py</code>, <code>data/raw/sensors/</code> and <code>tasks/T77.md</code>.</li>\n</ul>\n<h2 id=\"md-sessions\">Sessions <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-sessions\" aria-label=\"Link to this heading\">#</a></h2>\n<ul>\n<li>In code, short and full: <a class=\"d-ref\" href=\"#board=3f9a1c2e\"><code>3f9a1c2e</code></a> and <a class=\"d-ref\" href=\"#board=3f9a1c2e\"><code>3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b</code></a>.</li>\n<li>In code, not on record: <code>0f3a9c21</code>.</li>\n<li>In prose a session id stays text: 3f9a1c2e.</li>\n</ul>\n<h2 id=\"md-what-the-kit-holds-no-record-of\">What the kit holds no record of <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-what-the-kit-holds-no-record-of\" aria-label=\"Link to this heading\">#</a></h2>\n<ul>\n<li>A commit <code>9f8e7d6c</code>, a script&#x27;s line <code>scripts/fit.py:12</code> and a folder <code>data/clean/</code> stay code.</li>\n</ul>\n<h2 id=\"md-hostile-code-spans\">Hostile code spans <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-hostile-code-spans\" aria-label=\"Link to this heading\">#</a></h2>\n<ul>\n<li><code>javascript:alert(1)</code>, <code>../tasks/T3.md</code>, <code>./tasks/T3.md</code>, <code>T3&quot;</code>, <code>T3‏</code> and <code>a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1a1</code>.</li>\n</ul>\n<h2 id=\"md-fenced-code\">Fenced code <a class=\"d-self\" href=\"#/doc/docs/every-kind.md#md-fenced-code\" aria-label=\"Link to this heading\">#</a></h2>\n<pre><code>T3 A7 tasks/T3.md 3f9a1c2e canopy-threshold\n`T3`\n</code></pre>",
  "headings": [
   {
    "level": 2,
    "text": "Tasks and questions",
    "anchor": "md-tasks-and-questions"
   },
   {
    "level": 2,
    "text": "Ideas",
    "anchor": "md-ideas"
   },
   {
    "level": 2,
    "text": "Files",
    "anchor": "md-files"
   },
   {
    "level": 2,
    "text": "Sessions",
    "anchor": "md-sessions"
   },
   {
    "level": 2,
    "text": "What the kit holds no record of",
    "anchor": "md-what-the-kit-holds-no-record-of"
   },
   {
    "level": 2,
    "text": "Hostile code spans",
    "anchor": "md-hostile-code-spans"
   },
   {
    "level": 2,
    "text": "Fenced code",
    "anchor": "md-fenced-code"
   }
  ],
  "entries": [],
  "plain_text": false,
  "trimmed": false,
  "problem": null,
  "lines": 44
 }
};
