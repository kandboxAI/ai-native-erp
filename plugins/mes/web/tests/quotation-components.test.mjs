// Run real SFC setup/watchers/actions with Vue's in-memory renderer. No browser,
// business database, file upload, network request or model call is involved.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";

const require = createRequire(
  new URL("../../../core/web/package.json", import.meta.url),
);
const { build } = require("esbuild");
const { parse, compileScript } = require("@vue/compiler-sfc");
const { createRenderer, h, reactive, nextTick } = require("vue");
const directory = fileURLToPath(
  new URL("../src/views/mes/quotations/", import.meta.url),
);
const output = await build({
  stdin: {
    contents: `export {default as Desk} from ${JSON.stringify(path.join(directory, "BatchManualCost.vue"))};export {default as Page} from ${JSON.stringify(path.join(directory, "QuotationPage.vue"))};export {default as Panel} from ${JSON.stringify(path.join(directory, "CncAdoptionPanel.vue"))};export {default as Workbench} from ${JSON.stringify(path.join(directory, "../quoting/index.vue"))};`,
    resolveDir: directory,
  },
  bundle: true,
  write: false,
  platform: "node",
  format: "cjs",
  external: ["vue", "dayjs"],
  plugins: [
    {
      name: "component-test",
      setup(builder) {
        const mocks = {
          "element-plus": `const record=t=>globalThis.__quotationFixture.messages.push(t);export const ElMessage=Object.assign(t=>globalThis.__quotationFixture.toasts.push(t),{error:record,success:record,warning:record});export const ElMessageBox={confirm:async()=>{if(globalThis.__quotationFixture.cancel)throw 'cancel';},prompt:async()=>{if(globalThis.__quotationFixture.cancel)throw 'cancel';return {value:globalThis.__quotationFixture.promptValue ?? ''};}};`,
          "@pureadmin/utils": `export const isFunction=value=>typeof value==='function';`,
          "vue-router": `export const useRoute=()=>globalThis.__quotationFixture.route;export const onBeforeRouteUpdate=guard=>{globalThis.__quotationFixture.routeGuard=guard};export const useRouter=()=>({push:async()=>{},replace:async target=>{const f=globalThis.__quotationFixture;f.replacements.push(target);f.onReplace?.(target);}});`,
          "@/utils/http": `export const http={request:(...args)=>globalThis.__quotationFixture.request(...args)};`,
          "@/utils/auth": `export const getToken=()=>({userId:'test-user'});export const hasPerms=key=>globalThis.__quotationFixture.principal.permissions.includes(key);`,
          "@/store/modules/user": `export const useUserStoreHook=()=>globalThis.__quotationFixture.principal;`,
          "@/utils/todoRefresh": `export const notifyTodosChanged=()=>{};`,
          "cnc-api": `export const request=async()=>globalThis.__quotationFixture.cnc;`,
          "workbench-api": `export const useWorkbench=()=>globalThis.__quotationFixture.workbench;export const request=(...args)=>globalThis.__quotationFixture.getPartData(...args);export class ApiError extends Error{};export const releaseAssets=()=>{};export const loadEvidenceAssets=async()=>{};export const downloadLink=()=>{};export const jsonOptions=(data,method='POST')=>({method,body:JSON.stringify(data)});export const assetUrl=()=>'';`,
          "empty-component": `export default {};`,
        };
        builder.onResolve(
          {
            filter:
              /^(element-plus|vue-router|@pureadmin\/utils|@\/utils\/http|@\/utils\/auth|@\/utils\/todoRefresh|@\/store\/modules\/user)$/,
          },
          (args) => ({ path: args.path, namespace: "mock" }),
        );
        builder.onResolve({ filter: /^@\/utils\/message$/ }, () => ({
          path: fileURLToPath(new URL("../../../core/web/src/utils/message.ts", import.meta.url)),
        }));
        builder.onResolve({ filter: /quoting\/api$/ }, () => ({
          path: "cnc-api",
          namespace: "mock",
        }));
        builder.onResolve({ filter: /^\.\/api$/ }, args =>
          args.importer.replaceAll("\\", "/").endsWith("/quoting/index.vue")
            ? { path: "workbench-api", namespace: "mock" }
            : undefined,
        );
        builder.onResolve({ filter: /^@\/components\// }, () => ({
          path: "empty-component",
          namespace: "mock",
        }));
        builder.onLoad({ filter: /.*/, namespace: "mock" }, (args) => ({
          contents: mocks[args.path],
          loader: "ts",
        }));
        builder.onLoad({ filter: /\.vue$/ }, (args) => {
          if (
            !/\/(QuotationPage|BatchManualCost|CncAdoptionPanel|quoting\/index)\.vue$/.test(
              args.path.replaceAll("\\", "/"),
            )
          )
            return { contents: "export default {};", loader: "ts" };
          const { descriptor } = parse(readFileSync(args.path, "utf8"), {
            filename: args.path,
          });
          return {
            contents: compileScript(descriptor, {
              id: "quotation-component-test",
            }).content,
            loader: "ts",
            resolveDir: path.dirname(args.path),
          };
        });
      },
    },
  ],
});
const module = { exports: {} };
new Function("require", "module", "exports", output.outputFiles[0].text)(
  require,
  module,
  module.exports,
);
const { Desk, Page, Panel, Workbench } = module.exports;
Desk.render = Page.render = Panel.render = Workbench.render = () => null;
const renderer = createRenderer({
  createElement: (tag) => ({ tag, children: [] }),
  createText: (text) => ({ text }),
  createComment: (text) => ({ text }),
  insert(node, parent) {
    parent.children.push(node);
  },
  remove() {},
  patchProp() {},
  setText(node, text) {
    node.text = text;
  },
  setElementText(node, text) {
    node.text = text;
  },
  parentNode: () => null,
  nextSibling: () => null,
});
const clone = (value) => JSON.parse(JSON.stringify(value));
async function flush() {
  for (let index = 0; index < 6; index++) {
    await Promise.resolve();
    await nextTick();
  }
}

test("合并图纸只提交匹配的零件页，重试不重复建件", async () => {
  const route = reactive({name:"MesQuoting", path:"/mes/quoting", query:{}});
  const workbench = reactive({
    parts: [], current: null,
    async refreshList() {}, async load(id) { this.current = {id, files:[], specs:{}, operations:[]}; },
    $reset() { this.current = null; },
  });
  const uploads = [], jobs = [];
  globalThis.__quotationFixture = {
    route, workbench, messages: [], replacements: [], principal: {permissions:["mes:quote:manage"]},
    async getPartData(url, options) {
      if (url === "/pdf-groups") return {total: 31, groups: [
        {name:"P12345_BODY", pages:[4], kind:"part"},
        {name:"P23456_BASE", pages:[14], kind:"part"},
        {name:"P23456_BASE_ASM", pages:[27], kind:"assembly"},
        {name:"", pages:[1], kind:"unknown"},
      ]};
      if (url === "/parts") {
        uploads.push([options.body.getAll("pdf_pages"), options.body.getAll("files").map(f=>f.name)]);
        return {id:"item"+uploads.length};
      }
      if (url.endsWith("/analyze")) {
        jobs.push(url);
        if (jobs.length === 2) throw Error("offline");
      }
      if (url.endsWith("/processes")) return [];
      return {};
    },
  };
  const app = renderer.createApp(Workbench);
  const component = app.mount({children:[]});
  try {
    await flush();
    const state = component.$.setupState;
    state.uploadFiles = ["all.pdf", "P23456_BASE.step", "p12345_body.STEP"].map(name=>new File(["sample"],name));
    await state.createPart();
    assert.equal(state.selectedCount, 2);
    assert.equal(uploads.length, 0);
    await state.createPart();
    assert.equal(state.pdfPlan[0].queued, true);
    await state.createPart();
    assert.deepEqual(uploads, [
      [["4"],["all.pdf","p12345_body.STEP"]], [["14"],["all.pdf","P23456_BASE.step"]],
    ]);
    assert.deepEqual(jobs, ["/parts/item1/analyze","/parts/item2/analyze","/parts/item2/analyze"]);
    assert.equal(state.pdfPlan.length, 0);
  } finally { app.unmount(); }
});

