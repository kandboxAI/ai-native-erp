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
    "./MaterialUpload.vue": {},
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

test("旧来源单独提示，版本反查、任务缺口和验收筛选各自独立", async () => {
  const data = {
    materials: [{ title: "需求说明", versions: [{ id: "new", version_no: 2 }, { id: "old", version_no: 1 }] }],
    requirements: [
      { id: "a", title: "导入", source_version_id: "old", tasks: [], acceptance_criteria: "可导入" },
      { id: "b", title: "导出", source_version_id: "new", tasks: [{ task_name: "生成表格" }], milestone_id: "m" },
    ],
    milestones: [], kinds: [],
  };
  const { vm } = setup("ProjectSpecification", { projectId: "p", version: 0 }, {
    load: async () => ({ code: 0, data }),
  });
  await new Promise(setImmediate);
  assert.equal(vm.total.value, 2);
  assert.equal(vm.citations.value.get("old")[0].id, "a");
  for (const [filter, id] of [["missing", "a"], ["changed", "a"], ["criteria", "b"], ["milestone", "a"]]) {
    vm.filter.value = filter;
    assert.deepEqual(vm.requirements.value.map(r => r.id), [id]);
  }
  vm.filter.value = "";
  vm.keyword.value = "生成表格";
  assert.equal(vm.requirements.value[0].id, "b");
});

test("从历史版本登记需求保持原绑定，只选择最末级任务", async () => {
  let saved;
  const { vm } = setup("ProjectSpecification", { projectId: "p", version: 0 }, {
    load: async () => ({ code: 0, data: {} }),
    getTaskOutline: async () => ({ code: 0, data: { items: [{ id: "parent", children: [{ id: "child", children: [] }] }] } }),
    save: async body => { saved = body; return { code: 0, data: { requirement_no: "REQ-0001" } }; },
  });
  await new Promise(setImmediate);
  await vm.edit(undefined, { id: "old" });
  assert.deepEqual(vm.options.value.map(t => t.id), ["child"]);
  Object.assign(vm.form.value, { title: "需求", source_location: "第 2 页", task_ids: ["child"] });
  await vm.save();
  assert.equal(saved.source_version_id, "old");
  assert.equal(saved.source_location, "第 2 页");
  assert.equal(saved.is_shared, false);
  assert.equal(vm.form.value, undefined);
});

test("多文件上传失败时清理已上传的待绑定附件并保留表单", async () => {
  const discarded = [];
  const { vm, errors, events } = setup("MaterialUpload", { projectId: "p" }, {}, {
    uploadFile: async (file, scene) => {
      assert.equal(scene, "mini_project_material");
      if (file.name === "2.pdf") throw new Error("上传失败");
      return { id: "pending" };
    },
    discardFile: async id => discarded.push(id),
  });
  vm.files.value = ["1.pdf", "2.pdf"].map(name => ({ file: { name }, title: name, kind_code: "other" }));
  await vm.save();
  assert.deepEqual(discarded, ["pending"]);
  assert.deepEqual(errors, ["上传失败"]);
  assert.equal(vm.files.value.length, 2);
  assert.equal(events.length, 0);
  assert.equal(vm.busy.value, false);
});
