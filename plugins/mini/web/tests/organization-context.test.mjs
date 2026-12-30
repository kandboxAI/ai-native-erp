import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { runInNewContext } from "node:vm";

const require = createRequire(
  new URL("../../../core/web/package.json", import.meta.url),
);
const vue = require("vue");
const ts = require("typescript");
const { parse, compileScript, compileTemplate } = require("@vue/compiler-sfc");

function evaluate(source, dependencies, globals = {}) {
  const exports = {};
  runInNewContext(
    ts.transpileModule(source, {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
      },
    }).outputText,
    {
      exports,
      require: (name) => {
        if (!(name in dependencies))
          throw new Error(`Unexpected import: ${name}`);
        return dependencies[name];
      },
      ...globals,
    },
  );
  return exports;
}

function renderer() {
  const node = (type, text = "") => ({
    type,
    text,
    children: [],
    parent: null,
  });
  return {
    root: node("root"),
    renderer: vue.createRenderer({
      createElement: (type) => node(type),
      createText: (text) => node("text", text),
      createComment: (text) => node("comment", text),
      insert(child, parent, anchor = null) {
        if (child.parent)
          child.parent.children.splice(child.parent.children.indexOf(child), 1);
        child.parent = parent;
        const at = anchor ? parent.children.indexOf(anchor) : -1;
        if (at < 0) parent.children.push(child);
        else parent.children.splice(at, 0, child);
      },
      remove(child) {
        if (child.parent)
          child.parent.children.splice(child.parent.children.indexOf(child), 1);
        child.parent = null;
      },
      setElementText(element, text) {
        element.text = text;
        element.children = [];
      },
      setText(element, text) {
        element.text = text;
      },
      parentNode: (node) => node.parent,
      nextSibling: (node) =>
        node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
      patchProp(element, key, _old, value) {
        element[key] = value;
      },
    }),
  };
}

const text = (node) => node.text + node.children.map(text).join("");
async function flush() {
  await vue.nextTick();
  await vue.nextTick();
}

test("页面组织状态互相独立，读取默认不限定组织，写入使用表单归属", async () => {
  const contextModule = evaluate(
    readFileSync(
      new URL("../src/api/miniContext.ts", import.meta.url),
      "utf8",
    ),
    { vue },
  );
  const first = contextModule.createBusinessContext(),
    second = contextModule.createBusinessContext();
  first.operationOrg.value = "A";
  assert.equal(second.operationOrg.value, "");
  const calls = [];
  const module = evaluate(
    readFileSync(new URL("../src/api/mini.ts", import.meta.url), "utf8"),
    {
      "@/utils/http": {
        http: {
          request: (...args) => {
            calls.push(args);
            return Promise.resolve({ code: 0, data: [] });
          },
        },
      },
      "./miniContext": { useBusinessContext: () => first },
    },
  );
  const apiA = module.createSampleApi(() => first.operationOrg.value);
  const apiB = module.createSampleApi(() => second.operationOrg.value);
  await apiA.listEmployees();
  assert.equal(calls.at(-1)[2].params.org_id, undefined);
  await apiA.saveEmployee({
    org_id: "B",
    employee_no: "1",
    full_name: "test",
    employment_status_code: "active",
    hire_date: null,
  });
  assert.equal(calls.at(-1)[2].params.org_id, "B");
  await apiB.getCashLedger();
  assert.equal(calls.at(-1)[2].params.org_id, undefined);
  await apiA.calculatePayroll("2026-10");
  assert.equal(calls.at(-1)[2].params.org_id, "A");
});

