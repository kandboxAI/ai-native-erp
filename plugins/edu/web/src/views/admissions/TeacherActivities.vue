<script setup lang="ts">
import { reactive, ref } from "vue";
import dayjs from "dayjs";
import { ElMessageBox } from "element-plus";
import type { UploadUserFile } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import { toUploadFiles, uploadSelectedFiles } from "@plugins/edu/web/src/api/eduFile";
import {
  listWorkLogs,
  saveWorkLog,
  deleteWorkLog,
  type WorkLog
} from "@plugins/edu/web/src/api/eduAdmissionActivities";

const teacher = ref<Record<string, any>>({});
const workVisible = ref(false);
const workEditVisible = ref(false);
const busy = ref(false);
const saving = ref(false);
const workRows = ref<WorkLog[]>([]);
const workPage = ref(1);
const workTotal = ref(0);
const logForm = reactive({
  id: "",
  punched_at: "",
  location: "",
  description: "",
  expected_updated_at: ""
});
const photos = ref<UploadUserFile[]>([]);
const errorMessage = (error: unknown) =>
  message(getHttpErrorMessage(error, "操作失败，请重试"), { type: "error" });
async function loadLogs() {
  busy.value = true;
  try {
    const { data } = await listWorkLogs(teacher.value.id, workPage.value);
    workRows.value = data.items;
    workTotal.value = data.total;
  } catch (error) {
    workRows.value = [];
    workTotal.value = 0;
    errorMessage(error);
  } finally {
    busy.value = false;
  }
}

async function openWorkLogs(row: Record<string, any>) {
  teacher.value = row;
  workPage.value = 1;
  workRows.value = [];
  workVisible.value = true;
  await loadLogs();
}

function editLog(row?: WorkLog) {
  Object.assign(logForm, {
    id: row?.id || "",
    punched_at: row?.punched_at || dayjs().format("YYYY-MM-DDTHH:mm:ssZ"),
    location: row?.location || "",
    description: row?.description || "",
    expected_updated_at: row?.updated_at || ""
  });
  photos.value = toUploadFiles(row?.photos || []);
  workEditVisible.value = true;
}

async function submitLog() {
  if (!logForm.punched_at || !logForm.description.trim()) {
    message("请填写工作时间和工作说明", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const photo_ids = await uploadSelectedFiles(
      photos.value,
      "admission_work_log_photo"
    );
    await saveWorkLog(
      {
        teacher_id: teacher.value.id,
        punched_at: logForm.punched_at,
        location: logForm.location,
        description: logForm.description,
        photo_ids,
        expected_updated_at: logForm.expected_updated_at || null
      },
      logForm.id || undefined
    );
    workEditVisible.value = false;
    message("工作记录已保存", { type: "success" });
    await loadLogs();
  } catch (error) {
    errorMessage(error);
  } finally {
    saving.value = false;
  }
}

async function removeLog(row: WorkLog) {
  try {
    await ElMessageBox.confirm("确认删除这条工作记录？", "提示", {
      confirmButtonClass: "app-button-danger",
      type: "warning"
    });
  } catch {
    return;
  }
  try {
    await deleteWorkLog(row);
    await loadLogs();
  } catch (error) {
    errorMessage(error);
  }
}

defineExpose({ openWorkLogs });
</script>

<template>
  <el-dialog
    v-model="workVisible"
    :title="`${teacher.full_name} · 工作记录`"
    width="900px"
    :close-on-click-modal="false"
  >
    <el-button data-list-action="create"
      v-if="hasPerms('admission_work_log:create') && teacher.is_active"
      type="primary"
      class="mb-4"
      @click="editLog()"
      >新增工作记录</el-button
    >
    <ReListTable list-key="TeacherActivities-0" :list-controls="false" :list-refresh="loadLogs" v-loading="busy" :data="workRows" stripe border>
      <el-table-column prop="punched_at" label="时间" width="170" align="center"
        ><template #default="{ row }">{{
          dayjs(row.punched_at).format("YYYY-MM-DD HH:mm")
        }}</template></el-table-column
      >
      <el-table-column
        prop="location"
        label="地点"
        min-width="150"
        align="center"
        show-overflow-tooltip
      />
      <el-table-column
        prop="description"
        label="工作说明"
        min-width="220"
        align="center"
        show-overflow-tooltip
      />
      <el-table-column label="照片" width="100" align="center"
        ><template #default="{ row }"
          ><el-image
            v-for="(photo, index) in row.photos"
            :key="photo.id"
            :src="photo.url"
            :preview-src-list="row.photos.map(p => p.url)"
            :initial-index="Number(index)"
            preview-teleported
            style="width: 32px; height: 32px" /></template
      ></el-table-column>
      <el-table-column label="操作" width="130" fixed="right" align="center"
        ><template #default="{ row }">
          <el-button data-list-action="edit"
            v-if="hasPerms('admission_work_log:update')"
            link
            type="primary"
            @click="editLog(row as WorkLog)"
            >编辑</el-button
          >
          <el-button data-list-action="delete"
            v-if="hasPerms('admission_work_log:delete')"
            link
            type="danger"
            @click="removeLog(row as WorkLog)"
            >删除</el-button
          >
        </template></el-table-column
      >
    </ReListTable>
    <ReListPagination
      v-model:current-page="workPage"
      :page-size="10"
      :total="workTotal"
      class="mt-4"
      @current-change="loadLogs"
    />
  </el-dialog>
  <el-dialog
    v-model="workEditVisible"
    :title="logForm.id ? '编辑工作记录' : '新增工作记录'"
    width="580px"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
  >
    <el-form label-width="90px" :disabled="saving">
      <el-form-item label="工作时间" required
        ><el-date-picker
          v-model="logForm.punched_at"
          type="datetime"
          value-format="YYYY-MM-DDTHH:mm:ssZ"
      /></el-form-item>
      <el-form-item label="地点"
        ><el-input v-model="logForm.location" maxlength="255"
      /></el-form-item>
      <el-form-item label="工作说明" required
        ><el-input
          v-model="logForm.description"
          type="textarea"
          :rows="4"
          maxlength="5000"
          show-word-limit
      /></el-form-item>
      <el-form-item label="照片"
        ><el-upload
          v-model:file-list="photos"
          :auto-upload="false"
          accept="image/jpeg,image/png,image/webp"
          list-type="picture-card"
          :limit="6"
          ><span>添加照片</span></el-upload
        ><span class="text-xs text-(--el-text-color-secondary)"
          >最多 6 张，每张不超过 10 MB</span
        ></el-form-item
      >
    </el-form>
    <template #footer
      ><el-button data-action="neutral" :disabled="saving" @click="workEditVisible = false"
        >取消</el-button
      ><el-button data-action="primary" type="primary" :loading="saving" @click="submitLog"
        >保存</el-button
      ></template
    >
  </el-dialog>
</template>
