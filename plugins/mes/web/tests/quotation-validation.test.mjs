import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const ts = createRequire(
  new URL("../../../core/web/package.json", import.meta.url),
)("typescript");
const approvalExports = {};
runInNewContext(
  ts.transpileModule(
    readFileSync(
      new URL("../src/views/mes/quotations/approval.ts", import.meta.url),
      "utf8",
    ).replace(/import type[\s\S]*?;\n/, ""),
    {
      compilerOptions: { module: ts.ModuleKind.CommonJS },
    },
  ).outputText,
  { exports: approvalExports },
);
const exports = {};
runInNewContext(
  ts.transpileModule(
    readFileSync(
      new URL("../src/views/mes/quotations/validation.ts", import.meta.url),
      "utf8",
    ).replace(/import type[\s\S]*?;\n/, ""),
    {
      compilerOptions: { module: ts.ModuleKind.CommonJS },
    },
  ).outputText.replace(
    /const approval_1 = require\("\.\/approval"\);/,
    "const approval_1 = approval;",
  ),
  { exports, approval: approvalExports },
);
const { validateRequirements, validateEngineering, validateApproval, engineeringSubmitCounts } = exports;
const goods = () => ({
  drawing_no: "P1",
  description: "连接板",
  quantity: 10,
  customer_material: "6082",
  files: [],
  quoted_material: "AL6082",
  weight_kg: 0.5,
  unit_price: 0,
  lead_days: 5,
});
const quote = () => ({
  title: "客户询价",
  customer_id: "customer",
  lines: [goods()],
});

test("批量填写按项目区分，默认不覆盖零金额、已填金额或非工程项目", () => {
  const fee = (amount) => ({item_code:"tool", item_name_snapshot:"模具费", is_requested:true, engineering_amount:amount});
  const blank = fee(null), zero = fee(0), custom = fee(80), reviewed = fee(null);
  const other = {...fee(null),item_code:"sample"};
  const groups = exports.requestedFeeGroups([
    {...goods(), additional_items:[blank,other]},
    {...goods(), status_code:"returned", additional_items:[zero]},
    {...goods(), additional_items:[custom,{...fee(null),is_requested:false}]},
    {...goods(), status_code:"review", additional_items:[reviewed]},
  ]);
  assert.equal(groups.length,2);
  assert.equal(groups[0].items.length,3);
  const amounts = new Map([["tool",50],["sample",null]]);
  const changes = exports.engineeringFeeChanges(groups,amounts,false);
  assert.equal(changes.length,1);
  assert.equal(changes[0].item,blank);
  assert.equal(blank.engineering_amount,null);
  assert.equal(exports.engineeringFeeChanges(groups,amounts,true).length,3);
  amounts.set("sample",0);
  assert.equal(exports.engineeringFeeChanges(groups,amounts,false)[1].amount,0);
  const line = {...goods(), additional_items:[blank]};
  assert.throws(()=>validateEngineering({lines:[line]}), /P1.*模具费.*工程金额/);
  validateEngineering({lines:[line,goods()]});
  blank.engineering_amount = 0;
  validateEngineering({lines:[line]});
});

test("basic requirements must be complete for both save and submission", () => {
  for (const submitting of [false, true]) {
    const body = quote();
    body.lines[0].customer_material = "  ";
    assert.throws(() => validateRequirements(body, submitting), /P1.*客户材料/);
  }
});

test("save accepts pending attachments but submission requires a drawing or model", () => {
  const body = quote();
  validateRequirements(body);
  assert.throws(() => validateRequirements(body, true), /P1.*图纸或模型/);
  body.lines[0].files = [{ attachment_id: "file", kind: "pdf" }];
  validateRequirements(body, true);
});

test("invalid quantity, empty inquiry and missing header data are blocked", () => {
  for (const quantity of [0, -1, NaN]) {
    const body = quote();
    body.lines[0].quantity = quantity;
    assert.throws(() => validateRequirements(body), /数量/);
  }
  assert.throws(
    () => validateRequirements({ ...quote(), lines: [] }),
    /至少录入/,
  );
  assert.throws(
    () => validateRequirements({ ...quote(), title: " " }),
    /询价名称/,
  );
  assert.throws(
    () => validateRequirements({ ...quote(), customer_id: "" }),
    /客户/,
  );
});

test("engineering submission requires at least one completed item and not final delivery", () => {
  validateEngineering(quote());
  validateEngineering({ ...quote(), lines: [{ ...goods(), lead_days: null }] });
  validateEngineering({
    ...quote(),
    lines: [goods(), { ...goods(), drawing_no: "P2", quoted_material: "", unit_price: null }],
  });
  for (const [field, value] of [
    ["quoted_material", ""],
    ["unit_price", null],
  ]) {
    const body = quote();
    body.lines[0][field] = value;
    assert.throws(() => validateEngineering(body), /至少完成一项/);
  }
});

