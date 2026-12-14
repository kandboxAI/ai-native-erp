<script setup lang="ts">
import { ref } from "vue";
import { ElMessageBox } from "element-plus";
import {
  listMyNotifications,
  markNotificationRead,
  confirmNotification,
  type NotificationMineRow,
} from "@/api/notificationCenter";
import { getHttpErrorMessage } from "@/utils/http/index";
const visible = ref(false),
  loading = ref(false),
  error = ref(""),
  rows = ref<NotificationMineRow[]>([]),
  page = ref(1),
  total = ref(0);
async function load() {
  loading.value = true;
  error.value = "";
  rows.value = [];
  try {
    const { data } = await listMyNotifications({
      scene_key: "education.schedule.version",
      page: page.value,
      page_size: 20,
    });
    rows.value = data.items;
    total.value = data.total;
  } catch (e) {
    error.value = getHttpErrorMessage(e, "课表通知加载失败");
  } finally {
    loading.value = false;
  }
}
function open() {
  visible.value = true;
  page.value = 1;
  void load();
}
async function read(row: NotificationMineRow) {
  try {
    await markNotificationRead(row.recipient_id);
    await load();
  } catch (e) {
    error.value = getHttpErrorMessage(e, "标记已读失败");
  }
}
async function confirm(row: NotificationMineRow) {
  try {
    await ElMessageBox.confirm(
      row.content || "确认您已知晓本次课表安排？",
      row.title,
      {
        confirmButtonClass: "app-button-success",
        confirmButtonText: "我已知晓",
        cancelButtonText: "暂不确认"
      },
    );
  } catch {
    return;
  }
  try {
    await confirmNotification(row.recipient_id);
    await load();
  } catch (e) {
    error.value = getHttpErrorMessage(e, "确认失败");
  }
}
</script>
<template>
  <el-button data-action="view" @click="open">我的课表通知与确认</el-button
  ><el-dialog v-model="visible" title="我的课表通知" width="min(900px,95vw)"
    ><div v-loading="loading">
      <el-alert
        v-if="error"
        :title="error"
        type="error"
        :closable="false"
      /><el-button data-action="primary" @click="load">刷新收件箱</el-button
      ><el-table v-if="!error" :data="rows" empty-text="尚未收到课表通知"
        ><el-table-column prop="title" label="标题" /><el-table-column
          prop="content"
          label="内容"
          min-width="240"
        /><el-table-column label="阅读状态"
          ><template #default="{ row }">{{
            row.read_at ? "已读" : "未读"
          }}</template></el-table-column
        ><el-table-column label="确认状态"
          ><template #default="{ row }">{{
            row.confirmed_at
              ? "已确认"
              : row.requires_confirmation
                ? "待确认"
                : "无需确认"
          }}</template></el-table-column
        ><el-table-column label="操作" width="160"
          ><template #default="{ row }"
            ><el-button
              data-action="success"
              v-if="!row.read_at"
              link
              @click="read(row as NotificationMineRow)"
              >标记已读</el-button
            ><el-button
              data-action="success"
              v-if="row.requires_confirmation && !row.confirmed_at"
              link
              type="primary"
              @click="confirm(row as NotificationMineRow)"
              >我已知晓</el-button
            ></template
          ></el-table-column
        ></el-table
      ><ReListPagination
        v-model:current-page="page"
        :page-size="20"
        :total="total"
        @current-change="load"
      /></div
  ></el-dialog>
</template>
