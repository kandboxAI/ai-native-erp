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
    contents: `export {default as Viewer} from "./ManualCostDialog.vue";export {tierAmount, commonCosts, unitCost} from "./manualCost";export {displayValue} from "./sheetValue";export * as costSheet from "./costSheet";export * as stock from "./stockPrice";export {default as PartRows} from ${JSON.stringify(path.join(directory, "MaterialRows.vue"))};export {default as CostGrid} from ${JSON.stringify(path.join(directory, "ProcessCostGrid.vue"))};export {default as DrawingWindow} from ${JSON.stringify(path.join(directory, "CostDrawingWindow.vue"))};export {default as Desk} from ${JSON.stringify(path.join(directory, "BatchManualCost.vue"))};export {default as Page} from ${JSON.stringify(path.join(directory, "QuotationPage.vue"))};export {default as Panel} from ${JSON.stringify(path.join(directory, "CncAdoptionPanel.vue"))};export {default as Workbench} from ${JSON.stringify(path.join(directory, "../quoting/index.vue"))};`,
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
          "@/utils/http": `export const http={request:(...args)=>globalThis.__quotationFixture.request(...args)};export const getHttpErrorMessage=(e,fallback)=>e.message||fallback;`,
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
            !/\/(QuotationPage|ManualCostDialog|BatchManualCost|ProcessCostGrid|MaterialRows|CostDrawingWindow|CostDrawingPreview|CncAdoptionPanel|quoting\/index)\.vue$/.test(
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
const { Desk, Page, Panel, Workbench, DrawingWindow, CostGrid } = module.exports;

test("单项和连续报价按当前档汇总主料、组件、附加材料及分摊，切换档位不改草稿", () => {
  const { displayValue, commonCosts } = module.exports;
  for (const kind of ["length_mm", "width_mm", "height_mm", "diameter_mm", "area"])
    assert.equal(displayValue(145.632, kind), "146");
  for (const continuous of [false, true]) {
    const rows = reactive([10, 20].map(quantity => ({ quantity, costs: { cnc3: 400 } })));
    const line = { id: "A", drawing_no: "A", engineering_note: "保留备注" };
    const form = { shape: "block", length_mm: 100, width_mm: 100, height_mm: 100, density: 1, price_per_kg: 30 };
    const materials = [{ usage: 2, unit_price: 5, tier_prices: [{ quantity: 20, unit_price: 3 }] }];
    const components = [{ parameters: { ...form, price_per_kg: 5 }, usage: 2, rows: [{ quantity: 10, costs: { cnc3: 20 } }] }];
    const draft = { line, form, materials, components, breakdown: rows, tooling: 600 };
    const snapshot = JSON.stringify(draft);
    const app = renderer.createApp(CostGrid, {
      rows, line, form, tooling: 600, common: commonCosts(form, materials, components),
      currentDraft: draft, drafts: continuous ? [draft] : undefined, currency: "CNY", unit: "件",
    });
    const grid = app.mount({ children: [] }).$.setupState;
    try {
      assert.deepEqual(grid.summary, { quantity: 10, material: "50.00", processing: "500.00", price: "550.00", total: "5500.00" });
      grid.selection = { id: "A", tier: 1 };
      assert.deepEqual(grid.summary, { quantity: 20, material: "46.00", processing: "470.00", price: "516.00", total: "10320.00" });
      assert.equal(JSON.stringify(draft), snapshot);
      rows[1].costs.cnc3 = 400.01;
      assert.equal(grid.summary.total, "10320.20");
    } finally { app.unmount(); }
  }
});

test("历史直接报价仅展示已存价格，不倒推缺失的成本", () => {
  const rows = [{ quantity: 10, costs: {} }];
  const line = { id: "B", unit_price: 99.98 };
  const app = renderer.createApp(CostGrid, {
    rows, line, form: {}, readonly: true, drafts: [{ line, breakdown: rows }],
    currency: "EUR", unit: "件",
  });
  const grid = app.mount({ children: [] }).$.setupState;
  try {
    assert.deepEqual(grid.summary, { quantity: 10, material: "—", processing: "—", price: "99.98", total: "999.80" });
  } finally { app.unmount(); }
});

test("工序费用保留有效小数，表面处理各档自动计费、手填零和清空恢复", () => {
  const { commonCosts, unitCost, displayValue, costSheet } = module.exports;
  const fee = value => displayValue(value, "fee");
  assert.deepEqual([240, "2.50", 0.01, 0, null].map(fee), ["240", "2.5", "0.01", "0", ""]);
  const form = { surface_area_mm2: 144680.879003, surface_rate_per_m2: 2 };
  const common = commonCosts(form);
  const draft = { form, breakdown: [100, 250, 1000].map(quantity => ({ quantity, costs: { cnc3: 10 } })) };
  const line = { draft, tier: 1 };
  const prices = () => draft.breakdown.map(row => unitCost(row, undefined, common));
  assert.equal(fee(common.surface), "0.29");
  assert.deepEqual(prices(), [10.29, 10.29, 10.29]);
  costSheet.writeCell(line, "surface", 2.5);
  assert.deepEqual(prices(), [10.29, 12.5, 10.29]);
  costSheet.writeCell(line, "surface", 0);
  assert.deepEqual(prices(), [10.29, 10, 10.29]);
  costSheet.writeCell(line, "surface", undefined);
  assert.deepEqual(prices(), [10.29, 10.29, 10.29]);
});
module.exports.Viewer.render = module.exports.PartRows.render = CostGrid.render = DrawingWindow.render = Desk.render = Page.render = Panel.render = Workbench.render = () => null;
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
    } else if (url.includes("/manual-history/")) {
      data = f.manualHistory ?? null;
    } else if (url.includes("/manual-materials")) {
      data = f.manualSettings ?? [];
    } else if (url.endsWith("/manual-cost/batch-preview")) {
      data = options.data.map(cost => ({unit_price: cost.mode === "process"
        ? (Object.values(cost.rows[0].costs).reduce((a,b) => a+b, 0) + (cost.tooling_amount || 0) / cost.rows[0].quantity).toFixed(2) : "12.80"}));
    } else if (url.endsWith("/engineering")) {
      if (f.failSave) throw Error("保存失败");
      if (options.data.manual_exchange_rate != null)
        f.server.manual_exchange_rate = options.data.manual_exchange_rate;
      for (const line of options.data.lines) {
        const saved = f.server.lines.find((row) => row.id === line.id);
        const tiers = line.quantity_tiers.map(t => ({
          ...saved.quantity_tiers?.find(existing => existing.id === t.id), ...t,
        }));
        Object.assign(saved, line, {quantity_tiers: tiers});
      }
      f.server.version_no++;
      f.server.status_code = "pricing";
      data = options.data.is_workstation_save ? {
        ...f.server, lines: f.server.lines.filter(line => options.data.lines.some(change => change.id === line.id)),
      } : f.server;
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
    } else if (method === "post" && url.endsWith("/quote/drawing-review/retry")) {
      data = { lines: [{ id: options.data.line_id, recognition: { id: "retry", status_code: "queued" } }] };
    } else if (method === "post" && url.endsWith("/quote/submit")) {
      assert.equal(options.data.version_no, f.server.version_no);
      f.server.status_code = "pending";
      data = f.server;
    } else if (method === "put" && url.endsWith("/quote") && f.server.status_code === "draft") {
      if (f.saveWait) await f.saveWait;
      f.server.version_no++;
      f.server.lines[0].files = options.data.lines[0].files;
      const item = options.data.lines[0];
      f.server.lines[0].customer_material = item.customer_material;
      if (item.confirm_recognition_id) f.server.lines[0].recognition.reviewed_at = "2026-12-30T09:00:00Z";
      data = f.server;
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

test("匹配主图后自动排队，提交只等草稿版本写入，不等识别", async () => {
  let release;
  const f = await fixture(state => {
    state.saveWait = new Promise(resolve => { release = resolve; });
    state.server.status_code = "draft";
    state.server.customer_id = "customer";
    state.server.lines.length = 1;
  });
  try {
    const p = f.page;
    p.mode = "sales";
    p.draft.lines[0].files = [{ attachment_id: "file", kind: "pdf", name: "P1.pdf", role_key: "drawing" }];
    f.server.lines[0].recognition = { id: "task", status_code: "running" };
    await flush();
    await new Promise(resolve => setTimeout(resolve, 750));
    assert.equal(f.calls.at(-1).data.review_drawings, true);
    const submitting = p.run(() => p.action("submit"));
    release();
    await submitting;
    assert.equal(f.calls.filter(c => c.method === "put").length, 1);
    assert.equal(f.calls.find(c => c.url.endsWith("/submit")).data.version_no, 2);
  } finally {
    release();
    f.cleanup();
  }
});

test("上传后立即提交、识别失败或发现差异均可返回核对或继续提交", async () => {
  for (const status of ["new", "failed", "completed"]) {
    const f = await fixture(state => {
      state.server.status_code = "draft";
      state.server.customer_id = "customer";
      state.server.lines.length = 1;
      if (status !== "new") Object.assign(state.server.lines[0], {
        files: [{ attachment_id: "file", kind: "pdf", name: "P1.pdf", role_key: "drawing" }],
        recognition: { id: "task", status_code: status, quick_data: { material: "6061" } },
      });
    });
    try {
      const p = f.page;
      p.mode = "sales";
      if (status === "new") p.draft.lines[0].files = [{ attachment_id: "file", kind: "pdf", name: "P1.pdf", role_key: "drawing" }];
      globalThis.__quotationFixture.cancel = true;
      await p.run(() => p.action("submit"));
      assert.ok(!f.calls.some(c => c.url.endsWith("/submit")));
      globalThis.__quotationFixture.cancel = false;
      await p.run(() => p.action("submit"));
      assert.equal(f.calls.find(c => c.url.endsWith("/submit")).data.lines[0].customer_material, "6082");
      assert.equal(p.showDrawingReview, false);
      assert.ok(!f.calls.some(c => c.method === "put"));
    } finally {
      f.cleanup();
    }
  }
});

test("图纸审核进度按整单主文件统计，跨页、筛选、重试和换图时保持准确", async () => {
  const f = await fixture(state => {
    state.server.status_code = "draft";
    const statuses = ["completed", "running", "queued", "failed", "cancelled"];
    statuses.forEach((status, i) => {
      const line = state.server.lines[i * 21];
      line.files = [{ attachment_id: line.id, kind: "pdf", role_key: "drawing" }];
      line.recognition = { id: line.id, status_code: status, quick_data: { material: "6061" } };
    });
    state.server.lines[1].files = [{ attachment_id: "extra", kind: "other", role_key: "extra" }];
  });
  try {
    const p = f.page;
    p.mode = "sales";
    p.lineKeyword = "不存在的图号";
    assert.equal(p.visibleLines.length, 0);
    assert.deepEqual(p.reviewProgress, { total: 5, completed: 1, running: 1, queued: 1,
      failed: 2, check: 1, waiting: 0, percent: 20 });
    await p.retryDrawing(p.draft.lines[63]);
    assert.equal(p.reviewProgress.queued, 2);
    assert.equal(p.reviewProgress.failed, 1);
    for (const line of p.draft.lines.filter(l => l.recognition)) {
      line.recognition = { id: line.id, status_code: "completed", quick_data: { material: "6082" } };
    }
    assert.equal(p.reviewProgress.percent, 100);
    assert.equal(p.reviewProgress.check, 0);
    p.draft.lines[0].files[0].attachment_id = "replacement";
    assert.equal(p.reviewProgress.waiting, 1);
    assert.equal(p.reviewProgress.percent, 80);
    p.draft.status_code = "pending";
    assert.equal(p.reviewProgress, undefined);
  } finally {
    f.cleanup();
  }
});

test("已完成但无有效参数的货品不提供手动补识别", async () => {
  const f = await fixture(state => {
    state.server.status_code = "draft";
    state.server.customer_id = "customer";
    Object.assign(state.server.lines[0], {
      files: [{ attachment_id: "drawing", kind: "pdf", role_key: "drawing" }],
      recognition: { id: "empty", status_code: "completed", quick_data: {} },
    });
  });
  try {
    const p = f.page;
    p.mode = "sales";
    const first = p.draft.lines[0];
    assert.equal(p.drawingStatus(first).label, "无可用参数");
    assert.equal(p.canRetryDrawing(first), false);
    await p.run(() => p.retryDrawing(first));
    assert.ok(!f.calls.some(c => c.url.endsWith("/drawing-review/retry")));
    assert.equal(first.recognition.status_code, "completed");
  } finally {
    f.cleanup();
  }
});

test("草稿单行重试保留未保存输入，其他货品不重新识别", async () => {
  const f = await fixture(state => {
    state.server.status_code = "draft";
    state.server.customer_id = "customer";
    state.server.lines.length = 2;
    for (const line of state.server.lines) Object.assign(line, {
      files: [{ attachment_id: line.id, kind: "pdf", name: "P1.pdf", role_key: "drawing" }],
      recognition: { id: line.id + "-failed", status_code: "failed" },
    });
  });
  try {
    const p = f.page;
    p.mode = "sales";
    const [first, second] = p.draft.lines;
    first.customer_material = "6061";
    assert.equal(p.canRetryDrawing(first), true);
    await p.run(() => p.retryDrawing(first));
    assert.deepEqual(f.calls.at(-1).data, { version_no: 1, line_id: first.id, recognition_id: first.id + "-failed" });
    assert.equal(first.customer_material, "6061");
    assert.equal(first.recognition.status_code, "queued");
    assert.equal(p.canRetryDrawing(first), false);
    assert.equal(second.recognition.status_code, "failed");
    assert.equal(p.canRetryDrawing(second), true);
    second.files[0].attachment_id = "replacement";
    assert.equal(p.canRetryDrawing(second), false);
    assert.ok(!f.calls.some(c => c.method === "put"));
  } finally {
    f.cleanup();
  }
});

test("业务员仅凭询价管理权限审核草稿，确认前不自动覆盖客户要求", async () => {
  const f = await fixture(state => {
    state.principal.permissions = ["mes:quotation:list", "mes:quotation:manage"];
    state.server.customer_id = "customer";
    state.server.status_code = "draft";
    state.server.lines.length = 1;
    Object.assign(state.server.lines[0], {
      files: [{ attachment_id: "file", kind: "pdf", name: "P1.pdf", role_key: "drawing" }],
      recognition: { id: "task", status_code: "completed", quick_data: { material: "6061" } },
    });
  });
  try {
    const p = f.page;
    p.mode = "sales";
    assert.equal(p.price, false);
    assert.equal(p.showDrawingReview, true);
    assert.equal(p.canRetryDrawing(p.draft.lines[0]), false);
    p.onlyDrawingIssues = true;
    assert.equal(p.visibleLines.length, 1);
    p.reviewRow = p.visibleLines[0];
    assert.equal(p.reviewRow.customer_material, "6082");
    assert.equal(p.drawingStatus(p.reviewRow).label, "1 项差异");
    await p.confirmDrawing({ customer_material: "6061" });
    assert.equal(f.calls.at(-1).data.lines[0].confirm_recognition_id, "task");
    assert.equal(p.draft.lines[0].customer_material, "6061");
    assert.equal(p.visibleLines.length, 0);
    assert.equal(p.drawingStatus(p.draft.lines[0]).confirmed, true);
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
    desk.common = {material:"AL6061",form:{density:2.7,price_per_kg:20}};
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
    assert.equal(f.server.lines[0].manual_cost.parameters.cny_price_per_kg,28);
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
    desk.rows[2].form.length_mm = 80; // 仅录入长、未完成算料，批量保存应跳过
    globalThis.__quotationFixture.failSave = true;
    await desk.save("next");
    assert.equal(desk.index,0);
    assert.equal(desk.current.form.minutes,undefined);
    assert.equal(f.page.draft.lines[0].quoted_material,"");
    globalThis.__quotationFixture.failSave = false;
    await desk.save("next");
    assert.equal(desk.index,1);
    assert.equal(desk.current.line.weight_kg,0.2);
    assert.equal(f.server.lines[0].unit_price,2.7);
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


test("分档工序核价重开后保留开模总额，各档分别分摊", async () => {
  const f = await fixture();
  const lines = f.page.draft.lines.slice(0,1);
  Object.assign(lines[0], { quantity: 100, quantity_tiers: [
    {id:"t1",quantity:250}, {id:"t2",quantity:1000}
  ], additional_items:[{item_code:"tooling",is_requested:true,engineering_amount:10000}] });
  f.server.lines[0].quantity = 100;
  f.server.lines[0].quantity_tiers = lines[0].quantity_tiers.map(t => ({...t}));
  const app = renderer.createApp(Desk, {
    lines, quoteId:"quote", currency:"EUR", disabled:false, persist:f.page.saveWorkstation,
  });
  const desk = app.mount({ children: [] }).$.setupState;
  try {
    desk.open(lines);
    desk.current.material = "铸铝";
    desk.current.line.weight_kg = 0.2;
    desk.current.breakdown.forEach((r,i) => {
      r.costs.casting = [200,150,100][i];
      r.costs.surface = 2;
    });
    await desk.save("next");
    const saved = f.server.lines[0];
    assert.equal(saved.unit_price, 302);
    assert.equal(saved.manual_cost.tooling_amount, 10000);
    assert.deepEqual(saved.quantity_tiers.map(t => t.unit_price), [192,112]);
    assert.equal(saved.fees[0].amount, 10000);
    assert.equal(desk.current.tooling, 10000);
    assert.equal(desk.current.breakdown[1].costs.casting, 150);
    assert.equal(desk.dirty[0], false);
    desk.open([{ ...desk.current.line, tooling_in_unit_price: true }]);
    assert.deepEqual(desk.current.line.quantity_tiers.map(t => t.unit_price), [192, 112]);
    assert.equal(desk.current.breakdown[1].costs.casting, 150);
  } finally {
    app.unmount();
    f.cleanup();
  }
});

test("历史铸造备注不限制费用录入，旧毛坯和分档快照均可打开", async () => {
  const f = await fixture(({ server }) => {
    Object.assign(server.lines[0], {
      drawing_no: "04 005336 102 008", description: "Deckel", note: "砂型铸造；模具价格",
      quantity: 100, quantity_tiers: [{ quantity: 250 }, { quantity: 1000 }], unit_price: null,
      historical_reference: {
        quote_no: "BJ-HISTORY", revision: 1, drawing_revision: "A", is_compatible: true,
        quantity: "100", currency: "EUR", unit_price: "109.80", quoted_material: "AL6061-T6板", weight_kg: "2",
      },
    });
    Object.assign(server.lines[1], { note: "砂型铸造", manual_cost: { shape: "block" } });
    Object.assign(server.lines[2], { note: "砂型铸造", manual_cost: { mode: "process", rows: [] } });
  });
  const lines = f.page.draft.lines.slice(0, 3);
  const app = renderer.createApp(Desk, {
    lines, quoteId: "quote", currency: "EUR", disabled: false, persist: f.page.saveWorkstation,
  });
  const desk = app.mount({ children: [] }).$.setupState;
  try {
    assert.equal(lines[0].unit_price, 109.8);
    assert.match(lines[0].engineering_note, /BJ-HISTORY/);
    desk.open(lines);
    assert.deepEqual(desk.current.breakdown.map(row => row.quantity), [100, 250, 1000]);
    assert.equal(desk.current.breakdown[0].costs.casting, undefined);
    assert.equal(desk.dirty[0], false);
    desk.current.breakdown.forEach(r => { r.costs.surface = 6; });
    assert.equal(desk.result.unit_price, "6.00");
    assert.ok(desk.inputs);
    desk.open(lines, lines[1].id);
    assert.equal(desk.current.form.shape, "block");
    desk.open(lines, lines[2].id);
    assert.equal(desk.current.form.shape, "block");
    desk.open(lines, lines[0].id);
    assert.equal(lines[0].unit_price, 109.8);
  } finally {
    app.unmount();
    f.cleanup();
  }
});

test("铸造件可不填毛坯和净重，按档保存，只更新当前货品且不再请求试算", async () => {
  const f = await fixture();
  const lines = f.page.draft.lines.slice(0, 2);
  Object.assign(lines[0], { note: "砂型铸造", quantity: 100, unit_price: null, quantity_tiers: [
    { id: "q2", quantity: 250 }, { id: "q3", quantity: 1000 },
  ] });
  Object.assign(f.server.lines[0], { note: "砂型铸造", quantity: 100, quantity_tiers: lines[0].quantity_tiers });
  const app = renderer.createApp(Desk, {
    lines, quoteId: "quote", currency: "CNY", disabled: false, persist: f.page.saveWorkstation,
  });
  const desk = app.mount({ children: [] }).$.setupState;
  try {
    desk.open(lines);
    desk.current.material = "铸铝";
    desk.updateTooling(10000);
    desk.current.breakdown[0].costs.finishing = 5;
    assert.equal(desk.inputs, undefined);
    desk.current.breakdown.forEach((row, index) => {
      row.costs.casting = [200, 150, 100][index];
      row.costs.surface = 2;
    });
    desk.current.breakdown[1].tooling_amount = 5000;
    desk.current.breakdown[2].tooling_amount = 0;
    assert.equal(desk.result.unit_price, "307.00");
    await desk.save("next");
    assert.equal(desk.index, 1);
    assert.equal(f.page.draft.lines.length, 120);
    const payload = f.calls.find(call => call.url.endsWith("/engineering")).data;
    assert.equal(payload.lines.length, 1);
    assert.equal(payload.lines[0].manual_cost.mode, "process");
    assert.equal(payload.lines[0].weight_kg, null);
    assert.deepEqual(payload.lines[0].quantity_tiers.map(t => t.unit_price), [172, 102]);
    assert.equal(f.calls.some(c => c.url.includes("manual-cost/")), false);
    assert.equal(desk.rows[0].breakdown[2].tooling_amount, 0);
  } finally {
    app.unmount();
    f.cleanup();
  }
});

test("核价副屏按货品连续展示主图、补充图和多页 PDF，滚回时复用页码", async () => {
  const paths = [];
  globalThis.__quotationFixture = {
    principal: { userId: "U" },
    request: async (_, path) => {
      paths.push(path);
      return { code: 0, data: { pages: [{ number: 1 }, { number: 2 }] } };
    },
  };
  const line = reactive({ id: "L", files: [
    { kind: "pdf", name: "B.pdf", attachment_id: "b" },
    { kind: "model", name: "A.stp" },
    { kind: "pdf", name: "A.pdf", role_key: "drawing", attachment_id: "a" },
    { kind: "other", name: "C.PNG", attachment_id: "c" },
  ] });
  const app = renderer.createApp(DrawingWindow, { line, quoteId: "Q" });
  const state = app.mount({ children: [] }).$.setupState;
  let preview;
  try {
    assert.deepEqual(state.drawings.map(f => f.name), ["A.pdf", "B.pdf", "C.PNG"]);
    const component = state.CostDrawingPreview;
    component.render = () => null;
    preview = renderer.createApp(component, { file: state.drawings[0], index: 0, lineId: "L", quoteId: "Q" });
    const view = preview.mount({ children: [] }).$.setupState;
    assert.equal(paths.length, 0);
    view.visibility(0, true);
    await flush();
    assert.deepEqual(view.pages.map(p => p.number), [1, 2]);
    view.visibility(0, false);
    view.visibility(1, true);
    view.visibility(0, true);
    assert.deepEqual(paths, ["/api/mes/quotations/Q/lines/L/files/a/preview"]);
  } finally {
    preview?.unmount();
    app.unmount();
    delete globalThis.__quotationFixture;
  }
});

test("核价图纸窗口按需打开、复用，跟随货品并在离开工作台时关闭", async () => {
  const props = reactive({ quoteId: "Q", line: { drawing_no: "A" } });
  const messages = [];
  globalThis.__quotationFixture = { messages };
  const windows = [];
  let blocked = true;
  globalThis.window = Object.assign(new EventTarget(), {
    open() {
      if (blocked) return null;
      const popup = Object.assign(new EventTarget(), {
        focus() {},
        close() { this.closed = true; },
      });
      const doc = Object.assign(new EventTarget(), {
        defaultView: popup,
        documentElement: {},
        body: { style: {}, appendChild: node => node },
        createElement: () => ({ ownerDocument: doc }),
      });
      popup.document = doc;
      windows.push(popup);
      return popup;
    },
  });
  globalThis.document = { documentElement: {}, querySelectorAll: () => [] };
  const app = renderer.createApp({ render: () => h(DrawingWindow, { ...props, ref: "viewer" }) });
  try {
    const vm = app.mount({ children: [] });
    const viewer = vm.$refs.viewer;
    assert.equal(windows.length, 0);
    viewer.open();
    assert.match(messages[0], /被拦截/);
    blocked = false;
    viewer.open();
    await flush();
    assert.match(windows[0].document.title, /^A /);
    props.line = { drawing_no: "B" };
    await flush();
    viewer.open();
    assert.equal(windows.length, 1);
    assert.match(windows[0].document.title, /^B /);
    windows[0].dispatchEvent(new Event("pagehide"));
    viewer.open();
    assert.equal(windows.length, 2);
    props.quoteId = "Q2";
    await flush();
    assert.equal(windows[1].closed, true);
    viewer.open();
  } finally {
    app.unmount();
    delete globalThis.document;
    delete globalThis.window;
    delete globalThis.__quotationFixture;
  }
  assert.equal(windows[2].closed, true);
});

test("客户核价表 M–AL 固定顺序，AG、AH 粘贴外发加工与开模费，工序费用不重复计价", () => {
  const rows = reactive([100, 250, 1000].map(quantity => ({ quantity, costs: {} })));
  let tooling;
  const app = renderer.createApp(CostGrid, {
    rows, form: {}, common: {labor:80}, line: {}, currency: "CNY", unit: "件",
    "onUpdate:tooling": value => { tooling = value; },
  });
  const grid = app.mount({ children: [] }).$.setupState;
  try {
    assert.deepEqual(grid.visibleOps.map(([, label]) => label),
      "表面处理 热处理 铣床 CNC三轴 CNC四轴 CNC五轴 卧加 龙门 普车 数车 车铣复合 平磨 圆磨 大水磨 珩磨 坐标磨 W/C 钳工 EDM 深孔钻 外发加工 开模费 工装 刻字 第三方检测 检测".split(" "));
    const paste = (col, text) => grid.paste({ clipboardData: { getData: () => text }, preventDefault() {} }, 0, col);
    paste(20, "200\t10000\n150\t10000\n100\t10000");
    assert.deepEqual(rows.map(r => r.costs.casting), [200, 150, 100]);
    assert.equal(tooling, 10000);
    assert.equal(rows[0].tooling_amount, undefined);
    assert.equal(rows[1].tooling_amount, 10000);
    assert.equal(grid.visibleHeaders.findIndex(([key]) => key === "material"), 11);
    paste(0, "2\t3\t4");
    rows[0].costs.finishing = 1.25;
    assert.equal(rows[0].costs.material, undefined);
    assert.equal(grid.operationCost(rows[0]), "10.25");
  } finally {
    app.unmount();
  }
});

test("添加材料时按主货品创建独立分档价，可搜索材料别名", async () => {
  const items = reactive([]);
  const app = renderer.createApp(module.exports.PartRows, {
    items, rows:[100,250,1000].map(quantity => ({quantity,costs:{}})), cols:41, unit:"件", currency:"CNY",
    library:[{name:"CLS-M4-2",aliases:["螺母"],condition:""}]
  });
  const editor = app.mount({children:[]}).$.setupState;
  try {
    await editor.add();
    await editor.add();
    assert.equal(items.length,2);
    assert.equal(items[0].usage,1);
    assert.deepEqual(items[0].tier_prices.map(p=>p.quantity),[250,1000]);
    items[0].tier_prices[0].unit_price=0;
    assert.equal(items[1].tier_prices[0].unit_price,undefined);
    editor.search("螺母", values=>assert.equal(values[0].name,"CLS-M4-2"));
  } finally {app.unmount();}
});

test("附加材料按单件用量和档位价格核算，保存后保留默认价、零价与档位覆盖", async () => {
  const f = await fixture();
  const lines = f.page.draft.lines.slice(0,1);
  const tiers = [{id:"a",quantity:250},{id:"b",quantity:1000}];
  for (const line of [lines[0],f.server.lines[0]]) Object.assign(line, {quantity:100,quantity_tiers:tiers});
  const app = renderer.createApp(Desk, {lines,quoteId:"quote",currency:"CNY",disabled:false,persist:f.page.saveWorkstation});
  const desk = app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines);
    await flush();
    desk.current.material = "AL5052-H32";
    desk.current.line.weight_kg = 0.3;
    desk.current.breakdown.forEach(r => r.costs.cnc3 = 10);
    desk.updateTooling(10000);
    desk.current.materials.push({name:"CLS-M4-2",usage:9,unit_name:"个",
      tier_prices:[{quantity:250,unit_price:0.4},{quantity:1000,unit_price:0}]});
    assert.match(desk.error,/附加材料/);
    desk.current.materials[0].unit_price = 0.5;
    desk.continuous = true;
    desk.current.materials.push({name:"CLS-M3-2",usage:2,unit_name:"个",unit_price:0.3,
      tier_prices:[{quantity:250},{quantity:1000}]});
    assert.equal(desk.result.unit_price,"115.10");
    await flush();
    await desk.save("all");
    const saved = f.server.lines[0];
    assert.deepEqual(saved.quantity_tiers.map(t=>t.unit_price),[54.2,20.6]);
    assert.equal(saved.manual_cost.additional_materials[1].tier_prices.length,0);
    desk.open(f.page.draft.lines.slice(0,1));
    assert.equal(desk.current.materials[0].tier_prices[1].unit_price,0);
    assert.equal(desk.current.materials[1].tier_prices[0].unit_price,undefined);
    assert.equal(desk.result.unit_price,"115.10");
    desk.current.materials.splice(0,1);
    assert.equal(desk.result.unit_price,"110.60");
  } finally {app.unmount();f.cleanup();}
});

test("统一核价按需合并材料和分档费用，隐藏列后保存再打开不丢失", async () => {
  const f = await fixture();
  const lines = f.page.draft.lines.slice(0,1);
  Object.assign(lines[0], { quantity: 100, quantity_tiers: [{ id:"t", quantity:250 }] });
  Object.assign(f.server.lines[0], { quantity:100, quantity_tiers:[{ id:"t", quantity:250 }] });
  const app = renderer.createApp(Desk, { lines, quoteId:"quote", currency:"CNY", disabled:false, persist:f.page.saveWorkstation });
  const desk = app.mount({ children:[] }).$.setupState;
  try {
    desk.open(lines);
    desk.current.material = "铝";
    desk.current.line.weight_kg = 0.1;
    Object.assign(desk.current.form, { length_mm:100, width_mm:50, height_mm:10, density:2.7, price_per_kg:20 });
    desk.current.breakdown[0].costs = { casting:200, surface:2, cnc3:3 };
    desk.current.breakdown[1].costs = { casting:150, material:0 };
    desk.updateTooling(10000);
    desk.hiddenColumns = ["cnc3", "surface"];
    assert.equal(desk.result.unit_price, "307.70");
    await desk.save("next");
    assert.equal(f.server.lines[0].quantity_tiers[0].unit_price, 192.7);
    assert.equal(f.server.lines[0].manual_cost.parameters.minutes, undefined);
    assert.equal(f.server.lines[0].manual_cost.parameters.hourly_rate, undefined);
    desk.open(f.page.draft.lines.slice(0,1));
    assert.equal(desk.result.unit_price, "307.70");
    assert.equal(desk.current.breakdown[1].costs.material, undefined);
    assert.equal(desk.current.form.density, 2.7);
    assert.equal(desk.dirty[0], false);
  } finally { app.unmount(); f.cleanup(); }
});

test("历史核价保留原价，复制参数和重新核价不带入原工时费", async () => {
  const f = await fixture();
  const lines = f.page.draft.lines.slice(0,2);
  Object.assign(lines[0], {
    quoted_material:"铝", weight_kg:0.1, unit_price:170, engineering_unit_price:170,
    manual_cost:{mode:"process", parameters:{shape:"block", minutes:60, hourly_rate:80},
      rows:[{quantity:lines[0].quantity, costs:{cnc3:80, surface:10}}]},
    quantity_tiers:[]
  });
  let sent;
  const app = renderer.createApp(Desk, {
    lines, quoteId:"quote", currency:"CNY", disabled:false,
    persist:async updates => (sent = JSON.parse(JSON.stringify(updates)))
  });
  const desk = app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines);
    assert.equal(desk.result.unit_price,"170.00");
    desk.jump(1);
    desk.copyLast();
    assert.equal(desk.current.form.minutes,undefined);
    assert.equal(desk.current.form.hourly_rate,undefined);
    desk.jump(0);
    desk.current.line.weight_kg = 0.2;
    await desk.save("all");
    assert.equal(sent[0].unit_price,170);
    assert.equal(sent[0].manual_cost.parameters.minutes,60);
    desk.current.repriceLegacy = true;
    assert.equal(desk.result.unit_price,"90.00");
    await desk.save("all");
    assert.equal(sent[0].unit_price,90);
    assert.equal(sent[0].manual_cost.parameters,undefined);
    assert.equal(lines[0].manual_cost.parameters.minutes,60);
  } finally { app.unmount(); f.cleanup(); }
});

