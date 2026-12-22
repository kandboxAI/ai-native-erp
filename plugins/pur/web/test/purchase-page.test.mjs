import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";

const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
const vue = require("vue");
const { parse, compileScript } = require("vue/compiler-sfc");
const ts = require("typescript");

function loadPage(path, dependencies, inlineTemplate = true) {
  const source = readFileSync(new URL(path, import.meta.url), "utf8");
  const { descriptor, errors } = parse(source, { filename: path });
  assert.deepEqual(errors, []);
  const script = compileScript(descriptor, { id: path, inlineTemplate });
  const output = ts.transpileModule(script.content, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
  }).outputText;
  const module = { exports: {} };
  const load = name => {
    if (name === "vue") return vue;
    if (name in dependencies) return dependencies[name];
    throw new Error(`Unexpected dependency: ${name}`);
  };
  new Function("require", "module", "exports", output)(load, module, module.exports);
  return module.exports.default;
}

function createHost() {
  const node = (type, text = "") => ({ type, text, children: [], parent: null, props: {} });
  function remove(child) {
    if (!child.parent) return;
    const siblings = child.parent.children;
    const index = siblings.indexOf(child);
    if (index >= 0) siblings.splice(index, 1);
    child.parent = null;
  }
  const renderer = vue.createRenderer({
    createElement: type => node(type),
    createText: text => node("#text", text),
    createComment: text => node("#comment", text),
    setText: (el, text) => { el.text = text; },
    setElementText: (el, text) => { el.text = text; el.children = []; },
    parentNode: el => el.parent,
    nextSibling: el => el.parent?.children[el.parent.children.indexOf(el) + 1] || null,
    insert(child, parent, anchor = null) {
      remove(child);
      const index = anchor ? parent.children.indexOf(anchor) : -1;
      parent.children.splice(index < 0 ? parent.children.length : index, 0, child);
      child.parent = parent;
    },
    remove,
    patchProp: (el, key, previous, value) => { el.props[key] = value; },
  });
  return { renderer, root: node("root") };
}

function textContent(node) {
  if (node.type === "#comment") return "";
  return node.text + node.children.map(textContent).join("");
}

function loadCutting(api, inlineTemplate = true, permissions = [], state = {}) {
  const router = { options: { history: { state } }, push: target => Object.assign(state, target) };
  const stub = { render: () => vue.h("span") };
  return loadPage("../src/views/pur/index.vue", {
    "vue-router": { useRouter: () => router, useRoute: () => ({ query: {} }) },
    "element-plus": { ElMessage: { success() {}, warning() {} }, ElMessageBox: {} },
    "@/utils/http": { getHttpErrorMessage: () => "错误" },
    "@/utils/auth": { hasPerms: key => permissions.includes(key) },
    "@/components/ActionButton/index.vue": stub,
    "@/components/ListPagination/index.vue": stub,
    "@plugins/pur/web/src/api/pur": api,
    "./OrderSheet.vue": stub,
    "./DrawingDownload.vue": stub,
    "./DrawingDialog.vue": stub,
  }, inlineTemplate);
}

test("合并采购按各工序材料和规格带出物料，重复候选留给采购人员选择", async t => {
  const data = ["6061铝合金", "7075铝合金"].map((material, i) => ({
    id: "W" + i, org_id: "A", material, specification: "62×42×12 mm",
    unit: "piece", quantity: 2, lines: [],
  }));
  const page = loadCutting({
    getDemands: async () => ({ data }),
    getOptions: async () => ({ data: { items: [], suppliers: [], warehouses: [] } }),
    getDemandItems: async (id, keyword) => ({
      data: {
        items: id === "W0" ? [{ id: "A" }] : [{ id: "B" }, { id: "C" }],
        matched_id: id === "W0" && keyword === undefined ? "A" : null,
      },
    }),
  }, false);
  const { renderer, root } = createHost();
  const app = renderer.createApp({ ...page, render: () => vue.h("div") });
  const desk = app.mount(root).$.setupState;
  t.after(() => app.unmount());
  await vue.nextTick();
  await desk.create(data);
  assert.equal(desk.dialog, "生成采购单");
  assert.deepEqual(desk.draft.map(row => row.item_id), ["A", ""]);
  assert.equal(desk.draft[1].item_name, "7075铝合金");
  assert.equal(desk.draft[1].specification, "62×42×12 mm");
  desk.draft[1].item_id = "C";
  await desk.searchItems(1, "7075");
  assert.equal(desk.draft[1].item_id, "C");
});

