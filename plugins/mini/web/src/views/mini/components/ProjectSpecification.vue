<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { getFileUrl } from "@/api/systemFile";
import { getHttpErrorMessage } from "@/utils/http";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import MaterialUpload from "./MaterialUpload.vue";
import {
  useSampleApi, type MaterialVersion, type ProjectMaterial, type ProjectTaskRow, type RequirementInput,
  type RequirementRow, type Specification, type TaskNode,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{ projectId: string; materialsView: boolean; version: number }>();
const emit = defineEmits<{ detail: [task: ProjectTaskRow]; view: [name: string]; createTask: [row: RequirementRow] }>();
const { projectSpec, getTaskOutline, getProjectTask } = useSampleApi();
const api = projectSpec(props.projectId);
const data = shallowRef<Specification>();
const busy = ref(false);
const errorText = ref("");
const keyword = ref("");
const filter = ref("");
const page = ref(1);
const size = ref(20);
const showUpload = ref(false);
const target = shallowRef<ProjectMaterial>();
const form = ref<RequirementInput>();
const editingId = ref<string>();
const options = shallowRef<TaskNode[]>([]);
const marks = computed(() => new Map(data.value?.milestones.map(m => [m.id, m]) ?? []));
const versions = computed(() => (data.value?.materials ?? []).flatMap(m => m.versions.map((v, i) => ({
  ...v, label: m.title + " · V" + v.version_no, old: i > 0,
}))));
const source = computed(() => new Map(versions.value.map(v => [v.id, v])));
const citations = computed(() => {
  const map = new Map<string, RequirementRow[]>();
  for (const row of data.value?.requirements ?? []) {
    if (!row.source_version_id) continue;
    if (!map.has(row.source_version_id)) map.set(row.source_version_id, []);
    map.get(row.source_version_id).push(row);
  }
  return map;
});
const kinds = computed(() => new Map(data.value?.kinds.map(k => [k.value, k.label]) ?? []));
const matches = (text: string) => text.toLowerCase().includes(keyword.value.trim().toLowerCase());
const materials = computed(() => (data.value?.materials ?? []).filter(m =>
  (!filter.value || m.kind_code === filter.value) && (matches(m.title) || m.versions.some(v => matches(v.file_name ?? "")))));
const requirements = computed(() => (data.value?.requirements ?? []).filter(r =>
  matches([r.requirement_no, r.title, r.description, r.acceptance_criteria, source.value.get(r.source_version_id)?.label,
    ...r.tasks.map(t => t.task_name)].join(" ")) && (
    !filter.value || (filter.value === "missing" && !r.tasks.length) ||
    (filter.value === "criteria" && !r.acceptance_criteria) ||
    (filter.value === "changed" && source.value.get(r.source_version_id)?.old) ||
    (filter.value === "milestone" && !r.milestone_id))));
const total = computed(() => props.materialsView ? materials.value.length : requirements.value.length);
function slice<T>(rows: T[]) {
  return rows.slice((page.value - 1) * size.value, page.value * size.value);
}
watch([keyword, filter, size], () => { page.value = 1; });
watch(total, count => { page.value = Math.min(page.value, Math.max(1, Math.ceil(count / size.value))); });
let active = true;
onBeforeUnmount(() => { active = false; });
async function load() {
  if (busy.value) return;
  busy.value = true;
  errorText.value = "";
  try {
    const result = await api.load();
    if (result.code !== 0) throw new Error(result.message);
    data.value = result.data;
  } catch (error) {
    data.value = undefined;
    errorText.value = getHttpErrorMessage(error, "资料和需求加载失败");
  } finally {
    busy.value = false;
  }
}
watch(() => props.version, load, { immediate: true });
function resetQuery() {
  keyword.value = "";
  filter.value = "";
  void load();
}
function upload(material?: ProjectMaterial) {
  target.value = material;
  showUpload.value = true;
}
async function download(version: MaterialVersion) {
  if (!version?.file_id) return ElMessage.warning("原件不可用");
  try {
    const result = await getFileUrl(version.file_id);
    if (result.code !== 0 || !result.data?.url) throw new Error(result.message || "无法读取原件");
    if (active) window.open(result.data.url, "_blank", "noopener,noreferrer");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "原件读取失败"));
  }
}
function leaves(items: TaskNode[]): TaskNode[] {
  return items.flatMap(t => t.children.length ? leaves(t.children) : [t]);
}
async function edit(row?: RequirementRow, version?: MaterialVersion) {
  if (busy.value) return;
  busy.value = true;
  try {
    const result = await getTaskOutline(props.projectId);
    if (result.code !== 0) throw new Error(result.message);
    options.value = leaves(result.data.items);
    editingId.value = row?.id;
    form.value = {
      title: row?.title ?? "", description: row?.description ?? "", acceptance_criteria: row?.acceptance_criteria ?? "",
      source_version_id: row?.source_version_id ?? version?.id ?? null, source_location: row?.source_location ?? "",
      milestone_id: row?.milestone_id ?? null, task_ids: row?.tasks.map(t => t.id) ?? [],
      is_shared: row?.is_shared ?? false, updated_at: row?.updated_at,
    };
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "关联任务加载失败"));
  } finally {
    busy.value = false;
  }
}
async function save() {
  if (busy.value || !form.value) return;
  if (!form.value.title.trim()) return ElMessage.warning("请填写需求标题");
  busy.value = true;
  try {
    const input = form.value;
    const result = await api.save({ ...input, source_version_id: input.source_version_id || null,
      source_location: input.source_version_id ? input.source_location : null, milestone_id: input.milestone_id || null,
    }, editingId.value);
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success(result.data.requirement_no + " 已保存");
    form.value = undefined;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "需求保存失败"));
    return;
  } finally {
    busy.value = false;
  }
  await load();
}
async function remove(row: RequirementRow) {
  if (busy.value) return;
  try {
    await ElMessageBox.confirm("删除 " + row.requirement_no + " 并解除任务关联？资料和任务将保留。", "删除需求");
  } catch { return; }
  busy.value = true;
  try {
    const result = await api.remove(row);
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success("需求已删除");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "删除失败"));
    return;
  } finally { busy.value = false; }
  await load();
}
async function detail(id: string) {
  if (busy.value) return;
  busy.value = true;
  try {
    const result = await getProjectTask(props.projectId, id);
    if (result.code !== 0) throw new Error(result.message);
    if (active) emit("detail", result.data);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "任务加载失败"));
  } finally { busy.value = false; }
}
const tableHeader = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)",
};
function material(row: unknown) {
  return row as ProjectMaterial;
}
function requirement(row: unknown) {
  return row as RequirementRow;
}
function latest(row: unknown) {
  return material(row).versions[0];
}
function doneCount(row: unknown) {
  return requirement(row).tasks.filter((task) => task.status_code === "done").length;
}
function openLatest(row: unknown) {
  const version = latest(row);
  if (version) void download(version);
}
defineExpose({ canLeave: () => !showUpload.value && !form.value });
</script>

