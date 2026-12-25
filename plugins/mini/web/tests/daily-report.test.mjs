import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import * as tasks from "../src/views/mini/components/dailyReportTasks.ts";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript } = require("vue/compiler-sfc");
const date = "2027-03-01";
const task = { id: "3", project_name: "试点", task_name: "导出", status_code: "todo", priority_code: "normal" };

test("待办按北京时间区分截止日，优先临期、进行中、前置已完成的任务", () => {
  const list = tasks.pendingTasks([
    { ...task, id: "blocked", pending_predecessors: 1 },
    task, { ...task, id: "doing", status_code: "in_progress" },
    { ...task, id: "done", status_code: "done" },
    { ...task, id: "tomorrow", planned_end_at: "2027-03-01T16:00:00Z" },
    { ...task, id: "late", planned_end_at: "2027-02-28T15:59:59Z" },
  ], date);
  assert.deepEqual(list.map(t => t.item.id), ["late", "tomorrow", "doing", "3", "blocked"]);
  assert.match(list[1].label, /明天截止/);
  assert.equal(tasks.previousLabel(date, "2027-02-28"), "昨日计划回顾");
  assert.equal(tasks.previousLabel(date, "2027-02-26"), "上次计划回顾");
});

test("连续追加任务保留原计划和侧栏，按栏目去重，重分析后才能提交", async () => {
  const src = readFileSync(new URL("../src/views/mini/daily-report-form.vue", import.meta.url), "utf8");
  const script = compileScript(parse(src).descriptor, { id: "DailyReport" }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const second = { ...task, id: "4", task_name: "联调" };
  const api = {
    previousPlan: async () => ({ code: 0, data: null }),
    save: async id => ({ code: 0, data: { id: "draft", can_confirm: true,
      review_text: "评审", unreported_tasks: id ? [] : [task, second] } }),
  };
  const imports = {
    vue: { ...vue, onMounted() {}, onBeforeUnmount() {} },
    "vue-router": { useRoute: () => ({ query: {} }), useRouter() {}, onBeforeRouteLeave() {}, onBeforeRouteUpdate() {} },
    "@vueuse/core": { useEventListener() {}, useResizeObserver() {} },
    "element-plus": { ElMessage: { success() {}, error: assert.fail, warning: assert.fail } },
    "./components/dailyReportTasks": tasks,
    "./components/dailyReportContent": {
      reportHtml: s => s,
      reportText: s => (s || "").replaceAll("</p>", "\n").replaceAll("<p>", "").trim(),
    },
    "@plugins/mini/web/src/api/miniDailyReport": { dailyReportApi: api },
  };
  const mod = {};
  const doc = { createElement: () => ({ get outerHTML() { return "<p>" + this.textContent + "</p>"; } }) };
  new Function("exports", "require", "document", "window", js)(mod, key => imports[key] || {}, doc, {});
  const vm = mod.default.setup({}, { expose() {} });
  vm.ready.value = true;
  Object.assign(vm.form, { report_date: date, work_content: "<p>开发</p>", next_plan: "<p>一</p><p>二</p>" });
  for (const key of ["work_content", "next_plan"]) {
    let html = vm.form[key];
    vm.editors[key] = { getHtml: () => html, setHtml: s => { html = s; }, enable() {}, disable() {} };
  }
  await vm.save();
  assert.equal(vm.canConfirm.value, true);
  vm.appendTask("next_plan", task);
  vm.appendTask("next_plan", task);
  vm.appendTask("next_plan", second);
  vm.appendTask("work_content", task);
  assert.equal(vm.form.next_plan, "<p>一</p><p>二</p><p>【试点】导出</p><p>【试点】联调</p>");
  assert.equal(vm.form.work_content, "<p>开发</p><p>【试点】导出</p>");
  assert.equal(vm.canConfirm.value, false);
  assert.equal(vm.pending.value.length, 2);
  await vm.save();
  assert.equal(vm.canConfirm.value, true);
  assert.equal(vm.pending.value.length, 0);
});


test("任务同步需要主动勾选，排除仅明日计划和已同步任务", () => {
  const work = { ...task, updated_at: "2027-03-01T00:00:00Z", sections: ["work_content", "next_plan"],
    suggestion: { status_code: "in_progress", progress_rate: 50, added_hours: "2.5" } };
  const rows = tasks.feedbackRows([work, { ...work, id: "plan", sections: ["next_plan"] },
    { ...work, id: "prior", is_synced: true }, { ...work, id: "issue", sections: ["blockers"] }]);
  assert.equal(rows.length, 2);
  assert.deepEqual(tasks.feedbackUpdates(rows), []);
  rows[0].selected = true;
  rows[0].hours = 3;
  assert.equal(tasks.feedbackUpdates(rows)[0].added_hours, 3);
  rows[1].selected = true;
  const issue = tasks.feedbackUpdates(rows)[1];
  assert.equal(issue.status_code, "blocked");
  assert.equal(issue.progress_rate, null);
  assert.equal(issue.added_hours, 0);
});
