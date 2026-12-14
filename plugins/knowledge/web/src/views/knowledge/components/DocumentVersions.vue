<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  prepareBusinessVersion,
  restoreDocumentVersion,
  getKnowledgeReviewRequirements,
  discardDocumentVersion,
  withdrawVersionApproval,
  listDocumentVersions,
  getDocumentReadAccess,
  publishDocumentVersion,
  reconcileDocumentVersion,
  setVersionOverwriteRemote,
  submitDocumentVersion,
  type Document,
  type DocumentVersion,
  type DocumentReadAccess,
  type Base,
} from "@plugins/knowledge/web/src/api/knowledge";
import { getFileUrl } from "@/api/systemFile";
import { hasPerms } from "@/utils/auth";
import { formatTime } from "@/utils/datetime";
import { getHttpErrorMessage } from "@/utils/http";
import WorkflowStarterSelector from "@/components/WorkflowStarterSelector/index.vue";
import MarkdownPreview from "@/components/MarkdownPreview/index.vue";
import MarkdownComparison from "@/components/MarkdownComparison/index.vue";
import ReadAuthorization from "./ReadAuthorization.vue";
import { describeReadAccess } from "../readAccess";

const emit = defineEmits<{ changed: []; sync: [baseId: string] }>();
const router = useRouter();
const visible = ref(false);
const busy = ref(false);
const hasLoaded = ref(false);
const loadError = ref("");
const document = ref<Document>();
const base = ref<Base>();
const canManage = computed(
  () => base.value?.can_manage && hasPerms("knowledge:authorization:manage"),
);
const readAccess = ref<DocumentReadAccess>();
const requiresReview = computed(() => readAccess.value?.requires_review !== false);
const readAuthorization = ref<InstanceType<typeof ReadAuthorization>>();
const versions = ref<DocumentVersion[]>([]);
const selected = ref("");
const selector = ref<InstanceType<typeof WorkflowStarterSelector>>();
const reviewRequirements =
  ref<import("@/api/workflowRuntime").WorkflowStartRequirements>();
const current = computed(() =>
  versions.value.find((row) => row.id === selected.value),
);
const restoredFromLabel = computed(() => {
  const id = current.value?.restored_from_version_id;
  const source = versions.value.find((row) => row.id === id);
  return source ? `v${source.version_no}` : id;
});
const published = computed(() =>
  versions.value.find((row) => row.status_code === "published"),
);
// 历史版本作基准，新增和删除始终表示较新版本相对旧版的变化。
const isHistoricalSelection = computed(
  () => !!published.value && current.value?.version_no < published.value.version_no,
);
const draftVersion = computed(() =>
  versions.value.find((row) => row.status_code === "draft"),
);
const previousContent = computed(() => {
  if (published.value) return published.value.content;
  return current.value?.version_no === 1 ? "" : null;
});
const stateLabels: Record<string, string> = {
  generated: "业务生成归档",
  draft: "草稿",
  review: "审核中",
  approved: "审核通过",
  rejected: "已驳回 / 撤回",
  published: "已发布",
  superseded: "已被取代",
};
const publishLabels: Record<string, string> = {
  idle: "待审核 / 待自动发布",
  queued: "等待发布",
  creating: "提交引擎中",
  indexing: "等待解析",
  complete: "发布完成",
  failed: "发布失败",
  uncertain: "结果待核对",
};

