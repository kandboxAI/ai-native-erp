import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const compiled = ts.transpileModule(
  readFileSync(
    new URL(
      "../src/components/KnowledgeMarkdownEditor/editing.ts",
      import.meta.url
    ),
    "utf8"
  ),
  { compilerOptions: { module: ts.ModuleKind.CommonJS } }
).outputText;
const exports = {};
runInNewContext(compiled, { exports });
const { wrapSelection, mapLines, continueList, indentLines } = exports;
const state = (value, start = value.length, end = start) => ({
  value,
  start,
  end
});

test("工具栏保留选区前后正文，行变换不覆盖下一行", () => {
  const bold = wrapSelection(state("甲乙丙", 1, 2), "**", "**");
  assert.equal(bold.value, "甲**乙**丙");
  assert.equal(bold.value.slice(bold.start, bold.end), "乙");
  assert.equal(
    mapLines(state("首行\n次行", 0, 3), line => `> ${line}`).value,
    "> 首行\n次行"
  );
  assert.equal(
    mapLines(state("\n正文", 0), line => `# ${line}`).value,
    "# \n正文"
  );
});

test("列表 Enter 自动续号、任务重置为空，空项结束列表", () => {
  assert.equal(continueList(state("9. 项目")).value, "9. 项目\n10. ");
  assert.equal(continueList(state("- [x] 完成")).value, "- [x] 完成\n- [ ] ");
  assert.equal(continueList(state("正文\n- ")).value, "正文\n");
  assert.equal(continueList(state("普通正文")), null);
  assert.equal(continueList(state("- 项目", 0, 2)), null);
});

test("Tab 缩进与取消缩进保留光标，普通段落允许键盘移出编辑器", () => {
  const original = state("- 项目");
  const indented = indentLines(original, false);
  assert.equal(indented.value, "  - 项目");
  assert.equal(indented.start, original.start + 2);
  assert.equal(indentLines(indented, true).value, original.value);
  assert.equal(indentLines(state("普通正文"), false), null);
});