test("engineering submit counts ignore items already sent for review", () => {
  const incomplete = (drawing_no) => ({
    ...goods(),
    drawing_no,
    quoted_material: "",
    unit_price: null,
    status_code: "pending",
  });
  const first = {
    ...quote(),
    lines: [
      { ...goods(), drawing_no: "P1", status_code: "pending" },
      incomplete("P2"),
      incomplete("P3"),
    ],
  };
  assert.equal(engineeringSubmitCounts(first).readyCount, 1);
  assert.equal(engineeringSubmitCounts(first).remainCount, 2);

  const second = {
    ...quote(),
    lines: [
      { ...goods(), drawing_no: "P1", status_code: "review" },
      { ...goods(), drawing_no: "P2", status_code: "pending" },
      incomplete("P3"),
    ],
  };
  assert.equal(engineeringSubmitCounts(second).readyCount, 1);
  assert.equal(engineeringSubmitCounts(second).remainCount, 1);

  const last = {
    ...quote(),
    lines: [
      { ...goods(), drawing_no: "P1", status_code: "review" },
      { ...goods(), drawing_no: "P2", status_code: "final_review" },
      { ...goods(), drawing_no: "P3", status_code: "pending" },
    ],
  };
  assert.equal(engineeringSubmitCounts(last).readyCount, 1);
  assert.equal(engineeringSubmitCounts(last).remainCount, 0);
});

test("approval requires final delivery for items waiting first review", () => {
  const body = quote();
  body.lines[0].status_code = "review";
  validateApproval(body);
  for (const days of [null, 0, -1, 1.5, 3651]) {
    const current = quote();
    current.lines[0].status_code = "review";
    current.lines[0].lead_days = days;
    assert.throws(() => validateApproval(current), /P1.*最终交期/);
  }
});

test("approval rejects cleared, invalid engineering prices or review rates before submitting", () => {
  for (const value of [null, NaN, Infinity, -1]) {
    const body = quote();
    body.lines[0].status_code = "review";
    body.lines[0].unit_price = value;
    body.lines[0].engineering_unit_price = value;
    assert.throws(() => validateApproval(body), /有效工程原价/);
    body.lines[0].unit_price = 10;
    body.lines[0].engineering_unit_price = 10;
    body.lines[0].quantity_tiers = [
      { id: "tier", quantity: 100, unit_price: value, engineering_unit_price: value },
    ];
    assert.throws(() => validateApproval(body), /所有数量档/);
  }
  const rated = quote();
  rated.lines[0].status_code = "review";
  rated.lines[0].first_review_rate = 0;
  assert.throws(() => validateApproval(rated), /初审系数/);
});


test("二维和三维均可省略净重，零值无效", () => {
  const body = quote();
  const line = body.lines[0];
  line.files = [{kind: "model", name: "A.png"}, {kind: "model", name: "A.dxf"}];
  line.weight_kg = null;
  validateEngineering(body);
  line.weight_kg = 0;
  assert.throws(() => validateEngineering(body), /单件净重/);
  line.weight_kg = null;
  line.files.push({kind: "model", name: "A.STP", role_key: "extra"});
  validateEngineering(body);
});

test("有模型可留空净重和开模费，仍检查其他附加项目", () => {
  const body = quote();
  const line = body.lines[0];
  line.files = [{kind:"model", role_key:"model", name:"A.step"}];
  line.weight_kg = null;
  line.additional_items = [{item_code:"tooling", is_requested:true, engineering_amount:null, amount:null}];
  validateEngineering(body);
  assert.equal(approvalExports.finalReviewSubmission({ lines:[{...line,status_code:"sales_adjustment"}] }).additional_items.length,0);
  line.additional_items.push({item_code:"freight",is_requested:true});
  assert.throws(()=>validateEngineering(body), /freight/);
});

test("已填写的净重必须有效，异常行不影响其他行提交", () => {
  for (const weight_kg of [0, -1, NaN]) {
    const body = quote();
    body.lines[0].files = [{ kind: "model", name: "part.step", role_key: "model" }];
    body.lines[0].weight_kg = weight_kg;
    assert.throws(() => validateEngineering(body), /P1.*单件净重/);
    body.lines.push({ ...goods(), drawing_no: "P2", weight_kg: 0.000001 });
    assert.deepEqual({ ...engineeringSubmitCounts(body) }, { readyCount: 1, remainCount: 1 });
  }
});

test("含开模费的单价参与审核，业务补充仍可单独计运费", () => {
  const line = {
    id: "l1", engineering_unit_price: 300, first_review_rate: 1.2,
    tooling_in_unit_price: true,
    quantity_tiers: [{ engineering_unit_price: 190 }],
    additional_items: [
      { item_code: "tooling", is_requested: true, engineering_amount: 10000, amount: null },
      { item_code: "freight", amount: 15 },
    ],
  };
  approvalExports.applyCustomerPrices(line);
  assert.equal(line.unit_price, 360);
  assert.equal(line.quantity_tiers[0].unit_price, 228);
  assert.equal(line.additional_items[0].amount, null);
  const result = approvalExports.finalReviewSubmission({
    lines: [line], additional_item_options: [{ item_code: "freight" }],
  });
  assert.equal(result.additional_items.length, 1);
  assert.equal(result.additional_items[0].item_code, "freight");
});
