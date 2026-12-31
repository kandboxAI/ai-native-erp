import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const requireWeb = createRequire(
  new URL("../../../core/web/package.json", import.meta.url),
);
const ts = requireWeb("typescript");
function load(path, dependencies) {
  const exports = {};
  const source = readFileSync(new URL(path, import.meta.url), "utf8");
  runInNewContext(
    ts.transpileModule(source, {
      compilerOptions: { module: ts.ModuleKind.CommonJS },
    }).outputText,
    {
      exports,
      require: (name) => {
        if (name in dependencies) return dependencies[name];
        throw Error(`Unexpected dependency: ${name}`);
      },
    },
  );
  return exports;
}
const api = load("../src/views/mes/quotations/api.ts", {
  "@/utils/http": {},
  "@/utils/auth": {},
});
const { planDrawings: plan, bindDrawing, mergeExcel, mergeGoods, mergeRows, planExcel, previewExcel, setExcelMode } = load(
  "../src/views/mes/quotations/imports.ts",
  { "./api": api, "../drawingFormats": load("../src/views/mes/drawingFormats.ts", {}) },
);
const limits = { pdf: 50, model: 100, dxf: 30, other: 20 };
const planDrawings = (lines, files, target, mode = "add", custom = limits, assignments) =>
  plan(lines, files, target, mode, custom, assignments);
const line = (drawing_no = "") => ({ ...api.newLine(), drawing_no });
const file = (name, size = 20) => ({ name, size });

const { reviewStatus, requirementsOf, compareDrawing } = load("../src/views/mes/quotations/drawingReview.ts", {});
test("drawing review checks translated requirements, partial dimensions and changed originals", () => {
  const original = { ...line("D1"), customer_material: "AL 6061-T6", customer_dimensions: "120x80x12.00 mm",
    heat_treatment: "调质", surface_treatment: "阳极氧化", files: [{ role_key: "drawing", attachment_id: "f1" }] };
  const data = { material: "Al6061-T6", bounds: [120, 80, 12], treatment: "Anodizing", heat_treatment: "Quenching and tempering" };
  const current = { ...original, recognition: { status_code: "completed", quick_data: data } };
  assert.equal(reviewStatus(current, original).label, "未发现差异");
  const mismatch = { ...current, customer_material: "AL6061-T4", surface_treatment: "硬质阳极氧化" };
  assert.equal(reviewStatus(mismatch, original).mismatches.join(), "customer_material,surface_treatment");
  const confirmed = { ...current, recognition: { ...current.recognition, reviewed_at: "2026-12-30" } };
  assert.equal(reviewStatus(confirmed, original).confirmed, true);
  assert.equal(reviewStatus({ ...confirmed, heat_treatment: "淬火" }, original).confirmed, false);
  assert.equal(reviewStatus({ ...confirmed, files: [] }, original).data, undefined);
  const fields = compareDrawing(requirementsOf(original), { bounds: [120, 80, null] });
  assert.equal(fields[1].state, "尺寸不全");
  assert.equal(fields[2].state, "未识别");
  assert.equal(compareDrawing(requirementsOf({ ...original, customer_dimensions: "Φ30" }),
    { diameter_mm: 30, bounds: [30, 30, 80] })[1].state, "一致");
  assert.equal(compareDrawing(requirementsOf(original), { bounds: [12, 80, 120] })[1].state, "有差异");
  assert.equal(compareDrawing(requirementsOf(original), { treatment: "Anodizing 25 µm" })[2].state, "有差异");
});

