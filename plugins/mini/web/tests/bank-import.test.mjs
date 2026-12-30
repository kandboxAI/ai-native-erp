import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript } = require("vue/compiler-sfc");
const id = "00000000-0000-4000-8000-000000000003";
const tick = () => new Promise(setImmediate);

function preview(confirm, permissions = []) {
  const calls = [], events = [];
  const ok = data => ({code: 0, data});
  let revision = 2;
  let category = "interest", purpose;
  const bank = {
    revise: async (_, version, changes) => {
      assert.equal(version, revision);
      category = changes[0].category_code;
      purpose = changes[0].purpose;
      return ok({revision: ++revision});
    },
    preview: async key => {
      assert.equal(key, id);
      return ok({id, revision, warnings: [], account_id: "bank", org_id: "org", bound: true, preview: "token" + revision,
        accounts: [{ id: "bank", name: "测试账户" }],
        items: [
          {row_no: 3, amount: "-1.00", category_code: "reimbursement", candidates: [{id: "claim"}]},
          {row_no: 4, amount: "1.00", category_code: category, purpose, candidates: []},
          {row_no: 5, amount: "1.00", category_code: "interest", candidates: [], duplicate: true},
        ]});
    },
    apply: async (key, body) => {
      calls.push([key, body]);
      return ok({created: 1, matched: 1, skipped: 1});
    },
  };
  const modules = {
    vue,
    "vue-router": {useRoute: () => ({path: "/mini/cash", query: {bank_draft_id: id}}), useRouter: () => ({})},
    "element-plus": {ElMessage: {success() {}}, ElMessageBox: {confirm}},
    "@/components/ActionButton/index.vue": {},
    "@/components/ListPagination/index.vue": {},
    "@/utils/http": { getHttpErrorMessage: e => e.message },
    "@/store/modules/user": {useUserStoreHook: () => ({permissions})},
    "@plugins/mini/web/src/api/miniContext": {useBusinessContext: () => ({
      organizations: vue.ref([{id: "org", org_name: "示例"}]),
    })},
    "@plugins/mini/web/src/api/mini": {useSampleApi: () => ({bank})},
  };
  const source = readFileSync(new URL("../src/views/mini/components/BankImport.vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, {id: "BankImport"}).content;
  const js = ts.transpileModule(script, {
    compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022},
  }).outputText;
  const module = {};
  new Function("exports", "require", js)(module, name => modules[name]);
  const vm = module.default.setup({labels: {}}, {expose() {}, emit: event => events.push(event)});
  return {vm, events, calls, bank};
}

test("对话打开草案，重复笔跳过，选择已报销流水后经二次确认提交", async () => {
  let accepted = false;
  const {vm, events, calls} = preview(async () => { if (!accepted) throw "cancel"; });
  await tick();
  assert.equal(vm.open.value, true);
  assert.equal(vm.unresolved.value, 1);
  assert.equal(vm.fresh.value.length, 2);
  assert.equal(vm.money("1000000000000000.01"), "1,000,000,000,000,000.01");
  vm.matches.value[3] = "claim";
  assert.equal(vm.unresolved.value, 0);
  assert.equal(vm.additions.value, 1);
  vm.post();
  await tick();
  assert.equal(calls.length, 0);
  accepted = true;
  vm.post();
  await tick();
  assert.deepEqual(events, ["posted"]);
  assert.deepEqual(calls[0][1].choices, [
    {row_no: 3, category_code: "reimbursement", match: "claim"},
    {row_no: 4, category_code: "interest", match: "new"},
  ]);
});

test("用途保存后刷新确认凭据，保留有效匹配", async () => {
  const {vm, calls} = preview(async () => {});
  await tick();
  vm.matches.value[3] = "claim";
  vm.rows.value[1].purpose = "银行利息";
  vm.save();
  await tick();
  vm.post();
  await tick();
  assert.equal(calls[0][1].preview, "token3");
  assert.equal(calls[0][1].revision, 3);
  assert.equal(calls[0][1].choices[1].category_code, "interest");
  assert.equal(calls[0][1].choices[1].purpose, "银行利息");
});

test("用途可直接填写，确认时随新增流水保存", async () => {
  const {vm, calls} = preview(async () => {});
  await tick();
  vm.matches.value[3] = "claim";
  vm.rows.value[1].purpose = "软件开发款";
  assert.equal(vm.changes.value[0].purpose, "软件开发款");
  vm.post();
  await tick();
  assert.equal(calls[0][1].choices[1].purpose, "软件开发款");
});




test("财务知识库仅在人工确认后创建，加载表格不会自动入账", async () => {
  const {vm, bank, calls} = preview(async () => {}, ["mini:bank:archive", "knowledge:authorization:manage"]);
  await tick();
  let created = false;
  bank.library = async org => {
    assert.equal(org, "org");
    return {code: 0, data: created ? {base_id: id, items: [{version_id:id, name:"流水.xlsx", version:1}]} : {base_id:null, items:[]}};
  };
  bank.enableLibrary = async org => {
    assert.equal(org, "org");
    created = true;
    return {code: 0, data: {base_id: id}};
  };
  assert.equal(vm.canUseLibrary.value, true);
  assert.equal(created, false);
  await vm.selectLibrary();
  assert.equal(created, true);
  assert.equal(vm.library.value.items[0].version_id, id);
  assert.equal(calls.length, 0);
  const viewer = preview(async () => {}, ["knowledge:authorization:manage"]);
  assert.equal(viewer.vm.canUseLibrary.value, false);
});
