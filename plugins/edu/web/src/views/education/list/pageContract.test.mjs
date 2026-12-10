import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { test } from "node:test";
import ts from "typescript";
import dayjs from "dayjs";
import * as vue from "vue";
import { parse } from "@vue/compiler-sfc";

function evaluate(source, dependencies = {}, globals = {}) {
  const exports = {};
  const compiled = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022
    }
  }).outputText;
  runInNewContext(compiled, {
    exports,
    ...globals,
    require: key => {
      if (key in dependencies) return dependencies[key];
      if (key.endsWith(".vue") || key.startsWith("~icons/")) return {};
      throw new Error(`Unexpected dependency: ${key}`);
    }
  });
  return exports;
}

const source = readFileSync(new URL("./index.vue", import.meta.url), "utf8");
const script = parse(source).descriptor.scriptSetup.content;
const contract = evaluate(
  readFileSync(new URL("./pageContract.ts", import.meta.url), "utf8")
);
const ready = {
  status_code: "ready",
  actions: ["list"],
  can_import: false,
  permission_prefix: "education"
};
const unbound = {
  status_code: "unbound",
  actions: [],
  can_import: false,
  message: "界面已保留，接口未绑定"
};

function page(initialEntity, getCapabilities, props = {}) {
  const calls = [];
  const requests = [];
  const route = vue.reactive({
    meta: { entity: initialEntity },
    query: {},
    fullPath: "/example"
  });
  const api = {
    isFeeBackedEntity: key => ["fees", "paymentRecord", "feeCategory", "feeStructure", "feeSchedule", "refundRecord"].includes(key),
    isRealEducationEntity: key => ["teacher", "term", "class", "course", "studentAdmission"].includes(key),
    getEducationCapabilities: async () => {
      calls.push("capabilities");
      return { data: await getCapabilities() };
    },
    getEduOptions: async entity => {
      calls.push(`options:${entity}`);
      return { data: {} };
    },
    getEducationKnowledgeConfiguration: async () => ({ data: { enabled: true, knowledge_base_id: "existing-base",
      bases: [{ id: "existing-base", name: "已有知识库", is_review_exempt: false }] } }),
    getEduList: async request => {
      requests.push(request);
      const { entity } = request;
      calls.push(`list:${entity}`);
      return { data: { list: [{ id: "real-row" }], total: 1 } };
    },
    saveEduRow: () => {
      calls.push("save");
      throw new Error("unexpected write");
    },
    deleteEduRow: () => {
      calls.push("delete");
      throw new Error("unexpected write");
    }
  };
  const schemas = Object.fromEntries(
    ["teacher", "term", "class", "course", "studentAdmission", "fees"].map(key => [
      key,
      { title: key, fields: [{ prop: "title", label: "标题" }, ...(key === "fees" ? [{ prop: "status", label: "状态", type: "select", multiple: true, search: true }] : [])] }
    ])
  );
  schemas.feeStructure = evaluate(
    readFileSync(new URL("../schemas.ts", import.meta.url), "utf8"),
    { "./financeDemoSchemas": { financeDemoSchemas: {} } }
  ).eduSchemas.feeStructure;
  const exports = evaluate(
    script +
      "\nexport { initializePage, onSearch, loadOptions, openForm, onSubmit, onDelete, pageTitle, pageReady, pagePreview, pageVisible, visibleColumns, pageState, pageNotice, capabilityError, capabilityLoading, canCreate, canUpdate, canDelete, canImport, dataList, drawerVisible, resetQuery, form, query, changeFeeScope, feeScopeFieldVisible, activeSearchFilters, knowledgeLinked, knowledgeReviewOverride, syncCourseware };",
    {
      vue: { ...vue, onActivated() {}, onMounted() {}, watch() {} },
      dayjs,
      "@/plugins/i18n": { transformI18n: value => value },
      "@/components/RePureTableBar": {},
      "../schemas": { eduSchemas: schemas },
      "../student/openProfile": { useStudentNavigation: () => ({ openStudentProfile() {}, openStudentPortrait() {} }) },
      "vue-router": { useRoute: () => route, useRouter: () => ({ push() {} }) },
      "element-plus": {
        ElMessageBox: {
          confirm() {
            calls.push("confirm");
            return Promise.resolve();
          }
        }
      },
      "@/components/RePureTableBar/index": {},
      "@/components/ReIcon/src/hooks": { useRenderIcon() {} },
      "@/utils/message": { message() {} },
      "@/utils/http/index": { getHttpErrorMessage: error => error.message },
      "@/utils/auth": { hasPerms: () => true },
      "@plugins/edu/web/src/api/education": api,
      "@plugins/edu/web/src/api/eduFinanceDemo": { isFinanceDemoEntity: () => false, financeDemoEntities: new Set(), financeDemoDefaults: {} },
      "@plugins/edu/web/src/api/educationFeeManagement": { feeOptions: async () => ({ data: { orgs: [], classes: [], majors: [], students: [], fee_items: [] } }) },
      "./relatedConfigurations": { relatedConfigurations: {} },
      "@plugins/edu/web/src/api/masterDataChanges": {
        masterDataEntities: new Set(["academicYear", "term", "major", "teacher", "course", "room", "timeSlot", "class", "classMajor", "courseOffering", "student", "guardian"])
      },
      "@/views/education/schemas": { eduSchemas: schemas },
      "@/views/education/student/openProfile": {},
      "@plugins/edu/web/src/views/admissions/shared/utils/enrollmentStatus": {
        ENROLLED_STATUS: "在籍", editableEnrollmentStatusOptions: () => []
      },
      "@/views/admissions/workLogs": {},
      "@/views/admissions/commission": {
        COMMISSION_RULE: {},
        settlementOf: () => ({})
      },
      "./pageContract": contract
    },
    { defineOptions() {}, defineProps: () => ({ parentFilter: {}, ...props }) }
  );
  return { ...exports, route, calls, requests, api };
}