test("Excel creation reuses the initial A revision row and preserves an existing drawing revision", () => {
  const items = [
    {
      row_no: 2,
      drawing_no: "NEW",
      description: "新货品",
      customer_dimensions: "10×20×30",
      heat_treatment: "调质",
      quantity: 2,
      customer_material: "钢",
      surface_treatment: "",
      note: "",
    },
    {
      row_no: 3,
      drawing_no: "EXISTING",
      description: "已有货品",
      quantity: 3,
      customer_material: "钢",
      surface_treatment: "",
      note: "",
    },
  ];
  const existing = { ...line("EXISTING"), drawing_revision: "B", heat_treatment: "退火", weight_kg: 0.125, customer_dimensions: "Φ12" };
  const result = mergeExcel([line(), existing], items);
  assert.equal(result.lines.length, 2);
  assert.equal(result.lines[0].drawing_revision, "A");
  assert.equal(result.lines[1].drawing_revision, "B");
  assert.equal(existing.drawing_revision, "B");
  assert.deepEqual(api.requirements({ lines: result.lines }).lines.map(row => row.heat_treatment), ["调质", "退火"]);
  assert.equal(result.lines[1].weight_kg, 0.125);
  assert.equal(api.requirements({ lines: result.lines }).lines.map(row => row.customer_dimensions).join(), "10×20×30,Φ12");
  assert.ok(!("weight_kg" in api.requirements({ lines: result.lines }).lines[1]));
});

test("existing mode selects six drawing numbers from fifty files without adding other goods", () => {
  const lines = Array.from({ length: 6 }, (_, index) => line(`P${index}`));
  const files = Array.from({ length: 50 }, (_, index) => file(`p${index}.PDF`));
  const plan = planDrawings(lines, files, undefined, "existing");
  assert.equal(plan.filter((row) => !row.is_skipped).length, 6);
  assert.equal(
    plan.filter((row) => row.is_skipped && row.status === "已跳过").length,
    44,
  );
  assert.ok(plan.every((row) => !row.error));
  assert.throws(() => bindDrawing(lines, plan[10], {}), /已跳过/);
  assert.equal(lines.length, 6);
  assert.ok(lines.every((row) => row.files.length === 0));
});

test("add mode groups PDF and model into one new item while retaining existing attachments", () => {
  const lines = [line("P1")];
  lines[0].files = [{ kind: "pdf", attachment_id: "old-pdf" }];
  const plan = planDrawings(
    lines,
    [file("P1.step"), file("NEW.pdf"), file("NEW.stp")],
    undefined,
    "add",
  );
  assert.ok(plan.every((row) => !row.is_skipped && !row.error));
  plan.forEach((row, index) =>
    bindDrawing(lines, row, { kind: row.kind, attachment_id: `new-${index}` }),
  );
  assert.equal(lines.length, 2);
  assert.equal(
    lines[0].files.find((row) => row.kind === "pdf").attachment_id,
    "old-pdf",
  );
  assert.equal(lines[1].files.length, 2);
  assert.equal(lines[1].drawing_no, "NEW");
  assert.equal(lines[1].drawing_revision, "A");
  assert.equal(lines[1].quantity, 1);
  assert.equal(lines[1].customer_material, "");
});

test("skipped duplicates, oversized and unrelated files do not block matched files", () => {
  const lines = [line("P1")];
  const files = [
    file("P1.pdf"),
    file("unrelated.pdf", 201 * 1024 * 1024),
    file("unrelated.pdf"),
    ...Array.from({ length: 110 }, (_, index) => file(`other-${index}.step`)),
  ];
  const plan = planDrawings(lines, files, undefined, "existing");
  assert.equal(plan.filter((row) => !row.is_skipped).length, 1);
  assert.ok(plan.every((row) => !row.error));
  const adding = planDrawings(lines, files, undefined, "add");
  assert.ok(adding[1].error);
});

test("more than 100 files and 200MB can be queued while the per-file limit is enforced", () => {
  const lines = Array.from({ length: 101 }, (_, index) => line(`P${index}`));
  const files = lines.map((row) =>
    file(`${row.drawing_no}.pdf`, 3 * 1024 * 1024),
  );
  const plan = planDrawings(lines, files, undefined, "existing");
  assert.equal(plan.length, 101);
  assert.ok(plan.every((row) => !row.error && !row.is_skipped));
  const oversized = planDrawings(
    lines,
    [file("P0.step", 100 * 1024 * 1024 + 1)],
    undefined,
    "existing",
  );
  assert.match(oversized[0].error, /100MB/);
});

test("matched models can be uploaded together", () => {
  const plan = planDrawings(
    [line("P1")],
    [file("P1.stp"), file("p1.STEP")],
    undefined,
    "existing",
  );
  assert.ok(plan.every((row) => !row.is_skipped && !row.error));
});

