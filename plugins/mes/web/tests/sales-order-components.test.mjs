// Actual Vue SFC setup/actions in memory; all HTTP and dialogs are controlled substitutes.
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
const { createRenderer, reactive, nextTick } = require("vue");
const directory = fileURLToPath(new URL("../src/views/mes/", import.meta.url));
const bundle = await build({
  stdin: {
    contents: `export {default as Order} from './sales-orders/OrderPage.vue';export {default as History} from './quotations/HistoricalPrices.vue';export {default as Edit} from './sales-orders/CustomerOrderEdit.vue';export {default as Tiers} from './quotations/QuantityTiers.vue';export {default as Project} from './components/ProductionOrderEditor.vue';export {default as Batch} from './components/ProductionProductBatch.vue';export {default as Drawings} from './components/ProductionDrawingBatch.vue';`,
    resolveDir: directory,
  },
  bundle: true,
  write: false,
  platform: "node",
  format: "cjs",
  external: ["vue"],
  plugins: [
    {
      name: "order-fixture",
      setup(builder) {
        const mocks = {
          "vue-router": `export const useRoute=()=>globalThis.__orderFixture.route;export const useRouter=()=>globalThis.__orderFixture.router;`,
          "element-plus": `export const ElMessage={success:t=>globalThis.__orderFixture.messages.push(t),warning:t=>globalThis.__orderFixture.messages.push(t)};export const ElMessageBox={confirm:async()=>{if(globalThis.__orderFixture.cancel)throw 'cancel';},prompt:async()=>({value:'取消测试'})};`,
          "@/utils/http": `export const http={request:(...args)=>globalThis.__orderFixture.request(...args)};export const getHttpErrorMessage=(e,fallback)=>e?.message || fallback;`,
          "@/utils/message": `export const actionMessage=text=>globalThis.__orderFixture.messages.push(text);export const message=actionMessage;`,
          "@/utils/todoRefresh": `export const notifyTodosChanged=()=>{};`,
          "@/utils/auth": `export const getToken=()=>({userId:'user'});export const hasPerms=()=>true;`,
          "@plugins/mes/web/src/api/mes": `
            export const getMesProductOptions=async (keyword)=>globalThis.__orderFixture.catalog?.[keyword] || [];
            export const previewMesProductionProducts=async()=>({data:globalThis.__orderFixture.excelPreview});
            export const mesProductionProductTemplate="/api/mes/production-order-product-import/template";
            export const createMesProductionOrder=async (body)=>globalThis.__orderFixture.calls.push(body);
            export const updateMesProductionOrder=async (id,body)=>globalThis.__orderFixture.calls.push({id,...body});
            export const getMesOrgOptions=async()=>[];`,
          "@plugins/mes/web/src/api/mesArchives": `export const archiveOptions=async()=>[];`,
          "@/api/systemFile": `export const uploadFile=async file=>({id:file.name});export const discardFile=async()=>{};`,
        };
        builder.onResolve({ filter: /.*/ }, (args) => {
          if (mocks[args.path]) return { path: args.path, namespace: "mock" };
          if (args.path.startsWith("@/components/"))
            return { path: "empty", namespace: "mock" };
        });
        builder.onLoad({ filter: /.*/, namespace: "mock" }, (args) => ({
          contents: mocks[args.path] || "export default {};",
          loader: "ts",
        }));
        builder.onLoad({ filter: /\.vue$/ }, (args) => {
          if (
            !/(OrderPage|HistoricalPrices|CustomerOrderEdit|QuantityTiers|ProductionOrderEditor|ProductionProductBatch|ProductionDrawingBatch)\.vue$/.test(
              args.path,
            )
          )
            return { contents: "export default {};", loader: "ts" };
          const { descriptor } = parse(readFileSync(args.path, "utf8"));
          return {
            contents: compileScript(descriptor, { id: "order-flow" }).content,
            loader: "ts",
            resolveDir: path.dirname(args.path),
          };
        });
      },
    },
  ],
});
const module = { exports: {} };
new Function("require", "module", "exports", bundle.outputFiles[0].text)(
  require,
  module,
  module.exports,
);
const { Order, History, Edit, Tiers, Project, Batch, Drawings } = module.exports;
for (const component of [Order, History, Edit, Tiers, Project, Batch, Drawings]) component.render = () => null;
const renderer = createRenderer({
  createElement: () => ({ children: [] }),
  createText: (text) => ({ text }),
  createComment: (text) => ({ text }),
  insert: (node, parent) => parent.children.push(node),
  remove() {},
  patchProp() {},
  setText() {},
  setElementText() {},
  parentNode: () => null,
  nextSibling: () => null,
});
async function flush() {
  for (let i = 0; i < 12; i++) {
    await Promise.resolve();
    await nextTick();
  }
}
function source(index) {
  return {
    id: `line-${index}`,
    quotation_id: "quote",
    quotation_version_no: 7,
    quote_no: "BJ-1",
    revision: 1,
    org_id: "org",
    customer_id: "customer",
    customer_name_snapshot: "客户A",
    currency: "EUR",
    drawing_no: `P-${index}`,
    drawing_revision: "A",
    description: "零件",
    material: "6082",
    quantity: "10",
    unit_price: "12.80",
    unit_name: "件",
    lead_days: 14,
    quantity_tiers: [
      { id: `tier-${index}`, quantity: "50", unit_price: "8.00" },
    ],
  };
}
async function fixture(component = Order, props = {}, options = {}) {
  const f = (globalThis.__orderFixture = {
    route: reactive({
      path: "/mes/sales-orders",
      fullPath: "/mes/sales-orders?new=1&quote_id=quote",
      query: options.query || { new: "1", quote_id: "quote" },
    }),
    sources:
      options.sources || Array.from({ length: 120 }, (_, i) => source(i + 1)),
    calls: [],
    paths: [],
    messages: [],
    cancel: false,
    orders: {},
    failPost: false,
  });
  f.router = {
    push: async (target) => {
      f.paths.push(target);
    },
    replace: async (target) => {
      f.paths.push(target);
      f.route.path = target.path;
      f.route.query = target.query || {};
      f.route.fullPath =
        target.path + "?" + new URLSearchParams(target.query || {});
    },
  };
  f.request = async (method, url, options = {}) => {
    if (url === "/api/mes/production-drawing-limits")
      return {data: {pdf: 50, model: 100, dxf: 30, other: 20}};
    f.calls.push({ method, url, ...structuredClone(options) });
    if (url.includes("historical-prices"))
      return {
        code: 0,
        data: { items: f.history || [], total: f.history?.length || 0 },
      };
    if (url.endsWith("/production-defaults"))
      return {
        code: 0,
        data: f.defaults || { lines: [], unit_names: { piece: "件" } },
      };
    if (url.endsWith("/source-customers")) {
      const keyword = (options.params?.keyword || "").toLowerCase();
      return {
        code: 0,
        data: [
          ...new Map(
            f.sources.map((row) => [
              row.customer_id,
              { id: row.customer_id, name: row.customer_name_snapshot },
            ]),
          ).values(),
        ].filter((row) => row.name.toLowerCase().includes(keyword)),
      };
    }
    if (url.endsWith("/sources")) {
      const {
        page = 1,
        page_size = 20,
        customer_id,
        quotation_id,
        keyword = "",
      } = options.params || {};
      const rows = f.sources.filter(
        (row) =>
          (!customer_id || row.customer_id === customer_id) &&
          (!quotation_id || row.quotation_id === quotation_id) &&
          (!keyword ||
            row.drawing_no.includes(keyword) ||
            row.quote_no.includes(keyword)),
      );
      if (f.sourceWait) await f.sourceWait(options.params);
      return {
        code: 0,
        data: {
          items: rows.slice((page - 1) * page_size, page * page_size),
          total: rows.length,
        },
      };
    }
    if (method === "put")
      return {
        code: 0,
        data: { ...f.currentOrder, ...options.data, id: "order" },
      };
    if (method === "post") {
      if (f.failPost) throw Error("暂时失败");
      if (url.endsWith("/approve")) {
        const automatic = options.data.is_auto_generate;
        f.currentOrder = {
          ...f.currentOrder,
          status_code: "approved",
          version_no: options.data.version_no + 1,
          remaining_count: automatic ? 0 : f.currentOrder.remaining_count,
          productions: automatic ? [{ production_order_id: "generated" }] : [],
        };
        return { code: 0, data: f.currentOrder };
      }
      if (url.endsWith("/release"))
        return {
          code: 0,
          data: {
            ...f.currentOrder,
            remaining_count: 0,
            productions: [
              {
                id: "batch",
                production_order_id: "project",
                production_order_no: "PO-1",
                lines: options.data.lines,
              },
            ],
          },
        };
      const order = {
        id: "order",
        order_no: "SO-1",
        version_no: 1,
        currency: "EUR",
        status_code: "confirmed",
        lines: options.data.lines,
        productions: [],
      };
      f.orders.order = order;
      return { code: 0, data: order };
    }
    return {
      code: 0,
      data: f.orders[url.split("/").at(-1)] || { items: [], total: 0 },
    };
  };
  const app = renderer.createApp(component, props),
    vm = app.mount({ children: [] });
  await flush();
  return { f, state: vm.$.setupState, stop: () => app.unmount() };
}

