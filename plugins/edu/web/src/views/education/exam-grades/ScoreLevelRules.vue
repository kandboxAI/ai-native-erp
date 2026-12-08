<script setup lang="ts">
import { ref, onMounted } from "vue";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import {
  examLevelRules,
  saveExamLevelRules,
  type ExamLevelRules,
} from "@plugins/edu/web/src/api/educationExamRegister";
const props = defineProps<{ examId: string; examName: string }>();
const emit = defineEmits<{ saved: []; close: [] }>();
const data = ref<ExamLevelRules>(),
  busy = ref(false);
async function load() {
  busy.value = true;
  try {
    data.value = (await examLevelRules(props.examId)).data;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "读取等级规则失败"));
  } finally {
    busy.value = false;
  }
}
async function save() {
  if (!data.value) return;
  busy.value = true;
  try {
    data.value = (
      await saveExamLevelRules(props.examId, {
        version_no: data.value.version_no,
        rules: data.value.rules,
      })
    ).data;
    ElMessage.success("本次考试等级规则已保存");
    emit("saved");
    emit("close");
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "保存失败"));
  } finally {
    busy.value = false;
  }
}
onMounted(load);
</script>
<template>
  <div v-loading="busy" class="level-editor">
    <div class="level-heading">
      <div>
        <strong>{{ examName }}</strong
        ><span>按百分制划分等级</span>
      </div>
      <el-tag :type="data?.can_edit ? 'primary' : 'info'">{{
        data?.can_edit ? "本场考试独立设置" : "已发布 · 只读"
      }}</el-tag>
    </div>
    <div class="erp-list-panel">
      <el-table :data="data?.rules || []" empty-text="暂无等级规则"
        ><el-table-column label="等级" min-width="140"
          ><template #default="{ row }"
            ><span class="level-name">{{ row.level_label }}</span></template
          ></el-table-column
        ><el-table-column label="最低分（含）" min-width="180"
          ><template #default="{ row }"
            ><el-input-number
              v-model="row.min_score"
              :disabled="!data?.can_edit || busy"
              :min="0"
              :max="100"
              :step="0.1"
              :precision="1"
              controls-position="right" /></template></el-table-column
        ><el-table-column label="最高分（含）" min-width="180"
          ><template #default="{ row }"
            ><el-input-number
              v-model="row.max_score"
              :disabled="!data?.can_edit || busy"
              :min="0"
              :max="100"
              :step="0.1"
              :precision="1"
              controls-position="right" /></template></el-table-column
      ></el-table>
    </div>
    <p class="level-note">
      分数区间须连续覆盖 0—100 分。其他满分的科目按百分制换算后评定等级。
    </p>
    <div class="erp-form-actions">
      <div class="erp-form-actions__primary">
        <el-button @click="emit('close')">{{
          data?.can_edit ? "取消" : "关闭"
        }}</el-button
        ><el-button
          v-if="data?.can_edit"
          type="primary"
          :loading="busy"
          @click="save"
          >保存本次考试规则</el-button
        >
      </div>
    </div>
  </div>
</template>
<style scoped>
.level-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 16px;
  margin-bottom: 20px;
  padding: 18px;
  background: var(--el-fill-color-extra-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}
.level-heading strong {
  display: block;
  font-size: 16px;
}
.level-heading span:not(.el-tag) {
  display: block;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  margin-top: 6px;
}
.level-name {
  font-weight: 600;
}
.level-note {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  margin: 16px 0 0;
  line-height: 1.6;
}
</style>
