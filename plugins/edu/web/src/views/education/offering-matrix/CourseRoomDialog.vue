<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import { getDictionaryOptions } from "@/api/systemDictionary";
import { getHttpErrorMessage } from "@/utils/http";
import {
  matrixGet,
  matrixPut,
  type MatrixRecord,
} from "../../../api/educationOfferingMatrix";
const props = defineProps<{ courseId?: string }>();
const emit = defineEmits(["close", "saved"]);
const data = ref<MatrixRecord>(),
  loading = ref(false),
  saving = ref(false),
  roomType = ref(""),
  roomIds = ref<string[]>([]);
const types = ref<{ value: string; label: string; disabled?: boolean }[]>([]);
const rooms = computed(
  () =>
    data.value?.rooms.filter(
      (r: MatrixRecord) => !roomType.value || r.type === roomType.value,
    ) || [],
);
watch(
  () => props.courseId,
  async (id) => {
    if (!id) return;
    loading.value = true;
    data.value = undefined;
    try {
      const [r, dictionary] = await Promise.all([
        matrixGet("/course-rooms/" + id),
        getDictionaryOptions(["edu_room_type"], true),
      ]);
      if (props.courseId !== id) return;
      types.value = (dictionary.data.edu_room_type || []).map((t) => ({
        value: t.item_code,
        label: t.item_name,
        disabled: !t.is_active,
      }));
      data.value = r.data;
      roomType.value = r.data.required_room_type_code || "";
      roomIds.value = r.data.room_ids;
    } catch (e) {
      ElMessage.error(getHttpErrorMessage(e));
    } finally {
      loading.value = false;
    }
  },
  { immediate: true },
);
function changeType() {
  roomIds.value = roomIds.value.filter((id) =>
    rooms.value.some((r) => r.id === id),
  );
}
async function save() {
  if (!props.courseId) return;
  saving.value = true;
  try {
    await matrixPut("/course-rooms/" + props.courseId, {
      required_room_type_code: roomType.value || null,
      room_ids: roomIds.value,
    });
    ElMessage.success("场地要求已保存");
    emit("saved");
    emit("close");
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <el-dialog
    :model-value="!!courseId"
    :title="`${data?.course_name || '课程'} · 场地要求`"
    width="min(680px,94vw)"
    append-to-body
    @close="emit('close')"
    ><div v-loading="loading">
      <el-form label-position="top"
        ><el-form-item label="需要什么类型的场地"
          ><el-select
            v-model="roomType"
            filterable
            clearable
            placeholder="沿用原课程要求"
            style="width: 100%"
            @change="changeType"
            ><el-option
              v-for="t in types"
              :key="t.value"
              :value="t.value"
              :label="t.label"
              :disabled="t.disabled" /></el-select></el-form-item
        ><el-form-item label="可使用的场地"
          ><el-select
            v-model="roomIds"
            multiple
            filterable
            clearable
            :placeholder="
              roomType === 'training_room'
                ? '请选择该专业可用的实训室'
                : '不指定名单时，按类型自动安排'
            "
            style="width: 100%"
            ><el-option
              v-for="r in rooms"
              :key="r.id"
              :value="r.id"
              :label="`${r.name} · ${r.capacity ?? '未设置'}人`" /></el-select></el-form-item
      ></el-form>
      <p class="room-note">
        排课时按上课时段选择空闲场地，不会把课程随机固定到某个房间。
      </p>
    </div>
    <template #footer
      ><div class="erp-form-actions">
        <el-button @click="emit('close')">取消</el-button
        ><el-button
          type="primary"
          :disabled="!data || loading"
          :loading="saving"
          @click="save"
          >保存场地要求</el-button
        >
      </div></template
    ></el-dialog
  >
</template>
<style scoped>
.room-note {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.7;
}
</style>
