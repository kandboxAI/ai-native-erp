<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  listConnections,
  getConnectionSetup,
  configureWeKnora,
  testConnection,
  previewConnectionModels,
  applyConnectionDefaults,
  deleteConnection,
  type Connection,
  type ConnectionSetupOptions,
  type ConnectionModelOptions,
} from "@plugins/knowledge/web/src/api/knowledge";
import { getOrganizationTree } from "@/api/system";
import type { OrganizationTreeNode } from "@/api/organizationStructure";
import { formatDateTime } from "@/utils/datetime";
import { getHttpErrorMessage } from "@/utils/http";

defineOptions({ name: "KnowledgeConnections" });
const rows = ref<Connection[]>([]);
const setup = ref<ConnectionSetupOptions>({
  encryption_ready: false,
  schema_ready: false,
  allowed_origins: [],
});
const organizations = ref<OrganizationTreeNode[]>([]);
const organizationOptions = computed(() => {
  const flatten = (nodes: OrganizationTreeNode[]): OrganizationTreeNode[] =>
    nodes.flatMap((node) => [node, ...flatten(node.children || [])]);
  return flatten(organizations.value);
});
const loading = ref(false);
const saving = ref(false);
const syncingBases = ref(false);
const testingId = ref("");
const dialog = ref(false);
const editingId = ref<string>();
const initialQuestionGen = ref({ enabled: true, count: 3 });
const defaultModelFields = [
  { field: "weknora_embedding_model_no", options: "embedding_models", label: "向量" },
  { field: "weknora_summary_model_no", options: "summary_models", label: "摘要" },
  { field: "weknora_vision_model_no", options: "vision_models", label: "视觉" },
] as const;
const modelOptions = ref<ConnectionModelOptions>();
const modelsLoading = ref(false);
let modelRequestId = 0;
const savedModelLabel = computed(() =>
  modelsLoading.value
    ? "正在读取已保存模型…"
    : modelOptions.value
      ? "已保存模型（当前连接不可用）"
      : "当前选中的模型（请刷新模型列表）",
);
const form = reactive({
  org_id: null as string | null,
  connection_name: "",
  base_url: "",
  api_key: "",
  weknora_tenant_no: null as string | null,
  weknora_rerank_model_no: null as string | null,
  weknora_vision_model_no: null as string | null,
  weknora_embedding_model_no: null as string | null,
  weknora_summary_model_no: null as string | null,
  is_question_generation_enabled: true,
  question_generation_count: 3,
  is_active: true,
});
const questionGenChanged = computed(
  () =>
    form.is_question_generation_enabled !== initialQuestionGen.value.enabled ||
    (form.is_question_generation_enabled &&
      form.question_generation_count !== initialQuestionGen.value.count),
);
const connectionAccess = computed(() => ({
  org_id: form.org_id,
  base_url: form.base_url,
  api_key: form.api_key.trim() || null,
  weknora_tenant_no: form.weknora_tenant_no?.trim() || null,
}));
const canLoadModels = computed(() =>
  Boolean(connectionAccess.value.base_url && (editingId.value || connectionAccess.value.api_key)),
);
function resetModelOptions() {
  modelRequestId++;
  modelOptions.value = undefined;
  modelsLoading.value = false;
}
// 连接信息发生变化时清除旧选项，丢弃尚未返回的结果。
watch(connectionAccess, resetModelOptions, { flush: "sync" });

