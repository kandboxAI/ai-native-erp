import { drawingKind, drawingLimit, drawingMatcher, type DrawingLimits } from "../drawingFormats";
import {
  assignRoles,
  newLine,
  DEFAULT_DRAWING_REVISION,
  type AdditionalItemOption,
  type QuoteLine,
  type QuoteFile,
} from "./api";

export type ImportItem = Pick<
  QuoteLine,
  | "drawing_no"
  | "description"
  | "customer_material"
  | "customer_dimensions"
  | "surface_treatment"
  | "note"
> & { quantity: number | string; row_no: number; quantity_tiers?: (string | number)[]; requested_item_codes?: string[]; requested_item_names?: string[]; heat_treatment?: string };
export type ExcelPreview = {
  items: ImportItem[];
  errors: { row_no: number; message: string }[];
  additional_item_options: AdditionalItemOption[];
  total_rows: number;
};
export type DrawingImport = {
  targetIndex?: number;
  method?: string;
  file: File;
  drawing_no: string;
  kind: QuoteFile["kind"];
  action: string;
  error: string;
  message?: string;
  is_skipped: boolean;
  status: "待上传" | "上传中" | "已上传" | "上传失败" | "已跳过";
};
export type DrawingImportMode = "existing" | "add";
const key = (value: string) => value.trim().toLowerCase();
export const isBlank = (line: QuoteLine) =>
  !line.id &&
  !line.drawing_no &&
  !line.description &&
  !line.customer_material &&
  !line.customer_dimensions &&
  !line.heat_treatment &&
  !line.surface_treatment &&
  !line.note &&
  (!line.drawing_revision ||
    line.drawing_revision === DEFAULT_DRAWING_REVISION) &&
  !line.additional_items?.length && !line.quantity_tiers?.length &&
  !line.files.length &&
  line.quantity === 1;

function matching(lines: QuoteLine[], number: string) {
  const matches = lines.filter((line) => key(line.drawing_no) === key(number));
  if (matches.length > 1)
    throw Error(`${number} 存在多条货品或多个版本，请先在明细中明确图号`);
  return matches[0];
}

/** Pure preflight: no mutation, so a rejected row never partially alters the draft. */
export function mergeExcel(lines: QuoteLine[], items: ImportItem[]) {
  const result: QuoteLine[] = lines.map((line) => ({ ...line, files: [...line.files], additional_items: [...(line.additional_items || [])] }));
  const seen = new Set<string>();
  const imported: QuoteLine[] = [];
  let added = 0,
    updated = 0;
  for (const item of items) {
    if (seen.has(key(item.drawing_no)))
      throw Error(`${item.drawing_no} 图号重复`);
    seen.add(key(item.drawing_no));
    let line = matching(result, item.drawing_no);
    if (line) updated++;
    else {
      line = result.find(isBlank);
      if (!line) {
        line = newLine();
        result.push(line);
      }
      added++;
    }
    imported.push(line);
    // Preserve identifiers, version, attachments and all fields outside the fixed template.
    if (hasPrices(line)) throw Error(item.drawing_no + " 已有核价，请手动调整");
    const quantities = [...new Set([Number(item.quantity), ...(item.quantity_tiers || []).map(Number),
      ...(line.quantity_tiers || []).map(t => t.quantity)])];
    if (quantities.length > 5) throw Error(item.drawing_no + " 合并后数量档超过五档");
    line.quantity_tiers = quantities.slice(1).map(quantity => ({ quantity, unit_price: null }));
    for (const item_code of item.requested_item_codes || []) {
      if (!line.additional_items?.some(i => i.item_code === item_code))
        (line.additional_items ??= []).push({ item_code, amount: null, is_requested: true });
    }
    Object.assign(line, {
      drawing_no: item.drawing_no,
      quantity: Number(item.quantity),
      description: item.description,
      customer_material: item.customer_material,
      heat_treatment: item.heat_treatment ?? line.heat_treatment ?? "",
      customer_dimensions: item.customer_dimensions ?? line.customer_dimensions ?? "",
      surface_treatment: item.surface_treatment,
      note: item.note || "",
    });
  }
  if (result.length > 500) throw Error("导入后货品超过 500 项，请拆分询价");
  return { lines: result, added, updated, imported };
}