test("header selects and clears only its page while preserving cross-page choices and edits", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.choose(state.sources[0], true);
    state.choices["line-1"].quantity = 3;
    assert.equal(state.pageSelectedCount, 1);
    state.choosePage(true);
    assert.equal(state.pageSelectedCount, 20);
    state.sourcePage = 2;
    await state.loadSources();
    assert.equal(state.pageSelectedCount, 0);
    state.choosePage(true);
    assert.equal(state.selected.length, 40);
    state.choosePage(false);
    assert.equal(state.selected.length, 20);
    assert.equal(state.pageSelectedCount, 0);
    state.choosePage(true);
    for (let page = 3; page <= 6; page++) {
      state.sourcePage = page;
      await state.loadSources();
      state.choosePage(true);
    }
    assert.equal(state.selected.length, 120);
    assert.equal(state.choices["line-1"].quantity, 3);
    assert.equal(
      f.calls.filter((c) => c.url.endsWith("/sources") && c.params.customer_id)
        .length,
      6,
    );
  } finally {
    stop();
  }
});

test("new order requires a customer before querying or selecting quotation goods", async () => {
  const { f, state, stop } = await fixture(Order, {}, { query: { new: "1" } });
  try {
    assert.equal(state.sourceCustomer, null);
    assert.equal(state.sources.length, 0);
    assert.equal(
      f.calls.some((call) => call.url.endsWith("/sources")),
      false,
    );
    await state.loadSources();
    state.choose(f.sources[0], true);
    assert.equal(state.selected.length, 0);
    await assert.rejects(state.confirmOrder(), /先选择客户/);
    await state.changeCustomer("customer");
    assert.equal(state.sourceCustomer.id, "customer");
    assert.equal(state.sources.length, 20);
    assert.equal(
      f.calls.filter((call) => call.url.endsWith("/sources")).at(-1).params
        .customer_id,
      "customer",
    );
  } finally {
    stop();
  }
});

