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
const { planDrawings: plan, bindDrawing, mergeExcel } = load(
  "../src/views/mes/quotations/imports.ts",
  { "./api": api, "../drawingFormats": load("../src/views/mes/drawingFormats.ts", {}) },
);
const limits = { pdf: 50, model: 100, dxf: 30, other: 20 };
const planDrawings = (lines, files, target, mode = "add", custom = limits, assignments) =>
  plan(lines, files, target, mode, custom, assignments);
const line = (drawing_no = "") => ({ ...api.newLine(), drawing_no });
const file = (name, size = 20) => ({ name, size });

test("Excel creation reuses the initial A revision row and preserves an existing drawing revision", () => {
  const items = [
    {
      row_no: 2,
      drawing_no: "NEW",
      description: "新货品",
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
  const existing = { ...line("EXISTING"), drawing_revision: "B", heat_treatment: "退火", weight_kg: 0.125 };
  const result = mergeExcel([line(), existing], items);
  assert.equal(result.lines.length, 2);
  assert.equal(result.lines[0].drawing_revision, "A");
  assert.equal(result.lines[1].drawing_revision, "B");
  assert.equal(existing.drawing_revision, "B");
  assert.deepEqual(api.requirements({ lines: result.lines }).lines.map(row => row.heat_treatment), ["调质", "退火"]);
  assert.equal(result.lines[1].weight_kg, 0.125);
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

test("matched duplicate model files require correction before upload", () => {
  const plan = planDrawings(
    [line("P1")],
    [file("P1.stp"), file("p1.STEP")],
    undefined,
    "existing",
  );
  assert.ok(plan.every((row) => !row.is_skipped && row.error.includes("重复")));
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
  assert.ok(duplicate.every((row) => row.error.includes("重复")));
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
  assert.ok(preview().every(row => row.error.includes("重复")));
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
  assert.equal(rows[1].action, "替换现有文件");
  assert.match(planDrawings(lines, [file("X.pdf", 0)])[0].error, /为空/);
});
