import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";
import { runInNewContext } from "node:vm";

const requireWeb = createRequire(new URL("../../../../../../core/web/package.json", import.meta.url));
const vue = requireWeb("vue");
const ts = requireWeb("typescript");

const source = readFileSync(new URL("./WarehouseReviewDialog.vue", import.meta.url), "utf8");
const script = source.match(/<script setup lang="ts">([\s\S]*?)<\/script>/)[1];
const code = ts.transpileModule(`${script}\nglobalThis.state = { load, save, config, selected, enabled, loading, saving, error };`, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText;
const initial = () => ({
  warehouse_id: "general", warehouse_name: "后勤仓库", expected_updated_at: "2026-11-17T01:00:00Z",
  is_requisition_review_required: false,
  types: [{ key: "edu_head_teacher", label: "学生科前置审批" }, { key: "edu_teacher", label: "教务科前置审批" }],
  assignments: [], users: [],
});
function dialog(overrides = {}) {
  const calls = [], messages = [], events = [];
  const props = { modelValue: true, warehouseId: "general" };
  const api = {
    getWarehouseReviewConfig: async () => ({ code: 0, data: initial() }),
    saveWarehouseReviewConfig: async (id, data) => { calls.push({ id, data }); return { code: 0, data: initial() }; },
    ...overrides,
  };
  const sandbox = { exports: {}, defineProps: () => props, defineEmits: () => (...args) => events.push(args), require(id) {
    if (id === "vue") return { ...vue, watch() {} };
    if (id === "element-plus") return { ElMessage: Object.fromEntries(["success", "error", "warning"].map(key => [key, value => messages.push([key, value])])) };
    if (id === "@/utils/http") return { getHttpErrorMessage: value => value.message };
    if (id.includes("inventoryManagement")) return api;
    throw new Error(id);
  } };
  runInNewContext(code, sandbox);
  return { ...sandbox.state, props, api, calls, messages, events };
}

test("启用时完整提交指定人员及配置版本，不夹带仓库管理授权", async () => {
  const view = dialog();
  await view.load();
  view.enabled.value = true;
  view.selected.value = { edu_head_teacher: "affairs", edu_teacher: "academic" };
  await view.save();
  assert.deepEqual(JSON.parse(JSON.stringify(view.calls)), [{ id: "general", data: {
    expected_updated_at: "2026-11-17T01:00:00Z", is_requisition_review_required: true,
    assignments: [{ applicant_type_key: "edu_head_teacher", reviewer_user_id: "affairs" }, { applicant_type_key: "edu_teacher", reviewer_user_id: "academic" }],
  } }]);
  assert.equal(view.events[0][1], false);
});

test("缺少任一审批人时保持弹窗并提示补全", async () => {
  const view = dialog();
  await view.load();
  view.enabled.value = true;
  view.selected.value = { edu_head_teacher: "affairs" };
  await view.save();
  assert.equal(view.calls.length, 0);
  assert.equal(view.messages[0][0], "warning");
  assert.equal(view.events.length, 0);
});

test("停用提交空配置，避免把旧指定人员误当作继续启用", async () => {
  const view = dialog();
  await view.load();
  view.selected.value = { edu_teacher: "academic" };
  await view.save();
  assert.equal(view.calls[0].data.is_requisition_review_required, false);
  assert.equal(view.calls[0].data.assignments.length, 0);
});

test("配置冲突保留人员选择，允许重新加载后核对", async () => {
  const view = dialog({ saveWarehouseReviewConfig: async () => { throw new Error("配置已变化"); } });
  await view.load();
  view.enabled.value = true;
  view.selected.value = { edu_head_teacher: "affairs", edu_teacher: "academic" };
  await view.save();
  assert.equal(view.selected.value.edu_teacher, "academic");
  assert.equal(view.events.length, 0);
  assert.equal(view.messages[0][1], "配置已变化");
});

test("切换仓库后晚到的旧请求不覆盖新仓库配置", async () => {
  let finish;
  const view = dialog({ getWarehouseReviewConfig: () => new Promise(resolve => { finish = resolve; }) });
  const old = view.load();
  view.props.warehouseId = "books";
  view.api.getWarehouseReviewConfig = async () => ({ code: 0, data: { ...initial(), warehouse_id: "books", warehouse_name: "教材库" } });
  await view.load();
  finish({ code: 0, data: initial() });
  await old;
  assert.equal(view.config.value.warehouse_id, "books");
  assert.equal(view.loading.value, false);
});