test("multiple versions never guess a matching target", () => {
  const plan = planDrawings(
    [line("P1"), { ...line("p1"), drawing_revision: "B" }],
    [file("P1.pdf")],
    undefined,
    "existing",
  );
  assert.match(plan[0].error, /多个版本/);
  assert.equal(plan[0].is_skipped, false);
});

test("empty existing list skips all files, while add mode reuses a blank item", () => {
  const lines = [line()];
  const files = [file("NEW.pdf"), file("new.step")];
  assert.ok(
    planDrawings(lines, files, undefined, "existing").every(
      (row) => row.is_skipped,
    ),
  );
  const plan = planDrawings(lines, files, undefined, "add");
  plan.forEach((row) =>
    bindDrawing(lines, row, { kind: row.kind, attachment_id: row.file.name }),
  );
  assert.equal(lines.length, 1);
  assert.equal(lines[0].files.length, 2);
});

test("row upload targets the selected item even when filenames differ", () => {
  const lines = [line("P1")];
  const plan = planDrawings(
    lines,
    [file("a.pdf"), file("b.step")],
    lines[0],
    "existing",
  );
  assert.ok(
    plan.every(
      (row) => !row.error && !row.is_skipped && row.drawing_no === "P1",
    ),
  );
  const duplicate = planDrawings(
    lines,
    [file("a.pdf"), file("b.pdf")],
    lines[0],
    "existing",
  );
  assert.ok(duplicate.every((row) => !row.error));
});

test("existing mode at the goods limit ignores new drawing numbers", () => {
  const lines = Array.from({ length: 500 }, (_, index) => line(`P${index}`));
  const files = [file("P0.pdf"), file("NEW.pdf")];
  assert.equal(
    planDrawings(lines, files, undefined, "existing")[1].is_skipped,
    true,
  );
  assert.throws(
    () => planDrawings(lines, files, undefined, "add"),
    /超过 500 项/,
  );
});

test("customer originals pair with PDF and only supported geometry enters analysis", () => {
  const { canAnalyze, drawingContentType } = load("../src/views/mes/drawingFormats.ts", {});
  for (const ext of "prt sldprt dwg dxf igs iges x_t x_b xt xb step stp 3mt 3mf 3dxml sat amf ai psd cgr eprt sldftp hcg hsf ifc jpg jpeg sldlfp xaml prtdot ply png smg stl".split(" ").concat(["x t", "x b"])) {
    const name = "A." + ext.toUpperCase();
    const plan = planDrawings([line("A")], [file(name), file("A.pdf")], undefined, "add");
    assert.ok(plan.every(row => !row.error && !row.is_skipped), name);
    assert.equal(plan[0].kind, "model");
    assert.equal(canAnalyze(name), ["stp", "step", "igs", "iges", "dxf", "jpg", "jpeg", "png", "stl", "3mf", "ply"].includes(ext));
    assert.equal(drawingContentType(name), ["stp", "step"].includes(ext)
      ? "application/step" : "application/octet-stream");
  }
  assert.ok(planDrawings([line("A")], [file("A.prt.exe")], undefined, "add")[0].error);
});

test("native inputs require a configured converter for direct analysis", () => {
  const { canAnalyze } = load("../src/views/mes/drawingFormats.ts", {});
  for (const name of ["A.sldprt", "B.PRT", "C.x_t", "D.x_b"]) {
    assert.equal(canAnalyze(name), false);
    assert.equal(canAnalyze(name, true), true);
  }
  assert.equal(canAnalyze("A.stl", true), true);
  assert.equal(canAnalyze("A.dwg"), false);
  assert.equal(canAnalyze("A.dwg", false, true), true);
});

test("large DXF is accepted within the dedicated 30 MB limit", () => {
  const plan = size => planDrawings([line("A")], [file("A.DXF", size)], undefined, "add")[0];
  assert.ok(!plan(30 * 1024 * 1024).error);
  assert.ok(plan(30 * 1024 * 1024 + 1).error);
});

