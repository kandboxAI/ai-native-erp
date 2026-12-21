<script setup lang="ts">
import { computed, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, shallowRef } from "vue";
import { useAiPageContext } from "@/composables/useAiPageContext";
import { useRouter, onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import ListPagination from "@/components/ListPagination/index.vue";
import { getHttpErrorMessage } from "@/utils/http";
import { projectPriorities, useSampleApi, type DraftPreview, type DraftSummary } from "@plugins/mini/web/src/api/mini";
import { useBusinessContext } from "@plugins/mini/web/src/api/miniContext";
import { projectLocation } from "./projectNavigation";
import { draftTree } from "./draftTree";

const props = defineProps<{ draftId: string }>();
const router = useRouter();
const context = useBusinessContext();
const { projectDrafts: api } = useSampleApi();
const rows = shallowRef<DraftSummary[]>([]);
const detail = shallowRef<DraftPreview>();
const plan = computed(() => detail.value?.plan);
const report = computed(() => detail.value?.validation);
const tree = computed(() => draftTree(plan.value?.tasks ?? []));
const names = computed(() => new Map(Object.entries(detail.value?.member_labels ?? {})));
const page = ref(1);
const size = ref(20);
const total = ref(0);
const busy = ref(false);
const saving = ref(false);
const failure = ref("");
const revisionNotice = ref("");
const listRoute = { name: "MiniProject", query: { drafts: "1" } };
const org = (id: string) => context?.organizations.value.find(o => o.id === id)?.org_name || id;
const priority = (code: string) => projectPriorities.find(p => p.value === code)?.label || code;
const member = (key: string | null) => key ? names.value.get(key) ?? key : "未分配";
const time = (value: string | null) => value
  ? new Date(value).toLocaleString("zh-CN", { timeZone: "Asia/Shanghai", hour12: false }) : "—";
const openProject = (id: string) => router.replace(projectLocation(router, id, "overview"));
onBeforeRouteLeave(() => !saving.value);
onBeforeRouteUpdate(() => !saving.value);

async function load() {
  if (busy.value || saving.value) return;
  busy.value = true;
  failure.value = "";
  try {
    if (props.draftId) {
      if (!/^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(props.draftId)) throw new Error("草案编号无效");
      const res = await api.detail(props.draftId);
      if (res.code !== 0) throw new Error(res.message);
      const previous = detail.value;
      if (previous && previous.revision !== res.data.revision) {
        const changes = (["requirements", "tasks", "milestones"] as const).map((key, index) => {
          const before = new Map(previous.plan[key].map(item => [item.ref, JSON.stringify(item)] as const));
          let count = 0;
          for (const item of res.data.plan[key]) {
            if (before.get(item.ref) !== JSON.stringify(item)) count++;
            before.delete(item.ref);
          }
          return ["需求", "任务", "里程碑"][index] + "变化 " + (count + before.size) + " 项";
        });
        revisionNotice.value = `V${previous.revision} → V${res.data.revision} · ${changes.join("，")}，待确认 ${res.data.plan.questions.length} 项。请核对新版本。`;
      }
      syncFailed.value = false;
      detail.value = res.data;
    } else {
      const res = await api.list(page.value, size.value);
      if (res.code !== 0) throw new Error(res.message);
      rows.value = res.data.items;
      total.value = res.data.total;
    }
  } catch (error) {
    failure.value = getHttpErrorMessage(error, "草案加载失败，请刷新重试");
    detail.value = undefined;
    rows.value = [];
  } finally {
    busy.value = false;
  }
}
useAiPageContext({
  pageKey: "mini.project.draft",
  title: "项目计划草案",
  getContext: () => ({
    data_source: detail.value ? "live" : "unknown",
    filters: detail.value && !detail.value.project_id ? { draft_id: detail.value.id } : {},
  }),
});

let timer: number | undefined;
let checking = false;
const syncFailed = ref(false);
async function checkVersion() {
  const row = detail.value;
  if (timer === undefined || document.hidden || !row || row.project_id || checking || busy.value || saving.value) return;
  checking = true;
  try {
    const result = await api.version(row.id);
    if (result.code !== 0) throw new Error(result.message);
    if (timer === undefined || row !== detail.value || saving.value || busy.value) return;
    syncFailed.value = false;
    if (result.data.revision !== row.revision || result.data.is_applied) {
      await load();
    }
  } catch {
    syncFailed.value = true;
  } finally {
    checking = false;
  }
}
function startSync() {
  if (!props.draftId || timer !== undefined) return;
  timer = window.setInterval(checkVersion, 5000);
  document.addEventListener("visibilitychange", checkVersion);
  void checkVersion();
}
function stopSync() {
  window.clearInterval(timer);
  timer = undefined;
  document.removeEventListener("visibilitychange", checkVersion);
}
onMounted(() => { void load(); startSync(); });
onActivated(startSync);
onDeactivated(stopSync);
onBeforeUnmount(stopSync);

async function decide(apply: boolean) {
  const row = detail.value;
  if (!row || busy.value || saving.value || row.project_id || !row.validation ||
      (apply && row.validation.errors.length)) return;
  saving.value = true;
  const title = apply ? "确认创建项目" : "放弃草案";
  try {
    const info = row.validation;
    const label = "「" + row.plan.project.project_name + "」第 " + row.revision + " 版";
    const ok = await ElMessageBox.confirm(apply
      ? `在${org(row.org_id)}创建${label}，包含 ${info.requirement_count} 项需求、${info.task_count} 项可执行任务和 ${info.milestone_count} 个里程碑。尚有 ${info.warnings.length} 条提醒。` +
        (row.plan.questions.length ? `${row.plan.questions.length} 项待确认事项将保留在草案中，不会自动创建任务。` : "")
      : `放弃${label}后将无法继续使用该草案。`, title, {
      type: "warning", confirmButtonText: title, cancelButtonText: "返回检查",
    }).then(() => true, () => false);
    if (!ok) return;
    if (apply) {
      const res = await api.apply(row.id, row.revision);
      if (res.code !== 0) throw new Error(res.message);
      saving.value = false;
      ElMessage.success("项目已创建");
      await openProject(res.data.project_id);
    } else {
      const res = await api.discard(row.id, row.revision);
      if (res.code !== 0) throw new Error(res.message);
      saving.value = false;
      await router.replace(listRoute);
    }
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "操作结果未确认，请刷新核对"));
    saving.value = false;
    await load();
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <section v-loading="busy" class="draft-page">
    <header>
      <el-button link type="primary" @click="router.push({ name: 'MiniProject' })">项目中心</el-button>
      <span>/</span>
      <el-button v-if="draftId" link type="primary" @click="router.push(listRoute)">计划草案</el-button>
      <b v-else>计划草案</b>
      <el-button class="refresh" :disabled="saving" @click="load">刷新</el-button>
    </header>
    <el-alert v-if="failure" type="error" :title="failure" :closable="false" />
    <template v-else-if="!draftId">
      <el-table :data="rows" empty-text="暂无草案。可在客户端对话中提供需求文档，请智能体生成项目计划草案。">
        <el-table-column label="项目名称" min-width="210">
          <template #default="{ row }">
            <el-button link type="primary" @click="router.push({ name: 'MiniProject', query: { draft_id: row.id } })">
              {{ row.project_name }}
            </el-button>
          </template>
        </el-table-column>
        <el-table-column label="所属组织" min-width="150"><template #default="{ row }">{{ org(row.org_id) }}</template></el-table-column>
        <el-table-column label="版本" prop="revision" width="80" />
        <el-table-column label="更新时间（北京时间）" width="210"><template #default="{ row }">{{ time(row.updated_at) }}</template></el-table-column>
        <el-table-column label="状态" width="120"><template #default="{ row }">
          <el-button v-if="row.project_id" type="primary" link @click="openProject(row.project_id)">查看项目</el-button>
          <el-tag v-else type="warning">待确认</el-tag>
        </template></el-table-column>
      </el-table>
      <ListPagination v-model:current-page="page" v-model:page-size="size" :total="total" @change="load" />
    </template>
    <template v-else-if="detail && plan">
      <h2>{{ plan.project.project_name }} <el-tag>{{ detail.project_id ? "已生效" : "草案" }} · V{{ detail.revision }}</el-tag></h2>
      <el-alert v-if="revisionNotice && !detail.project_id" :key="revisionNotice"
        type="info" :title="revisionNotice" @close="revisionNotice = ''" />
      <p>{{ org(detail.org_id) }} · 负责人 {{ member(plan.project.manager_ref) }} · {{ priority(plan.project.priority_code) }}优先级</p>
      <p>计划周期　{{ plan.project.planned_start_date || "待定" }} 至 {{ plan.project.planned_end_date || "待定" }}</p>
      <p v-if="names.size">项目成员　{{ [...names.values()].join("、") }}</p>
      <p v-if="plan.project.goal">{{ plan.project.goal }}</p>
      <p v-for="(value, key) in plan.project.flex_form" :key="key">{{ key }}　{{ value }}</p>
      <el-alert v-if="syncFailed && !detail.project_id" type="warning" title="暂时无法检查新版本，请手动刷新" :closable="false" />
      <details v-if="plan.questions.length" open>
        <summary>待确认事项 · {{ plan.questions.length }} 项{{ detail.project_id ? "（创建时保留）" : "，不影响创建" }}</summary>
        <ol><li v-for="(question, index) in plan.questions" :key="index">{{ question }}</li></ol>
        <p v-if="!detail.project_id">可回到原对话，告诉 AI 第几项如何处理，并要求修订本草案。未处理的事项保留在这里，不会自动转为任务。</p>
      </details>
      <template v-if="report">
        <el-alert v-if="report.errors.length" type="error" title="以下问题阻止创建，请先修订草案" :closable="false">
          <p v-for="(message, i) in report.errors" :key="i">{{ message }}</p>
        </el-alert>
        <el-alert v-else-if="!report.warnings.length && !plan.questions.length" title="计划检查通过" type="success" :closable="false" />
        <details v-if="report.warnings.length" class="notice" open>
          <summary>{{ report.warnings.length }} 条提醒，不影响确认创建</summary>
          <p v-for="(message, i) in report.warnings" :key="i">{{ message }}</p>
        </details>
        <p>可执行任务 {{ report.task_count }} 项　预计 {{ report.estimated_hours }} 小时　排期按北京时间显示</p>
      </template>
      <el-tabs>
        <el-tab-pane :label="'任务 · ' + plan.tasks.length">
          <el-table :data="tree" row-key="ref" default-expand-all max-height="480">
            <el-table-column label="任务" min-width="230"><template #default="{ row }">{{ row.ref }} · {{ row.task_name }}</template></el-table-column>
            <el-table-column label="负责人" min-width="130"><template #default="{ row }">{{ member(row.assignee_ref) }}</template></el-table-column>
            <el-table-column label="优先级" width="82"><template #default="{ row }">{{ priority(row.priority_code) }}</template></el-table-column>
            <el-table-column label="预计工时" width="100"><template #default="{ row }">{{ row.children.length ? "汇总项" : row.estimated_hours }}</template></el-table-column>
            <el-table-column label="开始 / 结束" width="190"><template #default="{ row }">{{ time(row.planned_start_at) }}<br />{{ time(row.planned_end_at) }}</template></el-table-column>
            <el-table-column label="关联需求" min-width="110"><template #default="{ row }">{{ row.requirement_refs.join("、") || "—" }}</template></el-table-column>
            <el-table-column label="前置任务" min-width="110"><template #default="{ row }">{{ row.predecessor_refs.join("、") || "—" }}</template></el-table-column>
          </el-table>
        </el-tab-pane>
        <el-tab-pane :label="'需求 · ' + plan.requirements.length">
          <el-table :data="plan.requirements" max-height="480">
            <el-table-column label="编号" prop="ref" width="100" />
            <el-table-column label="需求" min-width="200"><template #default="{ row }"><b>{{ row.title }}</b><p v-if="row.description">{{ row.description }}</p></template></el-table-column>
            <el-table-column label="验收标准" min-width="240" prop="acceptance_criteria" />
            <el-table-column label="验收节点" prop="milestone_ref" width="120" />
          </el-table>
        </el-tab-pane>
        <el-tab-pane :label="'里程碑 · ' + plan.milestones.length">
          <el-table :data="plan.milestones" max-height="480">
            <el-table-column label="编号" prop="ref" width="100" />
            <el-table-column label="里程碑" prop="title" min-width="170" />
            <el-table-column label="计划日期" prop="due_date" width="130" />
            <el-table-column label="验收标准" prop="acceptance_criteria" min-width="230" />
            <el-table-column label="关联任务" min-width="150"><template #default="{ row }">{{ row.task_refs.join("、") || "—" }}</template></el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
      <div class="erp-form-actions">
        <el-button v-if="detail.project_id" type="primary" @click="openProject(detail.project_id)">进入项目</el-button>
        <template v-else>
          <el-button type="danger" plain :disabled="saving" @click="decide(false)">放弃草案</el-button>
          <el-button type="primary" :disabled="!report || !!report.errors.length || saving" @click="decide(true)">确认创建项目</el-button>
        </template>
      </div>
    </template>
  </section>
</template>

<style scoped>
.draft-page { padding: 20px; background: var(--el-bg-color); border-radius: 8px; overflow-wrap: anywhere; }
header { display: flex; align-items: center; gap: 12px; margin-bottom: 20px; }
.refresh { margin-left: auto; }
h2 { margin: 0 0 12px; font-size: 21px; }
p { white-space: pre-line; margin: 8px 0; line-height: 1.65; }
details { background: var(--el-color-warning-light-9); padding: 12px; margin: 12px 0; max-height: 180px; overflow: auto; }
summary { cursor: pointer; font-weight: 600; }
.notice { background: var(--el-color-primary-light-9); }
ol { padding-left: 24px; list-style: decimal; }
li { line-height: 1.7; white-space: pre-line; }
</style>