test("手填材料未匹配时，采购员勾选新建并确认采购才提交建档信息", async t => {
  const data = [{ id: "op", material: "7075航空铝", specification: "10×20", lines: [], quantity: 1 }];
  const requests = [];
  const page = loadCutting({
    getDemands: async () => ({ data }),
    getOptions: async () => ({ data: { items: [], suppliers: [], warehouses: [] } }),
    getDemandItems: async () => ({ data: { items: [], matched_id: null } }),
    perform: async (path, body) => {
      requests.push({ path, body });
      return { data: "CG1" };
    },
  }, false, ["pur:order:manage", "inventory_product:create"]);
  const { renderer, root } = createHost();
  const app = renderer.createApp({ ...page, render: () => vue.h("div") });
  const desk = app.mount(root).$.setupState;
  t.after(() => app.unmount());
  await desk.create(data);
  desk.supplier = "supplier";
  desk.expected = "2027-01-01";
  const entry = desk.draft[0];
  entry.price = 10;
  assert.equal(entry.create, false);
  await desk.submit();
  assert.equal(requests.length, 0);
  entry.create = true;
  entry.item_no = "R1";
  assert.equal(desk.creatingItems, true);
  assert.equal(requests.length, 0);
  await desk.submit();
  assert.equal(requests.length, 1);
  assert.equal(requests[0].path, "orders");
  assert.deepEqual(requests[0].body.lines[0].new_item, {
    item_no: "R1", item_name: "7075航空铝", specification: "10×20",
  });
});

test("合并采购成功后按返回单号打开新单，包含全部来源工单", async t => {
  const demands = ["W1", "W2"].map(id => ({ id, lines: [] }));
  const navigation = {};
  let data = demands;
  const page = loadCutting({
    getDemands: async () => ({ data }),
    perform: async () => {
      data = demands.map(d => ({ ...d, lines: [
        { order_id: "old", order_no: "CG1", closed: true },
        { order_id: "new", order_no: "CG2", remaining: 1, receipts: [] },
      ] }));
      return { data: "CG2" };
    },
  }, false, [], navigation);
  const { renderer, root } = createHost();
  const app = renderer.createApp({ ...page, render: () => vue.h("div") });
  const desk = app.mount(root).$.setupState;
  t.after(() => app.unmount());
  await vue.nextTick();
  desk.draft = demands.map(d => ({ d }));
  desk.dialog = "生成采购单";
  await desk.run("orders", {});
  assert.equal(desk.dialog, "");
  assert.equal(navigation.path, "/pur/orders");
  assert.equal(navigation.state.purchaseOrderId, "new");
  assert.equal(desk.data.filter(d => d.lines.some(l => l.order_id === navigation.state.purchaseOrderId)).length, 2);
});

function mountDesk(data = []) {
  const stub = { render: () => vue.h("span") };
  const cutting = loadCutting({ getDemands: async () => ({ data }) });
  const orders = loadPage("../src/views/pur/order/index.vue", {
    "../index.vue": { default: cutting, __esModule: true },
  });
  const { renderer, root } = createHost();
  const showOrders = vue.ref(false);
  const warnings = [];
  const app = renderer.createApp({
    render: () => vue.h(vue.BaseTransition, {
      mode: "out-in",
      onLeave: (el, done) => queueMicrotask(done),
    }, {
      default: () => vue.h(vue.KeepAlive, { include: ["PurCutting", "PurOrders"] }, [
        vue.h(showOrders.value ? orders : cutting, {
          key: showOrders.value ? "/pur/orders" : "/pur/cutting",
          frameInfo: {},
        }),
      ]),
    }),
  });
  app.config.warnHandler = message => warnings.push(message);
  app.directive("loading", {});
  app.component("ElCard", {
    setup: (_, { slots }) => () => vue.h("section", [slots.header?.(), slots.default?.()]),
  });
  for (const name of ["ElForm", "ElFormItem", "ElInput", "ElSelect", "ElOption", "ElDatePicker",
    "ElTable", "ElDialog", "ElLink", "ElTag"]) {
    app.component(name, { setup: (_, { slots }) => () => vue.h("div", slots.default?.()) });
  }
  app.component("ElButton", { render: () => vue.h("button") });
  app.component("ElTableColumn", stub);
  app.mount(root);
  return { app, root, showOrders, warnings };
}

