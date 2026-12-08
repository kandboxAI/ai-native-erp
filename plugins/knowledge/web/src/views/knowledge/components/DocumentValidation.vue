<script setup lang="ts">
import { ref } from "vue";
import { ElMessage } from "element-plus";
import {
  searchKnowledge,
  readKnowledgeDocument,
  readPublishedImageLink,
  readPublishedMarkdown,
  type Hit,
  type SearchResult,
} from "@plugins/knowledge/web/src/api/knowledge";
import MarkdownPreview from "@/components/MarkdownPreview/index.vue";
import { getHttpErrorMessage } from "@/utils/http";

defineOptions({ name: "DocumentValidation" });
const dialogVisible = ref(false);
const target = ref<{ id: string; document_name: string }>();
function open(row: { id: string; document_name: string }) {
  target.value = row;
  resetSearch();
  document.value = undefined;
  markdown.value = undefined;
  image.value = undefined;
  dialog.value = false;
  dialogVisible.value = true;
}
const imageName = /\.(?:jpe?g|png|webp)$/i;
const markdown = ref<Awaited<ReturnType<typeof readPublishedMarkdown>>["data"]>();
const image = ref<{ document_name: string; url: string }>();
function isMissingOriginalError(cause: unknown): boolean {
  if (cause == null || typeof cause !== "object") return false;
  const response = (cause as { response?: { status?: number; data?: { message?: unknown } } }).response;
  return response?.status === 404 && response?.data?.message === "暂无可预览的正式原件";
}
async function openReader(row: { id: string; document_name: string; document_type?: string; is_managed_markdown?: boolean }) {
  target.value = row;
  document.value = undefined;
  markdown.value = undefined;
  image.value = undefined;
  if (row.is_managed_markdown || row.document_type === "manual") {
    loading.value = true;
    try {
      const response = await readPublishedMarkdown(row.id);
      if (response.code !== 0) throw new Error(response.message);
      markdown.value = response.data;
      dialog.value = true;
    } catch (cause) {
      ElMessage.error(getHttpErrorMessage(cause, "正文加载失败"));
    } finally {
      loading.value = false;
    }
    return;
  }
  if ((!row.document_type || row.document_type === "file") && imageName.test(row.document_name)) {
    let fallbackToChunks = false;
    loading.value = true;
    try {
      const response = await readPublishedImageLink(row.id);
      if (response.code !== 0 || !response.data?.url) throw new Error(response.message || "图片加载失败");
      image.value = {
        document_name: response.data.file_name || row.document_name,
        url: response.data.url,
      };
      dialog.value = true;
    } catch (cause) {
      if (isMissingOriginalError(cause)) {
        fallbackToChunks = true;
      } else {
        ElMessage.error(getHttpErrorMessage(cause, "图片加载失败"));
      }
    } finally {
      loading.value = false;
    }
    if (!fallbackToChunks) return;
  }
  documentId.value = row.id;
  return read();
}
defineExpose({ open, openReader });
const outcomeLabels: Record<string, string> = {
  ok: "重排成功",
  threshold_degraded: "重排成功，已扩大匹配范围",
  fallback_top1: "重排成功，已保留最相关的内容",
  all_below_threshold: "重排已执行，未找到足够相关的内容",
  model_error: "重排失败：模型调用出错",
  model_unavailable: "重排失败：模型不可用",
  no_model: "未验证：未找到重排模型",
  disabled: "未验证：未启用重排模型",
  no_candidates: "未验证：没有可供重排的候选片段",
  unknown: "未验证：服务未返回重排状态",
};
function rerankLabel(item: SearchResult["diagnostics"][number]) {
  if (item.applied) return outcomeLabels[item.outcome] || "重排已执行";
  if (
    [
      "model_error",
      "model_unavailable",
      "no_model",
      "disabled",
      "no_candidates",
      "unknown",
    ].includes(item.outcome)
  )
    return outcomeLabels[item.outcome];
  return "未验证：本次未执行重排";
}
const query = ref("");
const loading = ref(false);
const result = ref<SearchResult>();
const dialog = ref(false);
const document =
  ref<Awaited<ReturnType<typeof readKnowledgeDocument>>["data"]>();