test("engineering reorders, replaces and adds operations before updating a quote", async () => {
  const route = reactive({ name: "MesQuoting", path: "/mes/quoting", query: {} });
  const calls = [];
  const processes = [
    { id: "cutting", process_no: "GY001", process_name: "下料", processing_type_code: "outsourced" },
    { id: "qc", process_no: "GY033", process_name: "QC", processing_type_code: "in_house", process_type_code: "inspection" },
    { id: "fitting", process_no: "GY040", process_name: "去毛刺", processing_type_code: "in_house", process_type_code: "fitting" },
  ];
  let current = {
    id: "part", name: "连接板", version_no: 1, quantity: 4,
    specs: { is_requirements_confirmed: true }, files: [],
    analysis: {
      ai: {
        uncovered_requirements: ["边缘去毛刺"],
        process_archive_issues: [{ operation_name: "内孔精加工", reason: "档案不可用", work_content: "内孔珩磨" }],
      },
      warnings: [
        "未覆盖加工要求：边缘去毛刺；已匹配工序继续处理。",
        "候选工序“下料”的无效证据已剔除，不影响本页制造要求提取。",
      ],
    },
    operations: [
      { id: "op1", name: "CNC", process_id: "cnc", process_type_code: "cnc",
        pricing_mode_code: "hourly", unit_hours: "0.55", hourly_rate: "100",
        quote_rule_no: "price-cnc", origin_code: "ai", evidence_refs: ["f1"] },
      { id: "op2", name: "下料", process_id: "cutting", pricing_mode_code: "external",
        external_weight_basis_code: "net", external_rate: "10" },
    ],
  };
  const workbench = reactive({
    parts: [], current: null,
    async refreshList() { this.parts = [current]; },
    async load() { this.current = clone(current); },
    $reset() { this.current = null; },
  });
  globalThis.__quotationFixture = {
    route, workbench, messages: [], replacements: [],
    principal: { permissions: ["mes:quote:manage"] },
    async getPartData(url, options) {
      if (url.endsWith("/processes")) return processes;
      if (url === "/parts/part" && options?.method === "PUT") {
        const data = JSON.parse(options.body);
        calls.push({ url, data });
        current = { ...current, ...data, version_no: current.version_no + 1 };
        return clone(current);
      }
      if (url === "/parts/part") return clone(current);
      if (url.endsWith("/quote")) calls.push({ url });
      return {};
    },
  };
  const app = renderer.createApp(Workbench);
  const component = app.mount({ children: [] });
  try {
    await flush();
    const state = component.$.setupState;
    assert.deepEqual(state.pendingProcesses.map(row => row.workContent), ["边缘去毛刺", "内孔珩磨"]);
    assert.deepEqual(state.analysisNotes, ["候选工序“下料”的无效证据已剔除，不影响本页制造要求提取。"]);
    assert.equal(state.operationArchiveIssue(state.form.operations[0]), "工艺档案当前不可选");
    assert.equal(state.operationArchiveIssue(state.form.operations[1]), "");
    assert.equal(state.operationReviewCount, 3);
    state.openOperationReview();
    assert.equal(state.editorTab, "cost");
    await state.supplementProcess("cutting", "毛坯准备");
    assert.equal(state.form.operations[0].process_id, "cutting");
    assert.equal(state.form.operations[0].note, "毛坯准备");
    state.form.operations.shift();
    state.moveOperation(0, -1);
    assert.deepEqual(state.form.operations.map(row => row.id), ["op1", "op2"]);
    state.moveOperation(1, -1);
    state.selectManufacturingProcess(state.form.operations[1], "qc");
    state.form.operations[1].hourly_rate = 35;
    state.form.operations[1].unit_hours = 0.1;
    await state.supplementProcess("fitting", state.pendingProcesses[0].workContent);
    state.moveOperation(2, -1);
    assert.equal(state.form.specs.is_requirements_confirmed, false);
    assert.equal(state.dirty, true);
    assert.equal(state.editingOperationId, state.form.operations[1].id);

    await state.evaluate();
    assert.deepEqual(calls.map(call => call.url), ["/parts/part", "/parts/part/quote"]);
    const [cutting, fitting, qc] = calls[0].data.operations;
    assert.deepEqual([cutting.process_id, fitting.process_id, qc.process_id], ["cutting", "fitting", "qc"]);
    assert.equal(cutting.external_weight_basis_code, "net");
    assert.equal(fitting.unit_hours, null);
    assert.equal(fitting.note, "边缘去毛刺");
    assert.equal(qc.process_type_code, "inspection");
    assert.equal(qc.quote_rule_no, null);
    assert.equal(qc.unit_hours, 0.1);
    assert.equal(qc.hourly_rate, 35);
    assert.deepEqual(qc.evidence_refs, []);
  } finally {
    app.unmount();
  }
});

test("加工询价进入时仅初始化一次，地址中的零件变化只读取新零件", async () => {
  const route = reactive({ name: "MesQuoting", path: "/mes/quoting", query: {} });
  const reads = [];
  const items = [{ id: "first" }, { id: "second" }];
  const workbench = reactive({
    parts: [], current: null,
    async refreshList() { reads.push("list"); this.parts = items; },
    $reset() { this.current = null; },
  });
  const f = globalThis.__quotationFixture = {
    route, workbench, messages: [], replacements: [],
    onReplace: target => { route.query = target.query; },
    async getPartData(url) {
      reads.push(url);
      const id = items.find(item => url === `/parts/${item.id}`)?.id;
      if (id) return { id, name: id, version_no: 1, specs: {}, operations: [], files: [], analysis: {} };
      if (url.endsWith("/processes")) return [];
      return {};
    },
  };
  const app = renderer.createApp(Workbench);
  const component = app.mount({ children: [] });
  try {
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(f.messages, []);
    assert.deepEqual(reads, ["/health", "list", "/parts/first", "/quote-rules", "/parts/first/processes"]);
    assert.equal(f.replacements.length, 0);
    assert.equal(route.query.part_id, undefined);

    const state = component.$.setupState;
    state.dirty = true;
    f.cancel = true;
    const next = { query: { part_id: "second" } };
    assert.equal(await f.routeGuard(next), false);
    assert.equal(workbench.current.id, "first");
    assert.equal(state.dirty, true);

    f.cancel = false;
    assert.equal(await f.routeGuard(next), true);
    route.query = next.query;
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(workbench.current.id, "second");
    assert.deepEqual(reads.slice(5), ["/parts/second", "/quote-rules", "/parts/second/processes"]);
    assert.equal(f.replacements.length, 0);
    assert.equal(state.dirty, false);

    await state.selectPart("first");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(reads.slice(8), ["/parts/first", "/quote-rules", "/parts/first/processes"]);
    assert.equal(f.replacements.length, 1);
    assert.equal(route.query.part_id, "first");
  } finally {
    app.unmount();
  }
});

const number = (index) => `PM-${String(index).padStart(4, "0")}`;