test("标准表格支持搜索、分页及行内编辑，并随工作表更新动态插槽", async () => {
  const { descriptor } = parse(
    readFileSync(
      new URL(
        "../src/views/mini/components/BusinessTable.vue",
        import.meta.url,
      ),
      "utf8",
    ),
  );
  let tableProps, goToPage, enterSearch, changeKeyword, changeOrganization;
  const Table = vue.defineComponent({
    props: ["data", "columns", "pagination"],
    emits: ["page-current-change", "page-size-change"],
    setup(props, { emit, slots, expose }) {
      expose({ getTableRef: () => ({}) });
      tableProps = props;
      goToPage = (page) => emit("page-current-change", page);
      return () =>
        vue.h(
          "table",
          props.data.map((row) =>
            vue.h(
              "cell",
              props.columns.map((column) =>
                column.slot
                  ? slots[column.slot]?.({ row })
                  : String(row[column.prop] ?? ""),
              ),
            ),
          ),
        );
    },
  });
  const Bar = vue.defineComponent({
    inheritAttrs: false,
    props: ["columns", "title", "tableRef"],
    emits: ["refresh", "fullscreen"],
    setup(props, { slots }) {
      // 与真实工具栏一样，仅在挂载时缓存列配置。
      const dynamicColumns = [...props.columns];
      return () => [
        slots.title?.(),
        slots.default?.({ size: "default", dynamicColumns }),
      ];
    },
  });
  const BusinessTable = evaluate(
    compileScript(descriptor, { id: "business-table", inlineTemplate: true })
      .content,
    {
      vue,
      "@pureadmin/table": { PureTable: Table },
      "@/components/ListPagination/index.vue": {},
      "@/components/ReListHeading/index": vue.defineComponent({
        props: ["title"],
        setup: (_, { slots }) => () => slots.default?.(),
      }),
      "element-plus": {
        ElMessage: { error() {}, success() {} },
        ElMessageBox: { confirm: async () => {} },
      },
      "@plugins/mini/web/src/api/mini": {
        deleteSampleRecord: async () => ({ code: 0 }),
      },
      "@plugins/mini/web/src/api/miniContext": {
        useBusinessContext: () => ({
          organizations: vue.ref([
            { id: "A", org_name: "组织A" },
            { id: "B", org_name: "组织B" },
          ]),
          operationOrg: vue.ref(""),
        }),
      },
      "@/components/RePureTableBar": { PureTableBar: Bar },
      "@/api/systemFile": {
        uploadSelectedFiles: async () => [],
        getFileUrl: async () => ({ code: 0, data: { url: "" } }),
      },
      "@/components/ReIcon/src/hooks": { useRenderIcon: () => null },
    },
  ).default;
  const loadedRows = Array.from({ length: 26 }, (_, index) => ({
    id: index + 1,
    name: `员工${index + 1}`,
    org_id: index % 2 === 0 ? "A" : "B",
    org_name: index % 2 === 0 ? "组织A" : "组织B",
    amount: 1234.5,
  }));
  const rows = vue.ref([]);
  const slotName = vue.ref("first");
  const controlled = vue.ref(false),
    selectedOrganization = vue.ref(""),
    showOrganization = vue.ref(true);
  const columns = vue.computed(() => [
    { label: "姓名", prop: "name" },
    { label: "金额", prop: "amount" },
    { label: "动态列", slot: slotName.value },
  ]);
  const host = renderer();
  const app = host.renderer.createApp({
    render: () =>
      vue.h(
        BusinessTable,
        {
          title: "测试",
          data: rows.value,
          columns: columns.value,
          organizationFilterVisible: showOrganization.value,
          ...(controlled.value
            ? {
                organization: selectedOrganization.value,
                "onUpdate:organization": (value) => {
                  selectedOrganization.value = value;
                },
              }
            : {}),
        },
        {
          summary: ({ rows }) =>
            vue.h("summary-hint", `统计范围:${rows.length}`),
          [slotName.value]: ({ row }) =>
            vue.h("slot-cell", `${slotName.value}:${row.id}`),
        },
      ),
  });
  app.component("ElInput", {
    props: ["modelValue"],
    emits: ["update:modelValue", "keyup"],
    setup(_props, { emit }) {
      changeKeyword = (value) => emit("update:modelValue", value);
      enterSearch = () => emit("keyup", { key: "Enter" });
      return () => vue.h("input");
    },
  });
  app.component("ElSelect", {
    props: ["modelValue"],
    emits: ["update:modelValue"],
    setup(_props, { emit, slots }) {
      changeOrganization = (value) => emit("update:modelValue", value);
      return () => vue.h("select", slots.default?.());
    },
  });
  for (const name of ["ElForm", "ElFormItem", "ElButton", "ElOption"])
    app.component(name, {
      setup(_props, { slots, attrs }) {
        return () => vue.h("control", attrs, slots.default?.());
      },
    });
  app.mount(host.root);
  await flush();
  assert.equal(tableProps.data.length, 0);
  assert.equal(tableProps.columns[0].prop, "org_name");
  rows.value = loadedRows;
  await flush();
  assert.equal(tableProps.columns[0].label, "所属组织");
  assert.equal(tableProps.columns[0].formatter({ org_id: "A" }), "组织A");
  assert.equal(tableProps.columns[0].formatter({ org_id: "unknown" }), "—");
  assert.equal(tableProps.data.length, 20);
  assert.equal(tableProps.pagination.total, 26);
  assert.match(text(host.root), /统计范围:26/);
  assert.equal(
    tableProps.columns
      .find((column) => column.prop === "amount")
      .formatter({}, {}, 1234.5),
    "1,234.50",
  );
  goToPage(2);
  await flush();
  assert.equal(tableProps.data.length, 6);
  tableProps.data[0].name = "已编辑";
  assert.equal(rows.value[20].name, "已编辑");
  changeOrganization("A");
  await flush();
  assert.equal(tableProps.pagination.total, 13);
  assert.match(text(host.root), /统计范围:13/);
  changeKeyword("已编辑");
  await flush();
  enterSearch();
  await flush();
  assert.equal(tableProps.data.length, 1);
  assert.equal(tableProps.pagination.currentPage, 1);
  assert.equal(tableProps.data[0].id, 21);
  assert.match(text(host.root), /统计范围:1/);
  slotName.value = "second";
  await flush();
  assert.match(text(host.root), /second:21/);
  assert.doesNotMatch(text(host.root), /first:21/);
  controlled.value = true;
  selectedOrganization.value = "B";
  changeKeyword("");
  enterSearch();
  await flush();
  assert.equal(tableProps.pagination.total, 13);
  changeOrganization("A");
  await flush();
  assert.equal(selectedOrganization.value, "A");
  assert.equal(tableProps.pagination.total, 13);
  const find = (node, predicate) =>
    predicate(node)
      ? node
      : node.children.map((child) => find(child, predicate)).find(Boolean);
  find(
    host.root,
    (node) => node.type === "control" && text(node) === "重置",
  ).onClick();
  await flush();
  assert.equal(selectedOrganization.value, "");
  assert.equal(tableProps.pagination.total, 26);
  showOrganization.value = false;
  await flush();
  assert.equal(
    find(host.root, (node) => node.type === "select"),
    undefined,
  );
  app.unmount();
});

