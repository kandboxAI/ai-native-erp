<script setup lang="ts">
import { ref, watch } from "vue";
import {
  getMasterDataChanges,
  type ChangeRecord,
} from "@plugins/edu/web/src/api/masterDataChanges";
import { getHttpErrorMessage } from "@/utils/http/index";
import { hasPerms } from "@/utils/auth";

const props = defineProps<{ entity: string; recordId?: string; title?: string }>();
const visible = defineModel<boolean>({ default: false });
const rows = ref<ChangeRecord[]>([]);
const total = ref(0);
const page = ref(1);
const actor = ref("");
const dates = ref<[Date, Date] | null>(null);
const loading = ref(false);
const error = ref("");
let sequence = 0;
function value(input: unknown) {
  if (input === null || input === undefined || input === "") return "未填写";
  if (typeof input === "boolean") return input ? "是" : "否";
  return typeof input === "object" ? JSON.stringify(input) : String(input);
}
function time(input: string) {
  return new Date(input).toLocaleString("zh-CN", {
    timeZone: "Asia/Shanghai",
    hour12: false,
  });
}
const actions: Record<string, string> = {
  create: "新增",
  update: "修改",
  delete: "删除",
  import: "名单导入",
};
async function load() {
  const request = ++sequence;
  rows.value = [];
  total.value = 0;
  error.value = "";
  loading.value = true;
  try {
    const { data } = await getMasterDataChanges({
      entity: props.entity,
      record_id: props.recordId,
      actor: actor.value.trim() || undefined,
      start: dates.value?.[0]?.toISOString(),
      end: dates.value?.[1]?.toISOString(),
      page: page.value,
      page_size: 20,
    });
    if (request === sequence) {
      rows.value = data.list;
      total.value = data.total;
    }
  } catch (e) {
    if (request === sequence)
      error.value = getHttpErrorMessage(e, "变更记录加载失败，请重试");
  } finally {
    if (request === sequence) loading.value = false;
  }
}
function search() {
  if (page.value !== 1) page.value = 1;
  else void load();
}
watch(page, () => {
  if (visible.value) void load();
});
watch(
  () => [visible.value, props.entity, props.recordId],
  () => {
    sequence++;
    rows.value = [];
    total.value = 0;
    error.value = "";
    loading.value = false;
    if (visible.value) {
      actor.value = "";
      dates.value = null;
      if (page.value !== 1) page.value = 1;
      else void load();
    }
  },
);
</script>
<template>
  <el-drawer
    v-model="visible"
    :title="title || '变更记录'"
    size="min(960px, 96vw)"
    append-to-body
  >
    <p class="history-hint">
      查看谁在什么时候改了什么。仅记录功能启用后的成功操作；历史数据不会补造记录。时间为北京时间。
    </p>
    <div class="history-filters">
      <el-input
        v-model="actor"
        clearable
        placeholder="操作人完整姓名"
        aria-label="操作人完整姓名"
        @keyup.enter="search"
      />
      <el-date-picker
        v-model="dates"
        type="datetimerange"
        start-placeholder="开始时间"
        end-placeholder="结束时间"
      />
      <el-button data-action="primary" type="primary" :loading="loading" @click="search"
        >查询</el-button
      >
    </div>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
      show-icon
    >
      <el-button data-action="primary" link type="primary" @click="load">重新加载</el-button>
    </el-alert>
    <div v-loading="loading" class="history-results">
      <el-empty
        v-if="!loading && !error && !rows.length"
        description="暂无符合条件的变更记录"
      />
      <article v-for="row in rows" :key="row.id" class="history-card">
        <header>
          <strong>{{ row.target_label }}</strong>
          <el-tag
            size="small"
            :type="row.action === 'delete' ? 'danger' : 'info'"
            >{{ actions[row.action] || row.action }}</el-tag
          >
          <span>{{ row.actor_name }} · {{ time(row.changed_at) }}</span>
          <router-link
            v-if="row.request_id && hasPerms('operation_log:list')"
            :to="{ path: '/monitor/operation-logs', query: { request_id: row.request_id } }"
            class="text-(--el-color-primary)"
          >查看批次日志</router-link>
        </header>
        <ReListTable list-key="MasterDataChanges-0" :list-controls="false" :data="row.changes" stripe border>
          <el-table-column prop="label" label="变更项目" min-width="130" />
          <el-table-column label="变更前" min-width="180"
            ><template #default="{ row: field }"
              ><span class="history-value">{{
                field.before_display ?? value(field.before)
              }}</span></template
            ></el-table-column
          >
          <el-table-column label="变更后" min-width="180"
            ><template #default="{ row: field }"
              ><span class="history-value">{{
                field.after_display ?? value(field.after)
              }}</span></template
            ></el-table-column
          >
        </ReListTable>
      </article>
    </div>
    <ReListPagination

      v-model:current-page="page"
      :total="total"
      :page-size="20"
    />
  </el-drawer>
</template>
<style scoped>
.history-hint {
  margin: 0 0 18px;
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.history-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 20px;
}
.history-filters :deep(.el-input) {
  max-width: 210px;
}
.history-filters :deep(.el-date-editor) {
  max-width: 100%;
  min-width: 0;
}
.history-results {
  min-height: 160px;
}
.history-card {
  margin-bottom: 22px;
  padding: 16px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 12px;
}
.history-card header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}
.history-card header span {
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.history-value {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.6;
}
</style>
