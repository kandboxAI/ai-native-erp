// 非 PDF 原件共用一个附件位置，只有实体模型进入几何分析。
const extensions = new Set([
  ..."prt sldprt dwg dxf igs iges x_t x_b xt xb step stp 3mt 3mf 3dxml sat amf ai psd cgr eprt sldftp hcg hsf ifc jpg jpeg sldlfp xaml prtdot ply png smg stl".split(" "),
  "x t",
  "x b"
]);
export const modelAccept = Array.from(extensions, ext => "." + ext).join(",");
export const drawingAccept = ".pdf," + modelAccept;

export function drawingKind(name: string) {
  const ext = /^.+\.([^.]+)$/.exec(name)?.[1].toLowerCase();
  if (ext === "pdf") return "pdf";
  if (ext && extensions.has(ext)) return "model";
  return undefined;
}

export function drawingContentType(name: string) {
  if (drawingKind(name) === "pdf") return "application/pdf";
  return /\.(step|stp)$/i.test(name)
    ? "application/step"
    : "application/octet-stream";
}

export function isNativePart(name: string) {
  return /\.(sldprt|prt|x[ _]?[tb])$/i.test(name);
}

export function isDrawing(name: string) {
  return /\.(pdf|png|jpe?g|dwg|dxf)$/i.test(name);
}

export function isMesh(name: string) {
  return /\.(ply|stl|3mf)$/i.test(name);
}

export function canAnalyze(name: string, nativeConfigured = false, dwgConfigured = false) {
  if (isNativePart(name)) return nativeConfigured;
  if (/\.dwg$/i.test(name)) return dwgConfigured;
  return isDrawing(name) || isMesh(name) || /\.(step|stp|igs|iges)$/i.test(name);
}

/** 只替换本次选中的类别。更换原生模型时不得继续使用上一个版本的配套 STEP。 */
export function replacedDrawingIds(
  current: { id: string; name: string }[],
  incoming: { name: string }[]
) {
  const names = incoming.map(file => file.name);
  const drawings = names.some(isDrawing);
  const models = names.filter(name => !isDrawing(name));
  const paired = models.length === 1 && /\.(step|stp)$/i.test(models[0])
    ? models[0].replace(/\.[^.]+$/, "").toLowerCase()
    : "";
  return current.filter(file => {
    if (isDrawing(file.name)) return drawings;
    if (!models.length) return false;
    if (paired && isNativePart(file.name)) {
      const stem = file.name.replace(/\.[^.]+$/, "").toLowerCase();
      if ([paired, paired + "_stp", paired + "_step"].includes(stem)) return false;
    }
    return true;
  }).map(file => file.id);
}

export type DrawingLimits = Record<"pdf" | "model" | "dxf" | "other", number>;

export function drawingLimitLabel(limits: DrawingLimits) {
  return `PDF ≤ ${limits.pdf} MB，模型 ≤ ${limits.model} MB，DXF ≤ ${limits.dxf} MB，其他 ≤ ${limits.other} MB`;
}

export function drawingLimit(name: string, limits: DrawingLimits) {
  if (/\.pdf$/i.test(name)) return limits.pdf;
  if (/\.dxf$/i.test(name)) return limits.dxf;
  if (/\.(png|jpe?g|dwg|ai|psd)$/i.test(name)) return limits.other;
  return limits.model;
}

type DrawingMatch = {
  target?: number;
  method?: "精确匹配" | "模糊匹配";
  reason: string;
};

const normalize = (text: string) => text.trim().toLowerCase();

export function drawingMatcher(items: {name: string; codes: string[]}[]) {
  const exact = new Map<string, Set<number>>();
  const names = items.map(({ name, codes }, index) => {
    for (const value of [name, ...codes]) {
      if (!value?.trim()) continue;
      const key = normalize(value);
      if (!exact.has(key)) exact.set(key, new Set());
      exact.get(key)!.add(index);
    }
    return normalize(name);
  });
  return (value: string): DrawingMatch => {
    const stem = normalize(value);
    const hits = exact.get(stem);
    if (hits) {
      return hits.size === 1
        ? { target: Array.from(hits)[0], method: "精确匹配", reason: "" }
        : { reason: "匹配到多个货品" };
    }
    // 只匹配完整图号，避免把 A001 配到 A0012 或 A001-02。
    if (!stem) return { reason: "未匹配货品" };
    const escaped = stem.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
    const pattern = new RegExp("(^|[^a-z0-9-])" + escaped + "(?![a-z0-9-])");
    let target: number | undefined;
    for (let index = 0; index < names.length; index++) {
      const name = names[index];
      if (!pattern.test(name)) continue;
      if (target != null) return { reason: "匹配到多个货品" };
      target = index;
    }
    return target == null
      ? { reason: "未匹配货品" }
      : { target, method: "模糊匹配", reason: "" };
  };
}
