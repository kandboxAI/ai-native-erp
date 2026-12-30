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
  assert.equal(vm.showResult.value, true);
  vm.draft.value = "校对稿";
  vm.showResult.value = false;
  assert.equal(vm.draft.value, "校对稿");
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


test("项目列表快捷入口直接定位到概览顶部的分析区域", async () => {
  const source = readFileSync(new URL("../src/views/mini/components/ProjectOverview.vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, { id: "ProjectOverview" }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const api = { getProjectProfile: async () => ({ code: 0, data: { can_analyze: true } }) };
  const modules = { vue, "@plugins/mini/web/src/api/mini": { useSampleApi: () => api } };
  const mod = {};
  new Function("exports", "require", js)(mod, key => modules[key] || {});
  const props = vue.reactive({ project: { id: "project" }, focusAnalysis: false });
  const vm = mod.default.setup(props, { expose() {} });
  let count = 0;
  vm.analysis.value = { scrollIntoView() { count++; } };
  await vue.nextTick();
  assert.equal(count, 0);
  props.focusAnalysis = true;
  await vue.nextTick();
  await vue.nextTick();
  assert.equal(count, 1);
});


test("历史筛选、修订保存与周报定稿使用同一记录的最新版本", async () => {
  const source = readFileSync(new URL("../src/views/mini/components/ProjectProgress.vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, {id:"ProjectProgress"}).content;
  const js = ts.transpileModule(script, {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
  }).outputText;
  const row = {id:"report", summary_text:"初稿", revision:1, is_weekly:true, can_edit:true};
  const saved = [];
  const api = {
    progressHistory: async (...args) => {
      assert.deepEqual(args, ["project", "weekly", 1]);
      return {code:0, data:{items:[row], total:1}};
    },
    progressDetail: async (project, id) => {
      assert.equal(project, "project");
      assert.equal(id, row.id);
      return {code:0, data:row};
    },
    saveProgress: async (...args) => {
      saved.push(args);
      return {code:0, data:{...row, summary_text:args[3], revision:args[2]+1, can_edit:!args[4]}};
    },
  };
  let confirm = false;
  const deps = {vue, "vue-router":{useRouter:()=>({})},
    "element-plus":{ElMessage:{success(){},error:assert.fail},
      ElMessageBox:{confirm:()=>confirm ? Promise.resolve() : Promise.reject()}},
    "@plugins/mini/web/src/api/mini":{useSampleApi:()=>api}};
  const mod = {};
  new Function("exports","require",js)(mod, key=>deps[key] || {});
  const vm = mod.default.setup({current:{id:"project",project_name:"试点"}},{expose(){}});
  vm.filter.value="weekly";
  await vm.history();
  await vm.readRecord(vm.records.value[0]);
  assert.equal(vm.draft.value,"初稿");
  vm.draft.value="修订稿";
  await vm.save(false);
  assert.equal(vm.edited.value,false);
  await vm.save(true);
  assert.equal(saved.length,1);
  confirm=true;
  vm.draft.value="定稿正文";
  await vm.save(true);
  await vm.save(false);
  assert.deepEqual(saved,[["project","report",1,"修订稿",false],["project","report",2,"定稿正文",true]]);
  assert.equal(vm.result.value.can_edit,false);
});
