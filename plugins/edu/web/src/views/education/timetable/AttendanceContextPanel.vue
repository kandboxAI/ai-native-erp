<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from "vue";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  listAttendanceSessions,
  type AttendanceSession,
} from "@plugins/edu/web/src/api/eduStudentAttendance";
import type { ActualLesson } from "@plugins/edu/web/src/api/scheduleLifecycle";
import { attendanceLabel } from "../../students/attendance/labels";

const props = defineProps<{ lesson: ActualLesson }>();
const rows = ref<AttendanceSession[]>([]);
const total = ref(0);
const page = ref(1);
const loading = ref(false);
const loaded = ref(false);
const error = ref("");
let sequence = 0;

async function load(nextPage = 1) {
  const request = ++sequence;
  rows.value = [];
  total.value = 0;
  loaded.value = false;
  error.value = "";
  loading.value = false;
  page.value = nextPage;
  if (!hasPerms("attendance:list")) {
    error.value = "缺少查看考勤记录权限";
    return;
  }
  loading.value = true;
  try {
    const { data } = await listAttendanceSessions({
      class_id: props.lesson.class_id,
      date_from: props.lesson.execution_date,
      date_to: props.lesson.execution_date,
      page: nextPage,
      page_size: 20,
    });
    if (request !== sequence) return;
    rows.value = data.items;
    total.value = data.total;
    loaded.value = true;
  } catch (e) {
    if (request === sequence)
      error.value = getHttpErrorMessage(e, "当日考勤查询失败");
  } finally {
    if (request === sequence) loading.value = false;
  }
}

watch(
  () => props.lesson,
  () => load(),
  { immediate: true },
);
onBeforeUnmount(() => {
  sequence++;
});
</script>

<template>
  <section class="list-page" v-loading="loading">
    <p>日期：{{ lesson.execution_date }}</p>
    <el-alert
      title="以下为当前授权范围内同班同日的考勤场次，供人工核对，未自动关联本课次。考勤确认不代表授课确认，课表计划节数不代表已授课课时。"
      type="info"
      :closable="false"
    />
    <p>人数仅为当前可见的点名记录数，不代表班级应到人数。</p>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-button data-action="primary" :disabled="loading" @click="load(page)">重新查询</el-button>
    <ReListTable
      list-key="AttendanceContextPanel-0"
      :list-refresh="load"
      v-if="loaded"
      :data="rows"
      row-key="id"
      empty-text="当前授权范围内无当日考勤场次，不能据此认定全勤或未点名"
    >
      <el-table-column prop="checked_at" label="点名时间" min-width="170" />
      <el-table-column prop="session_type_code" label="点名类型">
        <template #default="{ row }">{{
          attendanceLabel(undefined, row.session_type_code, "session")
        }}</template>
      </el-table-column>
      <el-table-column prop="status" label="考勤状态">
        <template #default="{ row }">{{
          row.status === "confirmed" ? "已确认" : "草稿"
        }}</template>
      </el-table-column>
      <el-table-column prop="class_size" label="可见记录数" />
      <el-table-column prop="present_count" label="出勤" />
      <el-table-column prop="absent_count" label="缺勤" />
      <el-table-column prop="late_count" label="迟到" />
      <el-table-column prop="early_leave_count" label="早退" />
      <el-table-column prop="on_leave_count" label="请假" />

      <template #list-pagination
        ><ReListPagination
          v-if="loaded"
          :current-page="page"
          :page-size="20"
          :total="total"
          @current-change="load"
      /></template>
    </ReListTable>
  </section>
</template>
