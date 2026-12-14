<script setup lang="ts">
import { computed, ref, onMounted } from "vue";
import { ElMessage } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http/index";
import type { TimetablePlan } from "@plugins/edu/web/src/api/education";
import {
  scheduleContext,
  scheduleState,
  scheduleSnapshot,
  scheduleCommand,
  scheduleOptions,
  type ScheduleState,
  type FrozenSchedule,
  type ActualLesson,
  type ChangeCommand,
} from "@plugins/edu/web/src/api/scheduleLifecycle";
import ActualScheduleView from "./ActualScheduleView.vue";
const props = defineProps<{ plan?: TimetablePlan; manage?: boolean }>();
const emit = defineEmits<{ changed: []; legacy: [date: string] }>();
const busy = ref(false);
const org = ref("");
const error = ref("");
const state = ref<ScheduleState>();
const options = ref<{
  classes: { value: string; label: string }[];
  teachers: { value: string; label: string }[];
  rooms: { value: string; label: string }[];
  courses: { value: string; label: string }[];
}>({ classes: [], teachers: [], rooms: [], courses: [] });
const changeFrozen = ref<FrozenSchedule>();
const changeVisible = ref(false);
const original = ref<ActualLesson>();
const actualView = ref<InstanceType<typeof ActualScheduleView>>();
const change = ref({
  kind: "move",
  reason: "",
  target_date: "",
  target_room_id: "",
  target_slot_ids: [] as string[],
  target_teacher_id: "",
  duty: "",
  swap_key: "",
});
const swapOptions = ref<ActualLesson[]>([]);
const canWrite = computed(() => hasPerms("education:schedule:publish"));
async function act(fn: () => Promise<unknown>) {
  busy.value = true;
  error.value = "";
  try {
    await fn();
  } catch (e) {
    const code = (e as { code?: string })?.code;
    error.value =
      code === "ECONNABORTED" || code === "ETIMEDOUT"
        ? "请求等待超时，结果尚未确认。请刷新课表状态查看是否已完成，勿立即重复提交。"
        : getHttpErrorMessage(e, "操作失败，请核对后重试");
  } finally {
    busy.value = false;
  }
}
async function refresh() {
  if (org.value) {
    state.value = (await scheduleState(org.value)).data;
  }
}
async function open() {
  if (org.value && state.value && !error.value) return;
  await act(async () => {
    org.value = props.plan?.org_id || (await scheduleContext()).data.org_id;
    await refresh();
    if (state.value?.ready)
      options.value = (await scheduleOptions(org.value)).data;
  });
}
async function beginChange(row: ActualLesson) {
  original.value = row;
  change.value = {
    kind: "move",
    reason: "",
    target_date: "",
    target_room_id: "",
    target_slot_ids: [],
    target_teacher_id: "",
    duty: "",
    swap_key: "",
  };
  const r = state.value?.requests.find((r) => r.id === row.source_request_id);
  if (!r) return;
  await act(async () => {
    changeFrozen.value = (
      await scheduleSnapshot(org.value, r.snapshot_id)
    ).data;
    changeVisible.value = true;
  });
}
async function findSwap() {
  if (!change.value.target_date) return;
  await act(async () => {
    const { actualLessons } =
      await import("@plugins/edu/web/src/api/scheduleLifecycle");
    swapOptions.value = (
      await actualLessons({
        org_id: org.value,
        date_from: change.value.target_date,
        date_to: change.value.target_date,
        class_id: original.value?.class_id,
      })
    ).data.list.filter(
      (r) =>
        r.kind === "regular" &&
        r.occurrence_key !== original.value?.occurrence_key &&
        r.source_request_id === original.value?.source_request_id,
    );
  });
}
function lessonLabel(row: ActualLesson) {
  return `${row.execution_date} ${new Date(row.starts_at).toLocaleTimeString("zh-CN", { timeZone: "Asia/Shanghai" })} · ${options.value.courses.find((c) => c.value === row.course_id)?.label || "课程"}`;
}
async function submitChange() {
  const row = original.value;
  if (!row) return;
  const form = change.value;
  const cmd: ChangeCommand = {
    entry_id: row.entry_id,
    source_date: row.execution_date,
    change_kind_code: form.kind === "swap" ? "move" : form.kind,
    reason: form.reason,
  };
  const commands: ChangeCommand[] = [cmd];
  if (["move", "extra", "swap"].includes(form.kind)) {
    cmd.target_date = form.target_date;
    cmd.target_slot_ids = form.target_slot_ids;
    if (form.target_room_id) cmd.target_room_id = form.target_room_id;
  }
  if (form.kind === "substitute") {
    const duty = row.duties[Number(form.duty)];
    if (!duty) {
      error.value = "请选择要替换的教师职责";
      return;
    }
    cmd.replaced_teacher_id = duty.teacher_id;
    cmd.teacher_role_code = duty.role;
    cmd.target_teacher_id = form.target_teacher_id;
  }
  if (form.kind === "swap") {
    const other = swapOptions.value.find(
      (s) => s.occurrence_key === form.swap_key,
    );
    if (!other) {
      error.value = "请选择互换的另一课次";
      return;
    }
    const slots =
      changeFrozen.value?.slots
        .filter((s) => s.is_schedulable_snapshot)
        .sort((a, b) => a.sort_no_snapshot - b.sort_no_snapshot) || [];
    const dateTime = (v: string) =>
      new Date(v).toLocaleTimeString("en-GB", {
        timeZone:
          changeFrozen.value?.header.school_timezone_snapshot ||
          "Asia/Shanghai",
        hour12: false,
      });
    const sourceSlots = slots
      .filter(
        (s) =>
          s.start_time_snapshot >= dateTime(row.starts_at) &&
          s.end_time_snapshot <= dateTime(row.ends_at),
      )
      .map((s) => s.slot_id);
    commands.push({
      entry_id: other.entry_id,
      source_date: other.execution_date,
      change_kind_code: "move",
      reason: form.reason,
      target_date: row.execution_date,
      target_room_id: row.room_id || undefined,
      target_slot_ids: sourceSlots,
    });
  }
  await act(async () => {
    await scheduleCommand("changes", {
      org_id: org.value,
      source_request_id: row.source_request_id,
      request_key: crypto.randomUUID(),
      changes: commands,
    });
    changeVisible.value = false;
    await refresh();
    ElMessage.success("变更已送审；批准前课表保持原安排");
  });
}
onMounted(open);
</script>
<template>
  <section class="query-workbench" v-loading="busy">
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
      show-icon
    />
    <el-button data-action="primary" v-if="!org || error" @click="open">重新加载</el-button>
    <el-alert
      v-if="state && !state.ready"
      :title="state.message"
      type="warning"
      :closable="false"
    />
    <ActualScheduleView
      v-if="state?.ready"
      ref="actualView"
      :org-id="org"
      v-bind="options"
      :manage="canWrite"
      @change="beginChange"
      @legacy="emit('legacy', $event)"
    />
  </section>
  <el-dialog
    v-model="changeVisible"
    title="申请课次变更"
    width="min(700px,95vw)"
    ><el-alert v-if="error" :title="error" type="error" :closable="false" />
    <p v-if="original">原课次：{{ lessonLabel(original) }}</p>
    <el-form label-width="110px"
      ><el-form-item label="变更方式"
        ><el-select v-model="change.kind"
          ><el-option
            v-for="(label, key) in {
              move: '调课',
              swap: '双侧互换',
              extra: '额外补课',
              substitute: '代课',
              self_study: '改自习',
              cancelled: '停课',
            }"
            :key="key"
            :label="label"
            :value="key" /></el-select></el-form-item
      ><template v-if="['move', 'extra', 'swap'].includes(change.kind)"
        ><el-form-item label="目标日期"
          ><el-date-picker
            v-model="change.target_date"
            value-format="YYYY-MM-DD"
            @change="
              change.swap_key = '';
              swapOptions = [];
            " /></el-form-item
        ><el-form-item label="目标节次"
          ><el-select v-model="change.target_slot_ids" multiple
            ><el-option
              v-for="s in changeFrozen?.slots
                .filter((s) => s.is_schedulable_snapshot)
                .sort((a, b) => a.sort_no_snapshot - b.sort_no_snapshot)"
              :key="s.slot_id"
              :label="`第${s.sort_no_snapshot}节 ${s.start_time_snapshot}–${s.end_time_snapshot}`"
              :value="s.slot_id" /></el-select></el-form-item
        ><el-form-item label="目标教室"
          ><el-select
            v-model="change.target_room_id"
            clearable
            placeholder="沿用原教室"
            ><el-option
              v-for="r in options.rooms"
              :key="r.value"
              :label="r.label"
              :value="r.value" /></el-select></el-form-item></template
      ><el-form-item v-if="change.kind === 'swap'" label="互换另一侧"
        ><el-button data-action="primary" @click="findSwap">加载目标日同班课次</el-button
        ><el-select v-model="change.swap_key"
          ><el-option
            v-for="r in swapOptions"
            :key="r.occurrence_key"
            :label="lessonLabel(r)"
            :value="r.occurrence_key" /></el-select></el-form-item
      ><template v-if="change.kind === 'substitute'"
        ><el-form-item label="替换职责"
          ><el-select v-model="change.duty"
            ><el-option
              v-for="(d, i) in original?.duties"
              :key="i"
              :value="String(i)"
              :label="
                (options.teachers.find((t) => t.value === d.teacher_id)
                  ?.label || '原教师') +
                ' · ' +
                (d.role === 'lead' ? '主讲' : '协助')
              " /></el-select></el-form-item
        ><el-form-item label="代课教师"
          ><el-select v-model="change.target_teacher_id" filterable
            ><el-option
              v-for="t in options.teachers"
              :key="t.value"
              :label="t.label"
              :value="t.value" /></el-select></el-form-item></template
      ><el-form-item label="原因"
        ><el-input
          v-model="change.reason"
          type="textarea"
          maxlength="2000" /></el-form-item></el-form
    ><template #footer
      ><el-button data-action="neutral" @click="changeVisible = false">取消</el-button
      ><el-button
        data-action="primary"
        type="primary"
        :loading="busy"
        :disabled="!change.reason.trim()"
        @click="submitChange"
        >提交审批</el-button
      ></template
    ></el-dialog
  >
</template>
<style scoped>
.query-workbench {
  padding: 24px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
  background: var(--el-bg-color);
}

.schedule-lifecycle {
  margin-bottom: 20px;
  padding: 0 20px;
  background: var(--el-bg-color);
  border-radius: 8px;
}
h3 {
  margin: 24px 0 12px;
}
p {
  margin: 12px 0;
  color: var(--el-text-color-secondary);
}
</style>