async function fixture(configure = () => {}) {
  const permissions = [
    "mes:quotation:list",
    "mes:quotation:price",
    "mes:quotation:manage",
    "mes:quote:list",
    "mes:quote:manage",
    "mes:quote:analyze",
  ];
  const f = {
    messages: [],
    toasts: [],
    replacements: [],
    calls: [],
    cancel: false,
    route: reactive({
      path: "/mes/quotations",
      fullPath: "/mes/quotations?quote_id=quote&mode=engineering",
      query: { quote_id: "quote", mode: "engineering" },
    }),
    principal: reactive({ username: "工程测试", permissions }),
    cnc: {
      version_no: 1,
      quote: { id: "snapshot", version_no: 1, approved_by: null },
      job: { status_code: "completed" },
    },
    server: {
      id: "quote",
      quote_no: "BJ-TEST",
      version_no: 1,
      revision: 1,
      title: "询价",
      status_code: "pending",
      currency: "EUR",
      lines: [],
      events: [],
    },
  };
  f.server.lines = Array.from({ length: 120 }, (_, index) => ({
    id: `line-${index + 1}`,
    drawing_no: number(index + 1),
    drawing_revision: "A",
    description: "零件",
    quantity: 10,
    unit_name: "件",
    customer_material: "6082",
    quoted_material: "",
    weight_kg: null,
    unit_price: index === 3 ? null : 20 + index / 100,
    lead_days: null,
    surface_treatment: "",
    engineering_note: "",
    note: "",
    files: [],
    cnc_records: [
      {
        id: `record-${index + 1}`,
        part_id: `part-${index + 1}`,
        created_at: "2026-11-05T06:00:00Z",
        status_code: index === 7 ? "failed" : "completed",
        stage: index === 7 ? "解析失败" : "解析完成",
        is_stale: false,
      },
    ],
  }));
  configure(f);
  f.request = async (method, url, options = {}) => {
    f.calls.push({ method, url, data: clone(options.data ?? null) });
    let data;
    if (url.endsWith("/adoption-preview")) {
      data = {
        items: options.data.line_ids.map((line_id) => ({
          line_id,
          can_adopt: line_id !== "line-2" && !f.blockAll,
          cnc_quote_id: `snapshot-${line_id}`,
          quoted_material: "AL6082",
          cnc_unit_price: "80.00",
          cnc_currency: "CNY",
          suggested_unit_price:
            f.server.currency === "CNY"
              ? "80.00"
              : options.data.exchange_rate
                ? (80 / options.data.exchange_rate).toFixed(2)
                : null,
          price_message: "请填写汇率后自动回填",
          message:
            line_id === "line-2" || f.blockAll ? "核价依据已更新" : "可采用",
        })),
      };
    } else if (url.includes("/exchange-rate?")) {
      if (f.rateWait) await f.rateWait;
      if (!f.autoRate) throw new Error("参考汇率暂不可用，请人工填写");
      data = f.autoRate;
    } else if (url.includes("/manual-materials")) {
      data = [];
    } else if (url.endsWith("/manual-cost/batch-preview")) {
      data = options.data.map(() => ({unit_price:"12.80"}));
    } else if (url.endsWith("/engineering")) {
      if (f.failSave) throw Error("保存失败");
      if (options.data.manual_exchange_rate != null)
        f.server.manual_exchange_rate = options.data.manual_exchange_rate;
      for (const line of options.data.lines)
        Object.assign(
          f.server.lines.find((row) => row.id === line.id),
          line,
        );
      f.server.version_no++;
      f.server.status_code = "pricing";
      data = f.server;
    } else if (url.endsWith("/adopt-batch")) {
      assert.equal(options.data.version_no, f.server.version_no);
      const items = options.data.lines.map((line) => {
        const is_success = line.line_id !== "line-6";
        if (is_success)
          Object.assign(
            f.server.lines.find((row) => row.id === line.line_id),
            {
              quoted_material: "AL6082",
              adopted_cnc_quote_id: line.cnc_quote_id,
              unit_price: Number(
                (
                  80 /
                  (f.server.currency === "CNY" ? 1 : options.data.exchange_rate)
                ).toFixed(2),
              ),
            },
          );
        return {
          line_id: line.line_id,
          is_success,
          code: is_success ? 0 : 409,
          message: is_success ? "已采用核价" : "核价快照已变化，请重新确认",
        };
      });
      f.server.version_no++;
      data = { quotation: f.server, items };
    } else if (url.endsWith("/adopt")) {
      const line = f.server.lines.find((row) =>
        url.includes(`/lines/${row.id}/`),
      );
      line.adopted_cnc_quote_id = options.data.cnc_quote_id;
      f.server.version_no++;
      data = f.server;
    } else if (method === "post" && url.endsWith("/approve")) {
      for (const supplied of options.data.lines) {
        const line = f.server.lines.find((row) => row.id === supplied.id);
        const rate = supplied.first_review_rate ?? 1;
        const base = line.engineering_unit_price ?? line.unit_price;
        line.engineering_unit_price = base;
        line.first_review_rate = supplied.first_review_rate ?? null;
        line.final_review_rate = null;
        line.unit_price = Number((base * rate).toFixed(2));
        line.lead_days = supplied.lead_days;
        line.status_code = "final_review";
        for (const tier of line.quantity_tiers || []) {
          const tierBase = tier.engineering_unit_price ?? tier.unit_price;
          tier.engineering_unit_price = tierBase;
          tier.unit_price = Number((tierBase * rate).toFixed(2));
        }
      }
      f.server.version_no++;
      f.server.status_code = "final_review";
      data = f.server;
    } else if (method === "post" && url.endsWith("/actions/final_return_to_sales")) {
      assert.equal(options.data.version_no, f.server.version_no);
      f.server.version_no++;
      f.server.return_reason = options.data.note;
      f.server.status_code = "sales_adjustment";
      f.server.can_final_approve = false;
      data = f.server;
    } else if (method === "post" && url.endsWith("/submit-final-review")) {
      assert.equal(f.server.status_code, "sales_adjustment");
      assert.equal(options.data.version_no, f.server.version_no);
      f.server.version_no++;
      f.server.status_code = "final_review";
      f.server.can_submit_final_review = false;
      data = f.server;
    } else if (method === "post" && url.endsWith("/final-approve")) {
      assert.equal(f.server.status_code, "final_review");
      assert.equal(options.data.version_no, f.server.version_no);
      for (const supplied of options.data.lines) {
        const line = f.server.lines.find((row) => row.id === supplied.id);
        const rate =
          supplied.final_review_rate ?? line.first_review_rate ?? 1;
        const base = line.engineering_unit_price ?? line.unit_price;
        line.final_review_rate = supplied.final_review_rate ?? null;
        line.unit_price = Number((base * rate).toFixed(2));
        line.status_code = "quoted";
        for (const tier of line.quantity_tiers || []) {
          const tierBase = tier.engineering_unit_price ?? tier.unit_price;
          tier.unit_price = Number((tierBase * rate).toFixed(2));
        }
      }
      f.server.version_no++;
      f.server.status_code = "quoted";
      data = f.server;
    } else if (method === "post" && url.endsWith("/actions/void")) {
      assert.equal(options.data.version_no, f.server.version_no);
      f.server.version_no++;
      f.server.status_code = "voided";
      data = f.server;
    } else if (method === "delete" && url === `/api/mes/quotations/quote?version_no=${f.server.version_no}`) {
      data = { id: f.server.id };
    } else if (method === "get" && url.endsWith("/export-contact")) {
      data = { contact_name: "测试", contact_phone: "" };
    } else if (method === "get" && url.endsWith("/quote")) data = f.server;
    else throw Error(`unexpected request ${method} ${url}`);
    return { code: 0, data: clone(data) };
  };
  globalThis.__quotationFixture = f;
  globalThis.document = {
    body: {},
    visibilityState: "visible",
    addEventListener() {},
    removeEventListener() {},
  };
  const app = renderer.createApp(Page);
  const page = app.mount({ children: [] }).$.setupState;
  await flush();
  if (f.route.query.mode === "sales_adjustment" || f.route.query.mode === "final_review" || f.route.query.notice_open) {
    return {
      ...f,
      page,
      cleanup() {
        app.unmount();
        delete globalThis.document;
      },
    };
  }
  const wrapper = {
    render: () =>
      h(Panel, {
        quote: page.draft,
        editable: page.price,
        disabled: page.busy || page.importBusy,
        progressMessage: page.progressMessage,
        persist: page.persistForAdoption,
        onUpdate: (quote) => {
          page.draft = quote;
        },
        onBusy: (value) => {
          page.adoptionBusy = value;
        },
      }),
  };
  const panelApp = renderer.createApp(wrapper);
  const panelRoot = panelApp.mount({ children: [] });
  const panel = panelRoot.$.subTree.component.setupState;
  function selectionStub(state, field, idsOnly) {
    const selected = new Map();
    return {
      clearSelection() {
        selected.clear();
        state[field] = [];
      },
      toggleRowSelection(row, checked) {
        if (checked) selected.set(row.id, row);
        else selected.delete(row.id);
        state[field] = idsOnly ? [...selected.keys()] : [...selected.values()];
      },
    };
  }
  page.detailTable = selectionStub(page, "selected", false);
  panel.table = selectionStub(panel, "selectedIds", true);
  return {
    ...f,
    page,
    panel,
    cleanup() {
      panelApp.unmount();
      app.unmount();
      delete globalThis.document;
      delete globalThis.__quotationFixture;
    },
  };
}