async function refresh() {
  loadError.value = "";
  try {
    const [history, audience] = await Promise.all([
      listDocumentVersions(document.value.id),
      getDocumentReadAccess(document.value.id),
    ]);
    versions.value = history.data;
    readAccess.value = audience.data;
    document.value.is_base_permissions_inherited =
      audience.data.is_base_permissions_inherited;
    hasLoaded.value = true;
  } catch (error) {
    loadError.value = getHttpErrorMessage(error, "读取版本失败，请重试");
    throw error;
  }
  if (!versions.value.some((row) => row.id === selected.value))
    selected.value = versions.value[0]?.id || "";
}
async function action(work: () => Promise<void>) {
  busy.value = true;
  try {
    await work();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "版本操作失败"));
  } finally {
    busy.value = false;
  }
}
async function open(row: Document, knowledgeBase?: Base, versionId?: string) {
  document.value = { ...row };
  base.value = knowledgeBase ? { ...knowledgeBase } : undefined;
  readAccess.value = undefined;
  selected.value = "";
  versions.value = [];
  hasLoaded.value = false;
  loadError.value = "";
  visible.value = true;
  await action(refresh);
  if (versionId && versions.value.some((row) => row.id === versionId))
    selected.value = versionId;
}
async function restore(row: DocumentVersion) {
  let reason: string;
  const isFile = row.source_kind_key === "file";
  try {
    const result = await ElMessageBox.prompt(
      isFile
        ? `以 v${row.version_no} 原件（${row.document_name}）建立新草稿，保留当前授权；${requiresReview.value ? "审核通过后" : "确认发布后"}才更新生效内容。`
        : `以 v${row.version_no} 正文建立新草稿，保留当前授权；${requiresReview.value ? "审核通过后" : "确认发布后"}才更新生效内容。`,
      isFile ? "恢复历史文件" : "恢复历史正文",
      {
        inputPlaceholder: "请填写恢复原因",
        inputValidator: (value) => !!value?.trim() || "请填写恢复原因",
        confirmButtonText: "建立恢复草稿",
      },
    );
    reason = result.value.trim();
  } catch {
    return;
  }
  await action(async () => {
    const result = await restoreDocumentVersion(row, document.value, reason);
    await refresh();
    selected.value = result.data.version_id;
    emit("changed");
    ElMessage.success(
      isFile
        ? `恢复草稿已创建，请核对原件后${requiresReview.value ? "提交审核" : "确认发布"}`
        : `恢复草稿已创建，请核对差异后${requiresReview.value ? "提交审核" : "确认发布"}`,
    );
  });
}
async function prepareBusiness(row: DocumentVersion) {
  await action(async () => {
    await prepareBusinessVersion(row.id);
    await refresh();
    emit("changed");
    ElMessage.success("版本已准备送审；业务生成版本沿用原编号和正文");
  });
}
async function submitDraft() {
  // 始终提交当前草稿，避免选中历史版本时误提其他版本。
  const draft = draftVersion.value;
  if (busy.value || loadError.value || !draft) return;
  selected.value = draft.id;
  await action(() => submit(draft));
}
function syncDirectory() {
  visible.value = false;
  emit("sync", document.value.knowledge_base_id);
}
async function submit(row: DocumentVersion) {
  // 确认前重新取范围；服务端提交时还会再次校验，防止页面旧状态绕过。
  readAccess.value = (await getDocumentReadAccess(document.value.id)).data;
  if (!readAccess.value.has_read_grants) {
    ElMessage.warning("请先配置有效读取对象，再确认提交");
    return;
  }
  let choices: Record<string, string[]> = {};
  if (requiresReview.value) {
    reviewRequirements.value = (
      await getKnowledgeReviewRequirements(document.value.id)
    ).data;
    choices = await selector.value.collect(row.org_id);
    if (choices === null) return;
  }
  const forceOverwriteRemote = Boolean(
    row.can_manage_publication &&
      row.source_kind_key === "manual" &&
      document.value?.has_external_changes,
  );
  try {
    await ElMessageBox.confirm(
      `读取许可对象：${describeReadAccess(readAccess.value)}。${requiresReview.value ? "提交后冻结正文，审核通过后自动发布" : "免审批，确认后冻结正文并直接排队发布"}${forceOverwriteRemote ? "，并将强制覆盖远端外部变更" : ""}；实际读取仍受组织数据范围约束。`,
      requiresReview.value ? "提交审核" : "确认发布",
    );
  } catch {
    return;
  }
  await action(async () => {
    if (forceOverwriteRemote) {
      await setVersionOverwriteRemote(row, true);
    }
    await submitDocumentVersion(row, choices);
    ElMessage.success(requiresReview.value ? "已提交到统一审批待办" : "已加入发布队列，无需审核");
    await refresh();
    emit("changed");
  });
}
async function authorizationChanged() {
  await action(refresh);
  emit("changed");
}
async function publish(row: DocumentVersion, forceOverwriteRemote = false) {
  try {
    await ElMessageBox.confirm(
      forceOverwriteRemote
        ? "确认以当前 ERP 版本正文直接覆盖 WeKnora 远端文档？远端外部修改将被覆盖，发布完成后恢复读取。"
        : "确认重新发布此版本？在线文档更新期间会暂时无法读取，发布完成后恢复。",
      forceOverwriteRemote ? "覆盖远端发布" : "重试发布",
      {
        confirmButtonClass: forceOverwriteRemote
          ? "app-button-warning"
          : "app-button-success",
        type: forceOverwriteRemote ? "warning" : undefined,
      },
    );
  } catch {
    return;
  }
  await action(async () => {
    await publishDocumentVersion(row, forceOverwriteRemote);
    ElMessage.success(
      forceOverwriteRemote
        ? "已加入覆盖远端发布队列，稍后点击刷新查看结果"
        : "已重新加入发布队列，稍后点击刷新查看结果",
    );
    await refresh();
    emit("changed");
  });
}
async function reconcile(row: DocumentVersion) {
  let value: string | undefined;
  try {
    const documentNo = row.weknora_knowledge_no;
    if (
      row.source_kind_key === "manual" &&
      documentNo &&
      documentNo === document.value?.weknora_knowledge_no
    ) {
      value = documentNo;
      await ElMessageBox.confirm(
        "核对原文档的更新结果，不会重新写入正文。",
        "核对发布结果",
      );
    } else {
      const file = row.source_kind_key === "file";
      ({ value } = await ElMessageBox.prompt(
        file
          ? "留空时系统会到目标知识库核对原件，确认原件未写入后将重新排队发布。也可填写 WeKnora 文档编号核对已有原件。"
          : "请联系管理员确认发布结果，并填写对应的文档编号。",
        "核对发布结果",
        {
          inputValue: file ? documentNo || "" : "",
          inputPattern: file ? /^[a-zA-Z0-9_-]{0,128}$/ : /^[a-zA-Z0-9_-]{1,128}$/,
          inputErrorMessage: "请输入有效的文档编号",
        },
      ));
    }
  } catch {
    return;
  }
  await action(async () => {
    const result = await reconcileDocumentVersion(row, value || undefined);
    await refresh();
    emit("changed");
    ElMessage[
      result.data.publish_status_code === "failed" &&
      result.data.publication_error?.includes("外部变更")
        ? "warning"
        : "success"
    ](
      result.data.publish_status_code === "failed"
        ? result.data.publication_error || "尚未应用修订，可点击重试发布"
        : result.data.publish_status_code === "queued"
          ? "目标知识库未发现原件，已重新加入发布队列"
          : "已核对，等待后台解析验证",
    );
  });
}
async function original(row: DocumentVersion) {
  await action(async () => {
    const result = await getFileUrl(row.file_id);
    window.open(result.data.url, "_blank", "noopener,noreferrer");
  });
}
async function discard(row: DocumentVersion) {
  try {
    await ElMessageBox.confirm(
      "撤销本草稿后可新建修订，历史记录和原件仍保留。",
      "撤销草稿", { confirmButtonClass: "app-button-warning" }
    );
  } catch {
    return;
  }
  await action(async () => {
    await discardDocumentVersion(row);
    await refresh();
    emit("changed");
  });
}
defineExpose({ open });
async function withdraw(row: DocumentVersion) {
  let value: string;
  try {
    ({ value } = await ElMessageBox.prompt(
      "撤销后本版本仍保留，发布任务不能再切换它；请填写撤销原因。",
      "撤销未发布版本的批准",
      {
        confirmButtonClass: "app-button-warning",
        inputValidator: value => !!value?.trim() || "请输入原因"
      },
    ));
  } catch {
    return;
  }
  await action(async () => {
    await withdrawVersionApproval(row, value);
    await refresh();
    emit("changed");
  });
}
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="`${document?.document_name || ''} · 版本与发布`"
    width="min(1160px, 95vw)"
    destroy-on-close
    :close-on-click-modal="false"
  >
    <div class="version-actions">
      <el-button
        data-action="primary"
        v-if="draftVersion && !loadError"
        type="primary"
        :disabled="busy || !readAccess?.has_read_grants"
        @click="submitDraft"
        >{{ requiresReview ? "提交审核" : "确认发布" }}</el-button
      >
      <el-button data-action="primary" :disabled="busy" @click="action(refresh)">刷新版本</el-button>
      <el-button
        data-action="view"
        v-if="
          versions.some((row) => row.status_code === 'review') &&
          hasPerms('workflow_task:list')
        "
        @click="
          router.push('/system/workflow-task/index');
          visible = false;
        "
        >前往统一待办审核</el-button
      >
      <span v-if="versions.length"
        >当前生效版本：{{
          published ? `v${published.version_no}` : "尚未发布"
        }}；{{ requiresReview ? "审核通过后自动发布" : "免审批，确认后发布" }}。</span
      >
      <span v-else-if="hasLoaded && !loadError"
        >暂无版本，请先同步文档目录。</span
      >
    </div>
    <el-alert
      v-if="document?.engine_status === 'missing'"
      :title="`引擎文档已缺失。选择有完整正文或原件的已发布历史版本，点击‘以此版本恢复’，${requiresReview ? '审核通过' : '确认发布'}后会重新创建引擎文档并保留原读取授权。没有完整正文或原件的历史无法直接恢复。`"
      type="warning"
      :closable="false"
    />
    <el-alert
      v-if="loadError"
      :title="loadError"
      type="error"
      :closable="false"
    />
    <section v-if="readAccess && !loadError" class="read-access">
      <strong>读取范围</strong>
      <p>{{ describeReadAccess(readAccess) }}</p>
      <p v-if="!readAccess.has_read_grants" class="publication-error">
        草稿可以保留，请先设置读取对象再确认提交。已发布内容缺少许可时也无法查询。
      </p>
      <p>许可实时生效，实际读取还需知识读取权限和相应组织数据范围。</p>
      <el-button
        v-if="canManage"
        data-action="edit"
        :disabled="busy"
        @click="readAuthorization.open({ documents: [document] })"
        >配置本文件读取范围</el-button
      >
      <el-button
        data-action="edit"
        v-if="canManage"
        :disabled="busy"
        @click="readAuthorization.open({ base })"
        >配置整库默认读取范围</el-button
      >
    </section>
    <ReListTable
      list-key="DocumentVersions-0"
      :list-controls="false"
      :list-refresh="refresh"
      v-if="versions.length"
      v-loading="busy"
      :data="versions"
      highlight-current-row
      @current-change="(row) => (selected = row?.id || selected)"
    >
      <el-table-column prop="version_no" label="版本" width="75" />
      <el-table-column prop="document_name" label="标题" min-width="180" />
      <el-table-column prop="is_engine_baseline" label="来源" width="130"
        ><template #default="{ row }">{{
          row.is_engine_baseline ? "已同步文档" : "在线修订"
        }}</template></el-table-column
      >
      <el-table-column prop="is_engine_baseline" label="版本状态" width="130"
        ><template #default="{ row }">{{
          row.is_engine_baseline ? "无需审核" : row.status_code === "approved" && !row.reviewed_by ? "免审 / 发布中" : stateLabels[row.status_code]
        }}</template></el-table-column
      >
      <el-table-column prop="is_engine_baseline" label="发布任务" width="130"
        ><template #default="{ row }">{{
          row.is_engine_baseline
            ? row.status_code === "published"
              ? "已同步生效"
              : "已被取代"
            : publishLabels[row.publish_status_code]
        }}</template></el-table-column
      >
      <el-table-column label="操作" width="230"
        ><template #default="{ row }">
          <el-button
            data-action="warning"
            v-if="
              ((row.source_kind_key === 'manual' && row.content !== null) ||
                (row.source_kind_key === 'file' &&
                  !!row.file_id &&
                  !!row.file_hash_snapshot)) &&
              !document.owner_key &&
              !row.is_business_generated &&
              (row.status_code === 'superseded' ||
                (row.status_code === 'published' && document.engine_status === 'missing'))
            "
            link
            type="primary"
            :title="
              versions.some((v) =>
                ['draft', 'review', 'approved'].includes(v.status_code),
              )
                ? '已有待处理或发布失败的版本，请先完成发布或撤销批准后再恢复历史版本'
                : ''
            "
            :disabled="
              busy ||
              versions.some((v) =>
                ['draft', 'review', 'approved'].includes(v.status_code),
              )
            "
            @click.stop="restore(row as DocumentVersion)"
            >以此版本恢复</el-button
          >
          <el-button
            data-action="warning"
            v-if="
              row.status_code === 'approved' && hasPerms('knowledge:review')
            "
            link
            type="warning"
            :disabled="busy"
            @click.stop="withdraw(row as DocumentVersion)"
            >撤销批准</el-button
          >
          <el-button
            data-action="primary"
            v-if="row.status_code === 'generated'"
            link
            type="primary"
            :disabled="busy"
            @click.stop="prepareBusiness(row as DocumentVersion)"
            >准备送审</el-button
          >
          <el-button
            data-action="warning"
            v-if="row.status_code === 'draft'"
            link
            :disabled="busy"
            @click.stop="discard(row as DocumentVersion)"
            >撤销草稿</el-button
          >
          <el-button
            data-action="primary"
            v-if="
              row.status_code === 'approved' &&
              row.publish_status_code === 'failed' &&
              (row.can_manage_publication || hasPerms('knowledge:publish') || !requiresReview)
            "
            link
            type="primary"
            :disabled="busy"
            @click.stop="publish(row as DocumentVersion)"
            >重试发布</el-button
          >
          <el-button
            data-action="primary"
            v-if="
              row.publish_status_code === 'uncertain' &&
              (row.can_manage_publication || hasPerms('knowledge:publish') || !requiresReview)
            "
            link
            type="warning"
            :disabled="busy"
            @click.stop="reconcile(row as DocumentVersion)"
            >核对发布结果</el-button
          >
          <el-button
            data-action="warning"
            v-if="
              row.can_manage_publication &&
              row.source_kind_key === 'manual' &&
              row.status_code === 'approved' &&
              (row.publish_status_code === 'failed' ||
                row.publish_status_code === 'uncertain')
            "
            link
            type="warning"
            :disabled="busy"
            @click.stop="publish(row as DocumentVersion, true)"
            >覆盖远端发布</el-button
          >
          <el-button
            data-action="view"
            v-if="row.file_id"
            link
            :disabled="busy"
            @click.stop="original(row as DocumentVersion)"
            >查看原件</el-button
          >
        </template></el-table-column
      >
    </ReListTable>
    <el-empty
      v-if="!busy && hasLoaded && !loadError && !versions.length"
      description="暂无可用版本"
    >
      <p>请先同步文档。同步后仍无版本时，请联系管理员检查文档状态。</p>
      <el-button v-if="canManage" data-action="primary" type="primary" @click="syncDirectory"
        >同步文档目录</el-button
      >
    </el-empty>
    <template v-if="current">
      <p v-if="current.restored_from_version_id">
        恢复来源：{{ restoredFromLabel }}；{{ requiresReview ? "恢复后需重新审核" : "核对后确认发布，无需审核" }}。
      </p>
      <p v-if="!current.is_engine_baseline">
        变更原因：{{ current.change_reason || "未填写" }}
      </p>
      <p v-if="current.reviewed_at">
        审核人：{{ current.reviewed_by_name || "历史审核人" }} ·
        {{ formatTime(current.reviewed_at) }}
      </p>
      <p v-if="current.review_comment">
        处理说明：{{ current.review_comment }}
      </p>
      <p v-if="current.publication_error" class="publication-error">
        {{ current.publication_error }}
      </p>
      <p v-if="current.withdrawal_reason">
        撤销批准原因：{{ current.withdrawal_reason }}
      </p>
      <MarkdownPreview
        v-if="current.is_engine_baseline && current.source_kind_key === 'manual' && current.content != null"
        :content="current.content"
      />
      <MarkdownComparison
        v-else-if="current.source_kind_key === 'manual'"
        :old-content="isHistoricalSelection ? current.content : previousContent"
        :new-content="isHistoricalSelection ? published.content : current.content"
        :old-label="isHistoricalSelection ? `所选历史版本 v${current.version_no}` : `当前生效版本 ${published ? `v${published.version_no}` : '（无）'}`"
        :new-label="isHistoricalSelection ? `当前生效版本 v${published.version_no}` : `所选版本 v${current.version_no} · ${stateLabels[current.status_code]}`"
        :unavailable-reason="
          published?.is_engine_baseline || current.is_engine_baseline
            ? '此版本暂无完整正文，无法对比，请查看原文或原件。'
            : '缺少完整版本正文，暂时无法计算差异；请核对原文或原件。'
        "
      />
    </template>
    <WorkflowStarterSelector
      ref="selector"
      business-type="kb_document_version"
      :requirements="reviewRequirements"
    />
    <ReadAuthorization
      ref="readAuthorization"
      @changed="authorizationChanged"
    />
    <template #footer
      ><el-button data-action="neutral" @click="visible = false">关闭</el-button></template
    >
  </el-dialog>
</template>

<style scoped>
.version-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}
.version-actions span {
  color: var(--el-text-color-secondary);
}
.read-access {
  margin: 16px 0;
}
.read-access p {
  margin: 8px 0;
  overflow-wrap: anywhere;
}
.publication-error {
  color: var(--el-color-danger);
}
</style>
