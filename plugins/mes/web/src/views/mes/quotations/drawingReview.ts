import type { QuoteLine, QuickData } from "./api";

export const reviewFields = [
  { key: "customer_material", label: "客户材料", max: 128 },
  { key: "customer_dimensions", label: "成品尺寸 (mm)", max: 128 },
  { key: "surface_treatment", label: "表面处理", max: 500 },
  { key: "heat_treatment", label: "热处理", max: 256 },
] as const;
export type ReviewKey = typeof reviewFields[number]["key"];
export type ReviewValues = Record<ReviewKey, string>;

export function requirementsOf(line: QuoteLine): ReviewValues {
  return {
    customer_material: line.customer_material.trim(),
    customer_dimensions: line.customer_dimensions?.trim() || "",
    surface_treatment: line.surface_treatment?.trim() || "",
    heat_treatment: line.heat_treatment?.trim() || "",
  };
}

export function sourceOf(line: QuoteLine) {
  return JSON.stringify([line.drawing_no.trim(), line.drawing_revision.trim(),
    line.files.filter(f => f.role_key !== "extra").map(f => f.attachment_id + ":" + f.role_key).sort()]);
}

export function submissionReminder(lines: QuoteLine[], saved: Map<QuoteLine["id"], QuoteLine>) {
  let differences = 0, unfinished = 0, uncertain = 0;
  for (const line of lines) {
    try {
      const state = reviewStatus(line, saved.get(line.id));
      if (state.confirmed) continue;
      if (!state.data) unfinished++;
      else if (state.mismatches.length) differences++;
      else if (state.needsReview) uncertain++;
    } catch {
      // 异常识别数据只影响提示，仍允许提交。
      unfinished++;
    }
  }
  return [
    differences && differences + " 项货品有差异",
    uncertain && uncertain + " 项货品待核对",
    unfinished && unfinished + " 项货品审核未完成",
  ].filter(Boolean).join("，");
}

export function reviewBasis(line: QuoteLine) {
  return JSON.stringify([requirementsOf(line), line.description.trim(), line.note?.trim() || ""]);
}

const translations = new Map([
  ["anodizing", "阳极氧化"], ["anodized", "阳极氧化"], ["anodising", "阳极氧化"],
  ["hardanodizing", "硬质阳极氧化"], ["hardanodized", "硬质阳极氧化"],
  ["blackoxide", "发黑"], ["zincplating", "镀锌"], ["passivation", "钝化"],
  ["quenching", "淬火"], ["tempering", "回火"], ["annealing", "退火"],
  ["quenchingandtempering", "调质"], ["normalizing", "正火"], ["nitriding", "氮化"],
]);

function canonical(field: ReviewKey, value: string) {
  const text = value.normalize("NFKC").toLowerCase().replace(/\s+/g, "");
  if (field === "customer_dimensions") {
    // 只等同完整的毫米尺寸，保留轴的顺序、公差、单位及其他限定条件。
    const standard = text.replace(/[x*]/g, "×").replace(/^[φø⌀]/, "φ");
    if (/^(?:φ\d+(?:\.\d+)?|\d+(?:\.\d+)?(?:(?:mm)?×\d+(?:\.\d+)?){2})(?:mm)?$/.test(standard))
      return standard.replace(/mm/g, "").replace(/(\.\d*?)0+(?=×|$)/g, "$1").replace(/\.(?=×|$)/g, "");
    return standard;
  }
  if (field === "customer_material") return text;
  return translations.get(text) || text;
}

function dimensionText(data: QuickData, customer: string) {
  if (data.diameter_mm && (/^[φΦøØ⌀]/.test(customer) || !data.bounds?.length))
    return "Φ" + data.diameter_mm;
  const bounds = data.drawing_bounds?.every(n => n != null) ? data.drawing_bounds : data.bounds;
  return bounds?.length === 3 ? bounds.map(n => n ?? "?").join(" × ") : "";
}

export function compareDrawing(values: ReviewValues, data: QuickData) {
  const facts = {
    customer_material: data.material,
    customer_dimensions: dimensionText(data, values.customer_dimensions),
    surface_treatment: data.treatment,
    heat_treatment: data.heat_treatment,
  };
  return reviewFields.map(field => {
    const source = values[field.key];
    const value = facts[field.key]?.trim() || "";
    const incomplete = field.key === "customer_dimensions" && value.includes("?");
    const state = !value && !source ? "无数据" : incomplete ? "尺寸不全" : !value ? "未识别" :
      !source ? "客户未填" : canonical(field.key, source) === canonical(field.key, value) ? "一致" : "有差异";
    return { ...field, value, state, incomplete, attention: !["一致", "无数据"].includes(state) };
  });
}

export function reviewStatus(line: QuoteLine, saved?: QuoteLine) {
  const task = line.recognition;
  const stale = !!task && (!saved || sourceOf(line) !== sourceOf(saved));
  const data = !stale && (task?.status_code === "completed" || task?.has_retained_data) ? task.quick_data : undefined;
  const comparisons = data ? compareDrawing(requirementsOf(line), data) : [];
  const confirmed = !!(data && task?.reviewed_at && saved && reviewBasis(line) === reviewBasis(saved));
  const mismatches = comparisons.filter(row => row.state === "有差异").map(row => row.key);
  const check = comparisons.some(row => row.attention) || !!data?.warnings?.length ||
    !comparisons.some(row => row.value);
  const label = stale ? "需重新识别" : !task ? (line.files.some(f => f.role_key !== "extra") ? "未识别" : "无主文件") :
    task.status_code === "queued" ? "待识别" : task.status_code === "running" ? "识别中" :
    !data ? "识别未完成" : task.has_retained_data ? "补识别失败，查看原值" :
    !Object.keys(data).length ? "无可用参数" : confirmed ? "已确认" : mismatches.length ? mismatches.length + " 项差异" :
    check ? "待核对" : "未发现差异";
  const interrupted = task && ["failed", "cancelled"].includes(task.status_code);
  const needsReview = stale || !!interrupted || (!!data && !confirmed && (check || mismatches.length > 0));
  const tone = confirmed ? "success" : mismatches.length ? "danger" : needsReview ? "warning" : "primary";
  return { label, data, confirmed, stale, mismatches, needsReview, tone } as const;
}