test("engineering page can save a matching historical route independently from its prices", async () => {
  const reference = {
    quote_no: "BJ-HISTORY",
    revision: 1,
    quoted_at: "2026-10-01",
    currency: "EUR",
    unit_price: "12.80",
    quantity: "10",
    quoted_material: "AL6082",
    weight_kg: "0.5",
    drawing_revision: "A",
    is_compatible: true,
    unit_name: "件",
  };
  const f = await fixture((state) => {
    state.server.lines[0].historical_reference = reference;
    state.server.lines[3].historical_reference = reference;
    state.server.lines[3].historical_route = {
      quotation_line_id: "old-line", quote_no: "BJ-HISTORY", revision: 1,
      quoted_material: "AL6082", operation_names: ["下料", "加工"],
    };
  });
  const page = f.page;
  try {
    assert.equal(page.draft.lines[0].unit_price, 20);
    assert.equal(page.draft.lines[3].unit_price, 12.8);
    assert.match(page.draft.lines[3].engineering_note, /BJ-HISTORY/);
    assert.equal(f.server.lines[3].unit_price, null);
    assert.equal(page.draft.lines[3].historical_route_line_id, "old-line");
    page.draft.lines[3].unit_price = 13.2;
    await page.savePrice();
    const lines = f.calls.find(call => call.url.endsWith("/engineering")).data.lines;
    assert.equal(lines[3].historical_route_line_id, "old-line");
    assert.equal(lines[3].unit_price, 13.2);
    assert.equal(lines[0].historical_route_line_id, undefined);
  } finally {
    f.cleanup();
  }
});

test("real page searches and pages 120 goods without losing edits or full-form scope", async () => {
  const f = await fixture();
  try {
    const p = f.page;
    assert.equal(p.visibleLines.length, 20);
    p.lineKeyword = " pm-0096 ";
    await flush();
    assert.equal(p.visibleLines.length, 1);
    p.visibleLines[0].unit_price = 88.88;
    p.lineKeyword = "";
    await flush();
    p.linePage = 5;
    await flush();
    assert.equal(p.visibleLines[15].unit_price, 88.88);
    p.selectAllDetail();
    assert.equal(p.selected.length, 120);
    p.lineKeyword = "PM-009";
    await flush();
    p.selectAllDetail();
    assert.equal(p.selected.length, 10);
    assert.equal(p.draft.lines.length, 120);
    assert.equal(f.calls.length, 1);
  } finally {
    f.cleanup();
  }
});

test("real panel selects every matching page and keeps stable selected ids", async () => {
  const f = await fixture();
  try {
    const p = f.panel;
    p.keyword = "pm-00";
    await flush();
    assert.equal(p.filtered.length, 99);
    p.selectAll();
    await flush();
    assert.equal(p.selectedIds.length, 98);
    p.page = 2;
    await flush();
    assert.equal(p.visible[0].drawing_no, "PM-0021");
    assert.equal(p.selectedIds.length, 98);
    p.keyword = "PM-0096";
    await flush();
    p.selectAll();
    await flush();
    assert.deepEqual([...p.selectedIds], ["line-96"]);
    p.reset();
    await flush();
    p.selectAll();
    await flush();
    assert.equal(p.selectedIds.length, 119);
  } finally {
    f.cleanup();
  }
});

test("business search removes the selected goods and adding a row reveals the last page", async () => {
  const f = await fixture();
  try {
    const p = f.page;
    p.mode = "sales";
    p.draft.status_code = "draft";
    p.lineKeyword = "PM-0096";
    await flush();
    p.removeGoods(p.visibleLines[0]);
    await flush();
    assert.equal(p.draft.lines.length, 119);
    assert.equal(
      p.draft.lines.some((line) => line.id === "line-96"),
      false,
    );
    assert.equal(p.draft.lines[0].id, "line-1");
    p.removeGoods({ id: "unknown" });
    assert.equal(p.draft.lines.length, 119);
    await p.addGoods();
    await p.addGoods();
    await flush();
    assert.equal(p.lineKeyword, "");
    assert.equal(p.linePage, 7);
    assert.equal(p.visibleLines.at(-1).drawing_no, "");
    assert.notEqual(
      p.detailRowKey(p.draft.lines.at(-1)),
      p.detailRowKey(p.draft.lines.at(-2)),
    );
  } finally {
    f.cleanup();
  }
});

test("real batch adoption updates existing prices and preserves only failed selections", async () => {
  const f = await fixture();
  try {
    const p = f.panel;
    f.page.draft.lines[95].unit_price = 88.88;
    p.selectAll();
    await flush();
    await p.preview();
    await flush();
    assert.equal(p.dialog, true);
    assert.equal(p.reviewRows.length, 119);
    assert.equal(p.ready.length, 0);
    p.exchangeRate = 8;
    await p.preview(p.targetIds);
    await flush();
    assert.equal(p.ready.length, 118);
    assert.equal(
      p.reviewRows.find((row) => row.line_id === "line-2").message,
      "核价依据已更新",
    );
    await p.submit();
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/engineering")).length,
      0,
    );
    p.confirmed = true;
    await p.submit();
    await flush();
    assert.equal(p.submitted, true);
    assert.equal(p.successCount, 117);
    assert.equal(p.selectedIds.length, 2);
    assert.equal(p.dialog, true);
    assert.equal(
      p.reviewRows.filter((row) => row.state === "failed").length,
      1,
    );
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/engineering")).length,
      1,
    );
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/adopt-batch")).length,
      1,
    );
    assert.equal(
      f.calls.find((call) => call.url.endsWith("/engineering")).data.lines
        .length,
      120,
    );
    const body = f.calls.find((call) => call.url.endsWith("/adopt-batch")).data;
    assert.equal(body.lines.length, 118);
    assert.deepEqual(Object.keys(body.lines[0]).sort(), [
      "cnc_quote_id",
      "line_id",
    ]);
    assert.equal(f.page.draft.lines[95].unit_price, 10);
    assert.equal(
      f.page.draft.lines.filter((row) => row.adopted_cnc_quote_id).length,
      117,
    );
    await p.submit();
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/adopt-batch")).length,
      1,
    );
  } finally {
    f.cleanup();
  }
});

test("no eligible records means no engineering save or adoption write", async () => {
  const f = await fixture();
  try {
    globalThis.__quotationFixture.blockAll = true;
    f.panel.selectAll();
    await flush();
    await f.panel.preview();
    f.panel.confirmed = true;
    await f.panel.submit();
    assert.equal(f.panel.ready.length, 0);
    assert.equal(
      f.calls.filter(
        (call) =>
          call.url.endsWith("/engineering") ||
          call.url.endsWith("/adopt-batch"),
      ).length,
      0,
    );
  } finally {
    f.cleanup();
  }
});

