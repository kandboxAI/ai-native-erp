/**
 * 教师画像（需求 2 / P2-2）状态与动作层：全部走真实后端接口。
 *
 * 设计口径：
 * - **画像维度、指标、权重、综合分、等级、排名、优势短板、成长任务建议
 *   全部由后端 `portrait_service.py` 计算**，前端只做展示与表单校验，
 *   不再用 `teacher-config/mock.ts` 的业务记录本地拼一套口径（避免两套算法打架）。
 * - 页面接入方式：`onMounted` 里 `await hydratePortrait()`；需要本人视角用
 *   `await loadMyPortrait()`（走 `/portrait/me`，**不受数据范围限制**）。
 * - **需求 2 的权限隔离**：教师端拿到的快照里 `score_hidden = true`，
 *   `total_score` / `level_code` / `school_rank` / `department_rank` 已被服务端抹空，
 *   前端**不要**再用本地数据补算分数。
 * - 降级：接口不可用（未登录 / 无权限 / 后端未起）时 `portraitReady` 保持 false，
 *   调用方继续用 `teacher-config/mock.ts` 的演示数据，保证页面不白屏。
 */

import { reactive, ref } from "vue";

import {
  aggregatePortrait,
  archivePortrait,
  createPortraitDimension,
  createPortraitGrowth,
  createPortraitMetric,
  deletePortraitDimension,
  deletePortraitMetric,
  getMyPortrait,
  getPortraitOptions,
  getPortraitSummary,
  listPortraitGrowths,
  listPortraitSnapshots,
  publishPortrait,
  savePortraitManualScore,
  updatePortraitDimension,
  updatePortraitGrowth,
  updatePortraitMetric,
  type PortraitDimension,
  type PortraitGrowth,
  type PortraitMetric,
  type PortraitMyView,
  type PortraitOptions,
  type PortraitSnapshot,
  type PortraitSummary
} from "@plugins/edu/web/src/api/educationPortrait";

export type PortraitPeriod = { period_type_code: string; period_label: string };

/**
 * 后端 `app/db/pagination.py` 的 `PageParams` 把 `page_size` 上限定成 **100**，
 * 而 `PortraitSnapshotQuery` / `PortraitGrowthQuery` 都继承它 ⇒ 写 200 会直接 **422**。
 * 这两个列表当前是「一次拉全」（页面没有分页控件），所以按页循环取：
 * 每页取上限 100，取到 `total` 或某一页不满为止，最多 `PORTRAIT_MAX_PAGES` 页。
 */
const PORTRAIT_PAGE_SIZE = 100;
const PORTRAIT_MAX_PAGES = 5;

export const portraitState = reactive({
  options: null as PortraitOptions | null,
  dimensions: [] as PortraitDimension[],
  metrics: [] as PortraitMetric[],
  snapshots: [] as PortraitSnapshot[],
  snapshotTotal: 0,
  summary: null as PortraitSummary | null,
  myPortrait: null as PortraitMyView | null,
  growths: [] as PortraitGrowth[],
  growthTotal: 0,
  period: { period_type_code: "semester", period_label: "" } as PortraitPeriod,
  /** 低于该分数进入关注名单（后端下发，默认 80）。 */
  watchScore: 80,
  /** 当前正在查看的教师（列表/详情页选中）。 */
  currentTeacherId: "",
  /** 画像是否已从后端加载成功。 */
  source: "unknown" as "unknown" | "server" | "fallback"
});

/** 首次加载骨架屏开关。 */
export const portraitLoading = ref(false);
/** 后端数据是否可用（false 时调用方应回落到演示数据）。 */
export const portraitReady = ref(false);

const DEFAULT_PERIOD_TYPE = "semester";

function readError(error: unknown): string {
  const payload = (error as { response?: { data?: { message?: string } } })?.response?.data;
  return payload?.message || (error as Error)?.message || "画像接口调用失败";
}

/** 登录态/权限导致的失败不回落到演示数据，而是保持空态并暴露原因。 */
export const portraitNotice = ref("");

/** `dimension_name` → `dimension_key`（后端维度名与前端雷达图口径一致）。 */
export function dimensionKeyByName(): Record<string, string> {
  const map: Record<string, string> = {};
  for (const item of portraitState.dimensions) map[item.dimension_name] = item.dimension_key;
  return map;
}

/** 某位教师在本期的画像快照（找不到返回 undefined）。 */
export function snapshotOfTeacher(teacherId: string, periodLabel?: string): PortraitSnapshot | undefined {
  const label = periodLabel ?? portraitState.period.period_label;
  return portraitState.snapshots.find(
    item => item.teacher_id === teacherId && (!label || item.period_label === label)
  );
}