<template>
  <section v-loading="busy" class="list-page">
    <el-form :inline="true" class="list-filters" @submit.prevent="load">
      <el-form-item label="关键词：">
        <el-input v-model="keyword" clearable :placeholder="materialsView ? '搜索资料标题、文件名' : '搜索编号、需求、来源、关联任务'" />
      </el-form-item>
      <el-form-item :label="materialsView ? '分类：' : '需求：'">
        <el-select v-model="filter" clearable :placeholder="materialsView ? '全部分类' : '全部需求'">
          <template v-if="materialsView">
            <el-option v-for="kind in data?.kinds" :key="kind.value" v-bind="kind" />
          </template>
          <template v-else>
            <el-option value="missing" label="未关联任务" />
            <el-option value="criteria" label="缺少验收标准" />
            <el-option value="milestone" label="未安排验收节点" />
            <el-option value="changed" label="来源有新版" />
          </template>
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button data-list-query="search" type="primary" :icon="useRenderIcon('ri/search-line')" :loading="busy" @click="load">搜索</el-button>
        <el-button data-list-query="reset" :icon="useRenderIcon('ri/refresh-line')" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>
    <div v-if="data?.can_manage" class="list-card-toolbar list-card-toolbar-compact">
      <div class="list-card-actions">
        <ActionButton v-if="materialsView" intent="upload" @click="upload()">上传资料</ActionButton>
        <ActionButton v-else intent="create" @click="edit()">新增需求</ActionButton>
      </div>
    </div>
    <el-alert v-if="errorText" type="error" :title="errorText" :closable="false" />
    <el-table
      v-else-if="materialsView"
      :data="slice(materials)"
      row-key="id"
      :empty-text="busy ? '加载中' : '暂无可见资料'"
      :header-cell-style="tableHeader"
    >
      <el-table-column type="expand">
        <template #default="{ row }">
          <div v-for="v in row.versions" :key="v.id" class="version">
            <div class="file-info">
              <strong>V{{ v.version_no }} · {{ v.file_name || "原件不可用" }}</strong>
              <small>{{ new Date(v.created_at).toLocaleString("zh-CN") }} · {{ Math.ceil((v.file_size || 0) / 1024) }} KB</small>
              <p v-if="v.change_note">{{ v.change_note }}</p>
              <details v-if="citations.has(v.id)">
                <summary>引用此版本的需求（{{ citations.get(v.id).length }}）</summary>
                <p v-for="r in citations.get(v.id)" :key="r.id">
                  {{ r.requirement_no }} · {{ r.title }} {{ r.source_location ? " · " + r.source_location : "" }}
                  <el-button v-if="data?.can_manage" link type="primary" @click="edit(r)">复核</el-button>
                </p>
              </details>
            </div>
            <el-button v-if="data?.can_manage" link type="primary" @click="edit(undefined, v)">登记需求</el-button>
            <ActionButton intent="download" :disabled="!v.file_id" @click="download(v)">打开原件</ActionButton>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="分类" width="120">
        <template #default="{ row }">{{ kinds.get(row.kind_code) || row.kind_code }}</template>
      </el-table-column>
      <el-table-column label="资料" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">{{ row.title }}</template>
      </el-table-column>
      <el-table-column label="最新文件" min-width="180" show-overflow-tooltip>
        <template #default="{ row }">{{ latest(row)?.file_name || "原件不可用" }}</template>
      </el-table-column>
      <el-table-column label="版本" width="80">
        <template #default="{ row }">{{ latest(row) ? "V" + latest(row).version_no : "—" }}</template>
      </el-table-column>
      <el-table-column label="可见范围" width="120">
        <template #default="{ row }">{{ row.kind_code === "contract" ? "合同受限" : row.is_shared ? "成员可见" : "仅管理人员" }}</template>
      </el-table-column>
      <el-table-column label="操作" width="220" fixed="right" align="center">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="!latest(row)?.file_id" @click="openLatest(row)">打开原件</el-button>
          <el-button v-if="data?.can_manage" link type="primary" @click="upload(material(row))">上传新版</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-table
      v-else
      :data="slice(requirements)"
      row-key="id"
      :empty-text="busy ? '加载中' : '暂无匹配需求'"
      :header-cell-style="tableHeader"
    >
      <el-table-column type="expand">
        <template #default="{ row }">
          <p v-if="row.description">{{ row.description }}</p>
          <div class="meta">
            <small>来源</small>
            <span v-if="row.source_restricted">受限资料</span>
            <template v-else-if="source.has(row.source_version_id)">
              <el-button link type="primary" @click="download(source.get(row.source_version_id))">
                {{ source.get(row.source_version_id).label }}
              </el-button>
              <span>{{ row.source_location }}</span>
              <el-tag v-if="source.get(row.source_version_id).old" type="warning">来源有新版，请复核</el-tag>
            </template>
            <span v-else>手工录入</span>
          </div>
          <div v-if="row.tasks.length" class="meta">
            <small>关联任务</small>
            <el-button v-for="t in row.tasks" :key="t.id" link type="primary" @click="detail(t.id)">
              {{ t.status_code === "done" ? "✓ " : "" }}{{ t.task_name }}
            </el-button>
          </div>
          <div class="meta">
            <small>验收标准</small>
            <p v-if="row.acceptance_criteria">{{ row.acceptance_criteria }}</p>
            <el-tag v-else type="warning">待补充</el-tag>
          </div>
        </template>
      </el-table-column>
      <el-table-column prop="requirement_no" label="需求编号" min-width="140" />
      <el-table-column prop="title" label="需求" min-width="180" show-overflow-tooltip />
      <el-table-column label="来源" min-width="160" show-overflow-tooltip>
        <template #default="{ row }">
          <span v-if="row.source_restricted">受限资料</span>
          <span v-else-if="source.has(row.source_version_id)">{{ source.get(row.source_version_id).label }}</span>
          <span v-else>手工录入</span>
        </template>
      </el-table-column>
      <el-table-column label="任务" width="120">
        <template #default="{ row }">
          <el-tag v-if="!row.tasks.length" type="warning">未安排</el-tag>
          <span v-else>{{ doneCount(row) }} / {{ row.tasks.length }}</span>
        </template>
      </el-table-column>
      <el-table-column label="验收节点" min-width="140" show-overflow-tooltip>
        <template #default="{ row }">
          <el-button v-if="marks.has(row.milestone_id)" link type="primary" @click="emit('view', 'milestones')">
            {{ marks.get(row.milestone_id).title }}
          </el-button>
          <span v-else>未安排</span>
        </template>
      </el-table-column>
      <el-table-column label="可见范围" width="110">
        <template #default="{ row }">{{ row.is_shared ? "成员可见" : "仅管理人员" }}</template>
      </el-table-column>
      <el-table-column v-if="data?.can_manage" label="操作" width="240" fixed="right" align="center">
        <template #default="{ row }">
          <template v-if="!row.source_restricted">
            <el-button link type="primary" :disabled="busy || row.tasks.length >= 500" @click="emit('createTask', requirement(row))">新建任务</el-button>
            <el-button link type="primary" @click="edit(requirement(row))">编辑</el-button>
            <el-button link type="danger" @click="remove(requirement(row))">删除</el-button>
          </template>
        </template>
      </el-table-column>
    </el-table>
    <ListPagination
      v-if="!errorText"
      :current-page="page"
      :page-size="size"
      :total="total"
      @update:current-page="page = $event"
      @update:page-size="size = $event"
    />
    <MaterialUpload v-if="showUpload" :project-id="projectId" :material="target" :kinds="data.kinds"
      @close="showUpload = false" @saved="showUpload = false; load()" />
    <el-dialog :model-value="!!form" :title="editingId ? '编辑需求' : '新增需求'" width="min(720px, 96vw)"
      :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy" @close="form = undefined">
      <el-form v-if="form" label-width="96px" :disabled="busy">
        <el-form-item label="需求标题" required><el-input v-model="form.title" maxlength="200" /></el-form-item>
        <el-form-item label="需求说明"><el-input v-model="form.description" type="textarea" :rows="3" maxlength="5000" /></el-form-item>
        <el-form-item label="来源版本">
          <el-select v-model="form.source_version_id" clearable filterable placeholder="手工录入" @change="form.source_location = ''">
            <el-option v-for="v in versions" :key="v.id" :value="v.id" :label="v.label + (v.old ? '（历史）' : '')" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="form.source_version_id" label="来源位置">
          <el-input v-model="form.source_location" maxlength="200" placeholder="例如第 8 页 §3.2，或功能清单第 12–18 行" />
        </el-form-item>
        <el-form-item label="关联任务">
          <el-select v-model="form.task_ids" multiple filterable placeholder="选择最末级任务" :multiple-limit="500">
            <el-option v-for="t in options" :key="t.id" :value="t.id" :label="t.number + ' ' + t.task_name" />
          </el-select>
        </el-form-item>
        <el-form-item label="验收节点">
          <el-select v-model="form.milestone_id" clearable placeholder="选择项目里程碑">
            <el-option v-for="m in data.milestones" :key="m.id" :value="m.id" :label="m.title" />
          </el-select>
        </el-form-item>
        <el-form-item label="验收标准"><el-input v-model="form.acceptance_criteria" type="textarea" :rows="3" maxlength="2000" /></el-form-item>
        <el-form-item label="可见范围">
          <el-checkbox v-model="form.is_shared">向项目成员公开需求正文和验收标准</el-checkbox>
          <small>原件权限独立。共享前请检查正文是否含有合同金额、个人信息等敏感内容。</small>
        </el-form-item>
        <div class="erp-form-actions">
          <el-button @click="form = undefined">取消</el-button>
          <el-button type="primary" :loading="busy" @click="save">保存需求</el-button>
        </div>
      </el-form>
    </el-dialog>
  </section>
</template>

<style scoped>
.meta, .version { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.version > div { margin-right: auto; }
.version, .meta { margin-top: 12px; font-size: 14px; }
.version { padding: 8px 0; border-top: 1px solid var(--el-border-color-lighter); }
.version small { display: block; margin-top: 4px; }
.file-info { min-width: min(260px, 100%); flex: 1; }
summary { margin-top: 8px; color: var(--el-color-primary); cursor: pointer; }
small { color: var(--el-text-color-secondary); font-size: 13px; }
.meta small { width: 62px; }
.meta :deep(.el-button span) { white-space: normal; overflow-wrap: anywhere; text-align: left; }
.meta :deep(.el-button) { max-width: 100%; height: auto; margin: 0; }
p { margin: 10px 0 0; white-space: pre-wrap; line-height: 1.65; font-size: 14px; }
.meta p { margin: 0; flex: 1; }
:deep(.el-table) { width: 100%; }
:deep(.erp-list-pagination) {
  padding: 16px 0 0;
  border-top: 1px solid var(--el-border-color-lighter);
}
</style>