test("quotation entry preselects its customer and lists goods from all that customer's quotations", async () => {
  const rows = [
    source(1),
    { ...source(2), quotation_id: "second-quote", quote_no: "BJ-2" },
    {
      ...source(3),
      quotation_id: "other-quote",
      customer_id: "other",
      customer_name_snapshot: "客户B",
    },
  ];
  const { f, state, stop } = await fixture(Order, {}, { sources: rows });
  try {
    assert.equal(state.sourceCustomer.id, "customer");
    assert.equal(state.sources.length, 2);
    assert.deepEqual(
      state.sources.map((row) => row.quotation_id),
      ["quote", "second-quote"],
    );
    const query = f.calls
      .filter((call) => call.url.endsWith("/sources"))
      .at(-1).params;
    assert.equal(query.customer_id, "customer");
    assert.equal(query.quotation_id, undefined);
    state.choosePage(true);
    assert.equal(state.selected.length, 2);
    state.sourceKeyword = "BJ-2";
    await state.loadSources();
    assert.equal(state.sources.length, 1);
    assert.equal(state.selected.length, 2);
  } finally {
    stop();
  }
});

test("switching customer confirms clearing choices and cancellation preserves entered deal values", async () => {
  const rows = [
    source(1),
    {
      ...source(2),
      customer_id: "other",
      customer_name_snapshot: "客户B",
      quotation_id: "other-quote",
    },
  ];
  const { f, state, stop } = await fixture(Order, {}, { sources: rows });
  try {
    state.choose(state.sources[0], true);
    state.selected[0].quantity = 3;
    const key = state.requestKey;
    f.cancel = true;
    await state.changeCustomer("other");
    assert.equal(state.sourceCustomer.id, "customer");
    assert.equal(state.selected[0].quantity, 3);
    assert.equal(state.requestKey, key);
    f.cancel = false;
    await state.changeCustomer("other");
    assert.equal(state.sourceCustomer.id, "other");
    assert.equal(state.selected.length, 0);
    assert.notEqual(state.requestKey, key);
    assert.equal(state.sources[0].customer_id, "other");
    await state.changeCustomer("");
    assert.equal(state.sources.length, 0);
    assert.equal(state.sourceTotal, 0);
    assert.equal(state.sourceCustomer, null);
  } finally {
    stop();
  }
});

test("remote customer search preserves the selected option and late goods responses are discarded", async () => {
  const rows = [
    source(1),
    {
      ...source(2),
      customer_id: "other",
      customer_name_snapshot: "客户B",
      quotation_id: "other-quote",
    },
  ];
  const { f, state, stop } = await fixture(Order, {}, { sources: rows });
  let release;
  try {
    await state.loadSourceCustomers("客户B");
    assert.equal(state.customerOptions.length, 2);
    const wait = new Promise((resolve) => {
      release = resolve;
    });
    f.sourceWait = async (params) => {
      if (params.customer_id === "customer") await wait;
    };
    const stale = state.loadSources();
    await flush();
    await state.changeCustomer("other");
    release();
    await stale;
    assert.equal(state.sourceCustomer.id, "other");
    assert.equal(state.sources[0].customer_id, "other");
    assert.equal(state.sourceTotal, 1);
  } finally {
    release?.();
    stop();
  }
});

test("tier selection fills its price and confirmed goods are posted as one customer order", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.choose(state.sources[0], true);
    state.choose(state.sources[1], true);
    const selected = state.choices["line-1"];
    selected.tier_id = "tier-1";
    state.tierChanged(selected);
    assert.equal(selected.quantity, 50);
    assert.equal(selected.unit_price, 8);
    assert.equal(state.originalPrice(selected), 8);
    await state.confirmOrder();
    await flush();
    const writes = f.calls.filter((c) => c.method === "post");
    assert.equal(writes.length, 1);
    assert.equal(writes[0].data.lines.length, 2);
    assert.equal(writes[0].data.lines[0].quotation_tier_id, "tier-1");
    assert.equal(writes[0].data.lines[0].quotation_version_no, 7);
    assert.equal(f.paths.at(-1).query.order_id, "order");
  } finally {
    stop();
  }
});

test("main quote is visibly selected, switching back restores its quantity and price, and posts no tier UUID", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.sources[1].quantity_tiers = [];
    state.choose(state.sources[0], true);
    state.choose(state.sources[1], true);
    const row = state.choices["line-1"];
    const main = state.tierOptions(row.source)[0];
    assert.ok(main.value && row.tier_id === main.value);
    assert.equal(main.label, "10 件 / 12.80 EUR");
    assert.deepEqual(state.tierOptions(state.sources[1]), [main]);
    row.tier_id = "tier-1";
    state.tierChanged(row);
    assert.equal(row.quantity, 50);
    assert.equal(row.unit_price, 8);
    row.is_price_confirmed = true;
    row.tier_id = main.value;
    state.tierChanged(row);
    assert.equal(row.quantity, 10);
    assert.equal(row.unit_price, 12.8);
    assert.equal(state.originalPrice(row), 12.8);
    assert.equal(row.is_price_confirmed, false);
    await state.confirmOrder();
    const write = f.calls.find((call) => call.method === "post");
    assert.equal(write.data.lines[0].quotation_tier_id, null);
    assert.equal(write.data.lines[1].quotation_tier_id, null);
  } finally {
    stop();
  }
});