test("资金弹窗绑定当前报销单、防止重复提交，并固定成本入账月份", async () => {
  const { descriptor } = parse(
    readFileSync(
      new URL("../src/views/mini/content/cash.vue", import.meta.url),
      "utf8",
    ),
  );
  const calls = [];
  let finish;
  const ok = { code: 0, message: "ok", data: [] };
  const api = new Proxy(
    {},
    {
      get: (_target, name) => {
        if (name === "importCashEntries") return async rows => { calls.push(rows); return {...ok,data:{saved:rows.length}}; };
        if (name === "setEntryPurpose") return async (ids, text) => {
          calls.push([ids, text]);
          return {...ok, data:{count:ids.length}};
        };
        if (name === "actReimbursement")
          return (id, body) => {
            calls.push([id, body]);
            return new Promise((resolve) => {
              finish = resolve;
            });
          };
        if (name === "createReimbursement")
          return async (body) => {
            calls.push(["claim", body]);
            return ok;
          };
        if (name === "createLoan")
          return async (body) => {
            calls.push(["loan", body]);
            return ok;
          };
        if (name === "chargeFixedCost")
          return async (id, month) => {
            calls.push([id, month]);
            return ok;
          };
        if (name === "getCashLedger")
          return async () => ({
            ...ok,
            data: {
              accounts: [],
              entries: [],
              checkpoints: [],
              month_income: 0,
              month_expense: 0,
              month_net: 0,
            },
          });
        return async () => ok;
      },
    },
  );
  const page = evaluate(
    compileScript(descriptor, { id: "cash-test" }).content,
    {
      vue: { ...vue, onMounted: () => {} },
      "@/api/systemFile": {
        uploadSelectedFiles: async (files) => files.map(file => file.id),
        getFileUrl: async () => ({ code: 0, data: { url: "" } }),
      },
      "@/components/ReIcon/src/hooks": { useRenderIcon: () => null },
      "../components/BusinessTable.vue": {},
      "../components/ClaimSettlement.vue": {},
      "../components/BankImport.vue": {},
      "../components/BankEvidence.vue": {},
      "../components/ProjectCashDialog.vue": {},
      "../components/OrganizationField.vue": {},
      "@plugins/mini/web/src/api/miniContext": {
        useBusinessContext: () => undefined,
        useOrganizationLifetime: () => () => true,
      },
      "element-plus": { ElMessage: { warning() {}, error() {}, success() {} } },
      "@plugins/mini/web/src/api/mini": { useSampleApi: () => api },
    },
    { FileReader: class { readAsText(text) { this.result = text; this.onload(); } } },
  ).default.setup({}, { expose() {} });
  assert.equal(page.month.value, null);
  page.loans.value = [
    {
      id: "a",
      borrowed_on: "2026-08-01",
      debt_type_code: "company_payable",
      outstanding_amount: 100,
      repayment_status_code: "unpaid",
    },
    {
      id: "b",
      borrowed_on: "2026-09-01",
      debt_type_code: "employee_loan",
      outstanding_amount: 40,
      repayment_status_code: "partial",
    },
  ];
  assert.equal(page.filteredDebts.value.length, 2);
  assert.match(
    page.debtHint(page.filteredDebts.value),
    /公司待付 100.00 元，往来方待还 40.00 元/,
  );
  page.debtMonth.value = "2026-09";
  assert.equal(page.filteredDebts.value.length, 1);
  assert.match(
    page.debtHint(page.filteredDebts.value),
    /公司待付 0.00 元，往来方待还 40.00 元/,
  );
  assert.match(
    page.flowHint([
      { direction_code: "income", amount: 100 },
      { direction_code: "expense", amount: 30 },
    ]),
    /净流入 70.00 元/,
  );
  page.openPost({ id: "claim-a", subject: "a", amount: 10 });
  page.postAccount.value = "old-account";
  page.openPost({ id: "claim-b", subject: "b", amount: 20 });
  assert.equal(page.postAccount.value, "");
  const date = page.postDate.value;
  page.postDate.value = "";
  await page.submitForm();
  assert.equal(calls.length, 0);
  page.postDate.value = date;
  const pending = page.submitForm();
  await page.submitForm();
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], "claim-b");
  assert.equal(calls[0][1].account_id, undefined);
  assert.equal(calls[0][1].action, "pay");
  assert.match(calls[0][1].paid_on, /^\d{4}-\d{2}-\d{2}$/);
  finish(ok);
  await pending;
  assert.equal(page.formDialog.value, "");
  page.month.value = "2026-08";
  page.openCharge({ id: "cost-a", account_id: "bank-a", monthly_amount: 50 });
  page.postingMonth.value = "2026-08";
  page.month.value = "2026-09";
  await page.submitForm();
  assert.equal(calls[1][0], "cost-a");
  assert.equal(calls[1][1], "2026-08");
  page.entry.amount = 999;
  page.openForm("entry");
  assert.equal(page.entry.amount, 0);
  assert.equal(page.entry.account_id, "");
  page.entries.value = [
    { id:"e1", org_id:"A", needs_purpose:true, purpose_label:"待指定用途" },
    { id:"e2", org_id:"A", purpose_label:"软件采购" },
    { id:"e3", org_id:"A", purpose_label:"工资", purpose_locked:true },
  ];
  assert.deepEqual(Array.from(page.purposeLabels.value), ["工资", "软件采购"]);
  page.purposeFilter.value = "工资";
  assert.deepEqual(Array.from(page.filteredEntries.value, row => row.id), ["e3"]);
  page.purposeFilter.value = "";
  assert.equal(page.filteredEntries.value.length, 3);
  page.editPurpose(page.entries.value);
  assert.equal(page.purposeVisible.value,false);
  page.editPurpose(page.entries.value.slice(0,2));
  page.purposeText.value="云服务器";
  await page.savePurpose();
  assert.deepEqual(Array.from(calls.at(-1)[0]),["e1","e2"]);
  assert.equal(calls.at(-1)[1],"云服务器");
  page.cashImport.org_id = "A";
  for (const [header, direction, value, code, purpose] of [
    ["用途","支出","云服务器","other_expense","云服务器"],
    ["用途","income","项目回款","other_income","项目回款"],
  ]) {
    page.importFile({target:{files:[`日期,账户,方向,${header},金额,摘要\n2026-03-01,账户A,${direction},${value},100,测试`]}});
    await new Promise(setImmediate);
    assert.equal(calls.at(-1)[0].category_code,code);
    assert.equal(calls.at(-1)[0].purpose,purpose);
  }
  const previousCount = calls.length;
  page.importFile({target:{files:["日期,账户,方向,分类,金额,摘要\n2026-03-01,账户A,income,project_receipt,100,测试"]}});
  await new Promise(setImmediate);
  assert.equal(calls.length, previousCount);
  page.openDebt();
  page.loan.org_id = "company-kuaihe";
  page.loan.employee_id = "person-employed-at-qingdao";
  page.loan.amount = 100;
  await page.submitDebt();
  assert.equal(calls.at(-1)[0], "loan");
  assert.equal(calls.at(-1)[1].org_id, "company-kuaihe");
  assert.equal(calls.at(-1)[1].employee_id, "person-employed-at-qingdao");
  page.openForm("claim");
  page.claim.org_id = "company-kuaihe";
  page.claim.employee_id = "person-employed-at-qingdao";
  page.claim.amount = 100;
  page.claim.subject = "expense";
  page.invoiceFiles.value = [{ id: "test-invoice" }];
  await page.submitForm();
  assert.equal(calls.at(-1)[0], "claim");
  assert.equal(calls.at(-1)[1].file_ids[0], "test-invoice");
  assert.equal(calls.at(-1)[1].org_id, "company-kuaihe");
  assert.equal(calls.at(-1)[1].employee_id, "person-employed-at-qingdao");
  await page.showRepaymentHistory({
    id: "decimal-debt",
    full_name: "test",
    debt_type_code: "company_payable",
    amount: "1526.65",
    outstanding_amount: 1526.65,
  });
  assert.equal(page.repaymentHistoryDialog.value, true);
  assert.equal(page.repaymentHistoryLoading.value, false);
  // 接口的 Decimal 为字符串；实际编译并渲染弹窗金额，防止再次调用字符串.toFixed。
  const source = readFileSync(
    new URL("../src/views/mini/content/cash.vue", import.meta.url),
    "utf8",
  );
  const start = source.indexOf('<p v-if="selectedDebt"');
  const fragment = source.slice(start, source.indexOf("</p>", start) + 4);
  const compiled = compileTemplate({
    source: fragment,
    filename: "repayment-detail.vue",
    id: "repayment-detail",
  });
  assert.equal(compiled.errors.length, 0);
  const render = evaluate(compiled.code, { vue }).render;
  const host = renderer();
  const app = host.renderer.createApp({
    render: () => render(vue.proxyRefs(page), []),
  });
  app.mount(host.root);
  assert.match(text(host.root), /1,526.65/);
  app.unmount();
});

