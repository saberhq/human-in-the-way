// Runs the page's checks under node (the combined script tests/test_page.py builds) and exits 1 when one fails.
import { execFileSync } from "node:child_process"; import { fileURLToPath } from "node:url"; import vm from "node:vm";
const script = execFileSync(process.env.PYTHON || "python3", ["-I", fileURLToPath(new URL("../test_page.py", import.meta.url)), "--script"], { encoding: "utf8", maxBuffer: 1 << 26 });
vm.runInThisContext(script, { filename: "page-check.js" }); process.exitCode = (await globalThis.PAGE_DONE) ? 1 : 0;
