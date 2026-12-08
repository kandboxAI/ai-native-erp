<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { formatDateTime } from "@/utils/datetime";
import { ElMessage, ElMessageBox } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  portraitHistory,
  portraitRevision,
  sendPortraitToGuardians,
  type PortraitRevision,
} from "@plugins/edu/web/src/api/studentPortraitRevisions";
import {
  getLog as getInterviewLog,
  type ClassLog,
} from "@plugins/edu/web/src/api/eduClassLog";
const props = defineProps<{ studentId: string }>();
const emit = defineEmits<{ changed: [] }>();
const visible = ref(false),
  loading = ref(false),
  busy = ref(false);
const rows = ref<PortraitRevision[]>([]),
  selected = ref<PortraitRevision>();
const sourceVisible = ref(false);
const sending = ref(false);
const canSend = computed(() => hasPerms("student:update") && hasPerms("notification_center:publish"));
const sourceLog = ref<ClassLog>();
let sourceRequest = 0;
const sourceIds = computed(() => [
  ...new Set(selected.value?.sources?.map((s) => s.log_id) || []),
]);
const page = ref(1),
  total = ref(0);
let request = 0;
async function load() {
  const seq = ++request;
  loading.value = true;
  try {
    const result = await portraitHistory(props.studentId, page.value);
    if (seq === request) {
      rows.value = result.data.items;
      total.value = result.data.total;
    }
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "历史画像加载失败"));
  } finally {
    if (seq === request) loading.value = false;
  }
}
async function select(row: PortraitRevision) {
  const studentId = props.studentId,
    seq = request;
  busy.value = true;
  try {
    const result = await portraitRevision(studentId, row.id);
    if (studentId === props.studentId && seq === request)
      selected.value = result.data;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "画像版本加载失败"));
  } finally {
    busy.value = false;
  }
}
async function open(initial?: PortraitRevision) {
  const sourceId = props.studentId;
  visible.value = true;
  page.value = 1;
  selected.value = undefined;
  await load();
  if (props.studentId !== sourceId || !visible.value) return;
  if (initial) selected.value = initial;
}
async function viewSource(id: string) {
  const studentId = props.studentId;
  const seq = ++sourceRequest;
  try {
    const result = await getInterviewLog(id);
    if (studentId !== props.studentId || seq !== sourceRequest) return;
    sourceLog.value = result.data;
    sourceVisible.value = true;
  } catch (e) {
    ElMessage.error(
      getHttpErrorMessage(e, "访谈不存在或当前无权查看；历史画像保持不变"),
    );
  }
}
function download() {
  if (!selected.value?.plain_text) return;
  const url = URL.createObjectURL(
    new Blob([selected.value.plain_text], { type: "text/plain;charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = `学生画像-${selected.value.version_no || "历史快照"}.txt`;
  link.click();
  URL.revokeObjectURL(url);
}
async function sendToGuardians() {
  const version = selected.value;
  const studentId = props.studentId;
  if (!version?.plain_text?.trim() || sending.value) return;
  sending.value = true;
  try {
    try {
      await ElMessageBox.confirm(
        `将 v${version.version_no} 的完整报告发送到该学生已绑定家长的「家校动态」？请确认正文可向家长公开。`,
        "发送家长",
        { type: "warning", confirmButtonText: "确认发送", cancelButtonText: "取消" },
      );
    } catch {
      return;
    }
    if (studentId !== props.studentId || selected.value?.id !== version.id) return;
    const { data } = await sendPortraitToGuardians(studentId, version.id);
    if (data.status === "already_sent") {
      ElMessage.info("该版本已发送，可在家校回执中查看或补发");
    } else {
      ElMessage.success(`已发送给 ${data.recipient_count} 位家长`);
    }
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "画像发送失败"));
  } finally {
    sending.value = false;
  }
}
watch(
  () => props.studentId,
  () => {
    request++;
    busy.value = false;
    visible.value = false;
    sourceVisible.value = false;
    sourceLog.value = undefined;
    rows.value = [];
    selected.value = undefined;
  },
);
defineExpose({ open });
</script>
<template>
  <el-dialog
    v-model="visible"
    title="学生画像版本"
    class="student-portrait-versions-dialog"
    width="min(960px, 94vw)"
    append-to-body
  >
    <el-alert
      title="画像生成成功后立即生效，页面展示最新版本；历史版本保留当时的内容与依据。"
      type="info"
      :closable="false"
    />
    <el-table
      v-loading="loading"
      :data="rows"
      max-height="280"
      class="revision-table"
    >
      <el-table-column label="版本" width="120"
        ><template #default="{ row }">{{
          row.version_no ? `v${row.version_no}` : "历史快照"
        }}</template></el-table-column
      >
      <el-table-column label="生成时间" min-width="180">
        <template #default="{ row }">
          {{ formatDateTime(row.generated_at, "—") }}
        </template>
      </el-table-column>
      <el-table-column label="访谈依据" width="100"
        ><template #default="{ row }">{{
          row.source_counts?.interviews || 0
        }}</template></el-table-column
      >
      <el-table-column label="操作" width="100"
        ><template #default="{ row }"
          ><el-button
            data-action="view"
            link
            type="primary"
            :disabled="busy"
            @click="select(row as PortraitRevision)"
            >查看文本</el-button
          ></template
        ></el-table-column
      >
    </el-table>
    <ReListPagination
      v-model:current-page="page"
      :page-size="20"
      :total="total"
      @current-change="load"
    />
    <template v-if="selected">
      <div class="revision-actions">
        <strong>{{
          selected.version_no ? `v${selected.version_no}` : "历史快照"
        }}</strong>
        <el-button @click="download">下载纯文本</el-button>
        <el-button
          v-if="canSend"
          :loading="sending"
          :disabled="!selected.plain_text?.trim()"
          @click="sendToGuardians"
        >发送家长</el-button>
      </div>
      <pre class="portrait-text">{{
        selected.plain_text || "本版暂无纯文本"
      }}</pre>
      <p v-if="selected.source_cutoff_at">
        取数时间：{{
          formatDateTime(selected.source_cutoff_at, "—")
        }}；关联访谈：{{
          new Set(selected.sources?.map((s) => s.log_id) || []).size
        }}
        条。
      </p>
      <div
        v-if="sourceIds.length && hasPerms('class_log:detail')"
        class="revision-actions"
      >
        <span>访谈来源：</span
        ><el-button
          data-action="view"
          v-for="(id, index) in sourceIds"
          :key="id"
          link
          type="primary"
          @click="viewSource(id)"
          >查看访谈 {{ index + 1 }}</el-button
        >
      </div>
    </template>
  </el-dialog>
  <el-dialog
    v-model="sourceVisible"
    title="访谈来源"
    width="min(780px, 94vw)"
    append-to-body
    destroy-on-close
  >
    <el-alert
      title="此处读取当前访谈。历史画像的正文、取数事实及来源指纹不会随原日志修改。"
      type="info"
      :closable="false"
    />
    <template v-if="sourceLog">
      <h3>{{ sourceLog.title }}</h3>
      <p>
        {{ sourceLog.date }} · {{ sourceLog.class_name }} ·
        {{ sourceLog.student_name }}
      </p>
      <h4>访谈总结</h4>
      <pre class="portrait-text">{{
        sourceLog.portrait_summary || sourceLog.content || "未填写"
      }}</pre>
    </template>
  </el-dialog>