test("薪酬对账仅确认所选流水和工资册，按金额优先排序且不重复提交", async () => {
  const { descriptor } = parse(readFileSync(new URL("../src/views/mini/components/PayrollSettlement.vue", import.meta.url), "utf8"));
  const calls = [];
  const entries = [8,10].map(available => ({ available, amount: available, cash_entry_id: "bank-"+available, date: "2026-04-01", hint:"社保",counterparty:"" }));
  const settlement = {
    read: async () => ({ code: 0, data: { entries } }),
    allocate: async (...args) => {calls.push(args);return {code:0};}
  };
  const page = evaluate(compileScript(descriptor, { id: "pay" }).content, {
    vue,
    "element-plus": { ElMessage: { success() {} }, ElMessageBox: { confirm: async () => "confirm" } },
    "@plugins/mini/web/src/api/mini": {useSampleApi: () => ({ settlement })}
  }).default.setup({batches:[{id:"march",org_name:"A"}],month:"2026-03"}, {expose(){}});
  page.visible.value=true;
  page.batch.value="march";
  await page.load();
  page.choose({label:"社保", kind_key:"social",remaining:10});
  assert.equal(page.options.value[0].available,10);
  page.selected.value="bank-10";
  page.amount.value=10;
  await Promise.all([page.submit(),page.submit()]);
  assert.equal(calls.length,1);
  assert.equal(calls[0][0],"march");
  assert.equal(calls[0][2].cash_entry_id,"bank-10");
  assert.equal(page.target.value,undefined);
});

