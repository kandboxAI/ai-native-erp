import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript } = require("vue/compiler-sfc");

function editor() {
  const source = readFileSync(new URL("../src/views/mini/components/ProjectTemplates.vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, { id: "template-test" }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const config = {
    version: 1,
    tasks: ["1", "2", "2.1", "2.2"].map(number => ({
      number, task_name: number, estimated_hours: "1.50", priority_code: "normal",
      predecessors: number === "2.2" ? ["2.1"] : [],
      start_day: null, start_time: null, end_day: null, end_time: null,
    })),
    milestones: [{ title: "验收", due_day: 3, acceptance_criteria: "已交付", task_numbers: ["2.2"] }],
  };
  const templates = {
    detail: async () => ({ code: 0, data: {
      id: "source", org_id: "org", updated_at: "old", template_name: "项目",
      is_active: false, plan_config: config,
    } }),
  };
  const imports = {
    vue,
    "element-plus": { ElMessage: { error: assert.fail } },
    "@/utils/http": { getHttpErrorMessage: String },
    "@/components/ActionButton/index.vue": {},
    "@/components/ReIcon/src/hooks": { useRenderIcon: () => undefined },
    "@plugins/mini/web/src/api/miniContext": { useBusinessContext: () => undefined },
    "@plugins/mini/web/src/api/mini": { useSampleApi: () => ({ templates }) },
  };
  const module = {};
  new Function("exports", "require", js)(module, name => {
    assert.ok(name in imports, name);
    return imports[name];
  });
  return module.default.setup({ projects: [] }, { expose() {}, emit() {} });
}

test("复制模板清除旧身份，停用状态不带入副本，工时仅汇总叶节点", async () => {
  const vm = editor();
  await vm.edit({ id: "source" }, true);
  assert.equal(vm.draft.value.id, undefined);
  assert.equal(vm.draft.value.updated_at, undefined);
  assert.equal(vm.draft.value.org_id, "org");
  assert.equal(vm.draft.value.is_active, true);
  assert.equal(vm.hours.value, "4.50");
});

test("移除任务后同步重排层级和关联编号，有关联或有下级的任务不能直接移除", async () => {
  const vm = editor();
  await vm.edit({ id: "source" });
  vm.removeTask();
  assert.deepEqual(vm.tasks.value.map(t => t.number), ["1", "1.1", "1.2"]);
  assert.deepEqual(vm.tasks.value[2].predecessors, ["1.1"]);
  assert.deepEqual(vm.marks.value[0].task_numbers, ["1.2"]);
  for (const index of [0, 1, 2]) {
    vm.selection.value = index;
    vm.removeTask();
    assert.equal(vm.tasks.value.length, 3);
  }
  vm.selection.value = 0;
  vm.addTask(vm.task.value);
  assert.equal(vm.task.value.number, "1.3");
  vm.addTask();
  assert.equal(vm.task.value.number, "2");
});