test("individual adoption fills blank price and closes the dialog on success", async () => {
  const f = await fixture();
  try {
    const p = f.panel;
    await p.preview(["line-4"]);
    await flush();
    assert.equal(p.reviewRows.length, 1);
    assert.equal(p.ready.length, 0);
    assert.equal(p.needsRate, true);
    p.exchangeRate = 8;
    p.confirmed = true;
    await p.submit();
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/engineering")).length,
      0,
    );
    await p.preview(p.targetIds);
    await flush();
    assert.equal(p.ready.length, 1);
    assert.equal(p.ready[0].unit_price, 10);
    p.confirmed = true;
    await p.submit();
    await flush();
    assert.equal(f.page.draft.lines[3].unit_price, 10);
    assert.equal(f.page.draft.status_code, "pricing");
    assert.equal(p.submitted, true);
    assert.equal(p.dialog, false);
    assert.equal(p.exchangeRate, 8);
    assert.equal(
      Object.hasOwn(
        f.calls.find((call) => call.url.endsWith("/adopt-batch")).data.lines[0],
        "final_unit_price",
      ),
      false,
    );
  } finally {
    f.cleanup();
  }
});

test("same-currency AI price fills automatically without a rate or manual price", async () => {
  const f = await fixture();
  try {
    f.server.currency = f.page.draft.currency = "CNY";
    await flush();
    const p = f.panel;
    await p.preview(["line-4"]);
    await flush();
    assert.equal(p.needsRate, false);
    assert.equal(p.ready.length, 1);
    assert.equal(p.ready[0].unit_price, 80);
    p.confirmed = true;
    await p.submit();
    await flush();
    assert.equal(f.page.draft.lines[3].unit_price, 80);
  } finally {
    f.cleanup();
  }
});

test("one rate fills an entire batch of blank prices and invalidates stale previews", async () => {
  const f = await fixture();
  try {
    for (const row of f.page.draft.lines) row.unit_price = null;
    const p = f.panel;
    p.selectAll();
    await flush();
    await p.preview();
    await flush();
    assert.equal(p.ready.length, 0);
    assert.equal(p.needsRate, true);
    p.exchangeRate = 8;
    await p.preview(p.targetIds);
    await flush();
    assert.equal(p.ready.length, 118);
    p.exchangeRate = 10;
    p.confirmed = true;
    await p.submit();
    assert.equal(p.ready.length, 0);
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/engineering")).length,
      0,
    );
    p.exchangeRate = 8;
    p.confirmed = true;
    await p.submit();
    await flush();
    assert.equal(p.successCount, 117);
    assert.equal(p.selectedIds.length, 2);
    assert.equal(
      f.page.draft.lines.filter((row) => row.unit_price === 10).length,
      117,
    );
    const body = f.calls.find((call) => call.url.endsWith("/adopt-batch")).data;
    assert.equal(body.exchange_rate, 8);
    assert.equal(body.lines.length, 118);
    assert.equal(
      body.lines.every((row) => !Object.hasOwn(row, "final_unit_price")),
      true,
    );
  } finally {
    f.cleanup();
  }
});

test("default AI adoption replaces an existing 12.00 price rather than preserving it", async () => {
  const f = await fixture();
  try {
    f.page.draft.lines[0].unit_price = 12;
    const p = f.panel;
    await p.preview(["line-1"]);
    await flush();
    assert.equal(p.ready.length, 0);
    assert.equal(p.needsRate, true);
    p.exchangeRate = 8;
    await p.preview(p.targetIds);
    await flush();
    assert.equal(p.ready[0].original_unit_price, 12);
    assert.equal(p.ready[0].unit_price, 10);
    p.confirmed = true;
    await p.submit();
    await flush();
    const body = f.calls.find((call) => call.url.endsWith("/adopt-batch")).data;
    assert.deepEqual(Object.keys(body.lines[0]).sort(), [
      "cnc_quote_id",
      "line_id",
    ]);
    assert.equal(f.page.draft.lines[0].unit_price, 10);
    assert.equal(p.reviewRows[0].original_unit_price, 12);
  } finally {
    f.cleanup();
  }
});

test("engineer can manually adjust the customer price after adopting AI quote", async () => {
  const f = await fixture();
  try {
    const p = f.panel;
    await p.preview(["line-1"]);
    p.exchangeRate = 8;
    await p.preview(p.targetIds);
    p.confirmed = true;
    await p.submit();
    await flush();
    assert.equal(f.page.draft.lines[0].unit_price, 10);
    f.page.draft.lines[0].unit_price = 19.99;
    await f.page.savePrice(false);
    await flush();
    assert.equal(f.page.draft.lines[0].unit_price, 19.99);
    assert.equal(f.page.draft.status_code, "pricing");
  } finally {
    f.cleanup();
  }
});

const referenceRate = (rate = "8.00000000") => ({
  base: "EUR",
  quote: "CNY",
  rate,
  rate_date: "2026-11-05",
  provider: "Frankfurter / ECB",
  fetched_at: "2026-11-06T01:00:00Z",
  reference: "signed-public-reference",
});

test("reference rate fills the adoption preview automatically and travels with the confirmed value", async () => {
  const f = await fixture();
  try {
    globalThis.__quotationFixture.autoRate = referenceRate();
    const p = f.panel;
    await p.preview(["line-1", "line-4"]);
    assert.equal(p.exchangeRate, 8);
    assert.equal(p.rateReference.provider, "Frankfurter / ECB");
    assert.equal(p.rateReference.rate_date, "2026-11-05");
    assert.equal(p.ready.length, 2);
    assert.equal(p.ready[0].unit_price, 10);
    assert.equal(p.confirmed, false);
    p.confirmed = true;
    await p.submit();
    const body = f.calls.find((call) => call.url.endsWith("/adopt-batch")).data;
    assert.equal(body.exchange_rate, 8);
    assert.equal(body.exchange_rate_reference, "signed-public-reference");
    assert.equal(f.page.draft.lines[0].unit_price, 10);
    assert.equal(
      f.calls.filter((call) => call.url.includes("/exchange-rate?")).length,
      1,
    );
  } finally {
    f.cleanup();
  }
});

test("manual rate overrides a reference without a new lookup and requires a fresh preview", async () => {
  const f = await fixture();
  try {
    globalThis.__quotationFixture.autoRate = referenceRate();
    const p = f.panel;
    await p.preview(["line-1"]);
    p.exchangeRate = 10;
    p.confirmed = true;
    await p.submit();
    assert.equal(p.ready.length, 0);
    await p.preview(p.targetIds);
    assert.equal(p.ready[0].unit_price, 8);
    assert.equal(p.confirmed, false);
    assert.equal(
      f.calls.filter((call) => call.url.includes("/exchange-rate?")).length,
      1,
    );
    p.confirmed = true;
    await p.submit();
    assert.equal(
      f.calls.find((call) => call.url.endsWith("/adopt-batch")).data
        .exchange_rate,
      10,
    );
    assert.equal(f.page.draft.lines[0].unit_price, 8);
  } finally {
    f.cleanup();
  }
});

test("lookup failure leaves no invented rate and explicit retry can recover", async () => {
  const f = await fixture();
  try {
    const p = f.panel;
    await p.preview(["line-1"]);
    assert.equal(p.exchangeRate, null);
    assert.match(f.toasts.at(-1).message, /人工填写/);
    assert.equal(p.ready.length, 0);
    globalThis.__quotationFixture.autoRate = referenceRate();
    await p.preview(p.targetIds, true);
    assert.equal(p.exchangeRate, 8);
    assert.equal(f.toasts.length, 1);
    p.exchangeRate = 10;
    globalThis.__quotationFixture.autoRate = null;
    await p.preview(p.targetIds, true);
    assert.equal(p.exchangeRate, 10);
    assert.equal(p.ready[0].unit_price, 8);
    assert.match(f.toasts.at(-1).message, /人工填写/);
  } finally {
    f.cleanup();
  }
});