test("internal employee account can be replaced and unlinked by an administrator", async () => {
  const { descriptor } = parse(
    readFileSync(
      new URL("../src/views/mini/content/employee.vue", import.meta.url),
      "utf8",
    ),
  );
  const employee = { id: "employee-a", full_name: "员工甲", org_id: "org-a" };
  let bindings = [
    {
      employee_id: employee.id,
      user_id: "old-user",
      account_name: "原账号",
      is_active: true,
      org_id: employee.org_id,
    },
  ];
  const writes = [];
  const api = {
    listFlexFields: async () => ({ code: 0, data: [] }),
    listEmployees: async () => ({ code: 0, data: [employee] }),
    listEmployeeAccountBindings: async () => ({ code: 0, data: [...bindings] }),
    listEmployeeAccountOptions: async () => ({
      code: 0,
      data: [{ id: "new-user", name: "新账号", org_name: "示例公司" }],
    }),
    bindEmployeeAccount: async (body) => {
      writes.push(body);
      bindings = [
        { ...bindings[0], user_id: body.user_id, account_name: "新账号" },
      ];
      return { code: 0 };
    },
    unbindEmployeeAccount: async (userId, employeeId) => {
      writes.push([userId, employeeId]);
      bindings = [];
      return { code: 0 };
    },
  };
  const page = evaluate(
    compileScript(descriptor, { id: "employee-binding" }).content,
    {
      vue: { ...vue, onMounted() {} },
      "../components/FlexFields.vue": {},
      "../components/BusinessTable.vue": {},
      "../components/OrganizationField.vue": {},
      "@/components/ReIcon/src/hooks": { useRenderIcon() {} },
      "@/store/modules/user": {
        useUserStoreHook: () => ({
          permissions: [
            "mini:access",
            "user_profile:detail",
            "user_profile:list",
          ],
        }),
      },
      "element-plus": {
        ElMessage: { error() {}, success() {} },
        ElMessageBox: { confirm: async () => {} },
      },
      "@plugins/mini/web/src/api/mini": { useSampleApi: () => api },
    },
  ).default.setup({ personnelType: "internal" }, { expose() {} });
  await page.load();
  assert.equal(page.bindingFor(employee.id).account_name, "原账号");
  await page.openBinding(employee);
  page.bindingUserId.value = "new-user";
  await page.saveBinding();
  assert.equal(writes[0].previous_user_id, "old-user");
  assert.equal(writes[0].employee_id, employee.id);
  assert.equal(page.bindingFor(employee.id).account_name, "新账号");
  await page.removeBinding(employee);
  assert.deepEqual(Array.from(writes[1]), ["new-user", employee.id]);
  assert.equal(page.bindingFor(employee.id), undefined);
});