const documentId = ref("");
let searchRequest = 0;
function resetSearch() {
  searchRequest++;
  loading.value = false;
  query.value = "";
  result.value = undefined;
}
async function search() {
  if (loading.value || !query.value.trim() || !target.value) return;
  const request = ++searchRequest;
  loading.value = true;
  result.value = undefined;
  try {
    const response = await searchKnowledge(query.value.trim(), [target.value.id]);
    if (request === searchRequest) result.value = response.data;
  } catch (error) {
    if (request === searchRequest)
      ElMessage.error(getHttpErrorMessage(error, "查询失败"));
  } finally {
    if (request === searchRequest) loading.value = false;
  }
}
async function read(hit?: Hit, page = 1) {
  markdown.value = undefined;
  image.value = undefined;
  loading.value = true;
  if (hit) documentId.value = hit.document_id;
  try {
    document.value = (await readKnowledgeDocument(documentId.value, page)).data;
    dialog.value = true;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "读取文档失败"));
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <el-dialog
    v-model="dialogVisible"
    :title="`校验文档 · ${target?.document_name || ''}`"
    width="min(900px, 95vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="!loading"
    :show-close="!loading"
  >
    <p>输入与文档相关的问题，检查能否找到内容，以及搜索排序是否正常。</p>
    <el-form @submit.prevent="search">
      <el-form-item>
        <el-input
          v-model="query"
          maxlength="2000"
          placeholder="输入与当前文档相关的问题"
          :disabled="loading"
          clearable
        />
      </el-form-item>
      <el-form-item>
        <div class="list-query-actions">
          <el-button
            data-list-query="search"
            type="primary"
            :loading="loading"
            @click="search"
            >开始校验</el-button
          >
          <el-button
            data-list-query="reset"
            :disabled="loading"
            @click="resetSearch"
            >重置</el-button
          >
        </div>
      </el-form-item>
    </el-form>
    <template v-if="result">
      <el-alert
        :title="
          result.results.length
            ? '检索正常：已找到相关内容'
            : '未找到相关内容，请尝试其他问题'
        "
        :type="result.results.length ? 'success' : 'warning'"
        :closable="false"
      />
      <el-alert
        v-for="(item, index) in result.diagnostics"
        :key="index"
        :title="rerankLabel(item)"
        :type="item.applied ? 'success' : 'warning'"
        :closable="false"
      >
        <template
          v-if="item.candidate_count != null || item.result_count != null"
          #default
        >
          候选片段：{{ item.candidate_count ?? "未知" }}；重排结果：{{
            item.result_count ?? "未知"
          }}
        </template>
      </el-alert>
      <el-alert
        v-if="!result.diagnostics.length"
        title="重排未验证：没有可用的诊断结果"
        type="warning"
        :closable="false"
      />
      <el-empty
        v-if="!result.results.length"
        :description="
          result.recall_state === 'empty_authorized_scope'
            ? '当前文档尚未发布、已停用或未授予你读取权限'
            : '当前文档没有找到相关内容，可更换问题再次校验'
        "
      />
      <article
        v-for="(hit, index) in result.results"
        :key="`${hit.document_id}-${hit.chunk_index}-${index}`"
        class="passage"
      >
        <el-button link type="primary" :disabled="loading" @click="read(hit)">{{
          hit.document_name
        }}</el-button>
        <p class="source">片段 {{ hit.chunk_index ?? index + 1 }}</p>
        <p class="content">{{ hit.content }}</p>
        <p v-if="hit.truncated" class="source">
          片段已截断，可打开文档继续阅读。
        </p>
      </article>
    </template>
  </el-dialog>
  <el-dialog
      v-model="dialog"
      append-to-body
      :title="markdown?.document_name || image?.document_name || document?.document_name || '文档正文'"
      width="min(800px, 90vw)"
    >
      <MarkdownPreview v-if="markdown" :content="markdown.content" />
      <div v-else-if="image" class="image-preview">
        <el-image
          :src="image.url"
          :alt="image.document_name"
          :preview-src-list="[image.url]"
          fit="contain"
          preview-teleported
        />
      </div>
      <template v-else-if="document"
        ><section
          v-for="(chunk, index) in document.chunks"
          :key="`${chunk.chunk_index}-${index}`"
        >
          <p class="source">
            片段 {{ chunk.chunk_index
            }}{{ chunk.truncated ? "（已截断）" : "" }}
          </p>
          <p class="content">{{ chunk.content }}</p>
        </section>
        <ReListPagination
          :current-page="document.page"
          :page-size="document.page_size"
          :total="document.total_chunks"
          :disabled="loading"
          @current-change="(page) => read(undefined, page)"
      /></template>
    </el-dialog>
</template>

<style scoped>
.passage {
  padding: 18px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
.passage:last-child {
  border-bottom: 0;
}
.content {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.7;
}
.source {
  font-size: 12px;
  color: var(--el-text-color-secondary);
  margin: 8px 0;
}
.image-preview {
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: 240px;
  max-height: 70vh;
  overflow: auto;
}
.image-preview :deep(.el-image) {
  max-width: 100%;
  max-height: 70vh;
}
</style>
