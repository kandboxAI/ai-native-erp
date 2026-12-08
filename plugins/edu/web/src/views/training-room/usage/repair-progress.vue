<script setup lang="ts">
import { ref, watch } from "vue";
import type { TagProps } from "element-plus";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  LAB_REPAIR_STATUS_LABELS as statuses,
  decideLabFault,
  getLabFaultProgress,
  type FaultOrder,
  type LabRepairProgress
} from "@plugins/edu/web/src/api/eduTrainingRoom";

const visible = defineModel<boolean>({ required: true });
const props = defineProps<{
  fault: Pick<FaultOrder, "id" | "ticketNo" | "description"> | null;
  progressLoader?: (
    id: string
  ) => Promise<{ success: boolean; data: LabRepairProgress; message?: string }>;
  decisionHandler?: (
    id: string,
    approved: boolean,
    version: number,
    note: string
  ) => Promise<{ success: boolean; message?: string }>;
}>();
const emit = defineEmits<{ updated: [] }>();
const current = ref<LabRepairProgress | null>(null);
const loading = ref(false);
const submitting = ref(false);
const error = ref("");
const note = ref("");
let sequence = 0;

function statusType(status: string): TagProps["type"] {
  if (status === "completed") return "success";
  if (["cancelled", "rejected", "scrapped"].includes(status)) return "info";
  return status === "pending_acceptance" ? "warning" : "primary";
}

async function load() {
  const request = ++sequence;
  current.value = null;
  error.value = "";
  note.value = "";
  if (!visible.value || !props.fault) return;
  loading.value = true;
  try {
    const result = await (props.progressLoader || getLabFaultProgress)(
      props.fault.id
    );
    if (request !== sequence) return;
    if (result.success) current.value = result.data;
    else error.value = result.message || "维修进度加载失败";
  } catch (err) {
    if (request === sequence)
      error.value = getHttpErrorMessage(err, "维修进度加载失败");
  } finally {
    if (request === sequence) loading.value = false;
  }
}
watch([visible, () => props.fault?.id], load);