function hasPrices(line: QuoteLine) {
  return line.unit_price != null || line.engineering_unit_price != null || line.adopted_cnc_quote_id ||
    line.quantity_tiers?.some(t => t.unit_price != null || t.engineering_unit_price != null) ||
    line.additional_items?.some(i => i.amount != null || i.engineering_amount != null);
}

export type MergeRow = {
  line: QuoteLine;
  mode: "primary" | "tier" | "fee" | "files" | "skip";
  code: string;
};

const validNumber = (line: QuoteLine) =>
  !!line.drawing_no.trim() && !/^同上\s*\d*$/.test(line.drawing_no.trim());

export function suggestMerge(line: QuoteLine, options: AdditionalItemOption[]): MergeRow {
  const note = key(line.note || "");
  const matches = options.filter(o =>
    key(o.item_name) === note || o.import_aliases?.some(alias => key(alias) === note),
  );
  if (matches.length)
    return { line, mode: "fee", code: matches.length === 1 ? matches[0].item_code : "" };
  // 旧接口未下发别名时保留原提示，显式清空的别名不能回退。
  const alias = feeAliases.get(note);
  const option = options.find(o => o.item_code === alias);
  if (alias && !options.some(o => o.import_aliases != null))
    return { line, mode: "fee", code: option?.item_code || "" };
  return { line, mode: "tier", code: "" };
}

const feeAliases = new Map([
  ["模具价格", "tooling"], ["模具费", "tooling"], ["模具价", "tooling"],
  ["开模费", "tooling"], ["tooling cost", "tooling"], ["检测费", "inspection"],
  ["工装费", "fixture"], ["夹具费", "fixture"], ["工装夹具费", "fixture"], ["运费", "freight"],
]);

export function setRowMode(rows: MergeRow[], row: MergeRow, mode: MergeRow["mode"], options: AdditionalItemOption[]) {
  if (mode === "primary") {
    for (const other of rows) {
      if (other !== row && other.mode === "primary")
        Object.assign(other, suggestMerge(other.line, options));
    }
  }
  row.mode = mode;
}

export function mergeRows(lines: QuoteLine[], options: AdditionalItemOption[]): MergeRow[] {
  const rows = lines.map(line => suggestMerge(line, options));
  const main = rows.find(r => validNumber(r.line) && r.mode === "tier");
  if (main) main.mode = "primary";
  return rows;
}

export function mergeGoods(lines: QuoteLine[], rows: MergeRow[], options: AdditionalItemOption[]) {
  if (rows.length < 2 || rows.some(r => !lines.includes(r.line)))
    throw Error("请重新选择要合并的货品");
  const result = combineRows(rows, options);
  const selected = new Set(rows.map(r => r.line));
  return {
    ...result,
    lines: lines.filter(l => l === result.primary || !selected.has(l)).map(l => l === result.primary ? result.merged : l),
  };
}