/**
 * 教师本人画像 —— 教师端唯一入口，不依赖数据范围。
 * 返回 `PortraitMyView`；`snapshot.score_hidden` 为 true 时考核打分已被抹掉。
 */
export async function loadMyPortrait(params: { period_type_code?: string; period_label?: string } = {}) {
  const response = await getMyPortrait(params);
  portraitState.myPortrait = response.data ?? null;
  return portraitState.myPortrait;
}

/** 本人视图只读取本人接口，不依赖快照列表或教务汇总权限。 */
export async function hydratePersonalPortrait(params: Partial<PortraitPeriod> = {}): Promise<boolean> {
  portraitLoading.value = true;
  portraitReady.value = false;
  portraitNotice.value = "";
  portraitState.myPortrait = null;
  portraitState.summary = null;
  portraitState.snapshots.splice(0);
  portraitState.growths.splice(0);
  try {
    const view = await loadMyPortrait(params);
    if (view.snapshot) {
      portraitState.snapshots.push(view.snapshot);
      portraitState.period = {
        period_type_code: view.snapshot.period_type_code,
        period_label: view.snapshot.period_label
      };
    }
    portraitState.growths.push(...view.growths);
    portraitNotice.value = view.reason || "";
    portraitState.source = "server";
    portraitReady.value = true;
    return true;
  } catch (error) {
    portraitState.source = "unknown";
    portraitNotice.value = readError(error);
    return false;
  } finally {
    portraitLoading.value = false;
  }
}

/** 教务科汇总画像（结构分布 / 维度均分 / 等级分布 / 优秀与关注名单）。 */
export async function loadPortraitSummary(params: {
  period_type_code?: string;
  period_label?: string;
  department_id?: string;
} = {}) {
  const response = await getPortraitSummary(params);
  portraitState.summary = response.data ?? null;
  if (portraitState.summary?.period_label) {
    portraitState.period = {
      period_type_code: portraitState.summary.period_type_code || DEFAULT_PERIOD_TYPE,
      period_label: portraitState.summary.period_label
    };
  }
  return portraitState.summary;
}

/** 画像快照列表（教务视角，按数据范围收窄）。 */
export async function loadPortraitSnapshots(params: {
  period_type_code?: string;
  period_label?: string;
  department_id?: string;
  level_code?: string;
  status_code?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
} = {}) {
  const { page, page_size, ...filters } = params;
  const size = Math.min(page_size ?? PORTRAIT_PAGE_SIZE, PORTRAIT_PAGE_SIZE);
  const rows: PortraitSnapshot[] = [];
  let total = 0;
  const from = page ?? 1;
  const pages = page ? 1 : PORTRAIT_MAX_PAGES;
  for (let index = from; index < from + pages; index += 1) {
    const response = await listPortraitSnapshots({ page: index, page_size: size, ...filters });
    const items = response.data?.items ?? [];
    total = response.data?.total ?? items.length;
    rows.push(...items);
    if (rows.length >= total || items.length < size) break;
  }
  portraitState.snapshots.splice(0, portraitState.snapshots.length, ...rows);
  portraitState.snapshotTotal = total;
  return portraitState.snapshots;
}

/** 成长任务列表。 */
export async function fetchPortraitGrowths(params: {
  teacher_id?: string;
  dimension_key?: string;
  status_code?: string;
  source_code?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
} = {}) {
  const { page, page_size, ...filters } = params;
  const size = Math.min(page_size ?? PORTRAIT_PAGE_SIZE, PORTRAIT_PAGE_SIZE);
  const rows: PortraitGrowth[] = [];
  let total = 0;
  const from = page ?? 1;
  const pages = page ? 1 : PORTRAIT_MAX_PAGES;
  for (let index = from; index < from + pages; index += 1) {
    const response = await listPortraitGrowths({ page: index, page_size: size, ...filters });
    const items = response.data?.items ?? [];
    total = response.data?.total ?? items.length;
    rows.push(...items);
    if (rows.length >= total || items.length < size) break;
  }
  return { rows, total };
}

export async function loadPortraitGrowths(params: Parameters<typeof fetchPortraitGrowths>[0] = {}) {
  const { rows, total } = await fetchPortraitGrowths(params);
  portraitState.growths.splice(0, portraitState.growths.length, ...rows);
  portraitState.growthTotal = total;
  return portraitState.growths;
}