test("材料下料和采购订单在页签缓存与切换动画下往返显示", async () => {
  const { app, root, showOrders, warnings } = mountDesk();
  await vue.nextTick();
  assert.match(textContent(root), /材料下料/);
  for (const [value, title] of [[true, "采购订单"], [false, "材料下料"], [true, "采购订单"]]) {
    showOrders.value = value;
    await vue.nextTick();
    await vue.nextTick();
    assert.match(textContent(root), new RegExp(title));
  }
  assert.deepEqual(warnings.filter(message => /Transition|non-props attributes/.test(message)), []);
  app.unmount();
});

test("两个页面查询期间重复提交只请求一次", async t => {
  for (const orders of [false, true]) {
    let calls = 0;
    const page = loadCutting({
      getDemands: async () => { calls++; return { data: [] }; },
    }, false);
    const { renderer, root } = createHost();
    const app = renderer.createApp({ ...page, render: () => vue.h("div") }, { orders });
    const desk = app.mount(root).$.setupState;
    t.after(() => app.unmount());
    await vue.nextTick();
    const initial = calls;
    const pending = desk.search();
    assert.equal(desk.busy, true);
    await desk.search();
    await pending;
    assert.equal(calls, initial + 1);
    assert.equal(desk.busy, false);
  }
});

test("两个页面按预计到货日期查询，包含起止日，支持单日、清空和重置", async t => {
  const data = ["2027-01-31", "2027-02-01", "2027-02-02", "2027-02-03", null].map(
    (expected_on, id) => ({
      id, lines: expected_on ? [{ id, order_id: String(id), expected_on, remaining: 1, receipts: [] }] : [],
    }),
  );
  const { app, root, showOrders } = mountDesk(data);
  t.after(() => app.unmount());
  function nodes(node) {
    return [node.props, ...node.children.flatMap(nodes)];
  }
  const range = () => nodes(root).find(p => p.type === "daterange");
  const ids = () => nodes(root).find(p => p.data).data.map(row => row.d.id);
  async function query() {
    await nodes(root).find(p => p.onSubmit).onSubmit({ preventDefault() {} });
    await vue.nextTick();
  }
  for (const orders of [false, true]) {
    showOrders.value = orders;
    await vue.nextTick();
    await vue.nextTick();
    await vue.nextTick();
    const all = orders ? [0, 1, 2, 3] : [0, 1, 2, 3, 4];
    range()["onUpdate:modelValue"](["2027-02-01", "2027-02-02"]);
    await vue.nextTick();
    assert.deepEqual(ids(), all);
    await query();
    assert.deepEqual(ids(), [1, 2]);
    range()["onUpdate:modelValue"](null);
    await query();
    assert.deepEqual(ids(), all);
    range()["onUpdate:modelValue"](["2027-02-02", "2027-02-02"]);
    await query();
    assert.deepEqual(ids(), [2]);
    await nodes(root).find(p => p["data-list-query"] === "reset").onClick();
    await vue.nextTick();
    assert.equal(range().modelValue, null);
    assert.deepEqual(ids(), all);
  }
});

test("材料下料和采购订单点击重置后清空筛选并恢复第一页", async t => {
  const data = Array.from({ length: 21 }, (_, id) => ({
    id, number: "WO" + id, lines: [{ id, order_id: String(id), supplier: "甲厂", remaining: 1, receipts: [] }],
  }));
  const { app, root, showOrders } = mountDesk(data);
  t.after(() => app.unmount());
  function nodes(node) {
    return [node.props, ...node.children.flatMap(nodes)];
  }
  for (const orders of [false, true]) {
    showOrders.value = orders;
    await vue.nextTick();
    await vue.nextTick();
    await vue.nextTick();
    const fields = () => nodes(root).filter(p => p.placeholder);
    const values = ["WO", "甲厂", "毛坯料", "待到货"];
    fields().forEach((field, i) => field["onUpdate:modelValue"](values[i]));
    await nodes(root).find(p => p.onSubmit).onSubmit({ preventDefault() {} });
    const pager = nodes(root).find(p => p["onUpdate:currentPage"]);
    pager["onUpdate:currentPage"](2);
    await vue.nextTick();
    assert.equal(nodes(root).find(p => p.data).data[0].d.id, 20);
    const reset = nodes(root).find(p => p["data-list-query"] === "reset");
    assert.equal(reset["native-type"], "button");
    await reset.onClick();
    await vue.nextTick();
    assert.deepEqual(fields().map(p => p.modelValue), ["", "", "", ""]);
    assert.equal(nodes(root).find(p => p.data).data[0].d.id, 0);
  }
});