test("组件只录一次，各档共用用量与工序，整批费用逐档分摊", async () => {
  const f = await fixture();
  const lines = [{...f.page.draft.lines[0], id:"a", drawing_no:"RD0017808", quoted_material:"铝",
    quantity:100, quantity_tiers:[{id:"b",quantity:250}], additional_items:[{item_code:"tooling",is_requested:true}],
    weight_kg:null, unit_price:null, manual_cost:null}];
  let saved;
  const app = renderer.createApp(Desk, {
    lines, quoteId:"quote", currency:"CNY", disabled:false,
    persist:async updates => (saved = JSON.parse(JSON.stringify(updates)))
  });
  const desk = app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines);
    desk.current.components = [{name:"支架",material:"",parameters:{shape:"block"},
      rows:[{quantity:100,costs:{cnc3:5},tooling_amount:1000}]}];
    assert.match(desk.error,/用量/);
    desk.current.components[0].usage=8;
    assert.equal(desk.result.unit_price,"50.00");
    desk.continuous=true;
    await desk.save("next");
    assert.equal(saved[0].unit_price,50);
    assert.equal(saved[0].quantity_tiers[0].unit_price,44);
    const row = module.exports.costSheet.savedCostRow(saved[0]);
    assert.equal(row.components[0].rows.length,1);
    assert.equal(row.components[0].usage,8);
  } finally { app.unmount(); f.cleanup(); }
});