test("failed confirmation preserves its idempotency key and cancellation writes nothing", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.choose(state.sources[0], true);
    f.cancel = true;
    await assert.rejects(state.confirmOrder());
    assert.equal(f.calls.filter((c) => c.method === "post").length, 0);
    f.cancel = false;
    f.failPost = true;
    await assert.rejects(state.confirmOrder());
    const key = f.calls.at(-1).data.idempotency_key;
    f.failPost = false;
    await state.confirmOrder();
    assert.equal(
      f.calls.filter((c) => c.method === "post").at(-1).data.idempotency_key,
      key,
    );
  } finally {
    stop();
  }
});

test("discount recalculates against each quote tier and manual price cannot undercut seven tenths", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.choose(state.sources[0], true);
    const row = state.choices["line-1"];
    assert.equal(row.discount_rate, "1");
    row.discount_rate = "0.9";
    state.applyDiscount(row, state.originalPrice(row));
    assert.equal(row.unit_price, 11.52);
    assert.equal(row.adjustment_reason, "订单折扣：九折");
    row.tier_id = "tier-1";
    state.tierChanged(row);
    assert.equal(row.quantity, 50);
    assert.equal(row.unit_price, 7.2);
    assert.equal(state.originalPrice(row), 8);
    row.is_price_confirmed = true;
    await state.confirmOrder();
    const call = f.calls.find((value) => value.method === "post");
    assert.equal(call.data.lines[0].discount_rate, "0.9");
    assert.equal(call.data.lines[0].unit_price, 7.2);
  } finally {
    stop();
  }
  const second = await fixture();
  try {
    second.state.choose(second.state.sources[0], true);
    const row = second.state.choices["line-1"];
    row.discount_rate = "manual";
    row.unit_price = 8.95;
    await assert.rejects(second.state.confirmOrder(), /七折/);
    assert.equal(
      second.f.calls.some((value) => value.method === "post"),
      false,
    );
    assert.equal(second.state.discountPrice("0.03", "0.7"), 0.03);
    assert.equal(second.state.discountPrice("1.01", "0.95"), 0.96);
  } finally {
    second.stop();
  }
});

test("mixed customers cannot be selected by the page header and no partial choice is retained", async () => {
  const { f, state, stop } = await fixture();
  try {
    f.sources[10].customer_id = "other";
    state.choosePage(true);
    assert.match(f.messages.at(-1), /客户/);
    assert.equal(state.selected.length, 0);
    state.choose(f.sources[0], true);
    state.choose(f.sources[10], true);
    assert.equal(state.selected.length, 1);
  } finally {
    stop();
  }
});

test("confirmation requires order review before opening or submitting production", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.order = f.currentOrder = {
      id: "order",
      version_no: 1,
      status_code: "confirmed",
      can_approve: true,
      remaining_count: 1,
      productions: [],
      lines: [{ id: "a", remaining_quantity: "10", unit_name_snapshot: "件" }],
    };
    await assert.rejects(state.startRelease(), /审核/);
    await assert.rejects(state.release(), /审核/);
    assert.equal(
      f.calls.some(call => call.url.endsWith("/production-defaults") || call.url.endsWith("/release")),
      false,
    );
    state.openApproval();
    state.autoGenerate = false;
    await state.approveOrder();
    assert.equal(state.order.status_code, "approved");
    assert.deepEqual(f.calls.find(call => call.url.endsWith("/approve")).data, {
      version_no: 1,
      is_auto_generate: false,
    });
    await state.startRelease();
    assert.equal(state.releaseOpen, true);
  } finally {
    stop();
  }
});

test("whole-order approval defaults to automatic generation without submitting a second request", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.order = f.currentOrder = {
      id: "order",
      version_no: 1,
      status_code: "confirmed",
      can_approve: true,
      remaining_count: 1,
      productions: [],
    };
    state.openApproval();
    assert.equal(state.autoGenerate, true);
    await state.approveOrder();
    assert.deepEqual(f.calls.find(call => call.url.endsWith("/approve")).data, {
      version_no: 1,
      is_auto_generate: true,
    });
    assert.equal(state.order.productions[0].production_order_id, "generated");
    assert.equal(state.order.remaining_count, 0);
    assert.equal(state.approvalOpen, false);
    assert.equal(f.calls.some(call => call.url.endsWith("/release")), false);
  } finally {
    stop();
  }
});

test("production compares actual units and needs no extra confirmation when they match", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.order = f.currentOrder = {
      id: "order",
      version_no: 3,
      status_code: "approved",
      lines: [
        { id: "a", remaining_quantity: "10", unit_name_snapshot: "件" },
        { id: "b", remaining_quantity: "20", unit_name_snapshot: "件" },
      ],
      productions: [],
    };
    await state.startRelease();
    await assert.rejects(state.release(), /货品/);
    state.releaseRows.forEach((row) => {
      row.product_item_id = "material";
      row.product_unit_code = "kg";
    });
    await assert.rejects(state.release(), /单位/);
    state.releaseRows.forEach((row) => (row.product_unit_code = "piece"));
    await state.release();
    assert.equal(state.releaseOpen, false);
    const writes = f.calls.filter((c) => c.method === "post");
    assert.equal(writes.length, 1);
    assert.equal(writes[0].data.lines.length, 2);
    assert.equal(writes[0].data.lines[0].quantity, 10);
    assert.equal("is_unit_confirmed" in writes[0].data, false);
    assert.equal(state.order.productions.length, 1);
  } finally {
    stop();
  }
});

