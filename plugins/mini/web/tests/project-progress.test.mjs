import assert from "node:assert/strict";
import { test } from "node:test";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript } = require("vue/compiler-sfc");

test("周报按项目和周期发起，忽略旧响应，保护编辑内容并可跟进风险任务", async () => {
  const src = readFileSync(new URL("../src/views/mini/components/ProjectProgress.vue", import.meta.url), "utf8");
  const script = compileScript(parse(src).descriptor, { id: "ProjectProgress" }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  let pending, route, copied, allow = false;
  const calls = [];
  const api = {
    projectProgress: async (...args) => {
      calls.push(args);
      if (args[0] === "first") return new Promise(resolve => { pending = resolve; });
      return { code: 0, data: { summary_text: "本期完成联调" } };
    },
  };
  const modules = {
    vue,
    "vue-router": { useRouter: () => ({ push: location => { route = location; } }) },
    "element-plus": {
      ElMessage: { success() {}, error: assert.fail, warning: assert.fail },
      ElMessageBox: { confirm: () => allow ? Promise.resolve() : Promise.reject() },
    },
    "@plugins/mini/web/src/api/mini": { useSampleApi: () => api },
    "./projectNavigation": { projectLocation: (_, id, view, query) => ({ id, view, query }) },
  };
  const mod = {};
  new Function("exports", "require", "navigator", js)(mod, key => modules[key] || {},
    { clipboard: { writeText: async text => { copied = text; } } });
  const vm = mod.default.setup({}, { expose() {} });
  vm.open({ id: "first", project_name: "旧项目" });
  const old = vm.generate();
  await vue.nextTick();
  vm.open({ id: "second", project_name: "新项目" });
  await vm.change("last_week");
  vm.question.value = "  联调  ";
  await vm.generate();
  pending({ code: 0, data: { summary_text: "旧项目周报" } });
  await old;
  assert.deepEqual(calls, [["first", "", "recent"], ["second", "联调", "last_week"]]);
  assert.equal(vm.draft.value, "本期完成联调");
  vm.draft.value = "校对稿";
  await vm.change("this_week");
  assert.equal(vm.period.value, "last_week");
  await vm.copy();
  assert.equal(copied, "校对稿");
  await vm.follow("task");
  assert.equal(route, undefined);
  allow = true;
  await vm.follow("task");
  assert.deepEqual(route, { id: "second", view: "list", query: { task_id: "task" } });
});