test("组件分档独立计价，单项与连续报价共用，保存后明细可回看", async () => {
  const f = await fixture();
  const lines = [{...f.page.draft.lines[0], id:"a", drawing_no:"RD0017808", quoted_material:"铝",
    quantity:2500, quantity_tiers:[{id:"b",quantity:5000}], additional_items:[],
    weight_kg:0.5, unit_price:null, manual_cost:null}];
  let saved;
  const app = renderer.createApp(Desk, {
    lines, quoteId:"quote", currency:"CNY", disabled:false,
    persist:async updates => (saved = JSON.parse(JSON.stringify(updates)))
  });
  const desk = app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines);
    desk.current.components = [[8,17],[1,40],[1,55]].map(([usage,fee],i)=>({
      name:"组件"+i, usage, material:"", parameters:{shape:"block"},
      rows:[{quantity:2500,costs:{cnc3:fee}},{quantity:5000,costs:{cnc3:fee-1}}]
    }));
    assert.equal(desk.result.unit_price,"231.00");
    desk.continuous = true;
    desk.current.components[0].rows[0].tooling_amount = 2500;
    assert.equal(desk.result.unit_price,"232.00");
    await desk.save("all");
    assert.equal(saved[0].unit_price,232);
    assert.equal(saved[0].quantity_tiers[0].unit_price,221.5);
    const row = module.exports.costSheet.savedCostRow(saved[0]);
    assert.equal(row.components.length,3);
    assert.equal(row.components[0].usage,8);
    assert.equal(row.components[0].rows[1].costs.cnc3,16);
  } finally { app.unmount(); f.cleanup(); }
});