test("historical references require same currency and explicit confirmation, and preserve customer requirements", async () => {
  const { f, state, stop } = await fixture(History, {
    currency: "EUR",
    customerId: "customer",
    editable: true,
  });
  try {
    const line = reactive({
      drawing_no: "P-1",
      drawing_revision: "B",
      quantity: 10,
      customer_material: "客户材料",
      quoted_material: "",
      weight_kg: null,
      unit_price: null,
      engineering_note: "",
    });
    state.open(line);
    await flush();
    const historical = {
      quote_no: "BJ-OLD",
      revision: 2,
      drawing_no: "P-1",
      drawing_revision: "A",
      quantity: "50",
      customer_material: "旧材料",
      quoted_material: "6082",
      weight_kg: "0.5",
      unit_price: "8",
      currency: "CNY",
    };
    await state.apply(historical);
    assert.equal(line.unit_price, null);
    historical.currency = "EUR";
    f.cancel = true;
    await state.apply(historical);
    assert.equal(line.unit_price, null);
    f.cancel = false;
    await state.apply(historical);
    assert.equal(line.unit_price, 8);
    assert.equal(line.customer_material, "客户材料");
    assert.equal(line.quantity, 10);
    assert.match(line.engineering_note, /BJ-OLD R2/);
    assert.equal(state.visible, false);
  } finally {
    stop();
  }
});

test("order editing submits only editable deal fields and its current version", async () => {
  const order = {
    id: "order",
    version_no: 4,
    customer_po_no: "PO-A",
    note: "",
    lines: [
      {
        id: "line",
        drawing_no_snapshot: "P1",
        quantity: "10",
        unit_price: "12.80",
        original_unit_price_snapshot: "12.80",
        due_date: "2026-12-01",
      },
    ],
  };
  const saved = [];
  const { f, state, stop } = await fixture(Edit, {
    order,
    onSaved: (value) => saved.push(value),
  });
  try {
    f.currentOrder = order;
    state.rows[0].quantity = 6;
    state.rows[0].unit_price = 11;
    state.rows[0].is_price_confirmed = true;
    state.rows[0].adjustment_reason = "客户确认优惠";
    await state.save();
    const request = f.calls.find((call) => call.method === "put");
    assert.equal(request.data.version_no, 4);
    assert.equal(request.data.lines[0].unit_price, 11);
    assert.equal(request.data.lines[0].adjustment_reason, "客户确认优惠");
    assert.equal(
      "original_unit_price_snapshot" in request.data.lines[0],
      false,
    );
    assert.equal(order.lines[0].unit_price, "12.80");
    assert.equal(saved.length, 1);
  } finally {
    stop();
  }
});

test("quantity editor emits distinct valid tiers without mutating props and respects the five-tier limit", async () => {
  const line = reactive({
    quantity: 999999.999,
    unit_name: "件",
    unit_price: null,
    quantity_tiers: [],
  });
  const { state, stop } = await fixture(Tiers, {
    line,
    business: true,
    price: false,
    currency: "EUR",
    onPrimary: (value) => Object.assign(line, value),
    onUpdate: (value) => (line.quantity_tiers = value),
  });
  try {
    for (let i = 0; i < 5; i++) state.add();
    assert.equal(line.quantity_tiers.length, 4);
    assert.equal(new Set(line.quantity_tiers.map((t) => t.quantity)).size, 4);
    assert.ok(
      line.quantity_tiers.every((t) => t.quantity > 0 && t.quantity <= 1000000),
    );
    state.change(0, { quantity: 100 });
    state.remove(0);
    assert.equal(line.quantity, 100);
    assert.equal(line.quantity_tiers.length, 4);
    state.change(1, { quantity: 50 });
    state.remove(2);
    assert.equal(line.quantity_tiers[0].quantity, 50);
    assert.equal(line.quantity_tiers.length, 3);
  } finally {
    stop();
  }
});

test("production defaults fill existing items and units, and mark missing goods for transactional creation", async () => {
  const { f, state, stop } = await fixture();
  try {
    state.order = f.currentOrder = {
      id: "order",
      version_no: 3,
      status_code: "approved",
      lines: [
        {
          id: "a",
          drawing_no_snapshot: "P1",
          description_snapshot: "连接板",
          remaining_quantity: "10",
          unit_name_snapshot: "件",
        },
        {
          id: "b",
          drawing_no_snapshot: "P2",
          remaining_quantity: "20",
          unit_name_snapshot: "件",
        },
      ],
      productions: [],
    };
    f.defaults = {
      unit_names: { piece: "件" },
      lines: [
        {
          order_line_id: "a",
          product_item_id: null,
          item_no: "P1",
          item_name: "连接板",
          unit_code: "piece",
          unit_name: "件",
          match_status: "not_found",
          is_create_product: true,
          can_create: true,
        },
        {
          order_line_id: "b",
          product_item_id: "existing",
          item_no: "P2",
          item_name: "法兰盘",
          unit_code: "piece",
          unit_name: "件",
          match_status: "matched",
          is_create_product: false,
          can_create: true,
        },
      ],
    };
    await state.startRelease();
    assert.equal(state.releaseRows[0].is_create_product, true);
    assert.equal(state.releaseRows[0].product_unit_code, "piece");
    assert.equal(state.releaseRows[1].product_item_id, "existing");
    assert.equal(state.releaseRows[1].unit, "件");
    assert.match(state.releaseRows[1].initial_option.label, /P2/);
    await state.release();
    const request = f.calls.find((call) => call.url.endsWith("/release"));
    assert.equal(request.data.lines[0].is_create_product, true);
    assert.equal(request.data.lines[0].product_item_id, null);
    assert.equal(request.data.lines[0].product_unit_code, "piece");
    assert.equal(request.data.lines[1].product_item_id, "existing");
  } finally {
    stop();
  }
});