test("revise a failed quote without losing the other drawing or using stale geometry", () => {
  const { replacedDrawingIds } = load("../src/views/mes/drawingFormats.ts", {});
  const pdf = { id: "pdf", name: "A.pdf" };
  const model = { id: "step", name: "A.step" };
  const native = { id: "prt", name: "A_stp.prt" };
  const removed = (current, ...names) =>
    Array.from(replacedDrawingIds(current, names.map(name => ({ name }))));
  assert.deepEqual(removed([pdf], "A.prt"), []);
  assert.deepEqual(removed([pdf, model], "new.PDF"), ["pdf"]);
  assert.deepEqual(removed([pdf, model], "new.igs"), ["step"]);
  assert.deepEqual(removed([pdf, native], "A.stp"), []);
  assert.deepEqual(removed([pdf, native, model], "A.prt"), ["prt", "step"]);
  assert.deepEqual(removed([pdf, native, model], "B.step", "B.pdf"), ["pdf", "prt", "step"]);
});

test("quotation matches exact names before embedded drawing numbers and respects boundaries", () => {
  const lines = [
    { ...line("X1"), description: "PM-001 · 零件" },
    { ...line("X2"), description: "Mill Hammer handle" },
    { ...line("X3"), description: "Mill Hammer handle 附件" },
  ];
  const rows = planDrawings(lines, [
    file("pm-001.pdf"), file("PM-001.STEP"), file("Mill Hammer handle.step"),
    file("PM-00.pdf"), file("PM.pdf"),
  ], undefined, "existing");
  assert.equal(rows[0].method, "模糊匹配");
  assert.equal(rows[1].drawing_no, "X1");
  assert.equal(rows[2].targetIndex, 1);
  assert.equal(rows[2].method, "精确匹配");
  assert.ok(rows[3].is_skipped && rows[4].is_skipped);
});

test("manual assignment binds the exact revision and recalculates conflicts", () => {
  const lines = [line("X1"), { ...line("X1"), drawing_revision: "B" }];
  const files = [file("different.step"), file("X1.step")];
  const assignments = new Map([[files[0], 1], [files[1], 1]]);
  const preview = () => planDrawings(lines, files, undefined, "existing", limits, assignments);
  assert.ok(preview().every(row => !row.error));
  assignments.set(files[1], 0);
  const rows = preview();
  assert.ok(rows.every(row => !row.error && row.method === "手动指定"));
  bindDrawing(lines, rows[0], { kind: "model", attachment_id: "new" });
  assert.equal(lines[0].files.length, 0);
  assert.equal(lines[1].files[0].attachment_id, "new");
});

test("server limits apply per file including single-line replacements", () => {
  const lines = [line("X")];
  lines[0].files.push({ kind: "model" });
  const mb = 1024 ** 2;
  const rows = planDrawings(lines, [file("a.pdf", 5 * mb), file("b.step", 7 * mb)],
    lines[0], "existing", { ...limits, pdf: 5, model: 6 });
  assert.equal(rows[0].error, "");
  assert.match(rows[1].error, /6MB/);
  assert.equal(rows[1].action, "追加附件");
  assert.match(planDrawings(lines, [file("X.pdf", 0)])[0].error, /为空/);
});

test("merge keeps primary drawing, attachments and fees, rejects conflicts without mutation", () => {
  const first = line("P01"), next = { ...line("同上1"), quantity: 250,
    files: [{ kind: "pdf", attachment_id: "pdf" }],
    additional_items: [{ item_code: "tooling", is_requested: true, amount: null }] };
  const rows = [first, next];
  const merged = mergeGoods(rows, mergeRows(rows, []), []).lines;
  assert.equal(merged.length, 1);
  assert.equal(merged[0].files[0].attachment_id, "pdf");
  assert.deepEqual([...api.requirements({ lines: merged }).lines[0].quantity_tiers], [250]);
  assert.deepEqual([...api.requirements({ lines: merged }).lines[0].requested_item_codes], ["tooling"]);
  assert.equal(first.files.length, 0);
  next.unit_price = 9;
  assert.throws(() => mergeGoods(rows, mergeRows(rows, []), []), /核价/);
  next.unit_price = null;
  next.quantity = first.quantity;
  assert.throws(() => mergeGoods(rows, mergeRows(rows, []), []), /重复/);
});