test("100 项连续报价与单项报价共用草稿、进度和筛选，跨货品粘贴后批量保存", async () => {
  const f = await fixture();
  const lines = Array.from({length:100}, (_, i) => ({
    ...f.page.draft.lines[0], id:String(i), drawing_no:"JT-" + (i + 1), quoted_material:"铝",
    quantity:100, quantity_tiers:i === 0 ? [{id:"a",quantity:250},{id:"b",quantity:1000}] : [],
    additional_items:i === 0 ? [{item_code:"tooling",is_requested:true}] : [],
    weight_kg:0.5, unit_price:null, manual_cost:null
  }));
  let saved;
  const app = renderer.createApp(Desk, {
    lines, quoteId:"quote", currency:"CNY", disabled:false,
    persist:async updates => (saved = JSON.parse(JSON.stringify(updates)))
  });
  const desk = app.mount({children:[]}).$.setupState;
  const {headers, pasteSheet} = module.exports.costSheet;
  try {
    desk.open(lines);
    assert.equal(desk.continuous,false);
    assert.equal(desk.filtered.length,100);
    desk.continuous = true;
    desk.hiddenColumns = ["cnc4"];
    const entries = desk.targets.flatMap(draft => draft.breakdown.map((_,tier)=>({draft,tier})));
    assert.equal(entries.length,102);
    const cols = headers.filter(([k])=>!desk.hiddenColumns.includes(k));
    const at = key=>cols.slice(cols.findIndex(([k])=>k===key));
    assert.equal(pasteSheet("200\t10000\n150\n100\n80\t3000",entries,at("casting")),6);
    pasteSheet("2\t8",entries,at("cnc3"));
    assert.equal(desk.current.breakdown[0].costs.cnc5,8);
    assert.equal(desk.current.breakdown[0].costs.cnc4,undefined);
    assert.equal(desk.result.unit_price,"310.00");
    desk.activate(desk.targets[1]);
    desk.continuous = false;
    await flush();
    assert.equal(desk.index,1);
    assert.equal(desk.result.unit_price,"110.00");
    desk.search="JT-100";
    await flush();
    assert.equal(desk.index,99);
    await desk.save("all");
    assert.deepEqual(saved.map(r=>r.unit_price),[310,110]);
    assert.deepEqual(saved[0].quantity_tiers.map(t=>t.unit_price),[190,110]);
    assert.equal(saved[0].additional_items[0].engineering_amount,10000);
    assert.equal(desk.completed,2);
    desk.search="";
    desk.pending=true;
    await flush();
    assert.equal(desk.filtered.length,98);
    assert.equal(desk.index,99);
  } finally { app.unmount(); f.cleanup(); }
});

