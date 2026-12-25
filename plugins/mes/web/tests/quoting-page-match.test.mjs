import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";
import { fileURLToPath } from "node:url";

const require = createRequire(
  new URL("../../../core/web/package.json", import.meta.url),
);
const { build } = require("esbuild");
const bundled = await build({
  entryPoints: [
    fileURLToPath(new URL("../src/views/mes/quoting/pdfGroups.ts", import.meta.url)),
  ],
  bundle: true,
  write: false,
  platform: "node",
  format: "cjs",
});
const module = { exports: {} };
new Function("module", "exports", bundled.outputFiles[0].text)(
  module,
  module.exports,
);
const { matchedPageIndex, pageDrawingTitle } = module.exports;

test("打开零件时按图号进入对应页，旧解析结果可从页内文字回退识别", () => {
  const pages = [
    { title: "JIM-MHH-001", text: "DWG NO. JIM-MHH-001" },
    { text: "MILL HAMMER HANDLE\nJIM-MHH-002" },
  ];
  assert.equal(pageDrawingTitle(pages[1]), "JIM-MHH-002");
  assert.equal(matchedPageIndex("JIM-MHH-002", pages), 1);
  assert.equal(matchedPageIndex("jim-mhh-001", pages), 0);
  assert.equal(matchedPageIndex("JIM-MHH-003", pages), 0);
});

test("整串图号优先于末尾三位编号，001 不对上 0012", () => {
  const pages = [
    { title: "OTHER-002" },
    { title: "JIM-MHH-002" },
    { title: "JIM-MHH-0012" },
  ];
  assert.equal(matchedPageIndex("JIM-MHH-002", pages), 1);
  assert.equal(matchedPageIndex("锤柄-002", pages), 0);
  assert.equal(matchedPageIndex("002", pages), 0);
  assert.equal(matchedPageIndex("JIM-MHH-001", pages), 0);
  assert.equal(matchedPageIndex("01", pages), 0);
});
