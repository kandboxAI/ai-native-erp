<script setup lang="ts">
import { ref, watch } from "vue";
import dayjs from "dayjs";
import { ElMessage } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { getHttpErrorMessage } from "@/utils/http";
import { exportInspectionRegister } from "@plugins/edu/web/src/api/educationScheduling";
const visible = ref(false);
const exporting = ref(false);
const grades = ref<number[]>([1, 2, 3]);
const dates = ref<[string, string]>([dayjs().format("YYYY-MM-DD"), dayjs().format("YYYY-MM-DD")]);
const error = ref("");
watch([grades, dates], () => { error.value = ""; }, { deep: true });
function open() { error.value = ""; visible.value = true; }
async function download() {
  error.value = "";
  if (!grades.value.length) { error.value = "请选择至少一个年级"; return; }
  if (!dates.value?.[0] || !dates.value?.[1]) { error.value = "请选择导出日期范围"; return; }
  const count = dayjs(dates.value[1]).diff(dayjs(dates.value[0]), "day") + 1;
  if (count < 1 || count > 31) { error.value = "日期范围须为1至31天"; return; }
  exporting.value = true;
  try {
    const blob = await exportInspectionRegister({ grade_levels: grades.value, date_from: dates.value[0], date_to: dates.value[1] });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url; anchor.download = `教学检查登记表_${dates.value[0]}_${dates.value[1]}.xlsx`;
    anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    visible.value = false; ElMessage.success("检查登记表已导出");
  } catch (e) {
    const response = (e as { response?: { data?: Blob } })?.response?.data;
    if (response instanceof Blob) {
      try { error.value = JSON.parse(await response.text()).message || "导出失败，请稍后重试"; }
      catch { error.value = "导出失败，请稍后重试"; }
    } else error.value = getHttpErrorMessage(e, "导出失败，请稍后重试");
  } finally { exporting.value = false; }
}
</script>

<template>
  <ActionButton intent="download" @click="open">导出检查登记表</ActionButton>
  <el-dialog v-model="visible" title="导出检查登记表" width="min(560px, 94vw)" :close-on-click-modal="!exporting" :close-on-press-escape="!exporting" :show-close="!exporting" append-to-body>
    <el-form label-position="top" :disabled="exporting" @submit.prevent="download">
      <el-form-item label="年级" required><el-checkbox-group v-model="grades"><el-checkbox-button :value="1">一年级</el-checkbox-button><el-checkbox-button :value="2">二年级</el-checkbox-button><el-checkbox-button :value="3">三年级</el-checkbox-button></el-checkbox-group></el-form-item>
      <el-form-item label="日期范围" required><el-date-picker v-model="dates" type="daterange" value-format="YYYY-MM-DD" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" style="width:100%" /></el-form-item>
      <div class="export-format"><span>Excel 工作簿</span><span>每天一个工作表 · 最多31天</span></div>
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="export-error" />
    </el-form>
    <template #footer><div class="erp-form-actions"><el-button :disabled="exporting" @click="visible = false">取消</el-button><ActionButton intent="download" :loading="exporting" @click="download">导出表格</ActionButton></div></template>
  </el-dialog>
</template>

<style scoped>
.export-format { display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:14px 16px;background:var(--el-fill-color-light);border-radius:8px;color:var(--el-text-color-secondary);font-size:12px; }
.export-error { margin-top:16px; }
</style>