test("same currency does not query exchange rates", async () => {
  const f = await fixture();
  try {
    f.server.currency = f.page.draft.currency = "CNY";
    await flush();
    await f.panel.preview(["line-1"]);
    assert.equal(
      f.calls.filter((call) => call.url.includes("/exchange-rate?")).length,
      0,
    );
    assert.equal(f.panel.ready[0].unit_price, 80);
  } finally {
    f.cleanup();
  }
});

test("a late reference response cannot populate a different quotation currency", async () => {
  const f = await fixture();
  let release;
  try {
    const state = globalThis.__quotationFixture;
    state.autoRate = referenceRate();
    state.rateWait = new Promise((resolve) => {
      release = resolve;
    });
    const pending = f.panel.preview(["line-1"]);
    await flush();
    f.page.draft.currency = "USD";
    await flush();
    release();
    await pending;
    assert.equal(f.panel.exchangeRate, null);
    assert.equal(f.panel.rateReference, null);
    assert.equal(f.panel.dialog, false);
  } finally {
    release?.();
    f.cleanup();
  }
});

test("successful batch adoption closes the dialog after updating prices", async () => {
  const f = await fixture();
  try {
    f.server.currency = f.page.draft.currency = "CNY";
    await flush();
    const p = f.panel;
    await p.preview([
      "line-1",
      "line-3",
      "line-4",
      "line-5",
      "line-7",
      "line-9",
    ]);
    await flush();
    assert.equal(p.ready.length, 6);
    assert.equal(p.dialog, true);
    p.confirmed = true;
    await p.submit();
    await flush();
    assert.equal(p.successCount, 6);
    assert.equal(p.dialog, false);
    assert.equal(
      f.page.draft.lines.filter((row) => row.adopted_cnc_quote_id).length,
      6,
    );
    assert.match(f.messages.at(-1), /已采用 6 项/);
  } finally {
    f.cleanup();
  }
});

test("failed adoption keeps the dialog and error available for retry", async () => {
  const f = await fixture();
  try {
    f.server.currency = f.page.draft.currency = "CNY";
    await flush();
    const p = f.panel;
    await p.preview(["line-1"]);
    await flush();
    const state = globalThis.__quotationFixture,
      original = state.request;
    state.request = async (method, url, options) => {
      if (url.endsWith("/adopt-batch")) throw new Error("采用失败，请稍后重试");
      return original(method, url, options);
    };
    p.confirmed = true;
    await p.submit();
    await flush();
    assert.equal(p.dialog, true);
    assert.equal(p.submitted, false);
    assert.match(f.toasts.at(-1).message, /采用失败/);
    assert.equal(p.working, false);
  } finally {
    f.cleanup();
  }
});

test("deletes the selected draft only after confirmation", async () => {
  const f = await fixture(state => {
    state.route.query.mode = "view";
    state.server.status_code = "draft";
  });
  try {
    assert.equal(f.page.canDelete(f.page.draft), true);
    assert.equal(f.page.canDelete({ ...f.page.draft, status_code: "quoted" }), false);
    globalThis.__quotationFixture.cancel = true;
    await f.page.run(() => f.page.deleteQuote(f.page.draft));
    assert.equal(f.calls.filter(call => call.method === "delete").length, 0);
    globalThis.__quotationFixture.cancel = false;
    await f.page.run(() => f.page.deleteQuote(f.page.draft));
    const removal = f.calls.find(call => call.method === "delete");
    assert.equal(removal.url, "/api/mes/quotations/quote?version_no=1");
    assert.deepEqual(f.replacements, ["/mes/quotations"]);
    assert.match(f.toasts.at(-1).message, /已删除/);
  } finally {
    f.cleanup();
  }
});

test("voids an approved quotation without orders and displays its saved status", async () => {
  const f = await fixture(state => {
    state.route.query.mode = "view";
    state.server.status_code = "quoted";
    state.server.customer_order_count = 0;
    state.promptValue = "  客户取消询价  ";
  });
  try {
    const quote = f.page.draft;
    assert.equal(f.page.canVoid(quote), true);
    assert.equal(f.page.canVoid({ ...quote, customer_order_count: 1 }), false);
    assert.equal(f.page.canVoid({ ...quote, status_code: "draft" }), false);
    globalThis.__quotationFixture.cancel = true;
    await f.page.run(() => f.page.voidQuote(quote));
    assert.equal(f.calls.some(call => call.url.endsWith("/actions/void")), false);
    globalThis.__quotationFixture.cancel = false;
    await f.page.run(() => f.page.voidQuote(quote));
    const action = f.calls.find(call => call.url.endsWith("/actions/void"));
    assert.deepEqual(action.data, { version_no: 1, note: "客户取消询价" });
    assert.equal(f.page.draft.status_code, "voided");
    assert.equal(f.page.canVoid(f.page.draft), false);
  } finally {
    f.cleanup();
  }
});

test("approval validation displays a temporary viewport toast without setting the inline error", async () => {
  const f = await fixture(state => {
    state.principal.permissions = ["mes:quotation:list", "mes:quotation:approve"];
    state.route.query.mode = "review";
    state.server.status_code = "review";
    state.server.can_approve = true;
    state.server.lines.forEach(line => Object.assign(line, {
      unit_price: 20, engineering_unit_price: 20, quoted_material: "AL6082",
      lead_days: 14, status_code: "review",
    }));
    state.server.lines.at(-1).lead_days = null;
  });
  try {
    await f.page.run(() => f.page.action("approve"));
    const [toast] = f.toasts;
    assert.match(toast.message, /请填写最终交期/);
    assert.equal(toast.placement, "top");
    assert.equal(toast.appendTo, document.body);
    assert.equal(toast.duration, 5000);
    assert.equal(f.page.error, "");
    assert.equal(f.server.status_code, "review");
  } finally {
    f.cleanup();
  }
});

test("reviewer edits main and tier prices across pages, requires a reason and approves atomically", async () => {
  const f = await fixture((state) => {
    state.principal.permissions = [
      "mes:quotation:list",
      "mes:quotation:approve",
    ];
    state.route.query.mode = "review";
    state.server.status_code = "review";
    state.server.can_approve = true;
    state.server.lines.forEach((line) =>
      Object.assign(line, {
        unit_price: 20,
        engineering_unit_price: 20,
        quoted_material: "AL6082",
        lead_days: 14,
        status_code: "review",
      }),
    );
    state.server.lines[0].quantity_tiers = [
      {
        id: "tier-1",
        quantity: 100,
        unit_price: 10,
        engineering_unit_price: 10,
        calculation_note: "工程依据",
      },
    ];
  });
  try {
    assert.equal(f.page.review, true);
    assert.equal(f.page.price, false);
    f.page.draft.lines[0].first_review_rate = 1.25;
    f.page.refreshCustomerPrices(f.page.draft.lines[0], false);
    f.page.draft.lines[119].first_review_rate = 1.5;
    f.page.refreshCustomerPrices(f.page.draft.lines[119], false);
    assert.equal(f.page.reviewOriginal.lines[0].unit_price, 20);
    assert.equal(
      f.page.reviewOriginal.lines[0].quantity_tiers[0].unit_price,
      10,
    );
    assert.equal(f.page.reviewPriceChanged, true);
    await assert.rejects(() => f.page.action("approve"), /改价说明/);
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/approve")).length,
      0,
    );
    f.page.priceAdjustmentReason = "  客户定价调整  ";
    await f.page.action("approve");
    await flush();
    const payload = f.calls.find((call) => call.url.endsWith("/approve")).data;
    assert.equal(payload.price_adjustment_reason, "客户定价调整");
    assert.equal(payload.lines.length, 120);
    assert.equal(payload.lines[0].first_review_rate, 1.25);
    assert.equal(payload.lines[119].first_review_rate, 1.5);
    assert.equal(payload.lines[0].lead_days, 14);
    assert.equal(f.page.draft.lines[0].unit_price, 25);
    assert.equal(f.page.draft.lines[0].quantity_tiers[0].unit_price, 12.5);
    assert.equal(f.page.draft.status_code, "final_review");
    assert.equal(f.page.review, false);
    f.page.mode = "final_review";
    assert.equal(f.page.finalReview, false);
    f.principal.permissions = ["mes:quotation:list", "mes:quotation:final_approve"];
    f.page.mode = "review";
    assert.equal(f.page.finalReview, false);
    f.page.mode = "final_review";
    assert.equal(f.page.finalReview, true);
    const beforeFinalReview = clone(f.page.draft.lines);
    await f.page.action("final_approve");
    assert.equal(f.page.draft.status_code, "quoted");
    assert.equal(f.page.finalReview, false);
    assert.equal(f.page.draft.lines[0].unit_price, beforeFinalReview[0].unit_price);
    assert.equal(f.page.draft.lines[0].status_code, "quoted");
    assert.equal(
      f.calls.find((call) => call.url.endsWith("/final-approve")).data.lines[0]
        .final_review_rate,
      null,
    );
    assert.equal(
      f.server.lines[0].quantity_tiers[0].calculation_note,
      "工程依据",
    );
  } finally {
    f.cleanup();
  }
});