test("batch selection keeps goods across separate searches", async () => {
  const added = [];
  const { f, state, stop } = await fixture(Batch, { onAdd: rows => added.push(rows) });
  try {
    f.catalog = {
      "": [{ value: "A", label: "0001 · 连接板", unit: "pcs" }],
      bracket: [{ value: "B", label: "0002 · 支架", unit: "pcs" }],
    };
    state.visible = true;
    await flush();
    state.selected = ["A"];
    await state.search("bracket");
    state.selected = ["A", "B"];
    state.quantity = 3;
    state.addCatalog();
    assert.deepEqual(added[0].map(row => [row.product_item_id, row.planned_quantity]), [["A", 3], ["B", 3]]);
  } finally {
    stop();
  }
});

test("sales-generated project allows single and batch additions and preserves its customer", async () => {
  const { f, state, stop } = await fixture(Project, {
    purpose: "edit",
    initialProject: {
      id: "project", org_id: "org", version_no: 1, project_name: "项目",
      is_sales_order_linked: true, customer_id: "order-customer", customer_name: "订单客户",
      production_order_no: "PO", orders: [{ work_order_no: "PO-001" }, { work_order_no: "PO-003" }],
    },
  });
  try {
    state.visible = true;
    await nextTick();
    const goods = id => ({
      product_item_id: id, planned_quantity: 2, work_order_no: "", operations: [],
      priority_code: "normal",
    });
    assert.equal(state.canAddProducts, true);
    assert.equal(state.customerLocked, true);
    state.selectCustomer({ value: "other-customer" });
    state.openBatch();
    assert.equal(state.batchVisible, true);
    state.addBatch([goods("A"), goods("B")]);
    state.configure();
    state.configured({ ...state.product, product_item_id: "C" });
    state.products[0].planned_quantity = 7;
    await state.submit();
    assert.equal(f.calls[0].customer_id, "order-customer");
    assert.deepEqual(f.calls[0].products.map(row => [row.product_item_id, row.work_order_no, row.planned_quantity, row.publish]), [
      ["A", "PO-002", 7, false], ["B", "PO-004", 2, false], ["C", "PO-005", 1, false],
    ]);
  } finally {
    stop();
  }
});

test("Excel adds more than 100 goods and the project submits the complete list", async () => {
  const project = await fixture(Project);
  const batch = await fixture(Batch, { onAdd: project.state.addBatch });
  try {
    project.state.visible = true;
    await nextTick();
    Object.assign(project.state.form, {
      org_id: "org", production_order_no: "DEMO", project_name: "批量测试",
    });
    batch.state.visible = true;
    await flush();
    const size = 1201;
    batch.f.excelPreview = {
      errors: [],
      items: Array.from({ length: size }, (_, index) => ({
        row_no: index + 2, product_item_id: `product-${index}`,
        item_no: String(index).padStart(5, "0"), item_name: "货品",
        planned_quantity: "2",
      })),
    };
    const input = { files: [{ name: "batch.xlsx", size: 5000 }], value: "batch.xlsx" };
    await batch.state.loadExcel({ target: input });
    batch.state.addExcel();
    assert.equal(project.state.products.length, size);
    await project.state.submit();
    const products = batch.f.calls[0].products;
    assert.equal(products.length, size);
    assert.equal(new Set(products.map(row => row.work_order_no)).size, size);
    assert.equal(products.at(-1).work_order_no, "DEMO-1201");
  } finally {
    batch.stop();
    project.stop();
  }
});

test("Excel new goods retain their catalog draft through project submission without a new flag", async () => {
  const project = await fixture(Project);
  const batch = await fixture(Batch, { onAdd: project.state.addBatch });
  try {
    project.state.visible = true;
    await nextTick();
    Object.assign(project.state.form, { org_id: "org", production_order_no: "PO", project_name: "项目" });
    batch.state.visible = true;
    await flush();
    batch.f.excelPreview = { errors: [], items: [
      { row_no: 2, product_item_id: null, item_no: "213123", item_name: "qwe", unit_code: "piece", planned_quantity: "4", processing_type_code: "outsourced" },
      { row_no: 3, product_item_id: "existing-id", item_no: "P2", item_name: "旧件", unit_code: "kg", planned_quantity: "2" },
      { row_no: 4, product_item_id: "buy-id", item_no: "P3", item_name: "采购件", unit_code: "kg", planned_quantity: "1",
        processing_type_code: "purchased", priority_code: "urgent", due_at: "2027-01-02T23:59:00+08:00" },
    ] };
    await batch.state.loadExcel({ target: { files: [{ name: "batch.xlsx", size: 100 }], value: "" } });
    batch.state.changeDueDate(batch.state.preview.items[0], {
      target: { value: "2027-01-01", reportValidity: () => true },
    });
    batch.state.addExcel();
    await project.state.submit();
    const rows = batch.f.calls[0].products;
    assert.deepEqual(rows[0].new_product, { item_no: "213123", item_name: "qwe", unit_code: "piece", specification: undefined });
    assert.deepEqual(rows.map(row => row.processing_type_code), ["outsourced", "in_house", "purchased"]);
    assert.deepEqual(rows.map(row => row.priority_code), ["normal", "normal", "urgent"]);
    assert.deepEqual(rows.map(row => row.due_at), ["2027-01-01T23:59:00+08:00", null, "2027-01-02T23:59:00+08:00"]);
    assert.equal(rows[0].product_item_id, "");
    assert.equal(rows[1].product_item_id, "existing-id");
    assert.equal(rows[1].new_product, null);
  } finally {
    batch.stop();
    project.stop();
  }
});

