<script setup lang="ts">
import { computed } from "vue";
import type {
  PlanRisks,
  PlanSegment,
} from "@plugins/mes/web/src/api/mesSchedulePlans";
import PlanLoadHeatmap from "./PlanLoadHeatmap.vue";

const props = defineProps<{
  risks: PlanRisks;
  segments: PlanSegment[];
  startAt: string;
  endAt: string;
}>();
const emit = defineEmits<{
  locate: [ids: string[], at?: string];
  locateOrder: [id: string];
}>();
const bottlenecks = computed(
  () => props.risks.loads.filter((load) => load.is_bottleneck).length,
);
const conflictLabels: Record<PlanRisks["conflicts"][number]["kind"], string> = {
  overlap: "方案内重叠",
  reserved: "已有资源占用",
  unknown: "实际占用未确认释放",
  calendar: "设备日历不可用",
};
const time = (value: string) =>
  new Date(value).toLocaleString("zh-CN", {
    hour12: false,
    timeZone: "Asia/Shanghai",
  });
</script>

<template>
  <el-card shadow="never">
    <h3>负荷与排程风险</h3>
    <p class="muted">
      {{
        risks.is_current
          ? "按当前设备日历及占用核对，仅统计排程窗口内的时段"
          : "按计算时的设备日历及占用展示，仅统计排程窗口内的时段"
      }}
    </p>
    <el-tabs>
      <el-tab-pane
        :label="bottlenecks ? `设备负荷（${bottlenecks} 处瓶颈）` : '设备负荷'"
      >
        <PlanLoadHeatmap
          :loads="risks.loads"
          :segments="segments"
          :start-at="startAt"
          :end-at="endAt"
          :bottleneck-percent="risks.bottleneck_percent"
          @locate="(ids, at) => emit('locate', ids, at)"
        />
      </el-tab-pane>
      <el-tab-pane :label="`资源冲突（${risks.conflict_total}）`">
        <p v-if="risks.conflict_total > risks.conflicts.length" class="muted">
          显示最早 {{ risks.conflicts.length }} 条冲突。
        </p>
        <el-table
          :data="risks.conflicts"
          border
          max-height="420"
          empty-text="未检测到设备冲突"
        >
          <el-table-column prop="equipment_name" label="设备" min-width="145" />
          <el-table-column label="冲突类型" min-width="145">
            <template #default="{ row }">{{
              conflictLabels[row.kind as keyof typeof conflictLabels]
            }}</template>
          </el-table-column>
          <el-table-column label="冲突时段" min-width="175">
            <template #default="{ row }"
              >{{ time(row.start_at) }}<br />{{ time(row.end_at) }}</template
            >
          </el-table-column>
          <el-table-column label="关联工单与工序" min-width="220">
            <template #default="{ row }">
              <el-button
                link
                type="primary"
                @click="
                  emit(
                    'locate',
                    [row.operation.plan_operation_id],
                    row.start_at,
                  )
                "
              >
                {{ row.operation.work_order_no }} ·
                {{ row.operation.operation_name }}
              </el-button>
              <div v-if="row.other_operation">
                <el-button
                  link
                  type="primary"
                  @click="
                    emit(
                      'locate',
                      [row.other_operation.plan_operation_id],
                      row.start_at,
                    )
                  "
                >
                  {{ row.other_operation.work_order_no }} ·
                  {{ row.other_operation.operation_name }}
                </el-button>
              </div>
              <div
                v-for="source in row.visible_sources"
                :key="`${source.work_order_no}:${source.operation_name}`"
              >
                {{ source.work_order_no }} · {{ source.operation_name }}
              </div>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
      <el-tab-pane :label="`延期风险（${risks.delays.length}）`">
        <el-table
          :data="risks.delays"
          border
          max-height="420"
          empty-text="当前方案未显示预计延期"
        >
          <el-table-column label="货品工单" min-width="145">
            <template #default="{ row }">
              <el-button
                link
                type="primary"
                @click="emit('locateOrder', row.work_order_id)"
                >{{ row.work_order_no }}</el-button
              >
            </template>
          </el-table-column>
          <el-table-column label="承诺交期" min-width="160">
            <template #default="{ row }">{{ time(row.due_at) }}</template>
          </el-table-column>
          <el-table-column label="预计节点" min-width="175">
            <template #default="{ row }">
              {{ row.basis === "shipping" ? "出货" : "检验放行" }} ·
              {{ time(row.estimated_at) }}
            </template>
          </el-table-column>
          <el-table-column
            prop="delay_minutes"
            label="预计超期（分钟）"
            min-width="145"
          />
          <el-table-column label="关联工序" min-width="175">
            <template #default="{ row }">
              <el-button
                v-for="operation in row.operations"
                :key="operation.plan_operation_id"
                link
                type="primary"
                @click="emit('locate', [operation.plan_operation_id])"
                >{{ operation.operation_name }}</el-button
              >
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>
  </el-card>
</template>