</template>
<style scoped>
:global(.student-portrait-versions-dialog.el-dialog) {
  --el-dialog-padding-primary: 0px;
  border-radius: 16px;
  overflow: hidden;
}
:global(.student-portrait-versions-dialog .el-dialog__header) {
  padding: 20px 24px;
  background: linear-gradient(118deg, #163f72, #2468a8 62%, #4a91d2);
}
:global(.student-portrait-versions-dialog .el-dialog__title),
:global(.student-portrait-versions-dialog .el-dialog__close) {
  color: #fff;
}
:global(.student-portrait-versions-dialog .el-dialog__body) {
  padding: 20px clamp(12px, 3vw, 24px) 24px;
  max-height: 70vh;
  overflow: auto;
  background: #f3f7fd;
}
.revision-table {
  margin: 18px 0 12px;
  border: 1px solid #e5eaf2;
  border-radius: 12px;
  --el-table-header-bg-color: #edf4fc;
  --el-table-header-text-color: #163f72;
}
.revision-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin: 20px 0 12px;
}
.portrait-text {
  padding: 20px;
  border: 1px solid #e5eaf2;
  border-radius: 8px;
  background: #f8fafc;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  font: inherit;
  line-height: 1.8;
  max-height: 440px;
  overflow: auto;
}
</style>
