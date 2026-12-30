<script setup lang="ts">
import CuttingReferences from "./CuttingReferences.vue";
import { computed, ref, watch } from "vue";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import { ElMessageBox } from "element-plus";
import {
  getMesWorkOrder,
  updateMesOperationDescriptions,
} from "@plugins/mes/web/src/api/mes";
import {
  formatMesDate,
  mesStatusType,
  mesWorkOrderStatusKey,
  mesWorkOrderStatusLabel,
  mesProcessingTypeLabel,
  mesPercent,
  mesReportedQuantity,
  isMesOverdue,
} from "../shared";
import TaskDetail from "./TaskDetail.vue";
import WorkOrderDrawings from "./WorkOrderDrawings.vue";
const props = defineProps<{ workOrderId?: string }>();
const visible = defineModel<boolean>({ default: false });
const detail = ref<Awaited<ReturnType<typeof getMesWorkOrder>>["data"]>();
const activeTab = ref("progress");
const drawingCount = ref<number | null>(null);
const events = computed(() => [...(detail.value?.events ?? [])].sort(
  (a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.version_no - a.version_no,
));
async function refreshHistory(previous: number, version: number) {
  const order = detail.value;
  if (!order) return;
  // 仅推进本次保存基于的版本，避免覆盖其他人修改后的工单。
  if (order.version_no === previous) order.version_no = version;
  const current = ++historyRequest;
  try {
    const { data } = await getMesWorkOrder(order.id);
    if (current !== historyRequest || detail.value !== order) return;
    order.events = data.events;
    order.updated_at = data.updated_at;
  } catch {
    if (current === historyRequest && detail.value === order)
      message("操作记录刷新失败，请稍后刷新工单", { type: "warning" });
  }
}
let historyRequest = 0;
const loading = ref(false);
const error = ref("");
const taskVisible = ref(false);
const taskId = ref("");
const sourceOrderId = ref("");
const emit = defineEmits<{ updated: [] }>();
const edits = ref<Record<string, string>>({});
const saving = ref(false);
const editing = computed(() => Object.keys(edits.value).length > 0);
const lockedReason = computed(() => {
  if (!hasPerms("mes:work_order:manage")) return "当前账号没有工单管理权限";
  if (detail.value?.is_process_change_pending) return "工艺变更审批中";
  if (!detail.value?.can_edit_configuration) return "当前工单状态或执行、库存记录限制了编辑";
  if (detail.value.operations.some(task => task.planned_start_at)) return "工序已排程，暂不可编辑";
  return "";
});
async function beforeClose(done: () => void) {
  if (saving.value) return;
  if (editing.value) {
    try {
      await ElMessageBox.confirm("关闭后将丢弃未保存的工艺内容。", "关闭工单详情", {
        confirmButtonText: "丢弃并关闭", cancelButtonText: "继续编辑",
      });
    } catch { return; }
  }
  done();
}
async function saveDescriptions() {
  const order = detail.value;
  if (!order || saving.value || lockedReason.value) return;
  const changes = Object.fromEntries(order.operations
    .filter(row => row.id in edits.value && edits.value[row.id] !== (row.operation_description || ""))
    .map(row => [row.id, edits.value[row.id]]));
  if (!Object.keys(changes).length) {
    edits.value = {};
    return;
  }
  saving.value = true;
  try {
    const previous = order.version_no;
    const result = await updateMesOperationDescriptions(order.id, previous, changes);
    if (order !== detail.value) return;
    void refreshHistory(previous, result.data.version_no);
    for (const row of order.operations) {
      if (row.id in changes) row.operation_description = changes[row.id];
    }
    if (order === detail.value) edits.value = {};
    message("工艺内容已保存", { type: "success" });
    emit("updated");
  } catch (cause) {
    message(getHttpErrorMessage(cause, "保存失败，已保留编辑内容"), { type: "error" });
  } finally {
    saving.value = false;
  }
}
function emitSource(id: string) {
  activeTab.value = "progress";
  sourceOrderId.value = id;
  load();
}
let request = 0;
async function load() {
  drawingCount.value = null;
  edits.value = {};
  const current = ++request;
  detail.value = undefined;
  error.value = "";
  if (!visible.value || !props.workOrderId) {
    loading.value = false;
    return;
  }
  loading.value = true;
  try {
    const res = await getMesWorkOrder(sourceOrderId.value || props.workOrderId);
    if (current === request) detail.value = res.data;
  } catch (cause: any) {
    if (current === request) error.value = cause?.message || "工单详情加载失败";
  } finally {
    if (current === request) loading.value = false;
  }
}
function inspect(id: string) {
  taskId.value = id;
  taskVisible.value = true;
}
watch(
  () => [visible.value, props.workOrderId],
  () => {
    activeTab.value = "progress";
    taskVisible.value = false;
    sourceOrderId.value = "";
    load();
  },
);
</script>

<template>
  <el-drawer
    v-model="visible"
    title="生产工单详情"
    :before-close="beforeClose"
    size="min(1180px, 98vw)"
    destroy-on-close
  >
    <div v-loading="loading" class="detail-body">
      <el-alert v-if="error" :title="error" type="error" :closable="false"
        ><el-button link type="primary" @click="load"
          >重新加载</el-button
        ></el-alert
      >
      <template v-if="detail">
        <div class="order-heading">
          <div>
            <div class="eyebrow">生产工单</div>
            <h2>{{ detail.work_order_no }}</h2>
            <p>{{ detail.product_item_no }} · {{ detail.product_item_name }}</p>
          </div>
          <div class="heading-actions">
            <el-button
              v-if="sourceOrderId"
              :disabled="editing"
              @click="
                sourceOrderId = '';
                activeTab = 'progress';
                load();
              "
              >返回原工单</el-button
            ><el-tag :type="mesStatusType(mesWorkOrderStatusKey(detail))">{{
              mesWorkOrderStatusLabel(detail)
            }}</el-tag
            ><el-button type="primary" plain :disabled="editing" @click="load">刷新</el-button>
          </div>
        </div>
        <el-descriptions :column="3" border
          ><el-descriptions-item label="计划数量"
            >{{ detail.planned_quantity }}
            {{ detail.unit_name }}</el-descriptions-item
          ><el-descriptions-item label="货品类型">{{
            mesProcessingTypeLabel(detail.processing_type_code)
          }}</el-descriptions-item
          ><el-descriptions-item label="优先级">{{
            detail.priority_label
          }}</el-descriptions-item
          ><el-descriptions-item label="交付时间"
            ><span :class="{ overdue: isMesOverdue(detail) }"
              >{{ formatMesDate(detail.due_at)
              }}{{ isMesOverdue(detail) ? " · 已逾期" : "" }}</span
            ></el-descriptions-item
          ><el-descriptions-item label="成品合格"
            >{{ detail.good_quantity }}
            {{ detail.unit_name }}</el-descriptions-item
          ><el-descriptions-item label="成品报废 / 返工"
            >{{ detail.scrap_quantity }} /
            {{ detail.rework_quantity }}</el-descriptions-item
          ><el-descriptions-item
            v-if="detail.material_name_snapshot"
            label="加工材料"
            >{{ detail.material_name_snapshot }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="detail.heat_treatment_snapshot"
            label="热处理"
            >{{ detail.heat_treatment_snapshot }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="detail.surface_treatment_snapshot"
            label="表面处理"
            >{{ detail.surface_treatment_snapshot }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="detail.process_requirement_snapshot"
            label="工艺要求"
            :span="3"
            >{{ detail.process_requirement_snapshot }}</el-descriptions-item
          >
          <el-descriptions-item
            v-if="detail.outsourced_due_at"
            label="外协交期"
            >{{ formatMesDate(detail.outsourced_due_at) }}</el-descriptions-item
          >
          <el-descriptions-item label="最近更新">{{
            formatMesDate(detail.updated_at)
          }}</el-descriptions-item></el-descriptions
        >
        <CuttingReferences :materials="detail.cutting_materials || []" :quantity="Number(detail.planned_quantity)" />
        <p class="muted">
          工单关闭时按末道工序结算成品产量；进行中的产出请查看下方各工序报工。
        </p>
        <p v-if="detail.source_work_order_id">
          返修来源：<el-button
            v-if="detail.source_work_order_no"
            link
            type="primary"
            :disabled="editing"
            @click="emitSource(detail.source_work_order_id)"
            >{{ detail.source_work_order_no }}</el-button
          ><span v-else>来源工单不在当前查看范围内</span>
        </p>
        <el-tabs v-model="activeTab" class="order-tabs">
          <el-tab-pane label="生产进度" name="progress">
            <div class="section-heading">
              <h3>加工进度</h3>
              <span
                >完成 {{ detail.completed_operation_count }} /
                {{ detail.operation_count }} 道工序</span
              >
            </div>
            <el-progress
              :percentage="
                mesPercent(detail.completed_operation_count, detail.operation_count)
              "
              :stroke-width="8"
            />
            <div class="process-flow">
              <button
                v-for="task in detail.operations"
                :key="task.id"
                type="button"
                class="process-node"
                :class="[task.status_code]"
                @click="inspect(task.id)"
              >
                <span class="node-order">{{
                  task.status_code === "completed" ? "✓" : task.sequence_no
                }}</span
                ><strong>{{ task.operation_name }}</strong
                ><small>{{ task.status_label }}</small
                ><small
                  >{{ task.good_quantity }} / {{ task.planned_quantity }}
                  {{ task.unit_name }} 合格</small
                >
              </button>
            </div>
            <div class="section-heading">
              <h3>工序明细</h3>
              <div v-if="editing">
                <el-button :disabled="saving" @click="edits = {}">取消</el-button>
                <el-button type="primary" :loading="saving" @click="saveDescriptions">保存工艺内容</el-button>
              </div>
              <span v-else>{{ lockedReason || "点击工序查看执行记录" }}</span>
            </div>
            <el-table :data="detail.operations" row-key="id"
              ><el-table-column
                prop="sequence_no"
                label="顺序"
                width="65"
              /><el-table-column label="工序" min-width="135"
                ><template #default="{ row }"
                  ><el-button link type="primary" @click="inspect(row.id)"
                    >{{ row.operation_no }} · {{ row.operation_name }}</el-button
                  ></template
                ></el-table-column
              ><el-table-column label="派工人员" min-width="95"
                ><template #default="{ row }">{{
                  row.assigned_user_name || "未派工"
                }}</template></el-table-column
              ><el-table-column prop="operation_description" label="工艺内容" min-width="265">
                <template #default="{ row }">
                  <el-input v-if="row.id in edits" v-model="edits[row.id]" type="textarea"
                    :aria-label="row.operation_name + '工艺内容'" :disabled="saving"
                    :autosize="{ minRows: 2 }" maxlength="4000" placeholder="填写工艺内容" />
                  <template v-else>
                    <div class="instructions">{{ row.operation_description?.trim() ? row.operation_description : '未填写' }}</div>
                    <el-button v-if="!lockedReason" link type="primary" :disabled="saving"
                      @click="edits[row.id] = row.operation_description || ''">编辑</el-button>
                  </template>
                </template>
              </el-table-column>
              <el-table-column label="报工 / 计划" min-width="130"
                ><template #default="{ row }"
                  ><el-progress
                    :percentage="
                      mesPercent(mesReportedQuantity(row), row.planned_quantity)
                    "
                    :show-text="false"
                    :stroke-width="6"
                  /><small
                    >{{ mesReportedQuantity(row) }} / {{ row.planned_quantity }}
                    {{ row.unit_name }}</small
                  ></template
                ></el-table-column
              ><el-table-column label="合格 / 报废 / 返工" min-width="150"
                ><template #default="{ row }"
                  >{{ row.good_quantity }} / {{ row.scrap_quantity }} /
                  {{ row.rework_quantity }}</template
                ></el-table-column
              ><el-table-column label="状态" width="100"
                ><template #default="{ row }"
                  ><el-tag :type="mesStatusType(row.status_code)">{{
                    row.status_label
                  }}</el-tag></template
                ></el-table-column
              ><el-table-column label="实际开始 / 完成" min-width="175"
                ><template #default="{ row }"
                  ><div>{{ formatMesDate(row.actual_started_at) }}</div>
                  <div class="muted">
                    {{ formatMesDate(row.actual_finished_at) }}
                  </div></template
                ></el-table-column
              ></el-table
            >
            <p class="muted">
              报工进度包含合格、报废和返工；工序完成以执行状态为准。
            </p>
            <template v-if="detail.product_note">
              <h3>货品备注</h3>
              <p class="instructions">{{ detail.product_note }}</p>
            </template>
            <template v-if="detail.note"
              ><h3>工单说明</h3>
              <p class="instructions">{{ detail.note }}</p></template
            >
          </el-tab-pane>
          <el-tab-pane name="drawings" :label="drawingCount == null ? '工单图纸' : `工单图纸（${drawingCount}）`">
            <WorkOrderDrawings
              :order-id="detail.id"
              :order-version="detail.version_no"
              @count="drawingCount = $event"
              @saved="refreshHistory"
            />
          </el-tab-pane>
          <el-tab-pane name="history" :label="`操作记录（${events.length}）`">
            <div v-if="events.length" class="event-list" tabindex="0" aria-label="工单操作记录">
              <el-timeline
                ><el-timeline-item
                  v-for="event in events"
                  :key="event.id"
                  :timestamp="formatMesDate(event.created_at)"
                  >{{
                    {
                      created: "创建",
                      updated: "变更配置",
                      published: "下单",
                      paused: "暂停生产",
                      resumed: "恢复生产",
                      withdrawn: "撤回下单",
                      completed: "完结",
                      cancelled: "取消",
                      deleted: "删除",
                      scheduled: "排程调整",
                      drawing_updated: "图纸更新",
                      report_corrected: "报工更正",
                      process_change_requested: "发起工艺变更",
                      process_change_closed: "关闭工艺变更",
                      process_changed: "工艺变更生效",
                    }[event.event_type_code] || event.event_type_code
                  }}
                  · 版本 {{ event.version_no }}
                  <p v-if="event.note" class="instructions muted">
                    {{ event.note }}
                  </p></el-timeline-item
                ></el-timeline>
            </div>
            <el-empty v-else description="暂无操作记录" />
          </el-tab-pane>
        </el-tabs>
      </template>
    </div>
    <TaskDetail v-model="taskVisible" :task-id="taskId" />
  </el-drawer>
</template>

<style scoped>
.detail-body {
  min-height: 260px;
}

.order-tabs {
  margin-top: 16px;
}

.section-heading:first-child {
  margin-top: 4px;
}

.event-list {
  max-height: clamp(240px, 50vh, 640px);
  padding: 8px 12px 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.instructions {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.order-heading,
.heading-actions,
.section-heading {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.order-heading {
  margin-bottom: 24px;
}

.eyebrow,
.muted,
.section-heading span,
small {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

h2 {
  margin: 6px 0 8px;
  font-size: 26px;
}

h3 {
  margin: 0;
  font-size: 16px;
}

.section-heading {
  margin: 28px 0 16px;
}

p {
  margin: 10px 0;
}

.overdue {
  color: var(--el-color-danger);
}

.process-flow {
  display: flex;
  gap: 12px;
  padding: 22px 0 12px;
  overflow-x: auto;
}

.process-node {
  display: flex;
  flex: 0 0 150px;
  flex-direction: column;
  gap: 8px;
  align-items: flex-start;
  padding: 16px;
  text-align: left;
  cursor: pointer;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  transition: border-color 0.15s;
}

.process-node:hover,
.process-node:focus-visible {
  outline: 2px solid var(--el-color-primary-light-8);
  border-color: var(--el-color-primary);
}

.node-order {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color);
  border-radius: 50%;
}

.completed .node-order {
  color: var(--el-color-success);
  background: var(--el-color-success-light-9);
}

.in_progress .node-order {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.paused .node-order,
.waiting_quality .node-order {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
}
</style>
