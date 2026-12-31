import type { ObjectDirective } from "vue";
import { ElMessage } from "element-plus";
import { parseNumber } from "./costSheet";

type Value = number | string | null | undefined;

export function displayValue(value: Value, kind?: string) {
  if (value == null || value === "") return "";
  if (["length_mm", "width_mm", "height_mm", "diameter_mm", "area"].includes(kind ?? "")) return Number(value).toFixed(0);
  if (kind === "price_per_kg") return Number(value).toFixed(2);
  if (kind === "weight" || kind === "density") return Number(value).toFixed(3);
  if (kind === "fee") return Number(value).toFixed(2).replace(/\.?0+$/, "");
  return String(value);
}

// 保留真实值用于计算、编辑和复制，显示舍入不写回草稿。
function sync(el: HTMLInputElement, value: Value, kind?: string) {
  el.dataset.exact = value == null ? "" : String(value);
  el.dataset.kind = kind || "";
  if (el !== document.activeElement) el.value = displayValue(value, kind);
  else if (el.value !== el.dataset.exact && (el.value === "" || value == null || Number(el.value) !== Number(value)))
    el.value = el.dataset.exact;
}

export const vSheetValue: ObjectDirective<HTMLInputElement, Value> = {
  mounted(el, { value, arg }) {
    sync(el, value, arg);
    el.addEventListener("focus", () => {
      el.value = el.dataset.exact || "";
      el.select();
    });
    el.addEventListener("blur", () => {
      el.value = displayValue(el.dataset.exact, el.dataset.kind);
    });
  },
  updated(el, { value, arg }) { sync(el, value, arg); }
};

export function editNumber(event: Event, spec: { digits: number; max: number }, write: (n?: number) => void) {
  const input = event.target as HTMLInputElement;
  try {
    const raw = input.value;
    const value = raw === "" ? undefined : parseNumber(raw.startsWith(".") ? "0" + raw : raw, spec);
    write(value);
    input.dataset.exact = value == null ? "" : String(value);
  } catch (e) {
    input.value = input.dataset.exact || "";
    input.select();
    ElMessage.warning((e as Error).message);
  }
}