test("engineering can create an archive and pricing rule from a pending operation without losing quote edits", async () => {
  const route = reactive({ name: "MesQuoting", path: "/mes/quoting", query: {} });
  const calls = [];
  let current = {
    id: "part", org_id: "org", name: "盖板", version_no: 2, quantity: 4, specs: {},
    files: [], operations: [], analysis: { ai: { uncovered_requirements: ["内孔需珩磨"] } },
  };
  const workbench = reactive({
    parts: [], current: null,
    async refreshList() { this.parts = [current]; },
    $reset() { this.current = null; },
  });
  globalThis.__quotationFixture = {
    route, workbench, messages: [], replacements: [],
    principal: reactive({ permissions: ["mes:quote:list", "mes:quote:manage", "mes:archive:process:manage"] }),
    async getPartData(url, options) {
      if (url.endsWith("/processes")) return [];
      if (url.endsWith("/create-process-and-bind")) {
        const input = JSON.parse(options.body);
        calls.push(input);
        current = {
          ...current, quantity: input.part.quantity, version_no: 3,
          operations: [{ id: "bound-operation", process_id: "new-process", name: "珩磨", note: "内孔需珩磨" }],
          analysis: {
            ...current.analysis,
            process_review_bindings: { "requirement:0": { operation_id: "bound-operation", process_id: "new-process" } },
          },
        };
        return { part: clone(current), operation_id: "bound-operation" };
      }
      if (url === "/parts/part") return clone(current);
      return { version_no: 2 };
    },
  };
  const app = renderer.createApp(Workbench);
  const component = app.mount({ children: [] });
  try {
    await flush();
    const state = component.$.setupState;
    const target = { reviewKey: state.pendingProcesses[0].key, source: "内孔需珩磨" };
    state.openCreateProcess(target);
    assert.equal(state.createProcessOpen, false);
    globalThis.__quotationFixture.principal.permissions.push("mes:quote:rules");
    state.form.quantity = 5;
    state.openCreateProcess(target);
    assert.equal(state.createProcessOpen, true);
    await state.saveProcessBinding({
      record_no: "GY100", record_name: "珩磨", execution_kind_code: "machine",
      description: "", is_quality_required: false,
      pricing: { mode: "hourly", hourly_rate: 125, unit_hours: 0.2 },
    });
    assert.equal(calls.length, 1);
    assert.equal(calls[0].part.quantity, 5);
    assert.equal(calls[0].part.version_no, 2);
    assert.equal(calls[0].review_key, "requirement:0");
    assert.equal(calls[0].pricing.hourly_rate, 125);
    assert.equal(state.editingOperationId, "bound-operation");
    assert.equal(state.dirty, false);
    assert.equal(state.pendingProcesses.length, 0);
    state.form.operations.splice(0, 1);
    assert.equal(state.pendingProcesses.length, 1);
  } finally {
    app.unmount();
  }
});


test("提交复审后停留在详情页，点击复审退回通知直接恢复补充报价", async () => {
  const f = await fixture((state) => {
    state.onReplace = ({ query }) => {
      state.route.query = query;
      state.route.fullPath = "/mes/quotations?" + new URLSearchParams(query);
    };
    state.onReplace({ query: { quote_id: "quote", mode: "sales_adjustment" } });
    state.server.status_code = "sales_adjustment";
    state.server.can_submit_final_review = true;
  });
  try {
    assert.equal(f.page.salesAdjustment, true);
    await f.page.submitFinalReview();
    await flush();
    assert.equal(f.route.query.mode, "view");
    assert.equal(f.page.salesAdjustment, false);

    f.server.status_code = "sales_adjustment";
    f.server.can_submit_final_review = true;
    f.server.return_reason = "请调整折扣";
    f.server.version_no++;
    f.onReplace({ query: { quote_id: "quote", mode: "sales_adjustment" } });
    await flush();
    assert.equal(f.page.salesAdjustment, true);
    assert.equal(f.page.draft.return_reason, "请调整折扣");
    assert.equal(f.page.draft.version_no, f.server.version_no);
  } finally {
    f.cleanup();
  }
});


test("复审人退回业务后停留原页，再点复审通知加载新折扣并恢复复审", async () => {
  const review = { quote_id: "quote", mode: "final_review" };
  const f = await fixture((state) => {
    state.onReplace = ({ query }) => {
      const path = "/mes/quotations?" + new URLSearchParams(query);
      if (state.route.fullPath === path) return;
      state.route.query = query;
      state.route.fullPath = path;
    };
    state.onReplace({ query: review });
    state.principal.permissions.push("mes:quotation:final_approve");
    state.promptValue = "请调整折扣";
    state.server.status_code = "final_review";
    state.server.can_final_approve = true;
    state.server.adjustments = {
      discount: { quantity: 1, unit_price: "150.00", amount: "150.00" },
      additional_items: [],
    };
  });
  try {
    assert.equal(f.page.finalReview, true);
    await f.page.action("final_return_to_sales");
    await flush();
    assert.equal(f.page.draft.status_code, "sales_adjustment");
    assert.equal(f.page.finalReview, false);
    assert.equal(f.page.draft.adjustments.discount.unit_price, 150);
    f.server.version_no++;
    f.server.status_code = "final_review";
    f.server.return_reason = "";
    f.server.can_final_approve = true;
    f.server.adjustments.discount = { quantity: 1, unit_price: "160.00", amount: "160.00" };
    f.onReplace({ query: review });
    await flush();
    assert.equal(f.page.draft.adjustments.discount.unit_price, 160);
    assert.equal(f.page.draft.return_reason, "");
    assert.equal(f.page.draft.version_no, f.server.version_no);
    assert.equal(f.page.finalReview, true);
  } finally {
    f.cleanup();
  }
});


test("同一详情页点击复审通过通知，读取新版本并可直接打开导出窗口", async () => {
  const f = await fixture((state) => {
    state.principal.permissions.push("mes:quotation:export");
    state.route.query = { quote_id: "quote", mode: "view", notice_open: "1" };
    state.route.fullPath = "/mes/quotations?" + new URLSearchParams(state.route.query);
    state.server.status_code = "final_review";
    state.server.can_export = true;
  });
  try {
    const open = async (id) => {
      f.route.query.notice_open = id;
      f.route.fullPath = "/mes/quotations?" + new URLSearchParams(f.route.query);
      await flush();
    };
    f.server.status_code = "quoted";
    f.server.version_no++;
    await open("2");
    assert.equal(f.page.draft.status_code, "quoted");
    assert.equal(f.page.draft.version_no, f.server.version_no);
    assert.equal(f.page.canExport, true);
    await f.page.prepareExport();
    assert.equal(f.page.exportForm.filename, "BJ-TEST_R1.xlsx");
    f.server.can_export = false;
    await open("3");
    assert.equal(f.page.exportForm, undefined);
    assert.equal(f.page.canExport, false);
    assert.match(f.page.noticeHint, /导出权限/);
  } finally {
    f.cleanup();
  }
});

