import assert from "node:assert/strict";
import { test } from "node:test";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript } = require("vue/compiler-sfc");

test("员工项目中心按项目区分身份，交接后刷新移除负责人视图中的记录", async () => {
  const src = readFileSync(new URL("../src/views/mini/components/MemberProjects.vue", import.meta.url), "utf8");
  const script = compileScript(parse(src).descriptor, { id: "MemberProjects" }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  let rows = [{ id: "A", is_manager: true }, { id: "B", is_manager: false }];
  const modules = {
    vue: { ...vue, onMounted() {} },
    "vue-router": { useRouter: () => ({}) },
    "@plugins/mini/web/src/api/mini": { useSampleApi: () => ({
      memberProjects: async () => ({ code: 0, data: rows }),
    }) },
  };
  const mod = {};
  new Function("exports", "require", js)(mod, key => modules[key] || {});
  const vm = mod.default.setup({}, { expose() {} });
  await vm.load();
  assert.deepEqual(vm.visible.value.map(p => p.id), ["A", "B"]);
  vm.mine.value = true;
  assert.deepEqual(vm.visible.value.map(p => p.id), ["A"]);
  rows = rows.map(p => ({ ...p, is_manager: false }));
  await vm.load();
  assert.deepEqual(vm.visible.value, []);
});


test("项目设置保留旧权限，交接同步默认角色，移除后不提交已移除人员", async () => {
  const source = readFileSync(new URL("../src/views/mini/components/ProjectEditor.vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, { id: "ProjectEditor" }).content;
  const js = ts.transpileModule(script, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  let saved;
  const modules = {
    vue: { ...vue, onMounted() {} },
    "element-plus": { ElMessage: { warning: assert.fail, error: assert.fail }, ElMessageBox: { confirm: () => Promise.reject() } },
    "@/store/modules/user": { useUserStoreHook: () => ({ permissions: [] }) },
    "@/utils/http": { getHttpErrorMessage: error => error.message },
    "@plugins/mini/web/src/api/mini": { useSampleApi: () => ({
      teamOptions: async () => ({ code: 0, data: {
        project: { id: "A", project_name: "试点", project_no: "P1", org_id: "org", status_code: "active", manager_employee_id: "a" },
        can_edit: true, linked: true, member_employee_ids: ["a", "b", "c"], member_names: ["甲", "乙", "丙"],
        manager_employee_id: "a", roles: { a: "owner", b: "reader", c: "none" }, accounts: ["a", "b"]
      } }),
      projectKnowledgeOptions: async () => ({ code: 0, data: { org_id: "org", knowledge_base_id: "base",
        bases: [{ id: "base", is_review_exempt: false }] } }),
      listEmployees: async () => ({ code: 0, data: [] }),
      saveProject: async data => { saved = data; return { code: 0 }; },
    }) },
  };
  const mod = {};
  new Function("exports", "require", js)(mod, name => modules[name] || {});
  const vm = mod.default.setup({ projectId: "A" }, { expose() {}, emit() {} });
  await vm.init();
  assert.equal(vm.error.value, "");
  assert.equal(vm.roleOf("b"), "reader");
  assert.deepEqual(vm.permissionChanges().roles, {});
  vm.form.manager_employee_id = "b";
  assert.equal(vm.roleOf("b"), "owner");
  assert.equal(vm.roleOf("a"), "member");
  vm.removeMember("a");
  vm.form.member_employee_ids.push("d");
  assert.equal(vm.roleOf("d"), "member");
  assert.equal(await vm.canLeave(), false);
  await vm.save();
  assert.deepEqual(saved.member_employee_ids, ["b", "c", "d"]);
  assert.equal(saved.manager_employee_id, "b");
  assert.deepEqual(saved.knowledge_permissions.roles, { d: "member" });
  assert.equal(await vm.canLeave(), true);
});