/**
 * 首次加载：选项（维度 / 指标 / 字典 / 周期 / 关注线）+ 快照 + 汇总。
 * 任一环节失败即整体降级到演示数据，不抛异常打断页面。
 */
export async function hydratePortrait(
  params: { period_type_code?: string; period_label?: string; department_id?: string } = {}
): Promise<boolean> {
  portraitLoading.value = true;
  portraitNotice.value = "";
  try {
    const optionsResponse = await getPortraitOptions();
    const options = optionsResponse.data;
    if (!options) throw new Error("画像选项为空");
    portraitState.options = options;
    portraitState.dimensions.splice(0, portraitState.dimensions.length, ...options.dimensions);
    portraitState.metrics.splice(0, portraitState.metrics.length, ...options.metrics);
    portraitState.watchScore = Number(options.watch_score ?? 80);
    const latest = options.periods?.[0];
    portraitState.period = {
      period_type_code: params.period_type_code || latest?.period_type_code || DEFAULT_PERIOD_TYPE,
      period_label: params.period_label || latest?.period_label || ""
    };
    await Promise.all([
      loadPortraitSnapshots({
        period_type_code: portraitState.period.period_type_code,
        period_label: portraitState.period.period_label || undefined,
        department_id: params.department_id
      }),
      loadPortraitSummary({
        period_type_code: portraitState.period.period_type_code,
        period_label: portraitState.period.period_label || undefined,
        department_id: params.department_id
      })
    ]);
    portraitState.source = "server";
    portraitReady.value = true;
    return true;
  } catch (error) {
    portraitState.source = "fallback";
    portraitReady.value = false;
    portraitNotice.value = readError(error);
    return false;
  } finally {
    portraitLoading.value = false;
  }
}

/** 重新计算画像（按周期 / 部门 / 教师子集），返回快照条数。 */
export async function aggregateNow(payload: {
  period_type_code?: string;
  period_label?: string;
  period_start?: string;
  period_end?: string;
  department_id?: string;
  teacher_ids?: string[];
  visibility_code?: string;
  remark?: string;
} = {}) {
  const response = await aggregatePortrait({
    period_type_code: portraitState.period.period_type_code,
    period_label: portraitState.period.period_label || undefined,
    ...payload
  });
  await refreshPortrait();
  return response.data;
}

/** 人工补录某个指标的分数（重算维度分与综合分）。 */
export async function saveManualScore(payload: {
  teacher_id: string;
  metric_key: string;
  score: number | null;
  period_type_code?: string;
  period_label?: string;
  remark?: string | null;
}) {
  const response = await savePortraitManualScore({
    period_type_code: portraitState.period.period_type_code,
    period_label: portraitState.period.period_label,
    ...payload
  });
  await refreshPortrait();
  return response.data;
}

/** 发布画像（`visibility_code` 默认沿用快照上的取值；`full` 会校验数据完整度）。 */
export async function publishNow(payload: {
  snapshot_ids?: string[];
  period_type_code?: string;
  period_label?: string;
  visibility_code?: string;
} = {}) {
  const response = await publishPortrait({
    period_type_code: portraitState.period.period_type_code,
    period_label: portraitState.period.period_label || undefined,
    ...payload
  });
  await refreshPortrait();
  return response.data;
}

/** 归档画像。 */
export async function archiveNow(payload: { snapshot_ids?: string[] } = {}) {
  const response = await archivePortrait({
    period_type_code: portraitState.period.period_type_code,
    period_label: portraitState.period.period_label || undefined,
    ...payload
  });
  await refreshPortrait();
  return response.data;
}

export async function saveGrowth(payload: {
  teacher_id: string;
  dimension_key?: string | null;
  title: string;
  content?: string | null;
  source_code?: string;
  due_date?: string | null;
  remark?: string | null;
}) {
  const response = await createPortraitGrowth(payload);
  await loadPortraitGrowths({ teacher_id: payload.teacher_id });
  return response.data;
}

export async function patchGrowth(
  growthId: string,
  payload: { status_code?: string; progress?: number; title?: string; content?: string | null }
) {
  const response = await updatePortraitGrowth(growthId, payload);
  const index = portraitState.growths.findIndex(item => item.id === growthId);
  if (index >= 0) portraitState.growths[index] = response.data;
  return response.data;
}

/** 刷新当前周期下的快照与汇总（聚合 / 补录 / 发布后调用）。 */
export async function refreshPortrait() {
  await Promise.all([
    loadPortraitSnapshots({
      period_type_code: portraitState.period.period_type_code,
      period_label: portraitState.period.period_label || undefined
    }),
    loadPortraitSummary({
      period_type_code: portraitState.period.period_type_code,
      period_label: portraitState.period.period_label || undefined
    })
  ]);
}

