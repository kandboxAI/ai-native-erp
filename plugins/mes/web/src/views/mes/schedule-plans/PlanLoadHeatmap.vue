<script setup lang="ts">
import { computed, ref } from "vue";
import type {
  PlanRisks,
  PlanSegment,
} from "@plugins/mes/web/src/api/mesSchedulePlans";

type Load = PlanRisks["loads"][number];
const props = defineProps<{
  loads: Load[];
  segments: PlanSegment[];
  startAt: string;
  endAt: string;
  bottleneckPercent: number;
}>();
const emit = defineEmits<{ locate: [ids: string[], at: string] }>();

const timeZone = "Asia/Shanghai";
const dayMs = 86_400_000;
const dayKey = new Intl.DateTimeFormat("sv-SE", {
  timeZone,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});
const dayCaption = new Intl.DateTimeFormat("zh-CN", {
  weekday: "short",
  timeZone,
});
const clock = new Intl.DateTimeFormat("zh-CN", {
  timeZone,
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const midnight = (day: string) => Date.parse(`${day}T00:00:00+08:00`);
const loadKey = (load: Load) => `${load.equipment_id}/${load.day}`;
const selection = ref<string>();

const days = computed(() => {
  const start = Date.parse(props.startAt),
    end = Date.parse(props.endAt);
  const dates = [];
  if (start < end) {
    for (let at = midnight(dayKey.format(start)); at < end; at += dayMs) {
      const day = dayKey.format(at);
      dates.push({
        day,
        label: day.slice(5).replace("-", "/"),
        weekday: dayCaption.format(at),
      });
    }
  }
  return dates;
});

const loadByKey = computed(
  () => new Map(props.loads.map((load) => [loadKey(load), load])),
);
const devices = computed(() => {
  const byId = new Map<
    string,
    { id: string; name: string; peak: number; bottleneck: boolean }
  >();
  for (const load of props.loads) {
    const device = byId.get(load.equipment_id) ?? {
      id: load.equipment_id,
      name: load.equipment_name,
      peak: 0,
      bottleneck: false,
    };
    device.peak = Math.max(device.peak, load.load_percent ?? 0);
    device.bottleneck ||= load.is_bottleneck;
    byId.set(device.id, device);
  }
  return [...byId.values()].sort(
    (a, b) =>
      Number(b.bottleneck) - Number(a.bottleneck) ||
      b.peak - a.peak ||
      a.name.localeCompare(b.name, "zh-CN", { numeric: true }),
  );
});
const rows = computed(() =>
  devices.value.map((device) => ({
    ...device,
    cells: days.value.map(({ day }) => ({
      day,
      load: loadByKey.value.get(`${device.id}/${day}`),
    })),
  })),
);

const selected = computed(() => {
  const chosen = selection.value && loadByKey.value.get(selection.value);
  if (chosen) return chosen;
  return props.loads.reduce<Load | undefined>((best, load) => {
    if (!best || (load.is_bottleneck && !best.is_bottleneck)) return load;
    if (
      load.is_bottleneck === best.is_bottleneck &&
      (load.load_percent ?? -1) > (best.load_percent ?? -1)
    )
      return load;
    return best;
  }, undefined);
});

function loadTone(load: Load) {
  if (load.is_bottleneck) return "critical";
  if (load.available_minutes === 0) return "closed";
  if (load.load_percent == null) return "unknown";
  if (load.load_percent >= Math.min(60, props.bottleneckPercent)) return "busy";
  if (load.load_percent === 0) return "idle";
  return "normal";
}

function loadLabel(load: Load) {
  if (load.available_minutes === 0) return "无班次";
  if (load.load_percent == null) return "待核实";
  return `${load.load_percent}%`;
}

const operations = computed(() => {
  const load = selected.value;
  if (!load) return [];
  const startOfDay = midnight(load.day);
  type Period = [number, number];
  const grouped = new Map<
    string,
    { segment: PlanSegment; periods: Period[] }
  >();
  for (const segment of props.segments) {
    if (
      segment.equipment_id !== load.equipment_id ||
      !segment.is_equipment_occupied
    )
      continue;
    const start = Math.max(Date.parse(segment.planned_start_at), startOfDay);
    const end = Math.min(
      Date.parse(segment.planned_end_at),
      startOfDay + dayMs,
    );
    if (!(start < end)) continue;
    const group = grouped.get(segment.plan_operation_id) ?? {
      segment,
      periods: [],
    };
    group.periods.push([start, end]);
    grouped.set(segment.plan_operation_id, group);
  }
  return [...grouped.values()]
    .map(({ segment, periods }) => {
      const merged: Period[] = [];
      for (const [start, end] of periods.sort(([a], [b]) => a - b)) {
        const last = merged.at(-1);
        if (last && start <= last[1]) last[1] = Math.max(last[1], end);
        else merged.push([start, end]);
      }
      const [start, end] = merged[0];
      const finish = end === startOfDay + dayMs ? "24:00" : clock.format(end);
      return {
        id: segment.plan_operation_id,
        name: segment.operation_name,
        orderNo: segment.work_order_no,
        start,
        when:
          merged.length === 1
            ? `${clock.format(start)}–${finish}`
            : `${clock.format(start)} 起 · ${merged.length} 个时段`,
      };
    })
    .sort((a, b) => a.start - b.start);
});
</script>

<template>
  <el-empty
    v-if="!rows.length"
    description="本方案暂无设备占用"
    :image-size="64"
  />
  <template v-else>
    <div class="load-legend" aria-label="负荷图例">
      <span><i class="tone-idle" aria-hidden="true" />空闲</span>
      <span><i class="tone-normal" aria-hidden="true" />有占用</span>
      <span v-if="bottleneckPercent > 60"
        ><i class="tone-busy" aria-hidden="true" />负荷 ≥ 60%</span
      >
      <span
        ><i class="tone-critical" aria-hidden="true" />瓶颈 ≥
        {{ bottleneckPercent }}%</span
      >
      <span><i class="tone-closed" aria-hidden="true" />无班次</span>
    </div>
    <div class="load-layout">
      <div
        class="load-scroll"
        role="region"
        aria-label="设备每日负荷热力图"
        tabindex="0"
      >
        <table class="load-grid" aria-label="按设备和日期查看负荷">
          <thead>
            <tr>
              <th scope="col">设备</th>
              <th v-for="date in days" :key="date.day" scope="col">
                <span>{{ date.label }}</span
                ><small>{{ date.weekday }}</small>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in rows" :key="row.id">
              <th scope="row" :title="row.name">{{ row.name }}</th>
              <td v-for="{ day, load } in row.cells" :key="day">
                <button
                  v-if="load"
                  type="button"
                  class="load-cell"
                  :class="`tone-${loadTone(load)}`"
                  :aria-pressed="
                    selected != null && loadKey(selected) === loadKey(load)
                  "
                  :aria-label="`${row.name} ${day} ${loadLabel(load)}${load.is_bottleneck ? ' 瓶颈' : ''}`"
                  @click="selection = loadKey(load)"
                >
                  {{ loadLabel(load) }}
                  <small v-if="load.is_bottleneck">瓶颈</small>
                </button>
                <span
                  v-else
                  class="load-cell tone-unknown"
                  title="暂无负荷数据"
                  aria-label="暂无负荷数据"
                  >—</span
                >
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <section
        v-if="selected"
        class="load-details"
        aria-label="所选设备负荷明细"
        aria-live="polite"
      >
        <div class="load-details-title">
          <div>
            <h4>{{ selected.equipment_name }}</h4>
            <time :datetime="selected.day">{{ selected.day }}</time>
          </div>
          <span class="load-value" :class="`tone-${loadTone(selected)}`">{{
            loadLabel(selected)
          }}</span>
        </div>
        <dl class="load-minutes" aria-label="占用和可用工时">
          <div>
            <dt>本方案占用</dt>
            <dd>{{ selected.planned_minutes }} <small>分钟</small></dd>
          </div>
          <div>
            <dt>其他占用</dt>
            <dd>{{ selected.other_minutes }} <small>分钟</small></dd>
          </div>
          <div>
            <dt>日历可用</dt>
            <dd>
              {{ selected.available_minutes ?? "待核实" }}
              <small v-if="selected.available_minutes != null">分钟</small>
            </dd>
          </div>
        </dl>
        <h5 v-if="operations.length">本方案工序</h5>
        <ul v-if="operations.length" class="load-operations">
          <li v-for="operation in operations" :key="operation.id">
            <button
              type="button"
              @click="
                emit(
                  'locate',
                  [operation.id],
                  new Date(operation.start).toISOString(),
                )
              "
            >
              <span
                ><strong>{{ operation.name }}</strong
                ><small>{{ operation.orderNo }}</small></span
              >
              <span class="load-operation-time">{{ operation.when }} ›</span>
            </button>
          </li>
        </ul>
        <p v-else class="load-empty">本方案当天无设备工序</p>
      </section>
    </div>
  </template>
</template>

<style scoped>
.load-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(280px, 350px);
  gap: 16px;
  align-items: start;
}
.load-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-bottom: 12px;
  color: var(--el-text-color-regular);
  font-size: 12px;
}
.load-legend span {
  display: inline-flex;
  gap: 5px;
  align-items: center;
}
.load-legend i {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 3px;
  border: 1px solid var(--el-border-color-lighter);
}
.load-scroll {
  max-height: 440px;
  overflow: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}