test("连续粘贴先校验整块，保护只读列、材料共用参数和空格", () => {
  const {headers, pasteSheet} = module.exports.costSheet;
  const at = key=>headers.slice(headers.findIndex(([k])=>k===key));
  assert.equal(headers.length,42);
  assert.deepEqual(headers.slice(0,12).map(h=>h[1]),"名称 图号 数量 材料 长 宽 高 密度 材料价格 零件净重 原料重量 材料费用".split(" "));
  assert.deepEqual(headers.slice(-4).map(h=>h[1]),["工序费用","单件价格","总价","备注"]);
  assert.equal(module.exports.tierAmount(310,100),"31000.00");
  assert.equal(module.exports.tierAmount(1.01,0.5),"0.51");
  assert.equal(module.exports.tierAmount(undefined,10),"—");
  const draft = { material:"旧材料", line:{drawing_no:"A"}, form:{shape:"round",density:7.8},
    breakdown:[{quantity:10,costs:{cnc3:9}},{quantity:20,costs:{}}] };
  const rows = [0,1].map(tier=>({draft,tier}));
  assert.throws(()=>pasteSheet("0",rows,at("material")),/只读/);
  pasteSheet("客户另供毛坯",rows,at("engineering_note"));
  assert.equal(draft.line.engineering_note,"客户另供毛坯");
  assert.throws(()=>pasteSheet("A\nB",rows,at("engineering_note")),/只读/);
  assert.equal(draft.line.engineering_note,"客户另供毛坯");
  pasteSheet("2.123456",rows,at("net"));
  assert.equal(draft.line.weight_kg,2.123456);
  assert.throws(()=>pasteSheet("2\n3",rows,at("net")),/只读/);
  assert.throws(()=>pasteSheet("5\n-3",rows,at("cnc3")),/非负|数值/);
  assert.throws(()=>pasteSheet("2\t3",rows,at("quantity")),/只读/);
  assert.throws(()=>pasteSheet("10\t20\t30",rows,at("length_mm")),/只读/);
  assert.throws(()=>pasteSheet("10\n20",rows,at("length_mm")),/只读/);
  assert.throws(()=>pasteSheet("1\n2\n3",rows,at("cnc3")),/超出/);
  assert.throws(()=>pasteSheet("1.001",rows,at("cnc3")),/小数/);
  assert.equal(draft.form.length_mm,undefined);
  assert.equal(draft.breakdown[0].costs.material,undefined);
  assert.equal(draft.breakdown[0].costs.cnc3,9);
  pasteSheet("铝\t100\t30",rows,at("name"));
  assert.equal(draft.material,"铝");
  assert.equal(draft.form.diameter_mm,30);
  assert.equal(draft.form.density,undefined);
  pasteSheet("\t0\n1,234.56",rows,at("cnc3"));
  assert.deepEqual(draft.breakdown.map(r=>r.costs),[{cnc3:9,cnc4:0},{cnc3:1234.56}]);
});