/**
 * 把快照的 `dimension_scores` 转成雷达图口径：
 * `[{ key, label, value, color, weight }]`，缺失维度 value 为 null。
 */
export function radarOfSnapshot(snapshot: PortraitSnapshot | null | undefined) {
  if (!snapshot) return [];
  return portraitState.dimensions
    .filter(item => item.is_active)
    .map(dimension => {
      const raw = snapshot.dimension_scores?.[dimension.dimension_key];
      return {
        key: dimension.dimension_key,
        label: dimension.dimension_name,
        value: raw === null || raw === undefined ? null : Number(raw),
        color: dimension.color,
        weight: Number(dimension.weight)
      };
    });
}

/** 某位教师的成长任务（本地缓存过滤，避免重复请求）。 */
export function growthsOfTeacher(teacherId: string): PortraitGrowth[] {
  return portraitState.growths.filter(item => item.teacher_id === teacherId);
}

// ───────── 配置页投影（`teacher-config` 页的能力维度表） ─────────

/** 能力维度表的行模型：保持前端历史字段名，避免大改页面。 */
export type PortraitDimensionRow = {
  id: string;
  name: string;
  code: string;
  weight: number;
  target: number;
  benchmark: number;
  source: string;
  description: string;
  color: string;
  status: "启用" | "停用";
};

/**
 * 后端维度 → 配置页行：
 * `source` / `benchmark` / `target` 没有独立列，用该维度首个指标的取数来源与固定基准投影。
 */
export function dimensionRowsFromServer(): PortraitDimensionRow[] {
  const sourceLabels: Record<string, string> = {};
  for (const item of portraitState.options?.metric_sources ?? []) {
    sourceLabels[item.value] = item.label;
  }
  return portraitState.dimensions.map(dimension => {
    const firstMetric = portraitState.metrics.find(
      item => item.dimension_id === dimension.id
    );
    return {
      id: dimension.id,
      name: dimension.dimension_name,
      code: dimension.dimension_key,
      weight: Number(dimension.weight ?? 0),
      target: 90,
      benchmark: 100,
      source: firstMetric
        ? sourceLabels[firstMetric.source_code] || firstMetric.source_code
        : "",
      description: dimension.description ?? "",
      color: dimension.color || "#2468a8",
      status: dimension.is_active ? "启用" : "停用"
    };
  });
}

function toDimensionPayload(row: PortraitDimensionRow) {
  return {
    dimension_key: row.code,
    dimension_name: row.name,
    short_name: row.name,
    weight: Number(row.weight ?? 0),
    color: row.color || null,
    description: row.description || null,
    is_active: row.status === "启用",
    visible_to_teacher: true
  };
}

/** 新增维度（需要 `education:portrait:manage`）。 */
export async function createDimensionRow(row: PortraitDimensionRow) {
  const response = await createPortraitDimension(toDimensionPayload(row));
  await refreshDimensions();
  return response.data;
}

/** 更新维度。 */
export async function updateDimensionRow(dimensionId: string, row: PortraitDimensionRow) {
  const response = await updatePortraitDimension(dimensionId, toDimensionPayload(row));
  await refreshDimensions();
  return response.data;
}

/** 删除维度（该维度下还有指标时后端返回 409）。 */
export async function removeDimensionRow(dimensionId: string) {
  const response = await deletePortraitDimension(dimensionId);
  await refreshDimensions();
  return response.data;
}

/** 新增指标。 */
export async function createMetricRow(payload: {
  dimension_id: string;
  metric_key: string;
  metric_name: string;
  source_code: string;
  weight: number;
  is_manual?: boolean;
  description?: string | null;
}) {
  const response = await createPortraitMetric(payload);
  await refreshDimensions();
  return response.data;
}

/** 更新指标。 */
export async function updateMetricRow(metricId: string, payload: Partial<PortraitMetric>) {
  const response = await updatePortraitMetric(metricId, payload);
  await refreshDimensions();
  return response.data;
}

export async function removeMetricRow(metricId: string) {
  const response = await deletePortraitMetric(metricId);
  await refreshDimensions();
  return response.data;
}

/** 只刷新维度与指标定义。 */
export async function refreshDimensions() {
  const response = await getPortraitOptions();
  const options = response.data;
  if (!options) return;
  portraitState.options = options;
  portraitState.dimensions.splice(0, portraitState.dimensions.length, ...options.dimensions);
  portraitState.metrics.splice(0, portraitState.metrics.length, ...options.metrics);
}

