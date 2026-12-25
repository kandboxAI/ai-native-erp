import assert from "node:assert/strict";
import { test } from "node:test";
import { draftTree } from "../src/views/mini/components/draftTree.ts";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript } = require("vue/compiler-sfc");

test("预览页只在版本变化时重载，区分提醒和阻断项，确认时使用当前版本", async () => {
  const source = readFileSync(new URL("../src/views/mini/components/ProjectDrafts.vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, { id: "ProjectDrafts" }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const id = "01234567-1111-2222-3333-444444444444";
  let revision = 1, reads = 0, applied, confirmation, tick, stop;
  const api = {
    version: async () => ({ code: 0, data: { revision, is_applied: false } }),
    detail: async () => {
      reads++;
      return { code: 0, data: { id, revision, can_create_library: true,
        sources: [{ id: "f1", kind_code: "contract", name: "项目合同.pdf" },
          { id: "f2", kind_code: "meeting", name: "纪要.docx" }],
        validation: { errors: revision === 1 ? ["循环依赖"] : [], warnings: [] },
        plan: { project: { project_name: "试点" }, tasks: [{ ref: "T1", estimated_hours: revision }],
          requirements: [], milestones: [], questions: ["核对测试订单"] } } };
    },
    apply: async (...args) => {
      applied = args;
      return { code: 0, data: { project_id: "p" } };
    },
  };
  const imports = {
    vue: { ...vue, onMounted() {}, onActivated() {}, onDeactivated() {}, onBeforeUnmount: fn => { stop = fn; } },
    "vue-router": { useRouter: () => ({ replace() {} }), onBeforeRouteLeave() {}, onBeforeRouteUpdate() {} },
    "element-plus": { ElMessage: { success() {}, error: assert.fail },
      ElMessageBox: { confirm: async msg => { confirmation = msg; } } },
    "@/utils/http": { getHttpErrorMessage: error => error.message },
    "@/composables/useAiPageContext": { useAiPageContext() {} },
    "@/components/ListPagination/index.vue": {},
    "@plugins/mini/web/src/api/mini": { useSampleApi: () => ({ projectDrafts: api }) },
    "@plugins/mini/web/src/api/miniContext": { useBusinessContext() {} },
    "./projectNavigation": { projectLocation: () => ({}) }, "./draftTree": { draftTree },
  };
  const module = {};
  const win = { setInterval(fn) { tick = fn; return 1; }, clearInterval() {} };
  const doc = { hidden: false, addEventListener() {}, removeEventListener() {} };
  new Function("exports", "require", "window", "document", js)(module, key => imports[key], win, doc);
  const vm = module.default.setup({ draftId: id }, { expose() {} });
  await vm.load();
  vm.startSync();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(reads, 1);
  await vm.decide(true);
  assert.equal(applied, undefined);
  revision = 2;
  doc.hidden = true;
  await tick();
  assert.equal(reads, 1);
  doc.hidden = false;
  await tick();
  assert.equal(reads, 2);
  assert.match(vm.revisionNotice.value, /V1 → V2.*任务变化 1 项/);
  await vm.decide(true);
  assert.match(confirmation, /1 项待确认事项/);
  assert.deepEqual(applied, [id, 2, true, ["f2"], false]);
  assert.match(confirmation, /纪要.docx/);
  assert.doesNotMatch(confirmation, /项目合同.pdf/);
  stop();
  revision = 3;
  await tick();
  assert.equal(reads, 2);
});

test("草案支持先列子任务，保持同级顺序且不修改原始计划", () => {
  const rows = [{ ref: "B", parent_ref: "P" }, { ref: "P" }, { ref: "A", parent_ref: "P" }, { ref: "Q" }];
  const tree = draftTree(rows);
  assert.deepEqual(tree.map(t => t.ref), ["P", "Q"]);
  assert.deepEqual(tree[0].children.map(t => t.ref), ["B", "A"]);
  assert.equal(rows[0].children, undefined);
});

test("错误层级仍能预览全部任务，不产生循环节点", () => {
  for (const parent_ref of ["A", "B", "missing"]) {
    const nodes = draftTree([{ ref: "A", parent_ref }, { ref: "B", parent_ref: "A" }]);
    assert.equal(nodes.length, 2);
    assert.ok(nodes.every(n => !n.children.length));
  }
});
