import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { renderWorkOrderCard } from "../src/views/mes/work-orders/cardTemplate.ts";

const sample = {
  work_order_no: "P-2026-003",
  production_order_id: "project",
  product_item_no: "WL-02",
  product_item_name: "支架",
  planned_quantity: 1,
  released_at: "2026-12-10T16:00:00Z",
  due_at: "2026-12-24T15:59:00Z",
  material_name_snapshot: "透明PC",
  heat_treatment_snapshot: "退火",
  surface_treatment_snapshot: "抛光",
  note: "系统内部说明",
  product_note: "抽检 <3> & 复核",
  operations: [{ sequence_no: 1, operation_no: "10", operation_name: "加工",
    operation_description: "<script>1</script>" }],
};

const render = (overrides = {}) =>
  renderWorkOrderCard({ ...sample, ...overrides }, "data:image/png;base64,TEST");

test("批量打印按选择顺序分页并只调用一次打印，失败不输出部分卡片", async () => {
  const require = createRequire(new URL("../../../core/web/package.json", import.meta.url));
  const build = require("esbuild").buildSync({
    entryPoints: [fileURLToPath(new URL("../src/views/mes/work-orders/printCard.ts", import.meta.url))],
    bundle: true, write: false, format: "cjs", platform: "node",
    external: ["qrcode", "@plugins/mes/web/src/api/mes"],
  });
  const module = { exports: {} };
  const printed = [];
  const document = {
    createElement: () => ({ style: {}, setAttribute() {}, contentWindow: {
      addEventListener() {}, focus() {}, print() { printed.push("print"); },
    } }),
    body: { append(frame) { printed.push(frame.srcdoc); frame.onload(); } },
  };
  const mocks = name => name === "qrcode" ? { toDataURL: async no => "QR-" + no } : {
    async getMesWorkOrder(id) {
      if (id === "missing") throw Error();
      return { data: { ...sample, work_order_no: id } };
    },
  };
  new Function("module", "require", "document", "__PRODUCT_BRANDING__", build.outputFiles[0].text)(
    module, mocks, document, { title: "示例公司" },
  );
  const orders = ["P-3", "P-1", "P-2", "P-4", "P-5"].map(id => ({ id, work_order_no: id }));
  const progress = [];
  await module.exports.printProjectCards("P", orders, n => progress.push(n));
  assert.deepEqual(progress, [4, 5]);
  assert.equal(printed.length, 2);
  assert.equal(printed[1], "print");
  assert.doesNotMatch(printed[0], /<h1|示例公司/);
  assert.match(printed[0], /main \+ main \{ break-before: page/);
  assert.deepEqual(printed[0].match(/QR-P-\d/g), orders.map(order => "QR-" + order.id));
  await assert.rejects(module.exports.printProjectCards("P", [
    ...orders, { id: "missing", work_order_no: "P-6" },
  ], () => {}), /P-6/);
  assert.equal(printed.length, 2);
});

test("工单卡使用产品工单编码、实际下单日及工单快照，工序说明安全转义", () => {
  const html = render();
  assert.doesNotMatch(html, /<h1|示例公司/);
  assert.match(html, /工单二维码/);
  assert.ok(!html.includes(sample.product_item_no));
  assert.ok(!html.includes(sample.note));
  assert.ok(!render({ product_note: null }).includes(sample.note));
  for (const [label, value] of Object.entries({
    货品编码: "P-2026-003", 货品序号: "3", 下单数量: "1",
    下单时间: "2026-12-11", 货品交期: "2026-12-24", 货品名称: "支架",
    货品材料: "透明PC", 热处理: "退火", 表面处理: "抛光", 货品备注: "抽检 &lt;3&gt; &amp; 复核",
  })) assert.ok(html.includes(`${label}：</span><div>${value}</div>`), label);
  assert.match(html, /&lt;script&gt;1&lt;\/script&gt;/);
  assert.match(html, /10 \/ 加工/);
});

test("独立工单、草稿、缺失字段及空工序留空，不用创建日期代替下单时间", () => {
  const html = render({ production_order_id: null, created_at: "2026-11-01",
    status_code: "draft", released_at: null, due_at: null,
    heat_treatment_snapshot: null, operations: [] });
  for (const label of ["货品序号", "下单时间", "货品交期", "热处理"])
    assert.ok(html.includes(`${label}：</span><div></div>`));
  assert.match(html, /<tbody><\/tbody>/);
});

test("旧版详情按最近的下单或撤回事件显示日期", () => {
  const events = [{ event_type_code: "published", created_at: "2026-12-13" }];
  assert.match(render({ released_at: undefined, events }), /2026-12-13/);
  events.push({ event_type_code: "withdrawn", created_at: "2026-12-14" });
  assert.doesNotMatch(render({ released_at: undefined, events }), /2026-12-13/);
});
