<script setup lang="ts">
import { computed, ref, watch, nextTick } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import CostDrawingPreview from "./CostDrawingPreview.vue";
import ManualMaterial from "./ManualMaterial.vue";
import EngineeringFees from "./EngineeringFees.vue";
import { request, type QuoteLine } from "./api";
import { lineReady } from "./validation";
import {
  costForm,
  convertedPrice,
  materialSource,
  costInputs,
  fillRow,
  manualChanges,
  type CostRow,
  type MaterialOption,
} from "./manualCost";

const props = defineProps<{
  quoteId: string;
  currency: string;
  lines: QuoteLine[];
  disabled: boolean;
  savedRate?: number | string | null;
  persist: (lines: QuoteLine[], rate?: number) => Promise<QuoteLine[]>;
}>();
type Row = CostRow & { line: QuoteLine; baseline: string };
type Result = {
  unit_price: string;
  processing: string;
  material: string;
  blank_kg: string;
};
const visible = ref(false),
  saving = ref(false),
  batch = ref(false),
  overwrite = ref(false);
const rows = ref<Row[]>([]),
  index = ref(0),
  search = ref(""),
  pending = ref(false);
const current = computed(() => rows.value[index.value]);
const common = ref<CostRow>({ material: "", form: {} });
const library = ref<MaterialOption[]>([]),
  loadingLibrary = ref(false);
const foreign = computed(() => props.currency !== "CNY");
const rate = ref<number | null>(null),
  originalRate = ref<number | null>(null);
const fetchingRate = ref(false),
  rateStatus = ref("");
const rateChanged = computed(
  () => foreign.value && rate.value !== originalRate.value,
);
const pricedLibrary = computed(() =>
  library.value.map((item) => ({
    ...item,
    currency: props.currency,
    converted_price:
      foreign.value && item.price_unit === "kg"
        ? convertedPrice(Number(item.price_per_kg), rate.value)
        : undefined,
  })),
);
let rateRequest = 0;
function editRate(value?: number | null) {
  ++rateRequest;
  fetchingRate.value = false;
  rate.value = value ?? null;
  rateStatus.value = rate.value ? "手动汇率" : "请填写有效汇率";
}
async function fetchRate() {
  const token = ++rateRequest;
  fetchingRate.value = true;
  rateStatus.value = "获取中…";
  try {
    const ref = await request<{ rate: string; rate_date: string }>(
      "/" + props.quoteId + "/exchange-rate?quote_currency=CNY",
    );
    if (token !== rateRequest || !visible.value) return;
    const value = Number(ref.rate);
    if (!(value > 0 && value <= 1000000)) throw Error("汇率无效");
    rate.value = value;
    rateStatus.value = "参考日期 " + ref.rate_date;
  } catch {
    if (token === rateRequest)
      rateStatus.value = rate.value
        ? "获取失败，已保留原值"
        : "获取失败，请手填汇率";
  } finally {
    if (token === rateRequest) fetchingRate.value = false;
  }
}
async function reprice() {
  if (!rate.value || saving.value) return;
  const changes = [];
  let skipped = 0;
  for (const row of rows.value) {
    const source = materialSource(row, library.value);
    const price = convertedPrice(source || 0, rate.value);
    if (!source || price == null) {
      skipped++;
      continue;
    }
    if (price !== row.form.price_per_kg) changes.push({ row, price, source });
  }
  const skipText = skipped
    ? "跳过 " + skipped + " 项（缺少唯一有效的人民币公斤价）。"
    : "";
  if (!changes.length)
    return ElMessage.info("没有需要换算的材料单价。" + skipText);
  const existing = changes.filter(
    (c) => c.row.form.price_per_kg != null,
  ).length;
  try {
    await ElMessageBox.confirm(
      "按 1 " +
        props.currency +
        " = " +
        rate.value +
        " CNY 重算本工作台全部货品（含筛选隐藏项），将更新 " +
        changes.length +
        " 项，其中覆盖已有单价 " +
        existing +
        " 项，含手填价格。" +
        skipText +
        "加工费率、已填数量档和附加费用保持不变。",
      "批量换算材料单价",
      {
        confirmButtonText: "确认换算",
        cancelButtonText: "取消",
        type: "warning",
      },
    );
  } catch {
    return;
  }
  for (const { row, source, price } of changes) {
    row.form.cny_price_per_kg = source;
    row.form.price_per_kg = price;
  }
  ElMessage.success("已更新 " + changes.length + " 项材料单价，请保存进度");
}
const list = ref<HTMLElement>();
const fields = [
  { key: "density", label: "密度 (g/cm³)", precision: 6, max: 100 },
  { key: "price_per_kg", label: "材料单价 / kg", precision: 2, max: 100000000 },
  { key: "minutes", label: "加工工时 (分钟/件)", precision: 3, max: 1000000 },
  {
    key: "hourly_rate",
    label: "加工费率 / 小时",
    precision: 2,
    max: 100000000,
  },
] as const;
const sizes = computed(() =>
  current.value?.form.shape === "round"
    ? (["length_mm", "diameter_mm"] as const)
    : (["length_mm", "width_mm", "height_mm"] as const),
);
const labels = {
  length_mm: "长",
  width_mm: "宽",
  height_mm: "高",
  diameter_mm: "直径",
};