test("删除需确认、拒绝重复点击、失败不刷新，正式报销按状态限制", async () => {
  const { descriptor } = parse(
    readFileSync(
      new URL(
        "../src/views/mini/components/BusinessTable.vue",
        import.meta.url,
      ),
      "utf8",
    ),
  );
  let confirmResolve,
    calls = 0,
    refreshed = 0;
  const props = {
    columns: [],
    data: [],
    title: "报销",
    deleteResource: "reimbursements",
  };
  const page = evaluate(
    compileScript(descriptor, { id: "delete-table" }).content,
    {
      vue: { ...vue, useSlots: () => ({}) },
      "@pureadmin/table": { PureTable: {} },
      "@/components/ListPagination/index.vue": {},
      "@/components/ReListHeading/index": {},
      "@/components/RePureTableBar": { PureTableBar: {} },
      "@/components/ReIcon/src/hooks": { useRenderIcon() {} },
      "@plugins/mini/web/src/api/miniContext": {
        useBusinessContext: () => undefined,
      },
      "@plugins/mini/web/src/api/mini": {
        deleteSampleRecord: async () => {
          calls++;
          return { code: 0 };
        },
      },
      "element-plus": {
        ElMessage: { error() {}, success() {} },
        ElMessageBox: {
          confirm: () =>
            new Promise((resolve) => {
              confirmResolve = resolve;
            }),
        },
      },
    },
  ).default.setup(props, {
    expose() {},
    emit(name) {
      if (name === "refresh") refreshed++;
    },
  });
  assert.equal(page.canDelete({ id: "a", status_code: "paid" }), false);
  assert.equal(page.canDelete({ id: "a", status_code: "submitted" }), false);
  const row = { id: "a", status_code: "draft" };
  const pending = page.deleteRow(row);
  await page.deleteRow(row);
  assert.equal(calls, 0);
  confirmResolve();
  await pending;
  assert.equal(calls, 1);
  assert.equal(refreshed, 1);
});

