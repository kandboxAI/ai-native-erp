import { isDrawing, isNativePart } from "../drawingFormats";

type Group = {
  name: string;
  kind: "part" | "assembly" | "list" | "unknown";
  pages: number[];
};
export type PdfIndex = { total: number; groups: Group[] };
export type PdfRow = {
  name: string;
  kind: Group["kind"];
  pages: string;
  selected: boolean;
  model: number;
  created?: string;
  queued?: boolean;
};

const key = (text: string) => text.trim().toLowerCase();

export function drawingTitle(text = "") {
  const lines = text.split(/\n/).map((line) => line.trim());
  for (const line of lines) {
    if (/\.(slddrw|sldprt)$/i.test(line)) return line.replace(/\.[^.]+$/, "").slice(0, 180);
  }
  for (const line of [...lines].reverse()) {
    if (/^(?=[\w.+-]*\d{3})[\w.+-]{5,150}$/.test(line) && /[A-Za-z_-]/.test(line))
      return line;
  }
  for (const line of lines) {
    const match =
      /^(?:图号|零件号|drawing\s*(?:no\.?|number)|part\s*no\.?)\s*[:：]?\s*([\w.-]+)$/i.exec(
        line,
      );
    if (match) return match[1].slice(0, 180);
  }
  return "";
}

export function pageDrawingTitle(page: { title?: string; text?: string }) {
  return (page.title || drawingTitle(page.text || "")).trim();
}

function trailingSerial(text: string) {
  return /(?:^|[^\d])(\d{3})$/.exec(text.trim())?.[1] || "";
}

export function matchedPageIndex(
  partName: string,
  pages: Array<{ title?: string; text?: string }>,
) {
  const name = partName.trim();
  if (!name || !pages.length) return 0;
  const exact = pages.findIndex(
    (page) => key(pageDrawingTitle(page)) === key(name),
  );
  if (exact >= 0) return exact;
  const serial = trailingSerial(name);
  if (!serial) return 0;
  const fallback = pages.findIndex(
    (page) => trailingSerial(pageDrawingTitle(page)) === serial,
  );
  return fallback >= 0 ? fallback : 0;
}
export function companionStep(file: File, models: File[]) {
  if (!isNativePart(file.name)) return undefined;
  const stem = key(file.name.replace(/\.[^.]+$/, ""));
  const matches = models.filter(
    (model) =>
      /\.ste?p$/i.test(model.name) &&
      [stem, stem.replace(/_ste?p$/, "")].includes(
        key(model.name.replace(/\.[^.]+$/, "")),
      ),
  );
  return matches.length === 1 ? matches[0] : undefined;
}

export function pdfRows(index: PdfIndex, models: File[]): PdfRow[] {
  const companions = new Set(
    models.map((file) => companionStep(file, models)).filter(Boolean),
  );
  const stems = models.map((file) =>
    companions.has(file) ? "" : key(file.name.replace(/\.[^.]+$/, "")),
  );
  const rows = index.groups.map((group) => {
    const name = key(group.name);
    const exact = stems.filter(
      (stem) => stem && (name === stem || name === stem.replace(/_ste?p$/, "")),
    );
    const candidates = exact.length
      ? exact
      : stems.filter(
          (stem) =>
            stem.length >= 4 &&
            [name.split("_")[0], name.split(" ")[0]].includes(stem),
        );
    const model =
      candidates.length === 1 && group.kind === "part"
        ? stems.indexOf(candidates[0])
        : -1;
    return {
      name: group.name,
      pages: group.pages.join(","),
      kind: group.kind,
      model,
      selected: group.kind === "part" && (!models.length || model >= 0),
    };
  });
  const assigned = rows.map((row) => row.model);
  rows.forEach((row) => {
    if (
      row.model >= 0 &&
      assigned.indexOf(row.model) !== assigned.lastIndexOf(row.model)
    ) {
      row.model = -1;
      row.selected = false;
    }
  });
  return rows;
}

export function selectedGroups(rows: PdfRow[], total: number, models: File[]) {
  const used = new Set<number>();
  const assigned = new Set<number>();
  const groups = rows
    .filter((row) => row.selected)
    .map((row) => {
      const pages: number[] = [];
      for (const range of row.pages.split(/[,，]/)) {
        const match = /^(\d+)(?:\s*-\s*(\d+))?$/.exec(range.trim());
        const first = Number(match?.[1]);
        const last = Number(match?.[2] ?? first);
        if (!first || first > last || last > total)
          throw Error("请检查页码，可填写 1,3-5");
        for (let i = first; i <= last; i++) {
          if (used.has(i)) throw Error("第 " + i + " 页重复选择，请核对分组");
          pages.push(i);
          used.add(i);
        }
      }
      const model = models[row.model];
      if (row.model !== -1) {
        if (!model || isDrawing(model.name) || assigned.has(row.model))
          throw Error("模型无效或重复分配，请核对分组");
        assigned.add(row.model);
      }
      const paired = model && companionStep(model, models);
      if (paired) {
        const id = models.indexOf(paired);
        if (assigned.has(id)) throw Error("同一份配套 STEP 不能重复分配");
        assigned.add(id);
      }
      return { row, pages, model, paired };
    });
  if (!groups.length) throw Error("请至少选择一组图纸");
  return groups;
}