test("旧提醒根据最新状态和权限切换到当前可办理环节", async () => {
  const f = await fixture((state) => {
    state.principal.permissions.push("mes:quotation:approve", "mes:quotation:final_approve");
    state.route.query.notice_open = "1";
  });
  try {
    for (const [status, action, flags] of [
      ["draft", "sales", { can_manage: true }],
      ["pricing", "engineering", { can_price: true }],
      ["review", "review", { can_approve: true }],
      ["sales_adjustment", "sales_adjustment", { can_submit_final_review: true }],
      ["final_review", "final_review", { can_final_approve: true }],
      ["pricing", "view", { can_price: false }],
      ["voided", "view", {}],
    ]) {
      Object.assign(f.server, flags, { status_code: status });
      f.route.query.notice_open = String(++f.server.version_no);
      f.route.fullPath = "/mes/quotations?" + new URLSearchParams(f.route.query);
      await flush();
      assert.equal(f.page.mode, action);
      assert.equal(f.page.draft.version_no, f.server.version_no);
    }
  } finally {
    f.cleanup();
  }
});

test("merge preview separates the tooling row, keeps both notes and all attachments", async () => {
  const f = await fixture(state => {
    state.route.query.mode = "view";
    state.server.status_code = "draft";
  });
  try {
    const page = f.page;
    page.mode = "sales";
    page.feeChoices = [{ item_code: "tooling", item_name: "模具费" }];
    page.draft.lines = [100, 250, 1000, 1].map((quantity, i) => ({
      id: "item" + i, drawing_no: i ? "同上" + i : "04 005336 102 008",
      quantity, note: i === 3 ? "模具价格" : "砂型铸造",
      files: [{ attachment_id: "file" + i, kind: "pdf", name: i + ".pdf" }],
    }));
    page.selected = [...page.draft.lines];
    page.openMerge();
    assert.equal(page.mergePlan[3].mode, "fee");
    assert.equal(page.mergePreview.result.merged.note, "砂型铸造；模具价格");
    assert.equal(page.mergePreview.result.quantities.join(), "100,250,1000");
    page.setMergeMode(page.mergePlan[3], "files");
    assert.equal(page.mergePreview.result.merged.additional_items.length, 0);
    page.setMergeMode(page.mergePlan[3], "fee");
    assert.equal(page.draft.lines.length, 4);
    page.confirmMerge();
    assert.equal(page.draft.lines.length, 1);
    const merged = page.draft.lines[0];
    assert.equal(merged.note, "砂型铸造；模具价格");
    assert.equal(merged.additional_items[0].item_code, "tooling");
    assert.equal(merged.files.length, 4);
    assert.equal(page.selected.length, 0);
  } finally {
    f.cleanup();
  }
});

test("核价共用汇率，手填后确认换算，保留无来源价格，支持单独保存汇率", async () => {
  const f = await fixture();
  const state = globalThis.__quotationFixture;
  state.autoRate = {rate:"7.15",rate_date:"2026-12-23"};
  const lines = f.page.draft.lines.slice(0,3);
  const props = {lines,quoteId:"quote",currency:"EUR",disabled:false,persist:f.page.saveWorkstation};
  const app = renderer.createApp(Desk,props);
  const desk = app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines);
    await flush();
    assert.equal(desk.rate,7.15);
    desk.editRate(8);
    await desk.save("all");
    assert.equal(f.page.draft.manual_exchange_rate,8);
    desk.common = {material:"AL6061",form:{density:2.7,price_per_kg:20,minutes:6,hourly_rate:100}};
    desk.fill();
    for (const row of desk.rows)
      Object.assign(row.form,{length_mm:100,width_mm:50,height_mm:10});
    desk.rows[0].form.cny_price_per_kg = 28;
    desk.rows[1].form.cny_price_per_kg = 24;
    state.cancel = true;
    await desk.reprice();
    assert.equal(desk.current.form.price_per_kg,20);
    state.cancel = false;
    await desk.reprice();
    assert.deepEqual(desk.rows.map(r=>r.form.price_per_kg),[3.5,3,20]);
    await desk.save("all");
    assert.equal(f.server.lines[0].manual_cost.cny_price_per_kg,28);
    const again = renderer.createApp(Desk,{...props,savedRate:f.page.draft.manual_exchange_rate});
    const reopened = again.mount({children:[]}).$.setupState;
    try {
      reopened.open(f.page.draft.lines.slice(0,3));
      await flush();
      assert.equal(reopened.rate,8);
      assert.equal(f.calls.filter(c=>c.url.includes("/exchange-rate?")).length,1);
      state.autoRate = null;
      await reopened.fetchRate();
      assert.equal(reopened.rate,8);
    } finally { again.unmount(); }
  } finally { app.unmount(); f.cleanup(); }
});

test("工作台保存成功才前进，保留未完成行和其他报价，连续保存使用最新版本", async () => {
  const f = await fixture();
  const lines = f.page.draft.lines.slice(0, 3);
  f.page.draft.lines[10].engineering_note = "原有编辑";
  const app = renderer.createApp(Desk, {
    lines, quoteId:"quote", currency:"EUR", disabled:false, persist:f.page.saveWorkstation,
  });
  const desk = app.mount({ children: [] }).$.setupState;
  try {
    desk.open(lines);
    await flush();
    assert.equal(desk.loadingLibrary, false);
    desk.common = {material:"AL6061",form:{density:2.7,price_per_kg:20,minutes:6,hourly_rate:100}};
    desk.fill();
    Object.assign(desk.current.form,{length_mm:100,width_mm:50,height_mm:10});
    desk.current.line.weight_kg = 0.1;
    desk.rows[1].line.weight_kg = 0.2;
    globalThis.__quotationFixture.failSave = true;
    await desk.save("next");
    assert.equal(desk.index,0);
    assert.equal(desk.current.form.minutes,6);
    assert.equal(f.page.draft.lines[0].quoted_material,"");
    globalThis.__quotationFixture.failSave = false;
    await desk.save("next");
    assert.equal(desk.index,1);
    assert.equal(desk.current.line.weight_kg,0.2);
    assert.equal(f.server.lines[0].unit_price,12.8);
    assert.equal(f.server.lines[10].engineering_note,"原有编辑");
    assert.equal(f.server.lines[1].weight_kg,null);
    desk.copyLast();
    await desk.save("all");
    assert.equal(f.server.lines[1].weight_kg,0.2);
    assert.equal(f.server.lines[2].quoted_material,"");
    assert.equal(desk.dirty[2],true);
    assert.equal(desk.completed,2);
    assert.equal(f.calls.filter(c=>c.url.endsWith("/engineering")).at(-1).data.version_no,2);
    desk.pending = true;
    await flush();
    assert.equal(desk.index, 2);
    assert.equal(desk.targets.length, 1);
    desk.current.line.additional_items = [
      {item_code:"tool",item_name_snapshot:"模具费",is_requested:true,engineering_amount:null},
    ];
    desk.current.line.weight_kg = 0.4;
    desk.copyLast();
    await desk.save("next");
    assert.match(f.messages.at(-1), /模具费/);
    assert.equal(f.server.lines[2].quoted_material, "");
    globalThis.__quotationFixture.cancel = true;
    desk.close();
    await flush();
    assert.equal(desk.visible, true);
    assert.equal(desk.current.line.weight_kg, 0.4);
  } finally {
    app.unmount();
    f.cleanup();
  }
});
