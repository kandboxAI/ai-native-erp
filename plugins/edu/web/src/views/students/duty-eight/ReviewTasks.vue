<script setup lang="ts">
import { onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { ElMessageBox } from "element-plus";
import { message } from "@/utils/message";
import { reviewTaskTarget } from "@plugins/edu/web/src/utils/dutyReviewSource";
import {
  listReviewTasks,
  handleReviewTask,
  type DutyReviewTask,
} from "@plugins/edu/web/src/api/eduDutyReview";

const router = useRouter();
const props = defineProps<{ taskId?: string }>();
const emit = defineEmits<{ openSource: [target: string] }>();
function openSource(id: string, entry = false) {
  const task = rows.value.find((row) => row.id === id);
  const target = task ? reviewTaskTarget(task, entry) : null;
  if (!target) {
    message("该待办缺少页面入口，请刷新待办；若仍无入口，请重启后端后重试", {
      type: "warning",
    });
    return;
  }
  if (target.split("?", 1)[0] === "/students/duty-eight")
    emit("openSource", target);
  else void router.push(target);
}
const rows = ref<DutyReviewTask[]>([]),
  total = ref(0),
  page = ref(1);
const history = ref(false),
  loading = ref(false),
  busy = ref(false),
  error = ref("");
const labels = {
  pending: "待核实",
  recorded: "已找到记录",
  explained: "已说明",
  exempt: "无需执行",
  expired: "已逾期",
};
async function load() {
  loading.value = true;
  error.value = "";
  try {
    const result = await listReviewTasks({
      page: page.value,
      page_size: 10,
      status_code: props.taskId || history.value ? "all" : "pending",
      task_id: props.taskId || undefined,
    });
    rows.value = result.data.items;
    total.value = result.data.total;
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "履职待办加载失败";
  } finally {
    loading.value = false;
  }
}
async function handle(id: string) {
  let note = "";
  try {
    const result = await ElMessageBox.prompt(
      "请说明未完成或无需执行的原因。提交后结束此条待办，不会生成工作记录，也不计为已完成；需要登记实际工作请使用“填写记录”。",
      "填写情况说明",
      {
        inputType: "textarea",
        inputValidator: (value) =>
          (Boolean(value?.trim()) && value.length <= 2000) ||
          "请填写1至2000字说明",
      },
    );
    note = result.value.trim();
  } catch {
    return;
  }
  busy.value = true;
  try {
    const result = (await handleReviewTask(id, "explain", note)).data;
    message(result.result_message || "待办已处理", {
      type: result.status_code === "pending" ? "info" : "success",
    });
    await load();
  } catch (reason) {
    message(reason instanceof Error ? reason.message : "处理失败", {
      type: "error",
    });
  } finally {
    busy.value = false;
  }
}
onMounted(load);
watch(() => props.taskId, () => {
  page.value = 1;
  void load();
});
</script>

<template>
  <el-card class="review-tasks" shadow="never">
    <template #header>
      <div class="review-header">
        <div class="review-heading">
          <strong>{{ taskId ? "履职待办详情" : "我的履职待办" }}</strong>
          <el-tag
            v-if="!taskId"
            :type="history ? 'info' : 'warning'"
            size="small"
            effect="light"
            >{{ history ? "全部" : "待处理" }} {{ total }} 项</el-tag
          >
        </div>
        <div class="review-toolbar">
          <el-switch
            v-if="!taskId"
            v-model="history"
            active-text="含已处理"
            @change="
              page = 1;
              load();
            "
          />
          <el-button data-action="primary" size="small" :loading="loading" @click="load"
            >刷新</el-button
          >
        </div>
      </div>
    </template>
    <p class="review-hint">
      每天凌晨 02:00 生成当天事项；请按当天安排完成并登记，或填写实际情况说明。
    </p>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-table
      v-else
      v-loading="loading"
      :data="rows"
      row-key="id"
      :empty-text="taskId ? '待办不存在或无权访问' : history ? '暂无履职待办记录' : '暂无待处理事项'"
    >
      <el-table-column
        prop="class_name"
        label="班级"
        min-width="160"
        show-overflow-tooltip
      />
      <el-table-column prop="title" label="待办事项" min-width="150">
        <template #default="{ row }"
          ><el-button data-action="view" link type="primary" @click="openSource(row.id, true)">{{
            row.title
          }}</el-button></template
        >
      </el-table-column>
      <el-table-column label="日期／周期" min-width="210"
        ><template #default="{ row }"
          ><span class="review-period"
            >{{ row.period_start
            }}<template v-if="row.period_start !== row.period_end">
              至 {{ row.period_end }}</template
            ></span
          ></template
        ></el-table-column
      >
      <el-table-column label="状态" width="115"
        ><template #default="{ row }"
          ><el-tag
            size="small"
            effect="light"
            :type="
              row.status_code === 'pending'
                ? 'warning'
                : row.status_code === 'recorded'
                  ? 'success'
                  : row.status_code === 'explained'
                    ? 'primary'
                    : 'info'
            "
            >{{
              labels[row.status_code as DutyReviewTask["status_code"]]
            }}</el-tag
          ></template
        ></el-table-column
      >
      <el-table-column
        v-if="taskId"
        prop="summary"
        label="事项说明"
        min-width="260"
      />
      <el-table-column
        prop="handling_note"
        label="处理说明"
        min-width="200"
        show-overflow-tooltip
      >
        <template #default="{ row }"
          ><span :class="{ 'review-muted': !row.handling_note }">{{
            row.handling_note ||
            (row.status_code === "recorded" ? "系统已找到对应记录" : "—")
          }}</span></template
        >
      </el-table-column>
      <el-table-column label="操作" width="190" fixed="right"
        ><template #default="{ row }">
          <div v-if="row.status_code === 'pending'" class="review-actions">
            <el-button
              data-action="edit"
              size="small"
              plain
              type="primary"
              @click="openSource(row.id, true)"
              >填写记录</el-button
            >
            <el-button data-action="edit" link :disabled="busy" @click="handle(row.id)"
              >填写说明</el-button
            >
          </div>
        </template></el-table-column
      >
    </el-table>
    <ReListPagination
      v-if="!taskId"
      v-model:current-page="page"
      class="review-pagination"
      :page-size="10"
      :total="total"
      @current-change="load"
    />
  </el-card>
</template>

<style scoped>
.review-tasks {
  margin-top: 18px;
}
.review-header,
.review-heading,
.review-toolbar {
  display: flex;
  align-items: center;
  gap: 12px;
}
.review-header {
  justify-content: space-between;
  flex-wrap: wrap;
}
.review-hint {
  margin: 0 0 12px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.6;
}
.review-period {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.review-muted {
  color: var(--el-text-color-placeholder);
}
.review-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  white-space: nowrap;
}
.review-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
.review-pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
