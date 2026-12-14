<script setup lang="ts">
import { ref } from "vue";
import dayjs from "dayjs";
import ActionButton from "@/components/ActionButton/index.vue";
import { exportMonthlySettlements } from "@plugins/edu/web/src/api/eduAdmissionActivities";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";

const emit = defineEmits<{ closed: [] }>();
const visible = ref(true);
const month = ref(dayjs().format("YYYY-MM"));
const downloading = ref(false);

async function download() {
  if (!month.value || downloading.value) return;
  downloading.value = true;
  try {
    const blob = await exportMonthlySettlements(month.value);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `招生核算汇总-${month.value}.xlsx`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    visible.value = false;
  } catch (error) {
    let detail = getHttpErrorMessage(error, "导出失败，请稍后重试");
    const data = (error as { response?: { data?: unknown } })?.response?.data;
    if (data instanceof Blob) {
      try { detail = JSON.parse(await data.text()).message || detail; } catch { /* 保留统一错误提示 */ }
    }
    message(detail, { type: "error" });
  } finally {
    downloading.value = false;
  }
}
</script>

<template>
  <el-dialog v-model="visible" title="按月导出招生核算" width="460px" :close-on-click-modal="!downloading" :close-on-press-escape="!downloading" :show-close="!downloading" @closed="emit('closed')">
    <el-form label-width="90px" :disabled="downloading" @submit.prevent="download">
      <el-form-item label="核算月份" required>
        <el-date-picker v-model="month" type="month" value-format="YYYY-MM" :clearable="false" class="w-full" />
      </el-form-item>
    </el-form>
    <p>导出所选月份已保存的核算汇总和学生明细，供历史留存与核对。</p>
    <template #footer>
      <div class="erp-form-actions">
        <el-button :disabled="downloading" @click="visible = false">取消</el-button>
        <ActionButton intent="download" :loading="downloading" :disabled="!month" @click="download">导出 Excel</ActionButton>
      </div>
    </template>
  </el-dialog>
</template>