test("两种报价模式共用组织字段、粘贴顺序和分摊方式，参考列只留存不计价", async () => {
  const f = await fixture();
  const fields = ["fee_laser", "fee_hidden", "fee_setup", "fee_ref", "tooling"].map((id,i) => ({
    id, name:["激光","抛光","调机","对比","开模费"][i], color:"#123456",
    pricing:["unit","unit","spread","reference","spread"][i],
    category:i===2 || i===4 ? "separate" : "process", is_active:true, default_visible:i!==1
  }));
  globalThis.__quotationFixture.manualSettings = {materials:[], fields_snapshot:fields, is_frozen:false};
  const lines = [{...f.page.draft.lines[0], quoted_material:"铝", quantity:100,
    quantity_tiers:[{id:"a",quantity:250}], additional_items:[], weight_kg:0.5, unit_price:null, manual_cost:null}];
  let saved;
  const app = renderer.createApp(Desk, {
    lines, quoteId:"quote", currency:"CNY", disabled:false,
    persist:async updates => (saved = JSON.parse(JSON.stringify(updates)))
  });
  const desk = app.mount({children:[]}).$.setupState;
  const {sheetHeaders, pasteSheet, operationCost} = module.exports.costSheet;
  try {
    desk.open(lines);
    await flush();
    assert.deepEqual([...desk.hiddenColumns],["fee_hidden"]);
    const draft = desk.current;
    const cols = sheetHeaders(fields.map(v => [v.id,v.name,v.color])).filter(([k]) => !desk.hiddenColumns.includes(k));
    const entries = draft.breakdown.map((_,tier) => ({draft,tier}));
    draft.breakdown[0].costs.fee_ref = 345;
    assert.match(desk.error,/参考列不计价/);
    assert.equal(desk.inputs,undefined);
    desk.continuous = true;
    pasteSheet("20\t1000\t700\t10000\n15\t1000\t800\t10000",entries,cols.slice(cols.findIndex(([key]) => key === "fee_laser")));
    assert.equal(operationCost(draft.breakdown[0],draft.fields),"20.00");
    assert.equal(desk.result.unit_price,"130.00");
    desk.continuous = false;
    await desk.save("all");
    assert.equal(saved[0].unit_price,130);
    assert.equal(saved[0].quantity_tiers[0].unit_price,59);
    assert.equal(saved[0].manual_cost.rows[1].costs.fee_ref,800);
    assert.deepEqual(saved[0].manual_cost.fields_snapshot,fields);
    globalThis.__quotationFixture.manualSettings.is_frozen = true;
    saved[0].manual_cost.rows[0].costs.fee_hidden = 1;
    desk.open(saved);
    await flush();
    assert.equal(desk.frozen,true);
    assert.equal(desk.hiddenColumns.length,0);
    assert.equal(desk.result.unit_price,"131.00");
  } finally { app.unmount(); f.cleanup(); }
});

test("跨货品粘贴按整步撤销、重做，草稿与个人布局恢复且不覆盖新版", async () => {
  const f = await fixture();
  const cache = new Map();
  const original = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", {configurable:true,value:{
    getItem:k=>cache.get(k), setItem:(k,v)=>cache.set(k,v), removeItem:k=>cache.delete(k)
  }});
  const lines = [1,2].map(n=>({...f.page.draft.lines[0], id:"L"+n, quoted_material:"铝",
    quantity:100, quantity_tiers:[], additional_items:[], manual_cost:null, unit_price:null, weight_kg:1,
    files:[{name:"不缓存图纸.pdf"}]}));
  let app, desk;
  async function mount(versionNo=1, orgId="org") {
    app?.unmount();
    app = renderer.createApp(Desk,{lines,orgId,quoteId:"quote",versionNo,currency:"CNY",
      disabled:false,persist:async changes=>JSON.parse(JSON.stringify(changes))});
    desk=app.mount({children:[]}).$.setupState;
    desk.open(lines);
    await flush();
  }
  try {
    await mount();
    desk.continuous=true;
    desk.widths={cnc3:188};
    desk.hiddenColumns=["cnc4"];
    const {headers,pasteSheet}=module.exports.costSheet;
    pasteSheet("8\n15",desk.rows.map(draft=>({draft,tier:0})),headers.slice(headers.findIndex(([k])=>k==="cnc3")));
    await flush();
    assert.equal(desk.canUndo,true);
    desk.journal.replay();
    assert.deepEqual(desk.dirty,[false,false]);
    desk.journal.replay(true);
    assert.deepEqual(desk.rows.map(r=>r.breakdown[0].costs.cnc3),[8,15]);
    await mount(1,"other");
    assert.equal(desk.pendingDraft,false);
    assert.equal(desk.continuous,false);
    assert.ok(!Array.from(cache.values()).join().includes("不缓存图纸"));
    await mount();
    assert.equal(desk.pendingDraft,true);
    desk.journal.recover(true);
    assert.equal(desk.widths.cnc3,188);
    assert.deepEqual(desk.hiddenColumns,["cnc4"]);
    assert.equal(desk.continuous,true);
    assert.deepEqual(desk.rows.map(r=>r.breakdown[0].costs.cnc3),[8,15]);
    await desk.save("all");
    assert.equal(desk.canUndo,false);
    await mount();
    assert.equal(desk.pendingDraft,false);
    desk.current.breakdown[0].costs.cnc3=42;
    await flush();
    await mount(2);
    assert.equal(desk.pendingDraft,false);
    assert.equal(desk.current.breakdown[0].costs.cnc3,undefined);
  } finally {
    app?.unmount();
    if(original) Object.defineProperty(globalThis,"localStorage",original);
    else delete globalThis.localStorage;
    f.cleanup();
  }
});

test("自动识别只回填空白货品，已开填的行保留手工值，失败不阻塞", async () => {
  const f = await fixture();
  const lines = reactive(["first","second","third"].map(id => ({
    ...f.page.draft.lines[0], id, quantity:100, customer_material:"客户材料",
    quoted_material:"", unit_price:null, manual_cost:null, weight_kg:null, additional_items:[],
    historical_route_line_id:undefined, adopted_cnc_quote_id:undefined, quantity_tiers:[],
    recognition:{id, status_code:"queued"}
  })));
  globalThis.__quotationFixture.manualSettings = {fields_snapshot:null,materials:[]};
  const app=renderer.createApp(Desk,{lines,quoteId:"quote",currency:"CNY",disabled:false,persist:async()=>[]});
  const desk=app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines,"first");
    await flush();
    assert.equal(desk.recognitionSummary.queued,3);
    desk.current.material="手填铝";
    desk.current.breakdown[0].costs.cnc3=20;
    const data = {material:"铜", area_mm2:9000, weight_kg:5};
    for (const line of lines.slice(0,2))
      line.recognition={id:line.id,status_code:"completed",quick_data:data};
    lines[2].recognition={id:"third",status_code:"failed"};
    await flush();
    assert.equal(desk.recognitionSummary.completed,2);
    assert.equal(desk.recognitionSummary.failed[0].id,"third");
    assert.equal(desk.current.material,"手填铝");
    assert.equal(desk.current.line.weight_kg,null);
    assert.equal(desk.current.breakdown[0].costs.cnc3,20);
    assert.equal(desk.rows[1].line.weight_kg,5);
    assert.equal(desk.rows[1].material,"铜");
    assert.equal(desk.dirty[1], false);
    assert.equal(desk.rows[1].form.surface_area_mm2,9000);
    assert.equal(desk.canAdoptQuick, true);
    desk.acceptSuggestions(desk.current);
    assert.equal(desk.canAdoptQuick, false);
    assert.equal(desk.current.material,"手填铝");
    assert.equal(desk.current.line.weight_kg,5);
  } finally { app.unmount(); f.app?.unmount(); }
});