.load-scroll:focus-visible,
.load-cell:focus-visible,
.load-operations button:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}
.load-grid {
  width: max-content;
  min-width: 100%;
  border-spacing: 0;
  font-size: 13px;
}
.load-grid th {
  padding: 9px 10px;
  font-weight: 600;
  white-space: nowrap;
}
.load-grid th small {
  display: block;
  margin-top: 3px;
  color: var(--el-text-color-secondary);
  font-size: 11px;
  font-weight: 400;
}
.load-grid thead th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: var(--el-fill-color-light);
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.load-grid thead th:first-child,
.load-grid tbody th {
  position: sticky;
  left: 0;
  width: 152px;
  max-width: 180px;
  text-align: left;
  box-shadow: 1px 0 var(--el-border-color-lighter);
}
.load-grid thead th:first-child {
  z-index: 3;
}
.load-grid tbody th {
  z-index: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  background: var(--el-bg-color);
}
.load-grid td {
  min-width: 82px;
  padding: 4px;
}
.load-cell {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 2px;
  width: 100%;
  min-height: 42px;
  border: 2px solid transparent;
  border-radius: 6px;
  font: inherit;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
button.load-cell {
  cursor: pointer;
}
.load-cell small {
  font-size: 10px;
  line-height: 1;
}
button.load-cell:hover {
  border-color: var(--el-color-primary-light-5);
}
.load-cell[aria-pressed="true"] {
  border-color: var(--el-color-primary);
}
.tone-idle {
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-regular);
}
.tone-normal {
  background: var(--el-color-primary-light-8);
  color: var(--el-text-color-primary);
}
.tone-busy {
  background: var(--el-color-warning-light-8);
  color: var(--el-text-color-primary);
}
.tone-critical {
  background: var(--el-color-danger-light-8);
  color: var(--el-color-danger-dark-2);
}
.tone-unknown {
  background: var(--el-fill-color-lighter);
  color: var(--el-text-color-secondary);
}
.tone-closed {
  background: repeating-linear-gradient(
    -45deg,
    var(--el-fill-color-light) 0 4px,
    var(--el-fill-color) 4px 6px
  );
  color: var(--el-text-color-secondary);
}
.load-details {
  min-width: 0;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  padding: 14px;
}
.load-details-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.load-details-title h4 {
  margin: 0 0 2px;
  font-size: 15px;
  overflow-wrap: anywhere;
}
.load-details-title time,
.load-empty {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
.load-value {
  flex-shrink: 0;
  padding: 4px 8px;
  border-radius: 5px;
  font-weight: 700;
  white-space: nowrap;
}
.load-minutes {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin: 12px 0;
  padding: 10px 0;
  border-block: 1px solid var(--el-border-color-lighter);
}
.load-minutes > div + div {
  border-left: 1px solid var(--el-border-color-lighter);
  padding-left: 8px;
}
.load-minutes dt,
.load-minutes small {
  font-size: 11px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}
.load-minutes dd {
  margin: 2px 0 0;
  font-size: 15px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
.load-details h5,
.load-empty {
  margin: 0;
}
.load-operations {
  list-style: none;
  padding: 0;
  margin: 4px 0 0;
  max-height: 220px;
  overflow: auto;
}
.load-operations button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  width: 100%;
  padding: 6px 4px;
  border: 0;
  border-radius: 4px;
  background: transparent;
  color: var(--el-color-primary);
  text-align: left;
  font-size: 12px;
  cursor: pointer;
}
.load-operations button:hover {
  background: var(--el-fill-color-light);
}
.load-operations small {
  display: block;
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}
.load-operation-time {
  flex-shrink: 0;
  font-size: 11px;
}
@media (max-width: 950px) {
  .load-layout {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