function combineRows(rows: MergeRow[], options: AdditionalItemOption[]) {
  const mains = rows.filter(r => r.mode === "primary");
  if (mains.length !== 1 || !validNumber(mains[0].line))
    throw Error("请选择一个包含实际图号的主货品");
  if (rows.some(r => hasPrices(r.line))) throw Error("已核价货品不能直接合并，请先核对报价");
  const primary = mains[0].line;
  const merged = { ...primary, files: [...primary.files], additional_items: [...(primary.additional_items || [])] };
  const quantities: number[] = [];
  const feeNotes = new Set<string>();
  for (const { line, mode, code } of [mains[0], ...rows.filter(r => r.mode !== "primary")]) {
    const isQuantity = mode === "primary" || mode === "tier";
    if (isQuantity) {
      for (const field of ["drawing_revision", "unit_name", "description", "customer_material",
        "surface_treatment", "heat_treatment", "customer_dimensions", "note"] as const) {
        const actual = line[field]?.trim();
        const original = merged[field]?.trim();
        if (original && actual && original !== actual)
          throw Error(line.drawing_no + " 与主货品的版本、单位、描述、材料、成品尺寸、处理要求或备注不一致");
        if (!original && actual) merged[field] = line[field] ?? "";
      }
      quantities.push(line.quantity, ...(line.quantity_tiers || []).map(t => t.quantity));
    } else if (line.quantity_tiers?.length) {
      throw Error(line.drawing_no + " 已有多档数量，请先核对后再转换用途");
    }
    for (const file of line.files) {
      if (!merged.files.some(f => f.attachment_id === file.attachment_id)) merged.files.push(file);
    }
    for (const fee of line.additional_items || [])
      if (!merged.additional_items.some(i => i.item_code === fee.item_code)) merged.additional_items.push(fee);
    if (mode === "fee") {
      if (line.note?.trim()) feeNotes.add(line.note.trim());
      const option = options.find(o => o.item_code === code);
      if (!option) throw Error("请为 " + line.drawing_no + " 选择已启用的附加项目");
      if (!merged.additional_items.some(i => i.item_code === code))
        merged.additional_items.push({ item_code: code, item_name_snapshot: option.item_name,
          amount: null, is_requested: true });
    }
  }
  if (quantities.length > 5 || quantities.some(n => !(n > 0)) || new Set(quantities).size !== quantities.length)
    throw Error("合并后最多五档，数量必须大于零且不能重复");
  // 先校验各数量档的货品要求，再按原顺序追加附加项目备注。
  if (feeNotes.size) {
    const mainNote = merged.note?.trim() || "";
    const notes = mainNote ? [mainNote] : [];
    for (const note of feeNotes) {
      if (!("；" + mainNote + "；").includes("；" + note + "；")) notes.push(note);
    }
    merged.note = notes.join("；");
    if (Array.from(merged.note).length > 1000)
      throw Error(primary.drawing_no + " 合并后客户备注超过 1000 字，请先精简备注");
  }
  if (merged.files.length > 20) throw Error("合并后附件超过 20 份，请先核对");
  merged.files = assignRoles(merged.files);
  merged.quantity_tiers = quantities.slice(1).map(quantity => ({ quantity, unit_price: null }));
  return { primary, merged, quantities };
}

export type ExcelRow = MergeRow & { source: ImportItem };

function groupByDrawing<T extends MergeRow>(rows: T[]) {
  const groups = new Map<string, T[]>();
  for (const row of rows) {
    const number = key(row.line.drawing_no);
    if (!groups.has(number)) groups.set(number, []);
    groups.get(number)!.push(row);
  }
  return groups;
}

export function planExcel(items: ImportItem[], options: AdditionalItemOption[]): ExcelRow[] {
  const rows = items.map(source => {
    const line: QuoteLine = {
      ...newLine(), drawing_no: source.drawing_no, quantity: Number(source.quantity),
      description: source.description, customer_material: source.customer_material,
      customer_dimensions: source.customer_dimensions ?? "",
      surface_treatment: source.surface_treatment, heat_treatment: source.heat_treatment ?? "",
      note: source.note,
      quantity_tiers: (source.quantity_tiers || []).map(q => ({ quantity: Number(q), unit_price: null })),
      additional_items: (source.requested_item_codes || []).map(item_code => ({
        item_code, amount: null, is_requested: true,
        item_name_snapshot: options.find(o => o.item_code === item_code)?.item_name,
      })),
    };
    return { ...suggestMerge(line, options), source };
  });
  for (const group of groupByDrawing(rows).values()) {
    const main = group.find(r => r.mode === "tier");
    if (main) main.mode = "primary";
  }
  return rows;
}

export function setExcelMode(rows: ExcelRow[], row: ExcelRow, mode: MergeRow["mode"], options: AdditionalItemOption[]) {
  setRowMode(rows.filter(r => key(r.line.drawing_no) === key(row.line.drawing_no)), row, mode, options);
}

export function previewExcel(lines: QuoteLine[], rows: ExcelRow[], options: AdditionalItemOption[]) {
  const items: ImportItem[] = [];
  for (const group of groupByDrawing(rows.filter(r => r.mode !== "skip")).values()) {
    const main = group.find(r => r.mode === "primary");
    try {
      if (!main) throw Error("请指定一行主货品");
      const { merged, quantities } = combineRows(group, options);
      items.push({
        ...main.source, quantity: merged.quantity, quantity_tiers: quantities.slice(1),
        description: merged.description, customer_material: merged.customer_material,
        customer_dimensions: main.source.customer_dimensions == null ? undefined : merged.customer_dimensions,
        note: merged.note, heat_treatment: main.source.heat_treatment == null ? undefined : merged.heat_treatment,
        surface_treatment: merged.surface_treatment,
        requested_item_codes: merged.additional_items.map(f => f.item_code),
      });
    } catch (cause) {
      throw Error("Excel 第 " + group.map(r => r.source.row_no).join("、") + " 行（" +
        group[0].line.drawing_no + "）" + (cause as Error).message);
    }
  }
  if (!items.length) throw Error("请至少保留一项货品");
  return mergeExcel(lines, items);
}