test("batch drawings pair with Excel goods and upload only on project save", async () => {
  const project = await fixture(Project);
  project.state.visible = true;
  await nextTick();
  Object.assign(project.state.form, { org_id: "org", production_order_no: "PO", project_name: "项目" });
  const batch = await fixture(Batch, { onAdd: project.state.addBatch });
  batch.state.preview = { errors: [], items: Array.from({length: 125}, (_, i) => ({
    item_no: "P" + i, item_name: "货品" + i, unit_code: "piece", planned_quantity: "1",
    product_item_id: i ? "id" + i : null,
  })) };
  batch.state.addExcel();
  const products = project.state.products;
  const drawings = await fixture(Drawings, { modelValue: true,
    products, numbers: project.state.draftNumbers,
    onApply: (index, files) => { products[index].drawing_files = files; },
  });
  try {
    drawings.state.addFiles(products.flatMap((_, i) => [
      { name: "货品" + i + ".step", size: 200, type: "application/step" },
      { name: "p" + i + ".PDF", size: 100, type: "application/pdf" },
    ]));
    assert.equal(drawings.state.review.ready.size, 125);
    assert.equal(drawings.state.pageRows.length, 20);
    assert.equal(products[0].drawing_files, undefined);
    drawings.state.apply();
    assert.equal(products[0].drawing_files[0].id, undefined);
    await project.state.submit();
    const rows = drawings.f.calls[0].products;
    assert.deepEqual(rows[124].drawing_attachment_ids, ["p124.PDF", "货品124.step"]);
    assert.deepEqual(rows[0].drawing_attachment_ids, ["p0.PDF", "货品0.step"]);
    assert.ok(!("drawing_match" in rows[0]));
  } finally {
    drawings.stop(); batch.stop(); project.stop();
  }
});

test("drawing pairs find embedded drawing numbers, preferring exact and rejecting partial or ambiguous matches", async () => {
  const {state, stop} = await fixture(Drawings, { modelValue: true,
    products: [
      {product_label: "P1 · DW-028-00 · 轴 / 钢"},
      {drawing_match: {item_no: "P2", item_name: "DW-026-00 · 支架"}},
      {new_product: {item_no: "P3", item_name: "定位板（A.02+）"}},
      {product_label: "P4 · P2 · 盖板"},
      {product_label: "P5 · 盖板 · DW-026-001"},
    ],
    numbers: ["O1", "O2", "O3", "O4", "O5"],
  });
  try {
    state.addFiles(["DW-026-00.pdf", "dw-026-00.STEP", "DW-028-00.pdf", "DW-028-00.stp",
      "A.02+.pdf", "P2.pdf", "盖板.pdf", "DW-028.pdf", "AX02+.stp", "钢.pdf"]
      .map(name => ({name, size: 100})));
    assert.deepEqual(state.entries.slice(0, 5).map(item => item.target), [1, 1, 0, 0, 2]);
    assert.ok(state.entries.slice(0, 5).every(item => item.method === "模糊匹配"));
    assert.equal(state.entries[5].target, 1);
    assert.equal(state.entries[5].method, "精确匹配");
    assert.equal(state.entries[6].reason, "匹配到多个货品");
    assert.ok(state.entries.slice(7).every(item => item.reason === "未匹配货品"));
    assert.equal(state.review.rows[0].issue, "同类文件重复");
    state.entries.splice(5);
    assert.equal(state.review.issues.length, 0);
    assert.equal(state.review.ready.get(1).length, 2);
  } finally { stop(); }
});

test("remove pending across pages keeps matched files and removes both sides of a conflict", async () => {
  const applied = [];
  const {state, stop} = await fixture(Drawings, { modelValue: true,
    products: [{product_label: "A · 件"}, {product_label: "B · 板"}],
    numbers: ["PO-001", "PO-002"], onApply: (...args) => applied.push(args),
  });
  try {
    state.addFiles(["A.pdf", "A.step", "B.pdf", "PO-002.pdf",
      ...Array.from({length: 23}, (_, i) => `extra${i}.pdf`),
    ].map(name => ({name, size: 100})));
    state.issuesOnly = true;
    await nextTick();
    state.page = 2;
    assert.equal(state.review.issues.length, 25);
    state.removePending();
    assert.equal(state.issuesOnly, false);
    assert.equal(state.page, 1);
    assert.deepEqual(state.entries.map(entry => entry.name), ["A.pdf", "A.step"]);
    state.apply();
    assert.equal(applied.length, 1);
    assert.equal(applied[0][0], 0);
  } finally { stop(); }
});

test("batch drawings require explicit resolution of duplicates, ambiguous and invalid files", async () => {
  const applied = [];
  const {state, stop} = await fixture(Drawings, { modelValue: true,
    products: [{new_product: {item_no: "A"}, drawing_files: [{kind:"pdf",name:"old.pdf"}]}, {product_label:"A · 件"}],
    numbers: ["PO-001", "PO-002"], onApply: (...args) => applied.push(args),
  });
  try {
    state.addFiles(["A.pdf", "PO-001.pdf", "PO-002.stp", "PO-002.step", "B.pdf", "C.exe", "D.pdf"]
      .map(name => ({name, size: name === "D.pdf" ? 51 * 1024 * 1024 : 100})));
    assert.deepEqual(state.review.issues.map(row => row.issue), [
      "匹配到多个货品", "已有同类附件", "同类文件重复", "同类文件重复",
      "未匹配货品", "不支持该图纸或模型格式", "D.pdf 超过上限 50 MB",
    ]);
    state.entries[0].target = 1;
    state.apply();
    assert.equal(applied.length, 0);
    state.entries = [state.entries[0], state.entries[2]];
    state.apply();
    assert.equal(applied.length, 1);
    assert.equal(applied[0][0], 1);
  } finally { stop(); }
});