test("shared list titles follow authorized menu names and keep embedded entity titles", () => {
  const capabilities = () => ({ entities: {}, aliases: {} });
  const p = page("class", capabilities);
  assert.equal(p.pageTitle.value, "class");
  p.route.meta.title = "班级设置";
  assert.equal(p.pageTitle.value, "班级设置");
  p.route.meta.title = "本校班级管理";
  assert.equal(p.pageTitle.value, "本校班级管理");
  const embedded = page("class", capabilities, { entityKey: "term" });
  embedded.route.meta.title = "班级设置";
  assert.equal(embedded.pageTitle.value, "term");
});

test("班级用关联开关控制绑定、自动建库和解绑", async () => {
  const p = page("class", () => ({ entities: { class: { ...ready, actions: ["list", "create", "update"] } }, aliases: {} }));
  await p.initializePage();
  await p.openForm();
  assert.equal(p.knowledgeLinked.value, true);
  assert.equal(p.form.is_knowledge_review_exempt, true);
  p.knowledgeLinked.value = false;
  p.form.is_knowledge_review_exempt = false;
  await p.openForm();
  assert.equal(p.knowledgeLinked.value, true);
  assert.equal(p.form.is_knowledge_review_exempt, true);
  await p.openForm({ id: "existing", class_name: "已有班级" });
  assert.equal(p.knowledgeLinked.value, true);
  assert.equal(p.form.is_knowledge_review_exempt, undefined);
  assert.equal(p.form.knowledge_base_id, "existing-base");
  const saved = [];
  p.api.saveEduRow = async payload => { saved.push({ ...payload }); return { data: {} }; };
  Object.assign(p.form, { class_no: "C1", class_name: "已有班级", cohort: 2026, org_id: "org" });
  await p.onSubmit();
  assert.equal(saved[0].knowledge_base_id, undefined);
  assert.equal(saved[0].create_knowledge_base, undefined);
  p.knowledgeReviewOverride.value = true;
  await p.onSubmit();
  const reviewChange = saved.pop();
  assert.equal(reviewChange.knowledge_base_id, "existing-base");
  assert.equal(reviewChange.is_knowledge_review_exempt, true);
  p.knowledgeReviewOverride.value = undefined;
  p.form.knowledge_base_id = "selected-base";
  await p.onSubmit();
  assert.equal(saved[1].knowledge_base_id, "selected-base");
  assert.equal(saved[1].create_knowledge_base, undefined);
  p.knowledgeLinked.value = false;
  await p.onSubmit();
  assert.equal(saved[2].knowledge_base_id, null);
  p.api.getEducationKnowledgeConfiguration = async () => ({ data: {
    enabled: true, knowledge_base_id: null, bases: []
  } });
  await p.openForm({ id: "historical", class_no: "C2", class_name: "历史班级", cohort: 2025, org_id: "org" });
  assert.equal(p.knowledgeLinked.value, false);
  await p.onSubmit();
  assert.equal(saved[3].create_knowledge_base, undefined);
  assert.equal(saved[3].knowledge_base_id, undefined);
  p.knowledgeLinked.value = true;
  p.form.is_knowledge_review_exempt = false;
  await p.onSubmit();
  assert.equal(saved[4].create_knowledge_base, true);
  assert.equal(saved[4].is_knowledge_review_exempt, false);
  assert.equal(saved[4].knowledge_base_id, undefined);
  assert.equal(saved[4].id, "historical");
  await p.openForm();
  Object.assign(p.form, { class_no: "C3", class_name: "新班级", cohort: 2026, org_id: "org" });
  await p.onSubmit();
  assert.equal(saved[5].create_knowledge_base, true);
  assert.match(source, /<el-switch v-model="knowledgeLinked" aria-label="关联知识库"/);
});