test("合并报销按合计推荐银行支出，金额和账户冲突不提交", async () => {
  const { descriptor } = parse(readFileSync(new URL("../src/views/mini/components/ClaimSettlement.vue", import.meta.url), "utf8"));
  const calls = [];
  const claims = [{id:"a", amount:"4", account_id:"bank", paid_on:"2026-03-31"},{id:"b",amount:"6"}];
  const entries = [4,10].map(n=>({id:"e"+n,amount:String(n),date:"2026-04-02",account_id:"bank"}));
  const claimMatch = {
    read: async () => ({code:0, data:{claims,entries}}),
    confirm: async (...args) => { calls.push(args); return {code:0}; },
  };
  const page = evaluate(compileScript(descriptor, {id:"claim-match"}).content, {
    vue,
    "element-plus": { ElMessage: {success(){}}, ElMessageBox: {confirm:async()=>"confirm"} },
    "@plugins/mini/web/src/api/mini": {useSampleApi:()=>({claimMatch})},
  }).default.setup({}, {expose(){},emit(){}});
  await page.open(claims[0]);
  assert.equal(page.candidates.value[0].id,"e4");
  page.others.value=["b"];
  assert.equal(page.candidates.value[0].id,"e10");
  page.selected.value="e4";
  await page.submit();
  page.selected.value="e10";
  page.info.value.claims[0].account_id="wrong";
  await page.submit();
  assert.equal(calls.length,0);
  page.info.value.claims[0].account_id="bank";
  assert.equal(page.dateDiff.value,true);
  await Promise.all([page.submit(),page.submit()]);
  assert.equal(calls.length,1);
  assert.equal(calls[0][1],"e10");
});

