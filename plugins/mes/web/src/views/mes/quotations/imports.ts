import { drawingKind, drawingLimit, drawingMatcher, type DrawingLimits } from "../drawingFormats";
import {
  newLine,
  DEFAULT_DRAWING_REVISION,
  type QuoteLine,
  type QuoteFile,
} from "./api";

export type ImportItem = Pick<
  QuoteLine,
  | "drawing_no"
  | "quantity"
  | "description"
  | "customer_material"
  | "surface_treatment"
  | "note"
> & { row_no: number; heat_treatment?: string };
export type ExcelPreview = {
  items: ImportItem[];
  errors: { row_no: number; message: string }[];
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
  !line.heat_treatment &&
  !line.surface_treatment &&
  !line.note &&
  (!line.drawing_revision ||
    line.drawing_revision === DEFAULT_DRAWING_REVISION) &&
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
  const result = lines.map((line) => ({ ...line, files: [...line.files] }));
  const seen = new Set<string>();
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
    // Preserve identifiers, version, attachments and all fields outside the fixed template.
    Object.assign(line, {
      drawing_no: item.drawing_no,
      quantity: Number(item.quantity),
      description: item.description,
      customer_material: item.customer_material,
      heat_treatment: item.heat_treatment ?? line.heat_treatment ?? "",
      surface_treatment: item.surface_treatment,
      note: item.note || "",
    });
  }
  if (result.length > 500) throw Error("导入后货品超过 500 项，请拆分询价");
  return { lines: result, added, updated };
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
    const detected = drawingKind(file.name);
    const kind = detected ?? "model";
    const ambiguous = hit.reason === "匹配到多个货品";
    const is_skipped = mode === "existing" && !line && !ambiguous;
    const action = ambiguous ? "待指定货品" : is_skipped ? "跳过未匹配" : !line ? "新增货品"
      : line.files.some(value => value.kind === kind) ? "替换现有文件" : "匹配现有货品";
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
    ? `new:${key(row.drawing_no)}:${row.kind}`
    : `line:${row.targetIndex}:${row.kind}`;
  const counts = new Map<string, number>();
  const included = result.filter((row) => !row.is_skipped);
  included.forEach((row) => {
    const value = slot(row);
    counts.set(value, (counts.get(value) || 0) + 1);
  });
  included.forEach((row) => {
    if (counts.get(slot(row))! > 1)
      row.error = "同图号重复上传同类文件，请仅保留一份（非 PDF 原件属于同类）";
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
  line.files = [
    ...line.files.filter((value) => value.kind !== file.kind),
    file,
  ];
}
