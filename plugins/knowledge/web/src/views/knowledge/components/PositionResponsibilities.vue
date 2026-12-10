<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useRouter } from "vue-router";
import { getHttpErrorMessage } from "@/utils/http";
import type { PositionKnowledge } from "@/api/aiContext";
import {
  getDocumentEditor,
  getKnowledgeDocument,
  readPublishedMarkdown,
  createManualDocument,
  listDocumentPage,
  saveDocumentEditor,
  type Document,
  type DocumentEditor
} from "@plugins/knowledge/web/src/api/knowledge";
import MarkdownPreview from "@/components/MarkdownPreview/index.vue";
import DocumentVersions from "./DocumentVersions.vue";

const props = defineProps<{ position: PositionKnowledge }>();
const router = useRouter();
const document = ref<Document>();
const editor = reactive<DocumentEditor>({
  document_name: "",
  content: "",
  source_hash_snapshot: "",
  change_reason: ""
});
const loading = ref(false);
const saving = ref(false);
const loaded = ref(false);
const editable = ref(false);
const originalContent = ref("");
const error = ref("");
const versions = ref<InstanceType<typeof DocumentVersions>>();

async function load() {
  loading.value = true;
  loaded.value = false;
  editable.value = false;
  error.value = "";
  try {
    if (props.position.overview_document_id) {
      if (!props.position.can_contribute) {
        const response = await readPublishedMarkdown(props.position.overview_document_id);
        if (response.code !== 0) throw new Error(response.message);
        editor.document_name = response.data.document_name;
        editor.content = response.data.content;
        loaded.value = true;
        return;
      }
      const response = await getKnowledgeDocument(props.position.overview_document_id);
      if (response.code !== 0) throw new Error(response.message);
      document.value = response.data;
    } else {
      const response = await listDocumentPage({
        knowledge_base_id: props.position.knowledge_base_id,
        query: "岗位职责",
        page: 1,
        page_size: 100
      });
      if (response.code !== 0) throw new Error(response.message);
      document.value = response.data.items.find(row =>
        ["岗位职责.md", "岗位职责"].includes(row.document_name)
      );
    }
    if (!document.value) {
      Object.assign(editor, {
        document_name: "岗位职责.md",
        content: "",
        source_hash_snapshot: "",
        change_reason: ""
      });
      loaded.value = true;
      editable.value = props.position.can_contribute;
      return;
    }
    if (!props.position.can_contribute) {
      const response = await readPublishedMarkdown(document.value.id);
      if (response.code !== 0) throw new Error(response.message);
      editor.document_name = response.data.document_name;
      editor.content = response.data.content;
      loaded.value = true;
      return;
    }
    // 编辑接口返回完整原文和版本校验标记，不能用脱敏、截断的上下文摘要保存。
    try {
      const result = await getDocumentEditor(document.value.id);
      if (result.code !== 0) throw new Error(result.message);
      Object.assign(editor, result.data);
      editable.value = true;
    } catch (cause) {
      // 编辑受限时仍通过正式正文接口读取，不展示他人未发布的草稿。
      error.value = getHttpErrorMessage(cause, "暂时无法编辑岗位职责");
      const response = await readPublishedMarkdown(document.value.id);
      if (response.code !== 0) throw new Error(response.message);
      Object.assign(editor, response.data, { source_hash_snapshot: "", change_reason: "" });
      error.value += "；当前展示已发布正文，暂不可编辑，请稍后重新读取";
    }
    loaded.value = true;
  } catch (cause) {
    error.value = getHttpErrorMessage(cause, "岗位职责加载失败");
  } finally {
    if (loaded.value) originalContent.value = editor.content ?? "";
    loading.value = false;
  }
}

async function reload() {
  if (editor.content !== originalContent.value) {
    try {
      await ElMessageBox.confirm("重新读取会替换尚未保存的内容，请先复制保留需要的修改。", "重新读取岗位职责", {
        type: "warning",
        confirmButtonText: "替换并重新读取",
        cancelButtonText: "保留当前内容"
      });
    } catch {
      return;
    }
  }
  await load();
}

async function save() {
  if (!loaded.value || !editable.value || saving.value) return;
  if (!editor.content?.trim()) return ElMessage.warning("请输入岗位职责正文");
  saving.value = true;
  try {
    let versionId: string | undefined;
    if (document.value) {
      try {
        const current = await getDocumentEditor(document.value.id);
        if (current.code !== 0) throw new Error(current.message);
        if (current.data.source_hash_snapshot !== editor.source_hash_snapshot) {
          throw new Error("草稿或已发布版本已变化，请重新读取后核对修改");
        }
        // 预检查通过后仍携带原版本标记保存，由服务端校验期间发生的变化。
        const response = await saveDocumentEditor(document.value.id, { ...editor });
        if (response.code !== 0) throw new Error(response.message);
        versionId = response.data.version_id;
      } catch (cause) {
        editable.value = false;
        error.value = `${getHttpErrorMessage(cause, "岗位职责保存失败")}；请重新读取核对，已保留编辑内容`;
        throw cause;
      }
    } else {
      const response = await createManualDocument(props.position.knowledge_base_id, {
        document_name: "岗位职责.md",
        content: editor.content,
        change_reason: editor.change_reason
      });
      if (response.code !== 0) throw new Error(response.message);
      document.value = response.data;
      versionId = response.data.latest_version_id;
    }
    // 保存成功后先停用旧校验标记；重新读取失败时保留文本，禁止用旧标记重存。
    loaded.value = false;
    ElMessage.success("草稿已保存，请核对差异后确认发布");
    await load();
    if (document.value) await versions.value?.open(document.value, undefined, versionId);
  } catch (cause) {
    ElMessage.error(getHttpErrorMessage(cause, "岗位职责保存失败，已保留编辑内容"));
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>

<template>
  <section v-loading="loading" class="responsibilities">
    <h4>{{ position.position_name }} · 岗位职责</h4>
    <el-alert v-if="error" :title="error" type="warning" :closable="false" />
    <el-button v-if="error" :disabled="saving || loading" @click="reload">重新读取</el-button>
    <template v-if="position.can_contribute">
      <p v-if="loaded">{{ editor.document_name }}（同岗位人员共享）</p>
      <el-input
        v-model="editor.content"
        type="textarea"
        :rows="10"
        :disabled="!loaded || saving"
        :readonly="!editable"
        :aria-label="`${position.position_name}岗位职责正文`"
        placeholder="请输入岗位职责，保存到岗位知识库中的《岗位职责.md》"
      />
      <el-button type="primary" :disabled="!loaded || !editable" :loading="saving" @click="save">保存草稿并确认发布</el-button>
      <el-button v-if="document" :disabled="saving" @click="versions?.open(document)">查看版本／确认发布</el-button>
    </template>
    <MarkdownPreview v-else-if="loaded && editor.content" :content="editor.content" />
    <el-empty v-else-if="loaded" description="暂无已发布的岗位职责" :image-size="60" />
    <el-button v-if="router.hasRoute('KnowledgeAuthorization')" link type="primary" @click="router.push({ name: 'KnowledgeAuthorization', query: { knowledge_base_id: position.knowledge_base_id } })">进入岗位知识库</el-button>
    <DocumentVersions ref="versions" @changed="reload" />
  </section>
</template>

<style scoped>
.responsibilities { margin: 16px 0; }
h4, p, .el-textarea { margin-bottom: 10px; }
</style>
