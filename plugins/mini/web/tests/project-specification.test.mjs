import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript } = require("vue/compiler-sfc");

function setup(component, props, api, files = {}) {
  const source = readFileSync(new URL("../src/views/mini/components/" + component + ".vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, { id: component }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const events = [], errors = [];
  const imports = {
    vue: { ...vue, onBeforeUnmount() {} },
    "element-plus": { ElMessage: { success() {}, error: msg => errors.push(msg), warning: assert.fail } },
    "@/utils/http": { getHttpErrorMessage: error => error.message },
    "@/api/systemFile": files,
    "@/components/ActionButton/index.vue": {},
    "@/components/ListPagination/index.vue": {},
    "@/components/ReIcon/src/hooks": { useRenderIcon: () => undefined },
    "@plugins/knowledge/web/src/views/knowledge/components/KnowledgeLibrary.vue": {},
    "@plugins/knowledge/web/src/views/knowledge/components/DocumentValidation.vue": {},
    "@plugins/mini/web/src/api/mini": { useSampleApi: () => ({ projectSpec: () => api, ...api }) },
  };
  const module = {};
  new Function("exports", "require", js)(module, name => {
    assert.ok(name in imports, name);
    return imports[name];
  });
  const vm = module.default.setup(props, { expose() {}, emit: (...args) => events.push(args) });
  return { vm, events, errors };
}

test("知识来源更新提示、任务缺口和验收筛选各自独立", async () => {
  const data = {
    materials: [{ title: "需求说明", versions: [{ id: "new", version_no: 2 }, { id: "old", version_no: 1 }] }],
    requirements: [
      { id: "a", title: "导入", knowledge_source: { version_id: "a", current_version_id: "b" }, tasks: [], acceptance_criteria: "可导入" },
      { id: "b", title: "导出", source_version_id: "new", tasks: [{ task_name: "生成表格" }], milestone_id: "m" },
    ],
    milestones: [], kinds: [],
  };
  const { vm } = setup("ProjectSpecification", { projectId: "p", version: 0 }, {
    load: async () => ({ code: 0, data }),
  });
  await new Promise(setImmediate);
  assert.equal(vm.total.value, 2);
  assert.equal(vm.source.value.get("new").label, "需求说明 · V2");
  for (const [filter, id] of [["missing", "a"], ["changed", "a"], ["criteria", "b"], ["milestone", "a"]]) {
    vm.filter.value = filter;
    assert.deepEqual(vm.requirements.value.map(r => r.id), [id]);
  }
  vm.filter.value = "";
  vm.keyword.value = "生成表格";
  assert.equal(vm.requirements.value[0].id, "b");
});

test("编辑已有需求保持历史来源，只选择最末级任务", async () => {
  let saved;
  const { vm } = setup("ProjectSpecification", { projectId: "p", version: 0 }, {
    load: async () => ({ code: 0, data: {} }),
    getTaskOutline: async () => ({ code: 0, data: { items: [{ id: "parent", children: [{ id: "child", children: [] }] }] } }),
    save: async body => { saved = body; return { code: 0, data: { requirement_no: "REQ-0001" } }; },
  });
  await new Promise(setImmediate);
  await vm.edit({ id: "r", source_version_id: "old", tasks: [], is_shared: false });
  assert.deepEqual(vm.options.value.map(t => t.id), ["child"]);
  Object.assign(vm.form.value, { title: "需求", source_location: "第 2 页", task_ids: ["child"] });
  await vm.save();
  assert.equal(saved.source_version_id, "old");
  assert.equal(saved.source_location, "第 2 页");
  assert.equal(saved.is_shared, false);
  assert.equal(vm.form.value, undefined);
});

test("登记需求限定当前项目库，引用正式版并在新版发布后提示复核", async () => {
  let saved;
  const data = { knowledge_base: { id: "base", can_read: true }, materials: [], requirements: [] };
  const { vm } = setup("ProjectSpecification", { projectId: "p", version: 0, materialsView: true }, {
    load: async () => ({ code: 0, data }),
    getTaskOutline: async () => ({ code: 0, data: { items: [] } }),
    save: async body => { saved = body; return { code: 0, data: { requirement_no: "REQ-0002" } }; },
  });
  await new Promise(setImmediate);
  const doc = { id: "doc", published_version_id: "published", published_version_no: 1, latest_version_id: "draft" };
  await vm.registerDocument({ ...doc, knowledge_base_id: "other" });
  assert.equal(vm.form.value, undefined);
  await vm.registerDocument({ ...doc, knowledge_base_id: "base" });
  const source = vm.selectedSource.value;
  vm.form.value.title = "导出";
  await vm.save();
  assert.equal(saved.knowledge_version_id, "published");
  assert.equal(saved.source_version_id, null);
  assert.equal(vm.changed({ knowledge_source: source }), false);
  assert.equal(vm.changed({ knowledge_source: { ...source, current_version_id: "new" } }), true);
});