test("采购订单按每张订单的供应商筛选，支持同工单重购和组合查询", async t => {
  const lines = ["甲厂", "甲厂二部", "甲厂"].map((supplier, id) => ({
    id, order_id: String(id), supplier, order_no: "CG" + id, remaining: 1, receipts: [],
  }));
  const { app, root, showOrders } = mountDesk([{ id: "W1", lines }]);
  t.after(() => app.unmount());
  await vue.nextTick();
  showOrders.value = true;
  await vue.nextTick();
  await vue.nextTick();
  function nodes(node) {
    return [node.props, ...node.children.flatMap(nodes)];
  }
  const supplier = nodes(root).find(p => p.placeholder === "全部供应商");
  const keyword = nodes(root).find(p => p.placeholder?.includes("工单"));
  assert.doesNotMatch(keyword.placeholder, /供应商/);
  async function query(name, text) {
    supplier["onUpdate:modelValue"](name);
    keyword["onUpdate:modelValue"](text);
    await nodes(root).find(p => p.onSubmit).onSubmit({ preventDefault() {} });
    await vue.nextTick();
    return nodes(root).find(p => p.data).data.map(row => row.line.order_no);
  }
  assert.deepEqual(await query("甲厂", ""), ["CG0", "CG2"]);
  assert.deepEqual(await query("甲厂", "cg2"), ["CG2"]);
  assert.deepEqual(await query("", "甲厂"), []);
  assert.deepEqual(await query("", ""), ["CG0", "CG1", "CG2"]);
});

test("材料下料按供应商精确筛选，可叠加关键词并清空", async t => {
  const data = ["甲厂", "甲厂二部", "甲厂", ""].map((supplier, id) => ({
    id, number: "WO" + id,
    lines: supplier ? [{ supplier, remaining: 1, receipts: [] }] : [],
  }));
  const { app, root } = mountDesk(data);
  t.after(() => app.unmount());
  await Promise.resolve();
  await vue.nextTick();
  function nodes(node) {
    return [node.props, ...node.children.flatMap(nodes)];
  }
  const fields = () => nodes(root);
  const ids = () => fields().find(p => p.data).data.map(row => row.d.id);
  const supplier = fields().find(p => p.placeholder === "全部供应商");
  const keyword = fields().find(p => p.placeholder?.includes("工单"));
  assert.deepEqual(fields().filter(p => p.label?.startsWith("甲厂")).map(p => p.value),
    ["甲厂", "甲厂二部"]);
  async function change(field, value) {
    field["onUpdate:modelValue"](value);
    await vue.nextTick();
  }
  async function query() {
    const button = fields().find(p => p["data-list-query"] === "search");
    assert.equal(button["native-type"], "submit");
    assert.equal(button.loading, undefined);
    assert.equal(button.onClick, undefined);
    await fields().find(p => p.onSubmit).onSubmit({ preventDefault() {} });
    await vue.nextTick();
  }
  await change(supplier, "甲厂");
  assert.deepEqual(ids(), [0, 1, 2, 3]);
  await query();
  assert.deepEqual(ids(), [0, 2]);
  await change(keyword, "wo2");
  await query();
  assert.deepEqual(ids(), [2]);
  await change(supplier, "");
  await change(keyword, "甲厂");
  await query();
  assert.deepEqual(ids(), []);
  await change(keyword, "");
  await query();
  assert.deepEqual(ids(), [0, 1, 2, 3]);
});