function snapshot(r: Row) {
  return JSON.stringify([
    r.material,
    r.form,
    r.line.weight_kg,
    r.line.quantity_tiers,
    r.line.additional_items,
    r.line.engineering_note,
  ]);
}
function makeRow(line: QuoteLine): Row {
  const row: Row = {
    line: {
      ...line,
      quantity_tiers: line.quantity_tiers?.map((t) => ({ ...t })),
      additional_items: line.additional_items?.map((f) => ({ ...f })),
    },
    material: line.quoted_material || "",
    form: costForm(line),
    baseline: "",
  };
  row.baseline = snapshot(row);
  return row;
}
const dirty = computed(() => rows.value.map((r) => snapshot(r) !== r.baseline));
const done = computed(() =>
  rows.value.map((r, i) => !dirty.value[i] && lineReady(r.line)),
);
const completed = computed(() => done.value.filter(Boolean).length);
const filtered = computed(() =>
  rows.value
    .map((r, i) => i)
    .filter(
      (i) =>
        (!pending.value || !done.value[i]) &&
        rows.value[i].line.drawing_no
          .toLowerCase()
          .includes(search.value.trim().toLowerCase()),
    ),
);
const targets = computed(() => filtered.value.map((i) => rows.value[i]));
const targetLines = computed(() => targets.value.map((r) => r.line));
const fees = computed(
  () =>
    current.value?.line.additional_items?.filter((i) => i.is_requested) || [],
);
function jump(i: number) {
  if (i < 0 || !rows.value[i]) return;
  index.value = i;
  nextTick(() =>
    list.value?.querySelector(".active")?.scrollIntoView({ block: "nearest" }),
  );
}
let libraryRequest = 0;
function open(lines: QuoteLine[], id?: string) {
  if (!lines.length || props.disabled) return;
  if (lines.length > 500) return ElMessage.warning("一次最多核价 500 项");
  rows.value = lines.map(makeRow);
  const initial = rows.value.find((row) => row.line.id === id);
  if (
    initial &&
    !initial.material &&
    initial.line.customer_material?.length <= 128
  ) {
    initial.material = initial.line.customer_material;
    initial.baseline = snapshot(initial);
  }
  search.value = "";
  pending.value = false;
  batch.value = false;
  overwrite.value = false;
  common.value = { material: "", form: {} };
  visible.value = true;
  ++rateRequest;
  fetchingRate.value = false;
  originalRate.value = rate.value =
    foreign.value && props.savedRate ? Number(props.savedRate) : null;
  rateStatus.value = rate.value ? "已保存汇率" : "";
  if (foreign.value && !rate.value) void fetchRate();
  jump(
    Math.max(
      0,
      lines.findIndex((l) => l.id === id),
    ),
  );
  library.value = [];
  const token = ++libraryRequest;
  loadingLibrary.value = true;
  request<MaterialOption[]>(
    "/" + props.quoteId + "/manual-materials?convert=false",
  )
    .then((items) => {
      if (token === libraryRequest) library.value = items;
    })
    .catch((e) => {
      if (token === libraryRequest) ElMessage.warning(e.message);
    })
    .finally(() => {
      if (token === libraryRequest) loadingLibrary.value = false;
    });
}
defineExpose({ open });
watch([search, pending], () => {
  if (!filtered.value.includes(index.value) && filtered.value.length)
    jump(filtered.value[0]);
});
const result = ref<Result>(),
  error = ref(""),
  retry = ref(0);