async function load() {
  loading.value = true;
  try {
    const [connections, options] = await Promise.all([
      listConnections(),
      getConnectionSetup(),
    ]);
    rows.value = connections.data;
    setup.value = options.data;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "读取连接失败"));
  } finally {
    loading.value = false;
  }
}
function edit(row?: Connection) {
  resetModelOptions();
  editingId.value = row?.id;
  const initialEnabled = row?.is_question_generation_enabled ?? true;
  const initialCount = row?.question_generation_count ?? 3;
  initialQuestionGen.value = { enabled: initialEnabled, count: initialCount };
  Object.assign(form, {
    org_id: row?.org_id ?? null,
    connection_name: row?.connection_name ?? "知识库服务",
    base_url:
      row?.base_url ??
      (setup.value.allowed_origins.length === 1
        ? setup.value.allowed_origins[0]
        : ""),
    api_key: "",
    weknora_tenant_no: row?.weknora_tenant_no ?? null,
    weknora_rerank_model_no: row?.weknora_rerank_model_no ?? null,
    weknora_vision_model_no: row?.weknora_vision_model_no ?? null,
    weknora_embedding_model_no: row?.weknora_embedding_model_no ?? null,
    weknora_summary_model_no: row?.weknora_summary_model_no ?? null,
    is_question_generation_enabled: initialEnabled,
    question_generation_count: initialCount,
    is_active: row?.is_active ?? true,
  });
  dialog.value = true;
  if (row) void loadModels();
}
watch(dialog, (visible) => {
  if (!visible) resetModelOptions();
});
function formatSyncSummary(
  data: Awaited<ReturnType<typeof applyConnectionDefaults>>["data"],
  prefix?: string,
) {
  const parts = prefix ? [prefix] : [];
  parts.push(`检测 ${data.total} 个已有知识库`, `更新 ${data.updated} 个`);
  if (data.synced_descriptions)
    parts.push(`同步描述 ${data.synced_descriptions} 个`);
  if (data.skipped) parts.push(`跳过 ${data.skipped} 个（缺少向量/摘要模型）`);
  if (data.errors.length) parts.push(`失败 ${data.errors.length} 个`);
  return parts.join("，");
}
async function syncExistingBasesNow() {
  if (!editingId.value) return;
  if (questionGenChanged.value) {
    ElMessage.info(
      "AI 问题生成设置已修改，请直接点击“测试并保存”，保存时将自动同步已有知识库",
    );
    return;
  }
  const modeText = form.is_question_generation_enabled
    ? `开启（每段 ${form.question_generation_count} 条）`
    : "关闭";
  try {
    await ElMessageBox.confirm(
      `将按当前已保存的 AI 问题生成配置（${modeText}）检测并同步本连接下所有已启用知识库，同时刷新知识库描述（不会改动向量模型）。是否继续？`,
      "同步已有知识库",
      { type: "info" },
    );
  } catch {
    return;
  }
  syncingBases.value = true;
  try {
    const { data } = await applyConnectionDefaults(editingId.value);
    if (data.total === 0) {
      ElMessage.info("当前连接下暂无已启用的知识库");
    } else if (
      data.updated > 0 ||
      data.synced_descriptions > 0 ||
      data.skipped > 0 ||
      data.errors.length > 0
    ) {
      ElMessage[data.errors.length ? "warning" : "success"](
        formatSyncSummary(data),
      );
    } else {
      ElMessage.success(`已有 ${data.total} 个知识库均已对齐，无需更新`);
    }
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "同步已有知识库失败"));
  } finally {
    syncingBases.value = false;
  }
}
async function save() {
  if (
    !form.connection_name ||
    !form.base_url ||
    (!editingId.value && !form.api_key.trim())
  )
    return ElMessage.warning("请填写连接名称、服务地址和访问密钥");
  const shouldSyncBases =
    Boolean(editingId.value) && form.is_active && questionGenChanged.value;
  saving.value = true;
  try {
    await configureWeKnora(
      {
        ...connectionAccess.value,
        connection_name: form.connection_name,
        is_active: form.is_active,
        weknora_rerank_model_no: form.weknora_rerank_model_no || null,
        weknora_vision_model_no: form.weknora_vision_model_no || null,
        weknora_embedding_model_no: form.weknora_embedding_model_no || null,
        weknora_summary_model_no: form.weknora_summary_model_no || null,
        is_question_generation_enabled: form.is_question_generation_enabled,
        question_generation_count: form.question_generation_count,
      },
      editingId.value,
    );
    form.api_key = "";
    if (shouldSyncBases && editingId.value) {
      try {
        const { data } = await applyConnectionDefaults(editingId.value);
        if (data.total === 0) {
          ElMessage.success("连接测试成功，配置已保存");
        } else if (
          data.updated > 0 ||
          data.synced_descriptions > 0 ||
          data.skipped > 0 ||
          data.errors.length > 0
        ) {
          ElMessage[data.errors.length ? "warning" : "success"](
            formatSyncSummary(data, "连接配置已保存"),
          );
        } else {
          ElMessage.success(
            `连接测试成功，配置已保存（已有 ${data.total} 个知识库均已对齐）`,
          );
        }
      } catch (syncError) {
        ElMessage.warning(
          `连接配置已保存，但同步已有知识库失败：${getHttpErrorMessage(syncError, "请稍后重试")}`,
        );
      }
    } else {
      ElMessage.success("连接测试成功，配置已保存");
    }
    dialog.value = false;
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "保存失败"));
  } finally {
    saving.value = false;
  }
}
async function inspect(row: Connection) {
  testingId.value = row.id;
  try {
    const { data } = await testConnection(row.id);
    ElMessage.success(
      `连接正常，可访问 ${data.knowledge_bases.length} 个知识库`,
    );
  } catch (error) {
    ElMessage.error(
      getHttpErrorMessage(error, "连接失败，请检查服务地址和访问密钥"),
    );
  } finally {
    testingId.value = "";
  }
}
async function loadModels() {
  if (!canLoadModels.value) return;
  resetModelOptions();
  const requestId = modelRequestId;
  const isCurrent = () => dialog.value && requestId === modelRequestId;
  modelsLoading.value = true;
  try {
    const result = await previewConnectionModels(connectionAccess.value, editingId.value);
    if (!isCurrent()) return;
    modelOptions.value = result.data;
  } catch (error) {
    if (isCurrent())
      ElMessage.error(getHttpErrorMessage(error, "读取连接模型失败"));
  } finally {
    if (isCurrent()) modelsLoading.value = false;
  }
}
async function remove(row: Connection) {
  try {
    await ElMessageBox.confirm(
      `删除“${row.connection_name}”后，其文档将无法读取。`,
      "删除连接",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      },
    );
  } catch {
    return;
  }
  loading.value = true;
  try {
    await deleteConnection(row.id);
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "删除失败"));
  } finally {
    loading.value = false;
  }
}
onMounted(async () => {
  await load();
  // 没有组织目录权限时沿用当前登录组织，服务端仍独立校验组织范围。
  try {
    organizations.value = (await getOrganizationTree()).data;
  } catch {
    organizations.value = [];
  }
});
</script>

