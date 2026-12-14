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