const plate = (size_min, size_max, price_per_kg, stock_form_code = "plate") => ({
  name: "AL6061", aliases: ["6061"], density: 2.7, price_unit: "kg", condition: "",
  size_min, size_max, price_per_kg, stock_form_code
});
test("板厚、棒径、开区间、通用回退和冲突均按结构化规则计算", () => {
  const { matchStock, stockPricing } = module.exports.stock;
  const library = [plate(3,6.35,31.5), plate(8,145,27.3), plate("9.53","9.53",34.4),
    plate(25,null,29,"round"),plate(null,null,50,"any"),plate(3,3,99,"profile")];
  const row = { material:" 6061 ", form:{shape:"block",height_mm:3} };
  const price = () => matchStock(row, library).item?.price_per_kg;
  assert.equal(price(),31.5);
  row.form.height_mm = 6.35;
  assert.equal(price(),31.5);
  row.form.height_mm = 7;
  assert.equal(price(),50);
  row.form.height_mm = 9.53;
  assert.equal(price(),34.4);
  const {selectedStock} = module.exports.stock;
  assert.equal(selectedStock(library[0],row.form,library).price_per_kg,34.4);
  const thin = {...library[0],name:"AL6061薄板"};
  assert.equal(matchStock({material:thin.name,form:row.form},[...library,thin]).item.price_per_kg,34.4);
  row.form.shape = "round";
  row.form.diameter_mm = 25;
  assert.equal(price(),29);
  const tracker = stockPricing();
  tracker.update(row,library,"USD",8);
  assert.equal(row.form.price_per_kg,3.63);
  library.push(plate(20,30,30,"round"));
  assert.equal(matchStock(row,library).conflict,true);
  assert.equal(selectedStock(library[3],row.form,library).price_per_kg,29);
  assert.equal(selectedStock(library[0],row.form,library).price_per_kg,null);
  tracker.update(row,library,"USD",8);
  assert.equal(row.form.price_per_kg,undefined);
  assert.equal(row.form.cny_price_per_kg,undefined);
  assert.equal(matchStock(row,[{...plate(null,null,25,"round"),condition:"整条"}]).item,undefined);
  assert.equal(matchStock(row,[{...plate(25,25,25,"round"),price_unit:"mm"}]).item,undefined);
});

test("人工核价随规格换价，保留人工及历史价格，清除失配旧价", async () => {
  const f = await fixture();
  const lines = reactive([{...f.page.draft.lines[0], id:"size", customer_material:"6061",
    quoted_material:"6061", manual_cost:null, unit_price:null, cnc_records:[], recognition:null}]);
  globalThis.__quotationFixture.manualSettings = {fields_snapshot:null,materials:[
    plate(3,6.35,31.5),plate(8,145,27.3),plate(9.53,9.53,34.4),plate(25,200,29,"round")]
    .map((rule,i)=>({...rule,name:["6061薄板","6061厚板","6061特殊板","6061圆棒"][i]}))};
  const app=renderer.createApp(Desk,{lines,quoteId:"quote",currency:"CNY",disabled:false,persist:async()=>[]});
  const desk=app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines,"size");
    await flush();
    const row=desk.current;
    const change=async (field,n) => {
      module.exports.costSheet.writeCell({draft:row,tier:0},field,n);
      await flush();
    };
    await change("height_mm",5);
    assert.equal(row.form.price_per_kg,31.5);
    assert.equal(row.material,"6061薄板");
    assert.equal(row.form.density,2.7);
    await change("height_mm",25);
    assert.equal(row.form.price_per_kg,27.3);
    assert.equal(row.material,"6061厚板");
    await change("height_mm",9.53);
    assert.equal(row.material,"6061特殊板");
    assert.equal(row.form.price_per_kg,34.4);
    assert.match(desk.priceHints.get(row.form),/自动/);
    await change("height_mm",7);
    assert.equal(row.form.price_per_kg,undefined);
    row.form.shape="round";
    await change("diameter_mm",30);
    assert.equal(row.material,"6061圆棒");
    assert.equal(row.form.price_per_kg,29);
    await change("price_per_kg",88);
    await change("diameter_mm",60);
    assert.equal(row.form.price_per_kg,88);
    assert.equal(row.form.cny_price_per_kg,undefined);
    desk.matchPrice(row,true);
    await flush();
    assert.equal(row.form.price_per_kg,29);
    row.form={shape:"block",height_mm:5,price_per_kg:11,cny_price_per_kg:11};
    await flush();
    await change("height_mm",20);
    assert.equal(row.form.price_per_kg,11);
    row.components=[{name:"棒",material:"6061",usage:1,parameters:{shape:"round"},
      rows:[{quantity:row.breakdown[0].quantity,costs:{}}]}];
    await flush();
    const part=row.components[0].parameters;
    part.diameter_mm=25;
    await flush();
    assert.equal(part.price_per_kg,29);
    assert.equal(row.components[0].material,"6061圆棒");
    part.diameter_mm=201;
    await flush();
    assert.equal(part.price_per_kg,undefined);
    assert.match(desk.priceHints.get(part),/无匹配/);
    desk.common={material:"6061",form:{price_per_kg:31.5,cny_price_per_kg:31.5}};
    desk.overwrite=true;
    desk.fill();
    await flush();
    assert.equal(row.form.price_per_kg,27.3);
    assert.equal(row.material,"6061厚板");
    desk.common={material:"6061",form:{price_per_kg:75}};
    desk.fill();
    await flush();
    await change("height_mm",5);
    assert.equal(row.form.price_per_kg,75);
    assert.equal(row.material,"6061");
  } finally {app.unmount();f.app?.unmount();}
});

test("快速识别完成后补齐核价参数，跨数量档按面积计费且保留手填值", async () => {
  const f = await fixture();
  const lines = reactive([{...f.page.draft.lines[0], id:"fast", quantity:100, customer_material:"客户原要求",
    quoted_material:"", manual_cost:null, unit_price:null, weight_kg:null, adopted_cnc_quote_id:undefined,
    historical_route_line_id:undefined, quantity_tiers:[{quantity:250}], additional_items:[],
    cnc_records:[{id:"record",is_quick:true,status_code:"running"}]}]);
  globalThis.__quotationFixture.manualSettings = {fields_snapshot:null,materials:[
    {name:"AL6061",aliases:["6061"],density:2.7,price_unit:"kg",price_per_kg:20}]};
  const app=renderer.createApp(Desk,{lines,quoteId:"quote",currency:"CNY",disabled:false,persist:async()=>[]});
  const desk=app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines,"fast");
    await flush();
    const row = desk.current;
    row.breakdown[1].costs.surface = 0;
    row.breakdown[0].costs.cnc3 = 10;
    const record = {id:"record",is_quick:true,status_code:"completed",quick_data:{
      material:"6061",treatment:"喷涂",volume_mm3:100000,area_mm2:144684.734304,
      bounds:[40,20,10],stock_mm:[45,25,15]}};
    lines[0].cnc_records = [{...record,is_stale:true}];
    await flush();
    assert.equal(row.material,"");
    lines[0].cnc_records = [record];
    await flush();
    assert.equal(row.material,"6061");
    assert.equal(row.form.length_mm,45);
    assert.equal(row.line.weight_kg,0.27);
    assert.equal(row.form.surface_area_mm2,144684.734304);
    const facts = Object.fromEntries(desk.quickInfo.map(({label, value}) => [label, value]));
    assert.equal(facts["表面处理"], "喷涂");
    assert.equal(facts["表面积"], "144685 mm²");
    assert.equal(facts["净尺寸"], "40.0 × 20.0 × 10.0 mm");
    assert.equal(facts["推荐毛坯"], "45 × 25 × 15 mm");
    row.form.surface_area_mm2 = undefined;
    assert.equal(desk.canAdoptQuick, true);
    desk.acceptSuggestions(row);
    assert.equal(row.form.surface_area_mm2, 144684.734304);
    assert.equal(desk.canAdoptQuick, false);
    row.form.surface_rate_per_m2 = 100;
    assert.equal(desk.commonAmount.surface,14.47);
    assert.equal(desk.result.unit_price,"25.38");
    assert.equal(desk.inputs.rows[1].costs.surface,0);
    assert.equal(desk.inputs.parameters.surface_rate_per_m2,100);
    row.form.surface_area_mm2=50000;
    row.material="自选材料";
    lines[0].cnc_records = [{...record}];
    await flush();
    assert.equal(row.material,"自选材料");
    assert.equal(desk.result.unit_price,"15.91");
    assert.equal(lines[0].weight_kg,null);
    assert.equal(row.line.customer_material,"客户原要求");
  } finally { app.unmount(); f.cleanup(); }
});