test("按采购单汇总，按非首行工单查询仍保留整单金额、收齐和入库进度", async t => {
  const line = { order_id: "merged", order_no: "CG-1", supplier: "甲厂", receipts: [], remaining: 0 };
  const data = [
    { id: "a", number: "WO-A", unit: "kg", lines: [{...line, id: "l1", amount: "10.01", accepted: 2}] },
    { id: "b", number: "WO-B", unit: "件", inspect: true, lines: [
      {...line, id: "l2", amount: "20.02", pending: 3},
      {...line, id: "l3", order_id: "other", order_no: "CG-2", closed: true, amount: 5},
    ] },
    { id: "c", number: "WO-C", lines: [{...line, id: "l4", amount: 9, remaining: 1}] },
  ];
  const page = loadCutting({ getDemands: async () => ({ data }) }, false, [], { purchaseOrderId: "merged" });
  const { renderer, root } = createHost();
  const app = renderer.createApp({ ...page, render: () => vue.h("div") }, { orders: true });
  const desk = app.mount(root).$.setupState;
  t.after(() => app.unmount());
  await vue.nextTick();
  await vue.nextTick();
  assert.equal(desk.sheet, "merged");
  assert.equal(desk.rows.length, 2);
  assert.equal(desk.rows[1].stage, "已退货");
  desk.keyword = "WO-B";
  desk.state = "待质检";
  await desk.search();
  assert.equal(desk.filtered.length, 1);
  const row = desk.filtered[0];
  assert.equal(row.entries.length, 3);
  assert.equal(row.amount, "39.03");
  assert.equal(row.received, 2);
  assert.equal(row.stored, 1);
  assert.equal(row.stage, "待质检");
  desk.keyword = "WO-A";
  desk.kind = "外采原料（半成品）";
  await desk.search();
  assert.equal(desk.filtered.length, 0);
});

test("到货、检验仅从采购订单执行，超量禁止提交，按选中明细与批次提交", async t => {
  const requests = [];
  const d = { id:"d", org_id:"org", unit:"件", lines:[] };
  const line = { id:"l", remaining:5, order_id:"p", receipts:[] };
  const batch = { id:"b", quantity:3, accepted:null };
  for (const orders of [false, true]) {
    const page = loadCutting({
      getDemands:async () => ({data:[]}),
      getOptions: async () => ({data:{warehouses:[{id:"wh",org_id:"org"}]}}),
      perform: async (path,body) => {requests.push({path,body}); return {data:null};},
    },false,["pur:order:manage","pur:order:inspect"]);
    const {renderer,root}=createHost();
    const app=renderer.createApp({...page,render:()=>vue.h("div")},{orders});
    const desk=app.mount(root).$.setupState;
    t.after(()=>app.unmount());
    await vue.nextTick();
    await desk.arrival(d,line);
    if (!orders) {
      assert.equal(desk.dialog,"");
      desk.inspect(d,batch);
      assert.equal(desk.dialog,"");
      continue;
    }
    assert.equal(desk.dialog,"到货登记");
    desk.delivery="P01";
    desk.arrivalInput="6";
    await desk.submit();
    assert.equal(requests.length,0);
    desk.arrivalInput="3";
    await desk.submit();
    assert.equal(requests[0].body.line_id,"l");
    assert.equal(requests[0].body.quantity,3);
    desk.inspect(d,batch);
    assert.equal(desk.dialog,"来料检验");
    await desk.submit();
    assert.equal(requests[1].body.receipt_id,"b");
    assert.equal(requests[1].body.accepted_quantity,3);
  }
});


test("采购详情仅展示当前订单的明细与批次，重购不混单，待检优先", t => {
  const stub = { render: () => vue.h("span") };
  const component = loadPage("../src/views/pur/OrderSheet.vue", {
    "@/components/ActionButton/index.vue": stub,
    "./DrawingDownload.vue": stub,
  }, false);
  const demands = [
    { id: "W1", lines: [
      { id: "old", order_id: "P1", amount: 100, closed: true, receipts: [{ id: "old-batch", accepted: 0 }] },
      { id: "new", order_id: "P2", amount: "50.25", receipts: [{ id: "stored", accepted: 1 }] },
    ] },
    { id: "W2", lines: [
      { id: "merged", order_id: "P2", amount: "10.05", receipts: [{ id: "pending", accepted: null }] },
    ] },
  ];
  const { renderer, root } = createHost();
  const app = renderer.createApp({ ...component, render: () => vue.h("div") }, {
    id: "P2", demands, canBuy: true, canInspect: true, dispositions: {}, status: () => "",
  });
  const sheet = app.mount(root).$.setupState;
  t.after(() => app.unmount());
  assert.deepEqual(sheet.rows.map(row => row.l.id), ["new", "merged"]);
  assert.deepEqual(sheet.receipts.map(row => row.batch.id), ["pending", "stored"]);
  assert.equal(sheet.total, "60.30");
  assert.equal(sheet.details.length, 2);
});