async function decide(approved: boolean) {
  if (!props.fault || !current.value || submitting.value) return;
  if (!approved && !note.value.trim()) {
    message("请填写验收不通过的原因", { type: "warning" });
    return;
  }
  submitting.value = true;
  try {
    const result = await (props.decisionHandler || decideLabFault)(
      props.fault.id,
      approved,
      current.value.version_no,
      note.value.trim()
    );
    if (!result.success) {
      message(result.message || "验收提交失败，请刷新后重试", {
        type: "warning"
      });
      return;
    }
    message(approved ? "验收通过，设备状态已更新" : "已退回后勤继续维修", {
      type: "success"
    });
    emit("updated");
    await load();
  } catch (err) {
    message(getHttpErrorMessage(err, "验收提交失败，请刷新后重试"), {
      type: "warning"
    });
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <el-drawer
    v-model="visible"
    append-to-body
    class="lab-repair-drawer"
    title="故障与后勤维修进度"
    size="min(680px, 100vw)"
    :close-on-click-modal="!submitting"
  >
    <div v-loading="loading" class="repair-progress-content">
      <div v-if="error" class="error-state">
        <el-alert :title="error" type="warning" :closable="false" />
        <el-button data-action="primary" @click="load">重新加载</el-button>
      </div>
      <template v-if="current">
        <section class="progress-section" aria-label="工单信息">
          <div class="section-heading">
            <h3>工单信息</h3>
            <el-tag :type="statusType(current.status_code)" effect="light">
              {{ statuses[current.status_code] || current.status_code }}
            </el-tag>
          </div>
          <el-descriptions :column="1" border class="order-details">
            <el-descriptions-item label="故障单">{{
              fault?.ticketNo
            }}</el-descriptions-item>
            <el-descriptions-item label="后勤工单">{{
              current.order_no
            }}</el-descriptions-item>
            <el-descriptions-item label="故障描述">{{
              fault?.description
            }}</el-descriptions-item>
            <el-descriptions-item label="维修负责人">{{
              current.handler_name || "待分派"
            }}</el-descriptions-item>
            <el-descriptions-item label="预计完成">{{
              current.expected_completed_at || "待确认"
            }}</el-descriptions-item>
          </el-descriptions>
        </section>

        <section class="progress-section" aria-label="现场与完工反馈">
          <div class="section-heading"><h3>现场与完工反馈</h3></div>
          <div class="feedback-grid">
            <div class="photo-block">
              <h4>报修现场</h4>
              <div v-if="current.report_images.length" class="photo-grid">
                <el-image
                  v-for="image in current.report_images"
                  :key="image.id"
                  :src="image.url"
                  :preview-src-list="
                    current.report_images.map(item => item.url)
                  "
                  preview-teleported
                  class="photo"
                  fit="cover"
                />
              </div>
              <p v-else class="empty-text">历史工单未上传照片</p>
            </div>
            <div class="photo-block">
              <h4>完工反馈</h4>
              <p class="feedback-note">
                {{ current.completion_note || "尚未提交完工说明" }}
              </p>
              <div v-if="current.completion_images.length" class="photo-grid">
                <el-image
                  v-for="image in current.completion_images"
                  :key="image.id"
                  :src="image.url"
                  :preview-src-list="
                    current.completion_images.map(item => item.url)
                  "
                  preview-teleported
                  class="photo"
                  fit="cover"
                />
              </div>
            </div>
          </div>
        </section>

        <section
          v-if="current.status_code === 'pending_acceptance'"
          class="progress-section acceptance-section"
          aria-label="验收处理"
        >
          <div class="section-heading"><h3>验收处理</h3></div>
          <el-alert
            type="info"
            :closable="false"
            show-icon
            title="后勤已提交验收；设备在验收通过前保持不可用。"
          />
          <el-form
            v-if="current.can_accept && hasPerms('repair_order:accept')"
            class="acceptance-form"
            label-position="top"
            @submit.prevent
          >
            <el-form-item label="验收意见" class="acceptance-note">
              <el-input
                v-model="note"
                type="textarea"
                :rows="3"
                maxlength="1000"
                show-word-limit
                :disabled="submitting"
                resize="vertical"
                placeholder="请填写验收意见；退回维修时须说明原因"
              />
            </el-form-item>
            <div class="acceptance-actions">
              <el-button
                data-action="success"
                type="primary"
                :loading="submitting"
                @click="decide(true)"
                >验收通过</el-button
              >
              <el-button
                data-action="warning"
                :disabled="submitting"
                @click="decide(false)"
                >退回维修</el-button
              >
            </div>
          </el-form>
        </section>

        <section class="progress-section" aria-label="维修时间线">
          <div class="section-heading">
            <h3>维修时间线</h3>
            <span class="record-count"
              >共 {{ current.progress.length }} 条记录</span
            >
          </div>
          <el-timeline v-if="current.progress.length" class="repair-timeline">
            <el-timeline-item
              v-for="item in current.progress"
              :key="item.id"
              :timestamp="item.created_at"
              placement="top"
            >
              <div class="timeline-card">
                <p class="timeline-note">{{ item.note }}</p>
                <p class="operator">
                  操作人：{{ item.operator_name_snapshot }}
                </p>
                <div
                  v-if="item.images.length"
                  class="photo-grid timeline-photos"
                >
                  <el-image
                    v-for="image in item.images"
                    :key="image.id"
                    :src="image.url"
                    :preview-src-list="item.images.map(value => value.url)"
                    preview-teleported
                    class="photo"
                    fit="cover"
                  />
                </div>
              </div>
            </el-timeline-item>
          </el-timeline>
          <p v-else class="empty-text">暂无维修记录</p>
        </section>
      </template>
    </div>
  </el-drawer>
</template>

<style scoped>
:global(.lab-repair-drawer .el-drawer__header) {
  padding: 20px 24px;
  margin-bottom: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

:global(.lab-repair-drawer .el-drawer__body) {
  padding: 20px;
  background: var(--el-fill-color-lighter);
}

.repair-progress-content {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
  min-height: 120px;
}

.progress-section {
  min-width: 0;
  padding: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.section-heading h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.order-details :deep(.el-descriptions__label) {
  width: 96px;
  white-space: nowrap;
}

.order-details :deep(.el-descriptions__content) {
  line-height: 1.7;
  overflow-wrap: anywhere;
}

.feedback-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}

.photo-block {
  min-width: 0;
}

.photo-block h4 {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 500;
  color: var(--el-text-color-secondary);
}

.feedback-note,
.timeline-note {
  margin: 0;
  line-height: 1.7;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.feedback-note {
  margin-bottom: 10px;
}

.photo-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.photo {
  flex: none;
  width: 88px;
  height: 88px;
  border-radius: 6px;
  background: var(--el-fill-color-light);
}

.acceptance-form {
  margin-top: 16px;
}

.acceptance-note {
  margin-bottom: 16px;
}

.acceptance-actions {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
}

.acceptance-actions :deep(.el-button) {
  margin: 0;
}

.repair-timeline {
  padding: 0 0 0 4px;
  margin: 0;
}

.repair-timeline :deep(.el-timeline-item:last-child) {
  padding-bottom: 0;
}

.timeline-card {
  padding: 12px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.timeline-photos {
  margin-top: 10px;
}

.operator {
  color: var(--el-text-color-secondary);
  margin: 8px 0 0;
  font-size: 12px;
}

.record-count,
.empty-text {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--el-text-color-secondary);
}

.error-state {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 12px;
}

@media (width <= 560px) {
  :global(.lab-repair-drawer .el-drawer__header) {
    padding: 16px;
  }

  :global(.lab-repair-drawer .el-drawer__body) {
    padding: 16px;
  }

  .repair-progress-content {
    gap: 16px;
  }

  .progress-section {
    padding: 14px;
  }

  .feedback-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }

  .acceptance-actions {
    gap: 8px;
  }

  .acceptance-actions :deep(.el-button) {
    flex: 1;
  }
}
</style>