test("铸件识别后不自动算毛坯费，补选密度联动净重，手填净重后不再联动", async () => {
  const f = await fixture();
  const lines = [{...f.page.draft.lines[0], id:"casting", quantity:100, customer_material:"铸铝",
    quoted_material:"", manual_cost:null, unit_price:null, weight_kg:null, adopted_cnc_quote_id:undefined,
    historical_route_line_id:undefined, quantity_tiers:[], note:"砂型铸造",
    cnc_records:[{id:"stp",is_quick:true,status_code:"completed",quick_data:{
      volume_mm3:344026.883689, area_mm2:144684.734304, stock_mm:[150,155,155]}}]}];
  globalThis.__quotationFixture.manualSettings = {fields_snapshot:null,materials:[]};
  const app=renderer.createApp(Desk,{lines,quoteId:"quote",currency:"EUR",disabled:false,savedRate:7,persist:async()=>[]});
  const desk=app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines);
    await flush();
    const row=desk.current;
    assert.equal(row.form.length_mm,undefined);
    assert.equal(row.line.weight_kg,null);
    row.form.density=2.7;
    await flush();
    assert.equal(row.line.weight_kg,0.928873);
    row.line.weight_kg=1.1;
    row.form.density=2.8;
    row.breakdown[0].costs.casting=200;
    row.form.surface_rate_per_m2=100;
    await flush();
    assert.equal(row.line.weight_kg,1.1);
    assert.equal(desk.result.unit_price,"214.47");
    row.line.unit_price = 214.47;
    row.material = "AL6061-T6板";
    row.form.price_per_kg = 3.94;
    await flush();
    assert.equal(row.form.length_mm, undefined);
    assert.equal(desk.canAdoptQuick, true);
    desk.acceptSuggestions(row);
    assert.deepEqual([row.form.length_mm,row.form.width_mm,row.form.height_mm], [150,155,155]);
    assert.equal(desk.canAdoptQuick, false);
    row.form.length_mm = 160;
    row.form.width_mm = undefined;
    assert.equal(desk.canAdoptQuick, true);
    desk.acceptSuggestions(row);
    assert.deepEqual([row.form.length_mm,row.form.width_mm,row.form.height_mm], [160,155,155]);
    assert.equal(row.line.weight_kg, 1.1);
    assert.equal(row.breakdown[0].costs.casting, 200);
    assert.equal(row.material, "AL6061-T6板");
    assert.equal(row.line.unit_price, 214.47);
    assert.equal(lines[0].unit_price, null);
    row.form.shape = "round";
    row.form.length_mm = undefined;
    assert.equal(desk.canAdoptQuick, false);
  } finally { app.unmount(); f.cleanup(); }
});

test("复用历史工序按数量匹配，主档变化、分摊及参考列明细不重复计费", async () => {
  const f = await fixture();
  const lines=[{...f.page.draft.lines[0],id:"L",drawing_revision:"A",unit_name:"件",quantity:250,
    quantity_tiers:[{quantity:100},{quantity:500}],weight_kg:0.5,
    additional_items:[{item_code:"tooling",is_requested:true}],manual_cost:null,unit_price:null}];
  const fields=[{id:"fee_ref",name:"参考",pricing:"reference"},{id:"fee_setup",name:"调机",pricing:"spread"},
    {id:"casting",pricing:"unit",name:"铸造费"},{id:"tooling",pricing:"spread"}];
  const source={quote_no:"BJ1",revision:1,quoted_material:"铸铝",unit_name:"件",drawing_revision:"A",currency:"CNY",
    manual_cost:{mode:"process",fields_snapshot:fields,tooling_amount:"10000",rows:[
      {quantity:"100",costs:{casting:"200",fee_ref:999,fee_setup:500}},
      {quantity:"250",tooling_amount:2500,costs:{casting:"150"}}
    ]}};
  globalThis.__quotationFixture.manualSettings={fields_snapshot:fields,materials:[]};
  globalThis.__quotationFixture.manualHistory=source;
  const app=renderer.createApp(Desk,{lines,quoteId:"quote",currency:"CNY",disabled:false,persist:async()=>[]});
  const desk=app.mount({children:[]}).$.setupState;
  try {
    desk.open(lines);
    await flush();
    await desk.reuseHistory();
    assert.equal(desk.result.unit_price,"160.00");
    assert.equal(desk.current.line.weight_kg,0.5);
    assert.equal(desk.current.line.additional_items[0].engineering_amount,2500);
    const {costDetails}=module.exports.costSheet;
    const parts=costDetails(desk.current.breakdown[2],2500,{},fields);
    assert.deepEqual(parts.map(p=>p.amount),["200.00","1.00","20.00"]);
    assert.equal(parts.at(-1).formula,"10000.00 ÷ 500");
    desk.journal.replay();
    assert.equal(desk.current.breakdown[0].costs.casting,undefined);
  } finally {app.unmount();f.cleanup();}
});

test("初审按主数量带入预计交期，保留已有交期，允许调整后提交", async () => {
  const f = await fixture(state => {
    state.principal.permissions = ["mes:quotation:list", "mes:quotation:approve"];
    state.route.query.mode = "review";
    state.server.status_code = "review";
    state.server.can_approve = true;
    state.server.lines.forEach((line,i) => Object.assign(line, {
      unit_price:20, engineering_unit_price:20, quoted_material:"AL6082", status_code:"review",
      lead_days:i === 1 ? 14 : null, lead_estimates:[{quantity:"99999",days:42},
        {quantity:String(line.quantity),days:i === 2 ? null : 19, suggested_days:i === 2 ? 9 : 19, missing:i === 2 ? ["汇率"] : []}]
    }));
  });
  try {
    assert.equal(f.page.draft.lines[0].lead_days,19);
    assert.equal(f.page.draft.lines[1].lead_days,14);
    assert.equal(f.page.draft.lines[2].lead_days,9);
    f.page.draft.lines[0].lead_days = 21;
    await f.page.action("approve");
    assert.equal(f.server.lines[0].lead_days,21);
  } finally {
    f.cleanup();
  }
});

test("只读核价工作台定位已完成货品，保留旧工时和各档工程原价，查看不写回", async () => {
  const f = await fixture(state => {
    Object.assign(state.server.lines[0], {
      status_code: "sales_adjustment", quantity: 100, quoted_material: "铸铝",
      engineering_unit_price: 1300.18, unit_price: 1550,
      manual_cost: { shape:"round", length_mm:150, diameter_mm:155, density:2.75,
        price_per_kg:30, minutes:800, hourly_rate:80 },
      quantity_tiers: [{quantity:250, engineering_unit_price:1250, unit_price:1500},
        {quantity:1000, engineering_unit_price:1100, unit_price:1450}],
    });
    Object.assign(state.server.lines[1], {
      status_code:"quoted", engineering_unit_price:55, unit_price:72,
      manual_cost:{mode:"process", rows:[{quantity:10,costs:{cnc3:25}}],
        additional_materials:[{name:"螺母",usage:2,unit_name:"个",unit_price:5}],tooling_amount:200},
    });
    state.server.lines[2].manual_cost = {mode:"process",rows:[]};
  });
  const app = renderer.createApp(module.exports.Viewer, {
    lines:f.page.savedCostLines, currency:"CNY", quoteId:"quote", disabled:false,
  });
  const view = app.mount({children:[]}).$.setupState;
  try {
    assert.equal(f.page.savedCostLines.length,2);
    const before = JSON.stringify(f.page.draft);
    const {savedDetails} = module.exports.costSheet;
    view.open("line-2");
    assert.equal(view.current.line.id,"line-2");
    assert.deepEqual(savedDetails(view.current,0).parts.map(p=>p.amount),["10.00","25.00","20.00"]);
    view.continuous = true;
    view.search = f.page.draft.lines[0].drawing_no;
    await nextTick();
    assert.equal(view.filtered.length,1);
    assert.deepEqual([0,1,2].map(i=>savedDetails(view.current,i).price),[1300.18,1250,1100]);
    assert.deepEqual(savedDetails(view.current,0).parts.map(p=>p.amount),["233.51","1066.67"]);
    assert.deepEqual(savedDetails(view.current,1).parts,[]);
    assert.equal(view.save,undefined);
    assert.equal(JSON.stringify(f.page.draft),before);
  } finally {
    app.unmount();
    f.cleanup();
  }
});