test("four rows merge all files but only three requested quantities", () => {
  const rows = ["P.stp", "ref.png", "P.pdf", "P-full.pdf"].map((name,i) => ({
    ...line(i ? "同上" + i : "P"), quantity: [100, 250, 1000, 1][i],
    files: [{ name, kind: name.endsWith(".pdf") ? "pdf" : "model", attachment_id: name }]
  }));
  const plan = mergeRows(rows, []);
  plan[3].mode = "files";
  const { merged } = mergeGoods(rows, plan, []);
  assert.equal(merged.files.length, 4);
  assert.equal(merged.quantity_tiers.map(t => t.quantity).join(), "250,1000");
  assert.equal(merged.files.find(f => f.role_key === "drawing").name, "P.pdf");
  assert.equal(merged.files.find(f => f.role_key === "model").name, "P.stp");
  assert.equal(merged.files.filter(f => f.role_key === "extra").length, 2);
  assert.ok(planDrawings([merged], Array.from({length:17}, (_,i) => file(i+".pdf")), merged)
    .every(r => r.error.includes("20")));
});

test("tooling adds one fee and appends its note without adding a quantity", () => {
  const options = [{item_code:"tooling", item_name:"模具费"}, {item_code:"inspection", item_name:"检测费"}];
  const rows = [100, 250, 1000, 1].map((quantity,i) => ({
    ...line(i ? "同上" + i : "04 005336 102 008"), quantity, note: i === 3 ? "模具价格" : "砂型铸造",
    files: [{ kind:"pdf", name:i + ".pdf", attachment_id:String(i) }]
  }));
  const plan = mergeRows(rows, options);
  assert.equal(plan.map(r => r.mode).join(), "primary,tier,tier,fee");
  assert.equal(plan[3].code, "tooling");
  const { merged, lines } = mergeGoods(rows, plan, options);
  const payload = api.requirements({ lines }).lines[0];
  assert.equal(merged.note, "砂型铸造；模具价格");
  assert.equal(payload.quantity, 100);
  assert.equal(payload.quantity_tiers.join(), "250,1000");
  assert.equal(payload.requested_item_codes.join(), "tooling");
  assert.equal(payload.files.length, 4);
  assert.equal(rows[3].note, "模具价格");
  plan[3].code = "inspection";
  assert.equal(mergeGoods(rows, plan, options).merged.additional_items[0].item_code, "inspection");
  plan[3].mode = "tier";
  assert.throws(() => mergeGoods(rows, plan, options), /备注/);
  assert.throws(() => mergeGoods(rows, mergeRows(rows, []), []), /选择已启用/);
});

const fees = [{ item_code: "tooling", item_name: "模具费" }, { item_code: "inspection", item_name: "检测费" }];
const deckel = () => ["100", "250", "1000", "1"].map((quantity, i) => ({
  row_no: i+2, drawing_no: "04 005336 102 008", description: "Deckel",
  quantity, customer_material: "EN AC-42100", surface_treatment: "硬质阳极氧化",
  heat_treatment: "", note: i === 3 ? "模具价格" : "砂型铸造",
}));

test("可配置别名完整匹配，清空后不恢复默认别名，冲突时留给用户选择", () => {
  const options = [{...fees[0], import_aliases:["一次性开模费用", "Tool Fee"]}];
  const items = deckel();
  const last = () => planExcel(items, options).at(-1);
  assert.equal(last().mode, "tier");
  items[3].note = "  TOOL FEE ";
  assert.equal(last().code, "tooling");
  items[3].note = "含一次性开模费用";
  assert.equal(last().mode, "tier");
  items[3].note = "一次性开模费用";
  const rows = planExcel(items, options);
  assert.equal(rows[3].mode, "fee");
  setExcelMode(rows, rows[3], "tier", options);
  assert.equal(rows[3].mode, "tier");
  options.push({...fees[1], import_aliases:["一次性开模费用"]});
  assert.equal(last().code, "");
  options[0].import_aliases = [];
  items[3].note = "模具价格";
  assert.equal(last().mode, "tier");
  assert.equal(planExcel(items, [options[1]]).at(-1).mode, "tier");
});