test("银行原件上传携带文件名，下载按流水请求并取回原件名称", async () => {
  const name = "四月流水.xlsx";
  const blob = new Blob(["fixture"], {type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"});
  const calls = [];
  const {createSampleApi} = evaluate(
    readFileSync(new URL("../src/api/mini.ts", import.meta.url), "utf8"), {
      "./miniContext": {},
      "@/utils/http": {http: {request(method, url, params, config) {
        calls.push({method, url, params});
        if (method === "get") {
          assert.equal(config.responseType, "blob");
          config.beforeResponseCallback({headers: {"content-disposition": "attachment; filename*=UTF-8''" + encodeURIComponent(name)}});
          return blob;
        }
      }}}
    });
  const {bank} = createSampleApi();
  await bank.upload("org", "dummy", name);
  assert.equal(calls[0].params.data.file_name, name);
  const result = await bank.download("entry");
  assert.equal(calls[1].url, "/api/mini/bank-archives/entry/download");
  assert.equal(result.name, name);
  assert.equal(result.blob, blob);
});


test("项目回款优先认领已有同额记录，新增成本按流水结算且不能修改金额", async () => {
  const source = readFileSync(new URL("../src/views/mini/components/ProjectCashDialog.vue", import.meta.url), "utf8");
  const {descriptor} = parse(source);
  assert.equal(compileTemplate({id: "cash-match", filename: "ProjectCashDialog.vue",
    source: descriptor.template.content}).errors.length, 0);
  const script = compileScript(descriptor, {id: "cash-match"}).content;
  const calls = [];
  const api = {
    options: async id => ({ code: 0, data: { targets: [
      {id: "contract", candidates: [{id:"receipt", same_day:true}], can_create:false},
      {id: "project", candidates: [], can_create:true},
    ]}}),
    match: async (id, body) => {
      calls.push([id, {...body}]);
      return {code:0};
    }
  };
  const component = evaluate(script, {
    vue: {...vue, onMounted() {}},
    "element-plus": {ElMessage: {success(){}, error(message) {throw new Error(message);}}},
    "@/utils/http": {getHttpErrorMessage: e => e.message},
    "@plugins/mini/web/src/api/mini": {useSampleApi: () => ({projectCash:api})},
  }).default;
  const setup = direction_code => component.setup(
    {entry: {id: direction_code, direction_code, amount: 80}}, {expose(){},emit(){}});
  const income = setup("income");
  await income.load();
  income.targetId.value = "contract";
  income.choose();
  assert.equal(income.valid.value,false);
  income.selection.value = "new";
  await income.save();
  assert.equal(calls.length,0);
  income.selection.value = "receipt";
  await income.save();
  assert.deepEqual(calls[0],["income", {target_id:"contract",existing_id:"receipt",confirmed:true}]);
  const expense = setup("expense");
  await expense.load();
  expense.targetId.value = "project";
  expense.choose();
  assert.equal(expense.valid.value,false);
  expense.costName.value = " 外包 ";
  await expense.save();
  assert.deepEqual(calls[1],["expense",{target_id:"project",cost_name:"外包",confirmed:true}]);
});


test("报销确认页切换申请时丢弃过期响应，费用和软件报销各自需要勾选", async () => {
  const route = vue.reactive({query: {request_id: "old"}});
  const calls = [];
  let resolveOld;
  const old = new Promise(resolve => { resolveOld = resolve; });
  const selfEmployeeApi = {
    getRequest: async id => id === "old" ? old : {request_id:id, status:"awaiting_confirmation"},
    getSoftwareClaim: async id => ({claim_id:id, status:"ready"}),
    approve: async id => calls.push(["approve",id]),
    submit: async id => calls.push(["submit",id]),
    approveSoftwareClaim: async id => calls.push(["software",id]),
  };
  const source = readFileSync(new URL("../src/views/mini/confirm.vue", import.meta.url), "utf8");
  const script = compileScript(parse(source).descriptor, {id:"confirm"}).content;
  const component = evaluate(script, {
    vue: {...vue, onMounted() {}},
    "vue-router": {useRoute: () => route},
    "element-plus": {ElMessage:{success(){},error:assert.fail}},
    "@/api/systemFile": {},
    "@/utils/http": {getHttpErrorMessage: String},
    "@plugins/mini/web/src/api/mini": {selfEmployeeApi},
  }).default;
  const page = component.setup({}, {expose() {}});
  const first = page.load();
  route.query = {software_claim_id:"software"};
  await new Promise(setImmediate);
  resolveOld({request_id:"old", status:"awaiting_confirmation"});
  await first;
  assert.equal(page.expense.value, null);
  await page.confirmSoftware();
  assert.equal(calls.length, 0);
  page.checked.value = true;
  await page.confirmSoftware();
  route.query = {request_id:"new"};
  await new Promise(setImmediate);
  assert.equal(page.checked.value, false);
  await page.confirmExpense();
  assert.equal(calls.length, 1);
  page.checked.value = true;
  await page.confirmExpense();
  assert.deepEqual(calls, [["software","software"],["approve","new"],["submit","new"]]);
});
