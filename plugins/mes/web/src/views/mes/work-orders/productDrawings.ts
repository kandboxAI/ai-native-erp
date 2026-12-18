import { uploadFile, discardFile } from "@/api/systemFile";

import type { MesProductDrawing } from "@plugins/mes/web/src/api/mes";
export type ProductDrawing = MesProductDrawing;
import { drawingKind, drawingContentType, drawingLimit, drawingLimitLabel, type DrawingLimits } from "../drawingFormats";
import { computed, ref, watch } from "vue";
import { http } from "@/utils/http";

export function useProductionDrawingLimits(active: () => boolean) {
  const limits = ref<DrawingLimits>();
  const failed = ref(false);
  async function reload() {
    failed.value = false;
    limits.value = undefined;
    try {
      const response = await http.request<{ data: DrawingLimits }>(
        "get", "/api/mes/production-drawing-limits",
      );
      limits.value = response.data;
    } catch {
      failed.value = true;
    }
  }
  watch(active, enabled => {
    if (enabled) void reload();
  }, { immediate: true });
  const limitLabel = computed(() => limits.value ? drawingLimitLabel(limits.value)
    : failed.value ? "上传限制加载失败" : "正在加载上传限制");
  return { limits, limitLabel, failed, reload };
}

export { drawingKind };
export function selectProductDrawings(
  files: File[],
  kind: ProductDrawing["kind"],
  existingCount: number,
  limits: DrawingLimits,
): ProductDrawing[] {
  if (files.length > 1)
    throw new Error("每个货品只允许一份 PDF 和一份其他原件");
  if (existingCount + files.length > 2)
    throw new Error("图纸与模型合计最多2个文件");
  return files.map((raw) => {
    if (drawingKind(raw.name) !== kind)
      throw new Error(
        kind === "pdf" ? "二维图纸只支持PDF文件" : "请选择支持的非 PDF 原件",
      );
    const limit = drawingLimit(raw.name, limits);
    if (raw.size <= 0) throw new Error("文件为空，请重新选择");
    if (raw.size > limit * 1024 ** 2)
      throw new Error(`${raw.name} 超过上限 ${limit} MB`);
    return { name: raw.name, kind, size: raw.size, raw };
  });
}
/** One picker accepts both types; validate the whole batch before replacing either slot. */
export function mergeProductDrawingSelection(
  incoming: File[],
  limits: DrawingLimits,
  current: ProductDrawing[] = [],
): ProductDrawing[] {
  if (!incoming.length) return [...current];
  if (incoming.length > 2)
    throw new Error("一次最多选择一份 PDF 和一份其他原件");
  const selected = incoming.map((raw) => {
    const kind = drawingKind(raw.name);
    if (!kind) throw new Error("不支持该图纸或模型格式");
    return selectProductDrawings([raw], kind, 0, limits)[0];
  });
  const kinds = new Set(selected.map((file) => file.kind));
  if (kinds.size !== selected.length)
    throw new Error(
      "同一批次每类只能选择一份文件，请选择一份 PDF 和一份其他原件",
    );
  return [...current.filter((file) => !kinds.has(file.kind)), ...selected].sort(
    (a, b) => Number(a.kind === "model") - Number(b.kind === "model"),
  );
}
export async function uploadProductDrawings(files: ProductDrawing[] = []) {
  if (
    files.length > 2 ||
    new Set(files.map((file) => file.kind)).size !== files.length
  )
    throw new Error("每个货品只允许一份 PDF 和一份其他原件");
  const ids: string[] = [];
  for (const file of files) {
    if (!file.id) {
      if (!file.raw || drawingKind(file.name) !== file.kind)
        throw new Error("图纸文件已失效，请重新选择");
      const contentType = drawingContentType(file.name);
      const raw =
        file.raw.type === contentType
          ? file.raw
          : new File([file.raw], file.raw.name, { type: contentType });
      const uploaded = await uploadFile(raw, "mes_work_order_drawing");
      file.id = uploaded.id;
      file.pending = true;
    }
    ids.push(file.id);
  }
  return ids;
}
export function releaseProductDrawings(
  files: ProductDrawing[] = [],
  retained: ProductDrawing[] = [],
) {
  const keep = new Set(retained.map((file) => file.id).filter(Boolean));
  for (const file of files)
    if (file.pending && file.id && !keep.has(file.id))
      discardFile(file.id).catch(() => undefined);
}
export function markProductDrawingsBound(files: ProductDrawing[] = []) {
  for (const file of files) file.pending = false;
}