export function planDrawings(
  lines: QuoteLine[],
  files: File[],
  target: QuoteLine | undefined,
  mode: DrawingImportMode,
  limits: DrawingLimits,
  assignments = new Map<File, number>(),
): DrawingImport[] {
  const match = drawingMatcher(lines.map(line => ({
    name: line.drawing_no.trim() ? line.description || "" : "",
    codes: [line.drawing_no],
  })));
  const result = files.map((file): DrawingImport => {
    const stem = file.name.replace(/\.[^.]+$/, "").trim();
    const manual = target ? lines.indexOf(target) : assignments.get(file);
    const hit = manual == null ? match(stem) : { target: manual, method: "手动指定", reason: "" };
    const line = hit.target == null ? undefined : lines[hit.target];
    const number = line?.drawing_no.trim() || (target ? files[0].name.replace(/\.[^.]+$/, "").trim() : stem);
    const detected = /\.(docx|xlsx)$/i.test(file.name) ? "other" : drawingKind(file.name);
    const kind: QuoteFile["kind"] = detected ?? "model";
    const ambiguous = hit.reason === "匹配到多个货品";
    const is_skipped = mode === "existing" && !line && !ambiguous;
    const action = ambiguous ? "待指定货品" : is_skipped ? "跳过未匹配" : !line ? "新增货品"
      : line.files.length ? "追加附件" : "匹配现有货品";
    let error = "";
    if (!is_skipped) {
      const limit = drawingLimit(file.name, limits);
      if (ambiguous) error = "匹配到多个货品或多个版本，请指定货品";
      else if (!detected) error = "不支持该图纸或模型格式";
      else if (!file.size) error = "文件为空，请重新选择";
      else if (file.size > limit * 1024 ** 2)
        error = `文件 ${(file.size / 1024 ** 2).toFixed(2)} MB，超过上限 ${limit}MB`;
      else if (!number || number.length > 64) error = "图号为空或超过 64 字，请指定货品或调整文件名";
    }
    return {
      file, drawing_no: number, kind, action, error, is_skipped,
      targetIndex: hit.target, method: hit.method,
      status: is_skipped ? "已跳过" : "待上传",
    };
  });
  const slot = (row: DrawingImport) => row.targetIndex == null
    ? `new:${key(row.drawing_no)}`
    : `line:${row.targetIndex}`;
  const counts = new Map<string, number>();
  const included = result.filter((row) => !row.is_skipped);
  included.forEach((row) => {
    const value = slot(row);
    counts.set(value, (counts.get(value) || 0) + 1);
  });
  included.forEach((row) => {
    const existing = row.targetIndex == null ? 0 : lines[row.targetIndex].files.length;
    if (counts.get(slot(row))! + existing > 20)
      row.error = "每项货品最多 20 份附件";
  });
  const additions = new Set(
    included
      .filter((row) => !row.error && row.action === "新增货品")
      .map((row) => key(row.drawing_no)),
  );
  if (
    lines.length + Math.max(0, additions.size - lines.filter(isBlank).length) >
    500
  )
    throw Error("导入后货品超过 500 项，请拆分询价");
  return result;
}

export function bindDrawing(
  lines: QuoteLine[],
  row: DrawingImport,
  file: QuoteFile,
  target?: QuoteLine,
) {
  if (row.is_skipped) throw Error("未匹配文件已跳过，不能绑定到货品");
  let line = target || (row.targetIndex == null ? matching(lines, row.drawing_no) : lines[row.targetIndex]);
  if (!line) {
    line = lines.find(isBlank);
    if (!line) {
      line = newLine();
      lines.push(line);
    }
  }
  if (!line.drawing_no) {
    line.drawing_no = row.drawing_no;
    line.description ||= row.drawing_no;
  }
  if (line.files.length >= 20) throw Error("每项货品最多 20 份附件");
  line.files = assignRoles([...line.files, file]);
}
