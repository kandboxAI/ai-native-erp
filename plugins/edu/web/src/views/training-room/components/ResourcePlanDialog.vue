<script setup lang="ts">
import { ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getEntryResources,
  saveEntryResources,
  type ResourceRequirement,
  type ResourceDevice,
} from "@plugins/edu/web/src/api/eduLessonResources";
import LessonRequirementEditor from "./LessonRequirementEditor.vue";
const visible = defineModel<boolean>({ required: true });
const props = defineProps<{ entryId: string; roomName?: string }>();
const loading = ref(false),
  saving = ref(false),
  error = ref("");
const requirements = ref<ResourceRequirement[]>([]),
  devices = ref<ResourceDevice[]>([]);
const types = ref<{ value: string; label: string }[]>([]);
const version = ref(0);
let generation = 0;
watch([visible, () => props.entryId], async () => {
  const request = ++generation;
  if (!visible.value || !props.entryId) return;
  loading.value = true;
  error.value = "";
  try {
    const result = await getEntryResources(props.entryId);
    if (request !== generation) return;
    requirements.value = result.data.requirements;
    devices.value = result.data.devices;
    types.value = result.data.device_types;
    version.value = result.data.version_no;
  } catch (reason) {
    if (request === generation)
      error.value = getHttpErrorMessage(reason, "资源需求加载失败");
  } finally {
    if (request === generation) loading.value = false;
  }
});
async function save() {
  if (saving.value) return;
  if (
    requirements.value.some(
      (row) => !row.device_type_code || row.device_id === "" || !row.quantity,
    )
  ) {
    ElMessage.warning("请补齐设备类型、预留数量及指定机器");
    return;
  }
  saving.value = true;
  try {
    await saveEntryResources(props.entryId, requirements.value, version.value);
    ElMessage.success("资源预占已保存，已校验完整学期的可用数量与冲突");
    visible.value = false;
  } catch (reason) {
    ElMessage.error(getHttpErrorMessage(reason, "资源预占失败"));
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <el-dialog
    v-model="visible"
    title="课程资源预占"
    width="min(740px, calc(100vw - 24px))"
    append-to-body
  >
    <div v-loading="loading">
      <el-alert
        v-if="!error"
        title="请选择按类型和数量预留，或指定机器预留；也可组合使用。确实无需设备时，可保存空清单，仅预占场地。"
        type="info"
        :closable="false"
        class="mb-4"
      />
      <el-alert v-if="error" :title="error" type="warning" :closable="false" />
      <LessonRequirementEditor
        v-else
        v-model="requirements"
        :devices="devices"
        :types="types"
        :room-name="roomName"
      />
    </div>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button
        type="primary"
        :disabled="loading || Boolean(error)"
        :loading="saving"
        @click="save"
        >校验并预占</el-button
      >
    </template>
  </el-dialog>
</template>
