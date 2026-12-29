import { computed, onBeforeUnmount, ref, watch, type ComputedRef, type Ref } from "vue";
import { getToken } from "@/utils/auth";
import { operations, parameters, type CostDraft } from "./costSheet";

// 只保存工程师可编辑的数据。客户资料、附件及审核价格不进本地草稿。
export function snapshot(r: CostDraft) {
  return JSON.stringify([
    r.material, r.form, r.breakdown, r.tooling, r.repriceLegacy, r.line.weight_kg,
    r.line.additional_items?.map(f => [f.item_code, f.engineering_amount]),
    r.line.engineering_note, r.materials, r.components,
  ]);
}
function restore(r: CostDraft, data: string) {
  const [material, form, breakdown, tooling, legacy, weight, fees, note, materials, components] = JSON.parse(data);
  r.material = material;
  r.materials = materials ?? r.materials;
  r.components = components ?? r.components;
  r.form = form;
  for (const tier of breakdown) delete tier.costs.material;
  r.breakdown = breakdown;
  r.tooling = tooling ?? undefined;
  r.repriceLegacy = legacy ?? undefined;
  r.line.weight_kg = weight;
  r.line.engineering_note = note;
  const amounts = new Map<string, number | null>(fees ?? []);
  for (const item of r.line.additional_items ?? [])
    if (amounts.has(item.item_code)) item.engineering_amount = amounts.get(item.item_code);
}

// 本机数据不作为可信输入，只接受当前表单支持的数值和数量档。
function validSnapshot(row: CostDraft, data: string) {
  const [name, form, tiers, tooling, legacy, weight, fees, note, materials, components] = JSON.parse(data);
  const amount = (n: unknown) => n == null || (typeof n === "number" && Number.isFinite(n) && n >= 0);
  const stock = new Set<string>(["diameter_mm", "cny_price_per_kg", "surface_area_mm2", "surface_rate_per_m2", ...parameters.map(([k]) => k)]);
  const keys = new Set<string>(["material","other","finishing", ...(row.fields?.map(f => f.id) ?? operations.map(([k]) => k))]);
  keys.delete("tooling");
  return typeof name === "string" && form && ["block","round"].includes(form.shape) &&
    Object.entries(form).every(([k,v]) => k === "shape" || (stock.has(k) && amount(v))) &&
    amount(tooling) && amount(weight) && (legacy == null || typeof legacy === "boolean") &&
    (note == null || typeof note === "string") &&
    (components == null || (Array.isArray(components) && components.length <= 100 && components.every(c =>
      typeof c?.name === "string" && typeof c.material === "string" && typeof c.drawing_no === "string" &&
      typeof c.note === "string" && amount(c.usage) && amount(c.weight_kg) && c.parameters &&
      ["block","round"].includes(c.parameters.shape) &&
      Object.entries(c.parameters).every(([k,v]) => k === "shape" || (stock.has(k) && amount(v))) &&
      Array.isArray(c.rows) && (c.rows.length === 1 || c.rows.length === row.breakdown.length) &&
      c.rows.every((t: CostDraft["breakdown"][number], i: number) => t?.quantity === row.breakdown[i].quantity &&
        amount(t.tooling_amount) && t.costs && typeof t.costs === "object" && !Array.isArray(t.costs) &&
        Object.entries(t.costs).every(([k,v]) => k !== "material" && keys.has(k) && amount(v)))))) &&
    (materials == null || (Array.isArray(materials) && materials.length <= 100 && materials.every(m =>
      typeof m?.name === "string" && typeof m.unit_name === "string" && amount(m.usage) && amount(m.unit_price) &&
      Array.isArray(m.tier_prices) && m.tier_prices.length === row.breakdown.length - 1 &&
      m.tier_prices.every((p: { quantity: number; unit_price?: number }, i: number) =>
        p?.quantity === row.breakdown[i + 1].quantity && amount(p.unit_price))))) &&
    Array.isArray(tiers) && tiers.length === row.breakdown.length &&
    tiers.every((t,i) => t.quantity === row.breakdown[i].quantity && amount(t.tooling_amount) &&
      t.costs && !Array.isArray(t.costs) && typeof t.costs === "object" &&
      Object.entries(t.costs).every(([k,v]) => keys.has(k) && amount(v))) &&
    (fees == null || (Array.isArray(fees) && fees.every(f => Array.isArray(f) && amount(f[1]))));
}