test("新建课程默认启用知识库，编辑可改绑并按需补同步课件", async () => {
  const p = page("course", () => ({ entities: { course: { ...ready, actions: ["list", "create", "update"] } }, aliases: {} }));
  await p.initializePage();
  await p.openForm();
  assert.equal(p.knowledgeLinked.value, true);
  assert.equal(p.form.is_knowledge_review_exempt, true);
  await p.openForm({ id: "existing", course_name: "语文" });
  assert.equal(p.knowledgeLinked.value, true);
  assert.equal(p.syncCourseware.value, false);
  assert.equal(p.form.knowledge_base_id, "existing-base");
  const saved = [];
  Object.assign(p.form, { course_no: "C1", org_id: "org", knowledge_base_id: "selected-base" });
  p.syncCourseware.value = true;
  let finishSave;
  p.api.saveEduRow = payload => {
    saved.push({ ...payload });
    return new Promise(resolve => { finishSave = resolve; });
  };
  const pendingSave = p.onSubmit();
  await p.onSubmit();
  assert.equal(saved.length, 1);
  finishSave({ data: {} });
  await pendingSave;
  p.api.saveEduRow = async payload => { saved.push({ ...payload }); return { data: {} }; };
  assert.equal(saved[0].knowledge_base_id, "selected-base");
  assert.equal(saved[0].create_knowledge_base, true);
  assert.equal(saved[0].is_knowledge_review_exempt, undefined);
  p.knowledgeLinked.value = false;
  await p.onSubmit();
  assert.equal(saved[1].knowledge_base_id, null);
  assert.equal(saved[1].create_knowledge_base, undefined);
  p.api.getEducationKnowledgeConfiguration = async () => ({ data: { enabled: true, knowledge_base_id: null, bases: [] } });
  await p.openForm({ id: "unbound", course_name: "语文", course_no: "C2", org_id: "org" });
  assert.equal(p.knowledgeLinked.value, false);
  p.knowledgeLinked.value = true;
  p.form.is_knowledge_review_exempt = false;
  await p.onSubmit();
  assert.equal(saved[2].create_knowledge_base, true);
  assert.equal(saved[2].is_knowledge_review_exempt, false);
  assert.equal(saved[2].knowledge_base_id, undefined);
});

test("admission preview preserves existing columns without list/options/write requests", async () => {
  const p = page("studentAdmission", () => ({
    entities: { studentAdmission: unbound },
    aliases: {}
  }));
  await p.initializePage();
  await p.onSearch();
  await p.loadOptions();
  p.openForm();
  await p.onSubmit();
  p.onDelete({ id: "unavailable" });
  assert.deepEqual(p.calls, ["capabilities"]);
  assert.equal(p.pageState.value.status_code, "unbound");
  assert.equal(p.pageReady.value, false);
  assert.equal(p.pagePreview.value, true);
  assert.equal(p.pageVisible.value, true);
  assert.ok(p.visibleColumns.value.some(column => column.prop === "title"));
  assert.ok(
    p.visibleColumns.value.every(column => column.slot !== "operation")
  );
  assert.equal(p.drawerVisible.value, false);
  assert.equal(p.pageNotice.value, "界面已保留，接口未绑定");
});

test("ready page loads real data but does not grant writes to a read-only identity", async () => {
  const p = page("teacher", () => ({
    entities: { teacher: ready },
    aliases: {}
  }));
  await p.initializePage();
  assert.deepEqual(p.calls, [
    "capabilities",
    "options:teacher",
    "list:teacher"
  ]);
  assert.equal(p.dataList.value[0].id, "real-row");
  assert.equal(p.pageReady.value, true);
  for (const name of ["canCreate", "canUpdate", "canDelete", "canImport"])
    assert.equal(p[name].value, false);
});

test("old tenant menu aliases use existing canonical entities and schemas", async () => {
  for (const [alias, canonical] of [
    ["academicTerm", "term"],
    ["studentGroup", "class"]
  ]) {
    const p = page(alias, () => ({
      entities: { [canonical]: ready },
      aliases: { [alias]: canonical }
    }));
    await p.initializePage();
    assert.deepEqual(p.calls, [
      "capabilities",
      `options:${canonical}`,
      `list:${canonical}`
    ]);
  }
});