const inputs = computed(() => current.value && costInputs(current.value.form));
watch(
  [visible, inputs, retry],
  ([show, data], _, cleanup) => {
    result.value = undefined;
    error.value = "";
    if (!show || !data) return;
    let active = true;
    const timer = setTimeout(async () => {
      try {
        const price = await request<Result>(
          "/manual-cost/preview",
          "post",
          data,
        );
        if (active) result.value = price;
      } catch (e) {
        if (active) error.value = e instanceof Error ? e.message : "试算失败";
      }
    }, 250);
    cleanup(() => {
      active = false;
      clearTimeout(timer);
    });
  },
  { flush: "sync" },
);
function fill() {
  for (const row of targets.value) fillRow(row, common.value, overwrite.value);
  ElMessage.success(
    "已在工作台填充 " + targets.value.length + " 项，请核对后保存",
  );
}
function copyLast() {
  const previous = rows.value[index.value - 1];
  if (!previous) return;
  current.value.material = previous.material;
  current.value.form = { ...previous.form };
}
function close() {
  if (saving.value) return;
  if (!dirty.value.some(Boolean) && !rateChanged.value) {
    visible.value = false;
    return;
  }
  ElMessageBox.confirm(
    (rateChanged.value ? "汇率尚未保存。" : "") +
      (dirty.value.some(Boolean)
        ? "还有 " + dirty.value.filter(Boolean).length + " 项未保存。"
        : "") +
      "关闭后将丢失这些修改。",
    "关闭人工核价",
    {
      type: "warning",
      confirmButtonText: "放弃修改",
      cancelButtonText: "继续核价",
    },
  )
    .then(() => (visible.value = false))
    .catch(() => {});
}
const previousIndex = computed(() =>
  filtered.value.filter((i) => i < index.value).at(-1),
);
const nextIndex = computed(() => filtered.value.find((i) => i > index.value));
async function save(mode: "next" | "all" | "direct") {
  if (saving.value || props.disabled) return;
  const r = current.value;
  const direct = mode === "direct";
  const wanted =
    mode === "all" ? rows.value.filter((_, i) => dirty.value[i]) : [r];
  const candidates = wanted.filter(
    (row) => direct || (row.material.trim() && costInputs(row.form)),
  );
  if (rateChanged.value && !rate.value)
    return ElMessage.warning("请填写大于零的汇率");
  if (!candidates.length && !(mode === "all" && rateChanged.value))
    return ElMessage.warning("请补齐材料、毛坯尺寸、密度、单价、工时和费率");
  const following = nextIndex.value;
  saving.value = true;
  try {
    if (
      !direct &&
      candidates.some(
        (row) =>
          row.line.adopted_cnc_quote_id ||
          row.line.historical_route_line_id ||
          (!row.line.manual_cost && row.line.unit_price != null),
      )
    ) {
      await ElMessageBox.confirm(
        "保存人工核价将替换已有工程原价、解除已选工艺路线。已有数量档单价保留。",
        "确认更新报价",
        {
          type: "warning",
          confirmButtonText: "确认更新",
          cancelButtonText: "取消",
        },
      );
    }
    const prices =
      direct || !candidates.length
        ? []
        : await request<Result[]>(
            "/manual-cost/batch-preview",
            "post",
            candidates.map((row) => costInputs(row.form)),
          );
    const updates = candidates.map((row, i) =>
      direct
        ? { ...row.line, manual_cost: null }
        : {
            ...row.line,
            ...manualChanges(
              row.line,
              costInputs(row.form)!,
              row.material,
              Number(prices[i].unit_price),
            ),
          },
    );
    if (mode === "next") {
      const missing = updates[0].additional_items?.find(
        (f) => f.is_requested && f.engineering_amount == null,
      );
      if (!updates[0].weight_kg || missing) {
        ElMessage.warning(
          !updates[0].weight_kg
            ? "请填写大于 0 的成品净重，或先保存进度"
            : "请填写" +
                (missing?.item_name_snapshot || missing?.item_code) +
                "金额，不收费请填 0",
        );
        return;
      }
    }
    const savingRate = foreign.value ? (rate.value ?? undefined) : undefined;
    const saved = await props.persist(updates, savingRate);
    originalRate.value = savingRate ?? null;
    const ids = new Set(updates.map((l) => l.id));
    const byId = new Map(saved.map((l) => [l.id, l]));
    rows.value = rows.value.map((row) =>
      ids.has(row.line.id) ? makeRow(byId.get(row.line.id)!) : row,
    );
    const skipped = wanted.length - updates.length;
    if (skipped)
      ElMessage.warning(
        "已保存 " +
          updates.length +
          " 项，另有 " +
          skipped +
          " 项参数未填全，仍保留在工作台",
      );
    else
      ElMessage.success(
        direct
          ? "已保留原价并切换为直接填价"
          : updates.length
            ? "已保存 " + updates.length + " 项核价进度"
            : "已保存询价汇率",
      );
    if (mode === "next" && following != null) jump(following);
    else if (
      pending.value &&
      !filtered.value.includes(index.value) &&
      filtered.value.length
    )
      jump(filtered.value[0]);
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(e instanceof Error ? e.message : "保存失败，输入已保留");
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <el-button
    type="primary"
    plain
    :disabled="disabled || !lines.length"
    @click="open(lines)"
    >人工核价（{{ lines.length }}）</el-button
  >
  <el-dialog
    v-model="visible"
    fullscreen
    append-to-body
    destroy-on-close
    class="manual-desk"
    :before-close="close"
    :close-on-click-modal="false"
    :show-close="!saving"
    @opened="jump(index)"
    @closed="rows = []"
    aria-label="人工核价工作台"
  >
    <template #header>
      <div class="bar">
        <strong>人工核价工作台</strong>
        <span>已完成 {{ completed }} / {{ rows.length }}</span>
        <el-progress
          :percentage="Math.round((100 * completed) / (rows.length || 1))"
          :show-text="false"
          style="width: 120px"
        />
        <span>未保存 {{ dirty.filter(Boolean).length }} 项</span>
        <div v-if="foreign" class="rate-tools">
          <span>1 {{ currency }} =</span>
          <el-input-number
            aria-label="人工核价汇率"
            :model-value="rate"
            @update:model-value="editRate"
            :controls="false"
            :precision="8"
            :min="0"
            :max="1000000"
            :disabled="saving"
            placeholder="手填汇率"
          />
          <span>CNY</span>
          <el-button
            link
            type="primary"
            :loading="fetchingRate"
            :disabled="saving"
            @click="fetchRate"
            >获取参考汇率</el-button
          >
          <el-button
            plain
            type="primary"
            size="small"
            :disabled="!rate || saving || loadingLibrary || fetchingRate"
            @click="reprice"
            >批量换算材料单价</el-button
          >
          <span>{{ rateStatus }}{{ rateChanged ? " · 未保存" : "" }}</span>
        </div>
        <el-button :disabled="saving" @click="batch = !batch">{{
          batch ? "收起批量设置" : "批量设置"
        }}</el-button>
      </div>
    </template>
    <div v-if="current" v-loading="saving" class="desk-body">
      <el-form
        v-if="batch"
        class="batch"
        label-position="top"
        :disabled="saving"
        size="small"
      >
        <el-form-item label="统一材料"
          ><ManualMaterial
            v-model="common.material"
            :form="common.form"
            :quote-id="quoteId"
            :currency="currency"
            :loading="loadingLibrary"
            :library="pricedLibrary"
            :exchange-rate="rate"
        /></el-form-item>
        <el-form-item v-for="f in fields" :key="f.key" :label="f.label"
          ><el-input-number
            v-model="common.form[f.key]"
            :precision="f.precision"
            :min="0"
            :max="f.max"
            :controls="false"
        /></el-form-item>
        <el-checkbox v-model="overwrite">覆盖已填参数</el-checkbox>
        <el-button type="primary" :disabled="!targets.length" @click="fill"
          >填充列表（{{ targets.length }}）</el-button
        >
        <EngineeringFees
          :lines="targetLines"
          :currency="currency"
          :busy="saving"
        />
      </el-form>
      <div class="panels">
        <aside>
          <div class="filter">
            <el-input v-model="search" placeholder="搜索图号" clearable />
            <el-checkbox v-model="pending">只看待报价</el-checkbox>
            <span>{{ filtered.length }} 项</span>
          </div>
          <div ref="list" class="goods">
            <button
              v-for="i in filtered"
              :key="rows[i].line.id"
              type="button"
              :class="{ active: i === index }"
              :aria-current="i === index"
              @click="jump(i)"
            >
              <b>{{ i + 1 }}　{{ rows[i].line.drawing_no }}</b>
              <span>{{ rows[i].line.customer_material || "未指定材料" }}</span>
              <span :class="{ complete: done[i], changed: dirty[i] }">{{
                dirty[i] ? "未保存" : done[i] ? "✓ 已完成" : "待报价"
              }}</span>
            </button>
            <el-empty
              v-if="!filtered.length"
              description="没有匹配的货品"
              :image-size="60"
            />
          </div>
        </aside>
        <main v-if="filtered.length">
          <CostDrawingPreview
            :key="current.line.id"
            :line="current.line"
            :quote-id="quoteId"
          />
        </main>
        <section
          v-if="filtered.length"
          :key="current.line.id"
          class="parameters"
        >
          <div class="bar">
            <strong>核价参数</strong><span>{{ currency }} · 未税</span>
            <el-button link type="primary" :disabled="!index" @click="copyLast"
              >复制上一项参数</el-button
            >
          </div>
          <p>
            {{ current.line.drawing_no }} · {{ current.line.quantity }}
            {{ current.line.unit_name }}　{{ current.line.description }}
          </p>
          <p>客户材料　{{ current.line.customer_material || "未指定" }}</p>
          <p
            v-if="
              current.line.heat_treatment ||
              current.line.surface_treatment ||
              current.line.note
            "
          >
            {{
              [
                current.line.heat_treatment,
                current.line.surface_treatment,
                current.line.note,
              ]
                .filter(Boolean)
                .join(" · ")
            }}
          </p>
          <el-form label-position="top" :disabled="saving">
            <el-form-item label="报价采用材料" required>
              <ManualMaterial
                v-model="current.material"
                :form="current.form"
                :quote-id="quoteId"
                :currency="currency"
                :loading="loadingLibrary"
                :library="pricedLibrary"
                :exchange-rate="rate"
              />
            </el-form-item>
            <div class="pair">
              <el-form-item
                v-for="f in fields.slice(0, 2)"
                :key="f.key"
                :label="f.label"
                required
              >
                <el-input-number
                  v-model="current.form[f.key]"
                  :precision="f.precision"
                  :min="0"
                  :max="f.max"
                  :controls="false"
                />
              </el-form-item>
            </div>
            <el-form-item label="毛坯尺寸 (mm)" required>
              <el-radio-group v-model="current.form.shape" size="small">
                <el-radio-button value="block">方料</el-radio-button
                ><el-radio-button value="round">圆棒</el-radio-button>
              </el-radio-group>
              <div class="sizes">
                <el-input-number
                  v-for="key in sizes"
                  :key="key"
                  v-model="current.form[key]"
                  :aria-label="labels[key]"
                  :precision="3"
                  :min="0"
                  :max="1000000"
                  :controls="false"
                >
                  <template #prefix>{{ labels[key] }}</template>
                </el-input-number>
              </div>
            </el-form-item>
            <div class="pair">
              <el-form-item
                v-for="f in fields.slice(2)"
                :key="f.key"
                :label="f.label"
                required
              >
                <el-input-number
                  v-model="current.form[f.key]"
                  :precision="f.precision"
                  :min="0"
                  :max="f.max"
                  :controls="false"
                />
              </el-form-item>
              <el-form-item label="单件净重 (kg)" required
                ><el-input-number
                  v-model="current.line.weight_kg"
                  :min="0"
                  :max="1000000"
                  :precision="6"
                  :controls="false"
              /></el-form-item>
              <el-form-item label="毛坯重 (kg)"
                ><span>{{ result?.blank_kg ?? "—" }}</span></el-form-item
              >
            </div>
            <div class="summary" aria-live="polite">
              <template v-if="result"
                ><div>
                  材料费 {{ result.material }}　+　加工费
                  {{ result.processing }}
                </div>
                <strong
                  >工程原价　{{ result.unit_price }} {{ currency }} / 件</strong
                ></template
              >
              <template v-else-if="error"
                >{{ error }}
                <el-button link type="primary" @click="retry++"
                  >重试</el-button
                ></template
              >
              <template v-else>{{
                inputs
                  ? "正在计算…"
                  : "补齐尺寸、密度、材料单价、工时和费率后自动计算"
              }}</template>
            </div>
            <template v-if="current.line.quantity_tiers?.length">
              <h4>数量档单价 · 留空沿用工程原价</h4>
              <label
                v-for="tier in current.line.quantity_tiers"
                :key="tier.id"
                class="amount"
                >{{ tier.quantity }} {{ current.line.unit_name
                }}<el-input-number
                  v-model="tier.unit_price"
                  :placeholder="result?.unit_price"
                  :precision="2"
                  :min="0"
                  :max="100000000"
                  :controls="false"
              /></label>
            </template>
            <template v-if="fees.length"
              ><h4>附加项目 · 每项一次，不收费填 0</h4>
              <label v-for="fee in fees" :key="fee.item_code" class="amount"
                >{{ fee.item_name_snapshot || fee.item_code
                }}<el-input-number
                  v-model="fee.engineering_amount"
                  placeholder="工程金额"
                  :precision="2"
                  :min="0"
                  :max="100000000"
                  :controls="false"
              /></label>
            </template>
            <el-form-item label="工程内部说明"
              ><el-input
                type="textarea"
                v-model="current.line.engineering_note"
                maxlength="1000"
                :rows="2"
            /></el-form-item>
            <el-button
              v-if="current.line.manual_cost"
              link
              :disabled="dirty[index]"
              @click="save('direct')"
              >保留已存原价，改为直接填价</el-button
            >
          </el-form>
        </section>
      </div>
    </div>
    <template #footer>
      <div class="erp-form-actions">
        <span v-if="current" class="counter"
          >第 {{ index + 1 }} /
          {{ rows.length }} 项　·　保存后请回明细提交初审</span
        >
        <el-button :disabled="saving" @click="close">关闭</el-button>
        <el-button
          :disabled="saving || previousIndex == null"
          @click="jump(previousIndex!)"
          >上一项</el-button
        >
        <el-button
          :disabled="saving || (!dirty.some(Boolean) && !rateChanged)"
          @click="save('all')"
          >保存进度</el-button
        >
        <el-button
          type="primary"
          :loading="saving"
          :disabled="!filtered.length || !result || !current?.material.trim()"
          @click="save('next')"
          >{{ nextIndex == null ? "保存当前项" : "保存并下一项" }}</el-button
        >
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.rate-tools {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
}
.rate-tools .el-input-number {
  width: 132px;
}
.rate-tools .el-button {
  margin: 0;
}
:global(.el-dialog.manual-desk.is-fullscreen) {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  padding: 0;
}
:global(.manual-desk > .el-dialog__header) {
  padding: 14px 56px 14px 20px;
  border-bottom: 1px solid var(--el-border-color-light);
}
:global(.manual-desk > .el-dialog__body) {
  min-height: 0;
  flex: 1;
  display: flex;
  overflow: auto;
}
:global(.manual-desk > .el-dialog__footer) {
  padding: 12px 20px;
  border-top: 1px solid var(--el-border-color-light);
}
.erp-form-actions {
  margin: 0;
  align-items: center;
}
.counter {
  margin-right: auto;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.desk-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}
.bar,
.batch,
.sizes,
.amount,
.filter {
  display: flex;
  align-items: center;
  gap: 12px;
}
.bar,
.filter,
.batch {
  flex-wrap: wrap;
  font-size: 13px;
}
.bar strong {
  font-size: 17px;
  color: var(--el-text-color-primary);
}
.batch {
  padding: 12px 20px;
  align-items: flex-end;
  border-bottom: 1px solid var(--el-border-color-light);
  max-height: 30vh;
  overflow: auto;
}
.batch .el-form-item {
  margin: 0;
  width: 124px;
}
.batch .el-form-item:first-child {
  width: 230px;
}
.panels {
  flex: 1;
  display: grid;
  grid-template-columns: clamp(190px, 16vw, 290px) minmax(0, 1fr) clamp(
      350px,
      26vw,
      460px
    );
  min-height: 0;
}
aside {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--el-border-color-light);
}
.filter {
  padding: 14px 14px 6px;
  row-gap: 4px;
  justify-content: space-between;
}
.filter .el-checkbox {
  margin: 0;
}
.goods,
main,
.parameters {
  overflow: auto;
  min-width: 0;
}
.goods {
  flex: 1;
}
.goods button {
  display: grid;
  text-align: left;
  width: 100%;
  padding: 14px;
  gap: 6px;
  overflow-wrap: anywhere;
  color: var(--el-text-color-regular);
  border: 0;
  border-top: 1px solid var(--el-border-color-lighter);
  border-left: 3px solid transparent;
  background: transparent;
  cursor: pointer;
  font-size: 13px;
}
.goods button:hover {
  background: var(--el-fill-color-light);
}
.goods button.active {
  background: var(--el-color-primary-light-9);
  border-left-color: var(--el-color-primary);
}
.goods button.active b {
  color: var(--el-color-primary);
}
.complete {
  color: var(--el-color-success);
}
.changed {
  color: var(--el-color-warning);
}
main {
  padding: 16px;
  background: var(--el-fill-color-extra-light);
  container-type: size;
}
main :deep(.drawing-scroll) {
  height: max(220px, calc(100cqh - 148px));
}
.parameters {
  border-left: 1px solid var(--el-border-color-light);
  padding: 16px;
  overflow-wrap: anywhere;
}
.parameters .bar .el-button {
  margin-left: auto;
}
.parameters p {
  font-size: 13px;
  margin: 8px 0;
  line-height: 1.5;
}
.parameters .el-form {
  margin-top: 14px;
}
.parameters .el-form-item {
  margin-bottom: 12px;
}
.pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 12px;
}
.parameters .el-input-number,
.sizes,
.batch .el-input-number {
  width: 100%;
  min-width: 0;
}
.sizes {
  gap: 6px;
  margin-top: 8px;
}
.sizes .el-input-number {
  flex: 1;
}
.sizes :deep(.el-input__wrapper) {
  padding: 0 5px;
}
.summary {
  background: var(--el-color-primary-light-9);
  padding: 12px;
  line-height: 1.8;
  border-radius: 6px;
  margin-bottom: 14px;
}
.summary strong {
  font-size: 17px;
  color: var(--el-color-primary);
}
.parameters h4 {
  margin: 16px 0 10px;
  font-size: 13px;
}
.amount {
  justify-content: space-between;
  margin-bottom: 10px;
}
.amount .el-input-number {
  width: 48%;
  flex-shrink: 0;
}
@media (max-width: 1100px) {
  .panels {
    grid-template-columns: 170px minmax(0, 1fr) 330px;
  }
  .parameters,
  main {
    padding: 10px;
  }
}
@media (max-width: 840px) {
  .panels {
    grid-template-columns: 165px minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) minmax(0, 1fr);
  }
  aside {
    grid-row: span 2;
  }
  .counter {
    display: none;
  }
}
</style>