type Change = { index: number; before: string; after: string };
type Edit = { changes: Change[]; before: number | null; after: number | null; group: number };
type Backup = { time: number; schema: string; values: Record<string, string>; rate?: number | null };
type Context = { quoteId: string; orgId?: string; versionNo?: number; currency: string };

export function useCostJournal(props: Context, rows: Ref<CostDraft[]>, visible: Ref<boolean>,
  rate: Ref<number | null>, originalRate: Ref<number | null>, cancelRate: () => void,
  continuous: Ref<boolean>, hidden: Ref<string[]>, widths: Ref<Record<string, number>>) {
  const cache = new WeakMap<CostDraft, ComputedRef<string>>();
  const values = computed(() => rows.value.map(r => {
    let value = cache.get(r);
    if (!value) {
      value = computed(() => snapshot(r));
      cache.set(r, value);
    }
    return value.value;
  }));
  const dirty = computed(() => values.value.map((v, i) => v !== rows.value[i].baseline));
  const undoStack: Edit[] = [], redoStack: Edit[] = [];
  const canUndo = ref(false), canRedo = ref(false), pendingDraft = ref(false);
  const localStatus = ref("");
  let owner = "", key = "", layout = "", schema = "";
  let ready = false, group = 0, typing = false;
  let last: string[] = [], lastRate: number | null = null;
  let inputTimer: ReturnType<typeof setTimeout> | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let backup: Backup;
  function read(key: string) {
    try { return JSON.parse(localStorage.getItem(key) || "null"); }
    catch { return null; }
  }
  function sync() {
    last = values.value;
    lastRate = rate.value;
    canUndo.value = !!undoStack.length;
    canRedo.value = !!redoStack.length;
  }
  function reset() {
    ready = false;
    clearTimeout(inputTimer);
    typing = false;
    clearTimeout(timer);
    pendingDraft.value = false;
    localStatus.value = "";
    undoStack.length = redoStack.length = 0;
    sync();
  }
  function start() {
    if (ready) return;
    owner = getToken()?.userId || "";
    layout = "mes:cost:v1:" + owner + ":" + props.orgId;
    key = layout + ":" + props.quoteId;
    schema = JSON.stringify([props.versionNo, props.currency, rows.value[0]?.fields]);
    const prefs = owner && read(layout);
    if (prefs) {
      continuous.value = prefs.continuous === true;
      if (Array.isArray(prefs.hidden)) {
        const known = new Set(Array.isArray(prefs.fields) ? prefs.fields : []);
        const defaults = hidden.value.filter(id => !known.has(id));
        hidden.value = [...new Set<string>([...defaults, ...prefs.hidden.filter((id: string) => !["price","quantity"].includes(id))])];
      }
      widths.value = Object.fromEntries(Object.entries<number>(prefs.widths || {}).filter(([,n]) =>
        typeof n === "number" && n >= 56 && n <= 480));
    }
    sync();
    ready = true;
    const saved: Backup = owner && read(key);
    if (saved && (saved.rate == null || (Number.isFinite(saved.rate) && saved.rate >= 0)) &&
        saved.schema === schema && saved.time > Date.now() - 7 * 86400000 && saved.values) {
      backup = saved;
      pendingDraft.value = rows.value.some(r => backup.values[r.line.id!]) || saved.rate !== undefined;
    } else {
      backup = { schema, time: Date.now(), values: {} };
      if (saved) {
        localStatus.value = "旧草稿已过期或版本已更新，未恢复";
        try { localStorage.removeItem(key); } catch { /* 禁用存储时仍可手动保存 */ }
      }
    }
  }
  watch([continuous, hidden, widths], () => {
    if (!ready || !owner || owner !== getToken()?.userId) return;
    try {
      localStorage.setItem(layout, JSON.stringify({ continuous: continuous.value, hidden: hidden.value, widths: widths.value, fields: rows.value[0]?.fields?.map(f => f.id) }));
    } catch { localStatus.value = "浏览器无法保存布局"; }
  }, { flush: "sync" });

  function flush(discard = false) {
    clearTimeout(timer);
    if (!ready || pendingDraft.value || !owner || owner !== getToken()?.userId) return;
    try {
      const latest: Backup = read(key);
      if (latest && latest.time > backup.time) {
        localStatus.value = "其他窗口已更新草稿，请保存进度";
        return;
      }
      const entries = { ...backup.values };
      for (const [i, row] of rows.value.entries()) {
        if (!row.line.id) continue;
        if (!discard && dirty.value[i]) entries[row.line.id] = values.value[i];
        else delete entries[row.line.id];
      }
      const changed = !discard && rate.value !== originalRate.value;
      backup = { schema, time: Date.now(), values: entries, rate: changed ? rate.value : undefined };
      if (Object.keys(entries).length || changed) localStorage.setItem(key, JSON.stringify(backup));
      else localStorage.removeItem(key);
      localStatus.value = !discard && (dirty.value.some(Boolean) || changed) ? "草稿已存本机" : "";
    } catch { localStatus.value = "本地草稿保存失败，请保存进度"; }
  }
  function schedule() {
    if (!owner || pendingDraft.value) return;
    clearTimeout(timer);
    localStatus.value = "草稿待保存";
    timer = setTimeout(flush, 500);
  }
  function recover(use: boolean) {
    if (use) {
      try {
        const parsed = rows.value.map(row => {
          const data = backup.values[row.line.id!];
          if (!data) return;
          if (!validSnapshot(row, data)) throw Error();
          return data;
        });
        parsed.forEach((data,i) => { if (data) restore(rows.value[i], data); });
        if (backup.rate !== undefined) {
          cancelRate();
          rate.value = backup.rate;
        }
      } catch { localStatus.value = "草稿格式或数量档不一致，无法恢复"; return; }
    }
    pendingDraft.value = false;
    flush(!use);
  }
  function saved() {
    undoStack.length = redoStack.length = 0;
    sync();
    schema = JSON.stringify([props.versionNo, props.currency, rows.value[0]?.fields]);
    flush();
  }
  function boundary() { group++; }
  function input() {
    typing = true;
    clearTimeout(inputTimer);
    inputTimer = setTimeout(() => { typing = false; }, 0);
  }
  function record() {
    if (!ready || !visible.value || pendingDraft.value || rows.value.length !== last.length) return;
    const changes: Change[] = [];
    values.value.forEach((after,index) => {
      if (last[index] !== after) changes.push({ index, before: last[index], after });
    });
    if (!changes.length && lastRate === rate.value) return;
    const prev = undoStack.at(-1);
    if (typing && prev?.group === group && changes.length === 1 && prev.changes.length === 1 &&
        changes[0].index === prev.changes[0].index) prev.changes[0].after = changes[0].after;
    else {
      if (!typing) boundary();
      undoStack.push({ changes, before: lastRate, after: rate.value, group });
      if (undoStack.length > 60) undoStack.shift();
      if (!typing) boundary();
    }
    redoStack.length = 0;
    sync();
    schedule();
  }
  watch([values, rate], record);
  function replay(redo = false) {
    record();
    const edit = (redo ? redoStack : undoStack).pop();
    if (!edit) return;
    boundary();
    for (const change of edit.changes) restore(rows.value[change.index], redo ? change.after : change.before);
    if (edit.before !== edit.after) {
      cancelRate();
      rate.value = redo ? edit.after : edit.before;
    }
    (redo ? undoStack : redoStack).push(edit);
    sync();
    schedule();
  }
  function pageHide() { if (visible.value) flush(); }
  if (typeof window !== "undefined") window.addEventListener("pagehide", pageHide);
  onBeforeUnmount(() => {
    if (typeof window !== "undefined") window.removeEventListener("pagehide", pageHide);
    pageHide();
    reset();
  });
  return { dirty, localStatus, pendingDraft, canUndo, canRedo, replay, start, reset, saved, flush, recover, boundary, input };
}