test("incomplete Excel preview cannot be submitted as a product", async () => {
  const added = [];
  const { f, state, stop } = await fixture(Batch, { onAdd: rows => added.push(rows) });
  try {
    state.visible = true;
    await flush();
    f.excelPreview = { errors: [], items: [{ row_no: 2, product_item_id: null, item_no: "P1", item_name: "新件", unit_code: "", planned_quantity: "1" }] };
    await state.loadExcel({ target: { files: [{ name: "batch.xlsx", size: 100 }], value: "" } });
    assert.equal(state.incompleteRows.length, 1);
    state.addExcel();
    assert.equal(added.length, 0);
  } finally { stop(); }
});

test("production API serializes new and existing goods without conflicting identifiers", async () => {
  const apiBundle = await build({
    stdin: {
      contents: "export {createMesProductionOrder, updateMesProductionOrder} from './mes.ts'",
      resolveDir: fileURLToPath(new URL("../src/api/", import.meta.url)),
    },
    bundle: true, write: false, platform: "node", format: "cjs",
    plugins: [{ name: "http-fixture", setup(builder) {
      builder.onResolve({ filter: /^@\/utils\/http\/index$/ }, () => ({ path: "http", namespace: "fixture" }));
      builder.onLoad({ filter: /.*/, namespace: "fixture" }, () => ({
        contents: "export const http={request:(...args)=>globalThis.__productionRequest=args}",
      }));
    } }],
  });
  const api = { exports: {} };
  new Function("module", "exports", apiBundle.outputFiles[0].text)(api, api.exports);
  const payload = { org_id: "org", production_order_no: "PO", project_name: "项目", products: [
    { work_order_no: "PO-1", product_item_id: "", new_product: { item_no: "213123", item_name: "qwe", unit_code: "piece" }, planned_quantity: 4, operations: [] },
    { work_order_no: "PO-2", product_item_id: "existing-id", new_product: null, planned_quantity: 2, operations: [] },
  ] };
  await api.exports.createMesProductionOrder(payload);
  const sent = JSON.parse(JSON.stringify(globalThis.__productionRequest[2].data));
  assert.equal("product_item_id" in sent.products[0], false);
  assert.equal(sent.products[0].new_product.item_no, "213123");
  assert.equal(sent.products[1].product_item_id, "existing-id");
  await api.exports.updateMesProductionOrder("project", { ...payload, version_no: 1 });
  assert.equal("product_item_id" in globalThis.__productionRequest[2].data.products[0], false);
  delete globalThis.__productionRequest;
});

test("production drawing batch applies configured limits beyond the former 20 MB cap", async () => {
  const {state, stop} = await fixture(Drawings, { modelValue: true,
    products: [{product_label:"A · 件"}], numbers: ["PO-001"],
  });
  try {
    state.addFiles([{name:"A.pdf", size:50 * 1024 ** 2}, {name:"A.step", size:100 * 1024 ** 2}]);
    assert.equal(state.review.issues.length, 0);
    assert.equal(state.review.ready.get(0).length, 2);
    state.addFiles([{name:"B.dxf", size:30 * 1024 ** 2 + 1}]);
    assert.match(state.review.issues[0].issue, /30 MB/);
  } finally { stop(); }
});


test("终审提醒每次打开均加载最新版本，已审、取消和无权限不弹出终审", async () => {
  const { f, state, stop } = await fixture();
  try {
    const open = async (version, status, allowed) => {
      f.orders.order = {
        id: "order", version_no: version, status_code: status,
        can_approve: allowed, productions: [], lines: [], remaining_count: 1,
      };
      await f.router.replace({ path: "/mes/sales-orders", query: {
        order_id: "order", mode: "approve", notice_open: String(version),
      }});
      await flush();
      assert.equal(state.order.version_no, version);
      assert.equal(state.approvalOpen, allowed && status === "confirmed");
    };
    await open(1, "confirmed", true);
    await open(2, "confirmed", true);
    await open(3, "approved", false);
    await open(4, "confirmed", false);
    await open(5, "cancelled", false);
    assert.equal(f.calls.some(call => call.url.endsWith("/approve")), false);
  } finally {
    stop();
  }
});

test("primary price and extra tier prices update independently in the quantity editor", async () => {
  const line = reactive({ quantity: 100, unit_name: "件", unit_price: null,
    quantity_tiers: [{ quantity: 250, unit_price: null }, { quantity: 1000, unit_price: null }] });
  const { state, stop } = await fixture(Tiers, {
    line, business: false, price: true, currency: "CNY",
    onPrimary: value => Object.assign(line, value),
    onUpdate: value => (line.quantity_tiers = value),
  });
  try {
    [400, 350, 300].forEach((value, i) => state.change(i, { unit_price: value, engineering_unit_price: value }));
    assert.equal(line.unit_price, 400);
    assert.equal(line.engineering_unit_price, 400);
    assert.deepEqual(line.quantity_tiers.map(t => t.unit_price), [350, 300]);
  } finally {
    stop();
  }
});