<template>
  <ReListPresentation>
  <div class="main list-page list-presentation-container">
    <ReListHeading />
    <section class="list-section">
      <el-alert
        v-if="!setup.schema_ready && !loading"
        title="知识库尚未就绪，请联系管理员在应用管理中完成升级。"
        type="info"
        :closable="false"
        class="mb-4"
      />
      <el-alert
        v-else-if="!setup.encryption_ready && !loading"
        title="知识库暂时无法配置，请联系管理员完成服务安全设置。"
        type="info"
        :closable="false"
        class="mb-4"
      />
      <el-alert
        v-else-if="!setup.allowed_origins.length && !loading"
        title="暂无可用的服务地址，请联系管理员完成设置后刷新。"
        type="info"
        :closable="false"
        class="mb-4"
      />
      <el-empty
        v-else-if="!rows.length && !loading"
        description="尚未配置知识库服务，点击“添加配置”开始。"
      />
      <ReListTable
        :list-heading="false"
        list-key="connections-0"
        list-local
        :list-refresh="load"
        v-loading="loading"
        :data="rows"
        row-key="id"
      >
        <el-table-column
          prop="connection_name"
          label="连接名称"
          min-width="150"
        />
        <el-table-column
          prop="base_url"
          label="服务地址"
          min-width="230"
          show-overflow-tooltip
        />
        <el-table-column
          prop="weknora_rerank_model_no"
          label="搜索优化"
          min-width="120"
          ><template #default="{ row }">{{
            row.weknora_rerank_model_no ? "已指定模型" : "关闭"
          }}</template></el-table-column
        >
        <el-table-column label="AI 问题生成" width="120"
          ><template #default="{ row }">{{
            row.is_question_generation_enabled === false
              ? "关闭"
              : `开启（${row.question_generation_count ?? 3}条）`
          }}</template></el-table-column
        >
        <el-table-column prop="is_active" label="状态" width="90"
          ><template #default="{ row }">{{
            row.is_active ? "启用" : "停用"
          }}</template></el-table-column
        >
        <el-table-column prop="updated_at" label="更新时间" min-width="170">
          <template #default="{ row }">{{
            formatDateTime(row.updated_at, "—")
          }}</template>
        </el-table-column>
        <el-table-column label="操作" width="220"
          ><template #default="{ row }"
            ><el-button
              data-action="primary" link
              type="primary"
              :loading="testingId === row.id"
              :disabled="loading || (!!testingId && testingId !== row.id)"
              @click="inspect(row as Connection)"
              >测试连接</el-button
            ><el-button
              data-list-action="edit"
              link
              type="primary"
              @click="edit(row as Connection)"
              >编辑</el-button
            ><el-button
              data-list-action="delete"
              link
              type="danger"
              @click="remove(row as Connection)"
              >删除</el-button
            ></template
          ></el-table-column
        >


        <template #list-actions
          ><el-button
            data-action="edit"
            type="primary"
            :disabled="
              loading ||
              !setup.encryption_ready ||
              !setup.schema_ready ||
              !setup.allowed_origins.length
            "
            @click="edit()"
            >添加配置</el-button
          ></template
        >
      </ReListTable>
    </section>
    <el-dialog
      v-model="dialog"
      :title="editingId ? '编辑知识库配置' : '添加知识库配置'"
      width="580px"
      destroy-on-close
      :close-on-click-modal="false"
      @closed="form.api_key = ''"
    >
      <el-form :model="form" label-width="110px" @submit.prevent="save">
        <el-form-item label="连接名称" required
          ><el-input v-model="form.connection_name" maxlength="128"
        /></el-form-item>
        <el-form-item v-if="organizations.length" label="所属组织"
          ><el-select
            v-model="form.org_id"
            filterable
            clearable
            :disabled="!!editingId"
            placeholder="默认当前登录组织"
            class="w-full"
          >
            <el-option
              v-for="org in organizationOptions"
              :key="org.id"
              :label="org.org_name"
              :value="org.id"
            /> </el-select
        ></el-form-item>
        <el-form-item label="服务地址" required>
          <el-select
            v-model="form.base_url"
            filterable
            class="w-full"
            placeholder="请选择服务地址"
          >
            <el-option
              v-for="origin in setup.allowed_origins"
              :key="origin"
              :label="origin"
              :value="origin"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="访问密钥" :required="!editingId">
          <el-input
            v-model="form.api_key"
            type="password"
            show-password
            autocomplete="new-password"
            maxlength="4096"
            :placeholder="
              editingId
                ? '留空保留现有密钥；更换地址或空间时需重新填写'
                : '请输入管理员提供的访问密钥'
            "
          />
        </el-form-item>
        <p v-if="editingId" class="mb-4">
          更换访问密钥后，请重新同步关联知识库的文档目录以恢复访问。
        </p>
        <el-collapse>
          <el-collapse-item title="高级设置" name="advanced">
            <el-form-item label="外部空间"
              ><el-input
                v-model="form.weknora_tenant_no"
                placeholder="可选，留空使用默认空间"
                maxlength="64"
            /></el-form-item>
            <el-form-item label="模型列表">
              <el-button
                data-action="neutral"
                :loading="modelsLoading"
                :disabled="!canLoadModels || saving"
                @click="loadModels"
              >刷新全部模型</el-button>
            </el-form-item>
            <el-form-item label="搜索排序模型"
              ><el-select
                v-model="form.weknora_rerank_model_no"
                clearable
                filterable
                :loading="modelsLoading"
                class="w-full"
                placeholder="可选，用于优化搜索结果排序"
                ><el-option
                  v-if="
                    form.weknora_rerank_model_no &&
                    !modelOptions?.rerank_models.some(
                      (item) =>
                        item.external_no === form.weknora_rerank_model_no,
                    )
                  "
                  :value="form.weknora_rerank_model_no"
                  :label="savedModelLabel"
                  disabled /><el-option
                  v-for="item in modelOptions?.rerank_models"
                  :key="item.external_no"
                  :value="item.external_no"
                  :label="item.name || item.external_no" /></el-select
              ></el-form-item
            >
            <el-form-item v-for="item in defaultModelFields" :key="item.field" :label="`默认${item.label}模型`">
              <el-select v-model="form[item.field]" clearable filterable
                :loading="modelsLoading" class="w-full"
                :placeholder="`选择 WeKnora 的${item.label}模型`"
                :no-data-text="`当前 WeKnora 连接暂无${item.label}模型`">
                <el-option v-if="form[item.field] && !modelOptions?.[item.options].some(model => model.external_no === form[item.field])"
                  :value="form[item.field]" :label="savedModelLabel" disabled />
                <el-option v-for="model in modelOptions?.[item.options]" :key="model.external_no"
                  :value="model.external_no" :label="model.display_name || model.name" />
              </el-select>
            </el-form-item>
            <el-form-item label="AI 问题生成">
              <div class="question-generation-field">
                <div class="question-generation-row">
                  <el-switch v-model="form.is_question_generation_enabled" />
                  <template v-if="form.is_question_generation_enabled">
                    <span class="question-generation-text">每段生成</span>
                    <el-input-number
                      v-model="form.question_generation_count"
                      :min="1"
                      :max="10"
                      :step="1"
                      size="small"
                      controls-position="right"
                      class="question-generation-count"
                    />
                    <span class="question-generation-text">条</span>
                  </template>
                  <el-button
                    v-if="editingId"
                    data-action="primary"
                    link
                    type="primary"
                    class="question-generation-sync"
                    :loading="syncingBases"
                    :disabled="saving || !form.is_active"
                    @click="syncExistingBasesNow"
                    >同步已有库</el-button
                  >
                </div>
                <div v-if="editingId" class="question-generation-hint">
                  修改此项并保存时会自动同步已有知识库；历史库也可点右侧“同步已有库”补齐
                </div>
              </div>
            </el-form-item>
            <el-form-item label="启用"
              ><el-switch v-model="form.is_active"
            /></el-form-item>
          </el-collapse-item>
        </el-collapse>
      </el-form>
      <template #footer
        ><el-button
          data-action="neutral"
          :disabled="saving || syncingBases"
          @click="dialog = false"
          >取消</el-button
        ><el-button
          data-action="primary"
          type="primary"
          :loading="saving"
          :disabled="syncingBases"
          @click="save"
          >测试并保存</el-button
        ></template
      >
    </el-dialog>
  </div>

  </ReListPresentation>
</template>

<style scoped>
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.question-generation-field {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
}
.question-generation-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 32px;
  width: 100%;
}
.question-generation-sync {
  margin-left: auto;
}
.question-generation-text {
  font-size: 13px;
  color: var(--el-text-color-regular);
}
.question-generation-count {
  width: 88px;
}
.question-generation-hint {
  font-size: 12px;
  line-height: 1.4;
  color: var(--el-text-color-secondary);
}
</style>