test("capability failure can retry and never falls back to an unchecked entity", async () => {
  let failed = true;
  const p = page("teacher", () => {
    if (failed) throw new Error("服务暂不可用");
    return { entities: { teacher: ready }, aliases: {} };
  });
  await p.initializePage();
  assert.deepEqual(p.calls, ["capabilities"]);
  assert.equal(p.capabilityError.value, "服务暂不可用");
  assert.equal(p.capabilityLoading.value, false);
  failed = false;
  await p.initializePage();
  assert.equal(p.pageReady.value, true);
  assert.equal(p.capabilityError.value, "");
});

test("unknown entity or missing list permission cannot trigger queries", async () => {
  for (const entities of [{}, { teacher: { ...ready, actions: [] } }]) {
    const p = page("teacher", () => ({ entities, aliases: {} }));
    await p.initializePage();
    assert.deepEqual(p.calls, ["capabilities"]);
    assert.equal(p.pageReady.value, false);
    assert.equal(p.pagePreview.value, false);
    assert.equal(p.pageVisible.value, false);
  }
});

test("route switch clears previous records and ignores late capabilities", async () => {
  let resolveFirst;
  let first = true;
  const p = page("teacher", () => {
    if (first) {
      first = false;
      return new Promise(resolve => {
        resolveFirst = resolve;
      });
    }
    return {
      entities: { teacher: ready, studentAdmission: unbound },
      aliases: {}
    };
  });
  const oldLoad = p.initializePage();
  p.dataList.value = [{ id: "previous" }];
  p.drawerVisible.value = true;
  p.route.meta.entity = "studentAdmission";
  await p.initializePage();
  resolveFirst({ entities: { teacher: ready }, aliases: {} });
  await oldLoad;
  assert.deepEqual(p.calls, ["capabilities", "capabilities"]);
  assert.equal(p.dataList.value.length, 0);
  assert.equal(p.drawerVisible.value, false);
  assert.equal(p.pageState.value.status_code, "unbound");
});

test("student fees delegate requests to the restored workspace", async () => {
  const p = page("fees", () => ({ aliases: {}, entities: { fees: ready } }));
  p.route.query = { status_codes: "paid,partially_paid", is_dashboard_scope: "true" };
  await p.initializePage();
  assert.equal(p.requests.length, 0);
});

test("fee scope selector shows only matching fields and clears previous targets", async () => {
  const p = page("feeStructure", () => ({ entities: { feeStructure: { ...ready, actions: ["list", "create", "update"] } }, aliases: {} }));
  await p.initializePage();
  p.openForm();
  const scoped = [
    { prop: "grade_level", scopeTypes: ["grade", "grade_major"] },
    { prop: "major_ids", scopeTypes: ["major", "grade_major"] },
    { prop: "class_ids", scopeTypes: ["class"] },
    { prop: "treatment_group_id", scopeTypes: ["treatment"] },
    { prop: "student_id", scopeTypes: ["student"] }
  ];
  for (const [scope, expected] of Object.entries({ grade: ["grade_level"], major: ["major_ids"], grade_major: ["grade_level", "major_ids"], class: ["class_ids"], treatment: ["treatment_group_id"], student: ["student_id"] })) {
    p.form.scope_type_key = scope;
    assert.deepEqual(scoped.filter(p.feeScopeFieldVisible).map(f => f.prop), expected);
  }
  Object.assign(p.form, { grade_level: 2, major_ids: ["old-major"], class_ids: ["old-class"], treatment_group_id: "old-group", student_id: "old-student", cohort: 2026 });
  p.changeFeeScope("student");
  assert.equal(p.form.grade_level, null);
  assert.equal(p.form.treatment_group_id, null);
  assert.equal(p.form.major_ids.length, 0);
  assert.equal(p.form.class_ids.length, 0);
  assert.equal(p.form.cohort, null);
  p.query.scope_type_key = "treatment";
  assert.equal(p.activeSearchFilters().scope_type_key, "treatment");
});

test("school standard form hides item selection, removes tiered pricing and orders project types", () => {
  const fields = evaluate(readFileSync(new URL("../schemas.ts", import.meta.url), "utf8"),
    { "./financeDemoSchemas": { financeDemoSchemas: {} } }).eduSchemas.feeStructure.fields;
  assert.equal(fields.some(f => f.prop === "fee_item_id"), false);
  assert.equal(fields.some(f => f.prop === "priority"), false);
  assert.deepEqual(Array.from(fields.find(f => f.prop === "price_model_code").options, o => o.value), ["flat", "per_unit"]);
  const types = Array.from(fields.find(f => f.prop === "item_type_code").options, o => o.value);
  assert.ok(types.indexOf("meal") < types.indexOf("deposit"));
  assert.ok(types.indexOf("living") < types.indexOf("deposit"));
  assert.equal(types.at(-1), "other");
  assert.equal(fields.find(f => f.prop === "student_id").multiple, undefined);
});
