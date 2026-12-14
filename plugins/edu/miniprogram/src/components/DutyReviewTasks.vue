<script setup lang="ts">
import { ref, watch } from "vue";
import {
  listReviewTasks,
  handleReviewTask,
  type DutyReviewTask,
} from "@plugins/edu/miniprogram/src/api/eduDutyReview";
import { showApiError } from "@/utils/permissions";

const props = defineProps<{ classId: string; refreshVersion: number; taskId?: string }>();
const expanded = ref(false);
const rows = ref<DutyReviewTask[]>([]);
const total = ref(0),
  page = ref(1);
const loading = ref(false),
  busy = ref(false),
  history = ref(false);
const error = ref(""),
  editingId = ref(""),
  note = ref("");
let sequence = 0;
async function load(more = false) {
  if (!props.classId) return;
  const current = ++sequence;
  loading.value = true;
  error.value = "";
  const next = more ? page.value + 1 : 1;
  try {
    const result = await listReviewTasks({
      class_id: props.classId,
      status_code: props.taskId || history.value ? "all" : "pending",
      task_id: props.taskId || undefined,
      page: next,
      page_size: 20,
    });
    if (current !== sequence) return;
    rows.value = more ? [...rows.value, ...result.items] : result.items;
    total.value = result.total;
    page.value = next;
  } catch (reason) {
    if (current === sequence)
      error.value =
        reason instanceof Error ? reason.message : "履职待办加载失败";
  } finally {
    if (current === sequence) loading.value = false;
  }
}
watch(
  () => [props.classId, props.refreshVersion, props.taskId, history.value, expanded.value],
  () => {
    if (!props.taskId && !expanded.value) {
      ++sequence;
      loading.value = false;
      return;
    }
    rows.value = [];
    total.value = 0;
    void load();
  },
  { immediate: true },
);
const labels = {
  pending: "待核实",
  recorded: "已找到记录",
  explained: "已说明",
  exempt: "无需执行",
  expired: "已逾期",
};
async function handle(
  task: DutyReviewTask,
  action: "recheck" | "explain",
) {
  if (busy.value) return;
  if (action !== "recheck" && !note.value.trim()) {
    uni.showToast({ title: "请填写未完成或无需执行的原因", icon: "none" });
    return;
  }
  busy.value = true;
  try {
    const result = await handleReviewTask(task.id, action, note.value.trim());
    editingId.value = note.value = "";
    await load();
    uni.showToast({
      title:
        result.status_code === "pending" ? "核对完成，仍待核实" : "待办已处理",
      icon: result.status_code === "pending" ? "none" : "success",
    });
  } catch (reason) {
    showApiError(reason);
  } finally {
    busy.value = false;
  }
}
function open(task: DutyReviewTask) {
  uni.navigateTo({ url: task.target });
}
</script>

<template>
  <view class="card review-panel">
    <view class="row between">
      <text class="title-md">{{ taskId ? "履职待办详情" : "履职核对待办" }}</text>
      <button v-if="!taskId" class="btn-sm btn-secondary review-toggle" :aria-expanded="expanded"
        :disabled="busy" @tap="expanded = !expanded">{{ expanded ? "收起" : "展开" }}</button>
    </view>
    <template v-if="taskId || expanded">
      <view v-if="!taskId" class="row between review-filter">
        <text class="hint">共 {{ total }} 条</text>
        <text class="link" @tap="history = !history">{{
          history ? "只看待办" : "处理记录"
        }}</text>
      </view>
      <text class="hint"
        >每天凌晨02:00生成当天事项，请按当天安排完成并登记；周、月事项在周期内累计。</text
      >
      <text v-if="error" class="hint error" @tap="load()"
        >{{ error }} · 点击重试</text
      >
      <text v-else-if="loading && !rows.length" class="hint">正在加载…</text>
      <text v-else-if="!rows.length" class="hint"
        >{{ taskId ? "待办不存在或无权访问" : `当前没有${history ? "核对记录" : "待核实事项"}` }}</text
      >
      <view v-for="task in rows" :key="task.id" class="review-task">
        <view class="row between"
          ><text>{{ task.title }}</text
          ><text class="hint">{{ labels[task.status_code] }}</text></view
        >
        <text class="hint"
          >{{ task.period_start
          }}{{
            task.period_start === task.period_end ? "" : ` 至 ${task.period_end}`
          }}</text
        >
        <text class="hint">{{
          task.status_code === "pending"
            ? task.summary
            : task.handling_note || (task.status_code === "expired" ? "周期已结束，待办已逾期关闭" : "已核对到对应业务记录")
        }}</text>
        <view v-if="task.status_code === 'pending'" class="actions">
          <button
            v-if="task.target"
            size="mini"
            :disabled="busy"
            @tap="open(task)"
          >
            填写／查看记录
          </button>
          <button size="mini" :disabled="busy" @tap="handle(task, 'recheck')">
            重新核对
          </button>
          <button
            size="mini"
            :disabled="busy"
            @tap="
              editingId = task.id;
              note = '';
            "
          >
            填写说明
          </button>
        </view>
        <view v-if="editingId === task.id" class="explanation">
          <textarea
            v-model="note"
            maxlength="2000"
            placeholder="请说明未完成或无需执行的原因。提交后结束待办，不生成工作记录。"
          />
          <view class="actions">
            <button size="mini" :disabled="busy" @tap="handle(task, 'explain')">
              提交说明
            </button>
            <button size="mini" :disabled="busy" @tap="editingId = ''">
              取消
            </button>
          </view>
        </view>
      </view>
      <button
        v-if="rows.length < total"
        size="mini"
        :disabled="loading"
        @tap="load(true)"
      >
        加载更多
      </button>
    </template>
  </view>
</template>

<style scoped>
.review-panel {
  margin-top: 20rpx;
}
.review-toggle { margin: 0; }
.review-filter { margin-top: 12rpx; }
.hint {
  display: block;
  margin-top: 10rpx;
  font-size: 23rpx;
  color: #697586;
  line-height: 1.6;
}
.link {
  color: #1769e0;
  font-size: 24rpx;
}
.error {
  color: #b42318;
}
.review-task {
  border-top: 1rpx solid #e7ebf0;
  padding-top: 20rpx;
  margin-top: 20rpx;
}
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin-top: 14rpx;
}
.actions button {
  margin: 0;
}
.explanation textarea {
  width: 100%;
  height: 150rpx;
  margin-top: 16rpx;
  background: #f5f7fa;
  padding: 16rpx;
  box-sizing: border-box;
  font-size: 25rpx;
}
</style>