test("customer seven-column drawing matches manual merge and saves three quantities plus tooling", () => {
  const rows = planExcel(deckel(), fees);
  assert.equal(rows.map(r => r.mode).join(), "primary,tier,tier,fee");
  const draft = [line()];
  const result = previewExcel(draft, rows, fees);
  assert.equal(result.added, 1);
  assert.equal(result.lines.length, 1);
  assert.equal(draft[0].drawing_no, "");
  const item = api.requirements(result).lines[0];
  assert.equal(item.quantity, 100);
  assert.equal(item.quantity_tiers.join(), "250,1000");
  assert.equal(item.requested_item_codes.join(), "tooling");
  assert.equal(item.note, "砂型铸造；模具价格");
  const lines = rows.map(r => r.line);
  const manual = mergeGoods(lines, mergeRows(lines, fees), fees);
  assert.deepEqual(api.requirements(manual).lines, api.requirements(result).lines);
});

test("per-row choices update just the selected drawing before applying", () => {
  const items = deckel();
  items.push({ ...items[0], row_no: 6, drawing_no: "B" });
  const rows = planExcel(items, fees);
  setExcelMode(rows, rows[1], "primary", fees);
  setExcelMode(rows, rows[2], "skip", fees);
  rows[3].code = "inspection";
  assert.equal(rows.map(r => r.mode).join(), "tier,primary,skip,fee,primary");
  const [a,b] = previewExcel([], rows, fees).imported;
  assert.equal(a.quantity, 250);
  assert.equal(a.quantity_tiers.map(t => t.quantity).join(), "100");
  assert.equal(a.additional_items[0].item_code, "inspection");
  assert.equal(b.drawing_no, "B");
  assert.equal(items[3].note, "模具价格");
  setExcelMode(rows, rows[0], "fee", fees);
  assert.throws(() => previewExcel([], rows, fees), /选择已启用/);
  rows[0].code = "tooling";
  assert.equal(previewExcel([], rows, fees).imported[0].additional_items.length, 2);
});

test("mixed templates deduplicate fees and reject conflicting or excessive tiers", () => {
  const items = deckel();
  items[0].quantity_tiers = ["500"];
  items[0].requested_item_codes = ["tooling"];
  const preview = () => previewExcel([], planExcel(items, fees), fees);
  const [line] = preview().imported;
  assert.equal(line.additional_items.length, 1);
  assert.equal(line.quantity_tiers.map(t => t.quantity).join(), "500,250,1000");
  items[0].quantity_tiers = ["250"];
  assert.throws(preview, /重复/);
  items[0].quantity_tiers = ["500","700","800"];
  assert.throws(preview, /五档/);
  items[0].quantity_tiers = [];
  for (const field of ["customer_material","surface_treatment","heat_treatment","note"]) {
    items[1][field] = "不同";
    if (field === "heat_treatment") items[0][field] = "淬火";
    assert.throws(preview, /第 2、3、4、5 行.*不一致/);
    items[1][field] = items[0][field];
  }
  assert.throws(() => previewExcel([], planExcel(items, []), []), /选择已启用/);
});

test("fee remarks preserve instructions once, respect skipped rows and never truncate", () => {
  const items = deckel();
  items.push({ ...items[3], row_no: 6 }, { ...items[3], row_no: 7, note: "检测费" });
  items[3].note = items[4].note = "模具价格，寿命要求10万次";
  const rows = planExcel(items, fees);
  for (const row of rows.slice(3, 5)) {
    setExcelMode(rows, row, "fee", fees);
    row.code = "tooling";
  }
  const preview = () => previewExcel([], rows, fees).imported[0].note;
  assert.equal(preview(), "砂型铸造；模具价格，寿命要求10万次；检测费");
  setExcelMode(rows, rows[5], "skip", fees);
  assert.equal(preview(), "砂型铸造；模具价格，寿命要求10万次");
  for (const row of rows.slice(0, 3)) row.line.note = "";
  assert.equal(preview(), "模具价格，寿命要求10万次");
  rows[0].line.note = "甲".repeat(1000);
  assert.throws(preview, /客户备注超过 1000/);
});
