<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  ArrowLeft,
  ArrowRight,
  ChatDotRound,
  CopyDocument,
  DocumentAdd,
  Plus,
  Refresh,
  Search,
} from "@element-plus/icons-vue";
import {
  useSampleApi,
  type ProjectCollaboration,
  type ProjectDocument,
  type ProjectMessage,
  type ProjectRow,
  type ProjectSessionSummary,
} from "@plugins/mini/web/src/api/mini";

import MarkdownPreview from "@/components/MarkdownPreview/index.vue";
import { getFileUrl } from "@/api/systemFile";
import { formatTime } from "@/utils/datetime";
import { readKnowledgeDocument, readPublishedMarkdown } from "@plugins/knowledge/web/src/api/knowledge";

const props = defineProps<{ project: ProjectRow }>();
defineEmits<{ close: [] }>();
const api = useSampleApi();
const data = ref<ProjectCollaboration>();
const busy = ref(false);
const loadingMessages = ref(false);
const error = ref("");
const person = ref("");
const role = ref("member");
const sessionQuery = ref("");
const activeSessionId = ref("");
const messages = ref<ProjectMessage[]>([]);
const more = ref(false);
const roles = [
  { value: "owner", label: "负责人" },
  { value: "member", label: "成员" },
  { value: "reader", label: "只读" },
];

const filteredSessions = computed(() => {
  const rows = data.value?.sessions ?? [];
  const keyword = sessionQuery.value.trim().toLowerCase();
  if (!keyword) return rows;
  return rows.filter(item =>
    (item.title || "未命名会话").toLowerCase().includes(keyword)
    || (item.created_by_name || "").toLowerCase().includes(keyword),
  );
});

const activeSession = computed<ProjectSessionSummary | undefined>(() =>
  data.value?.sessions.find(item => item.id === activeSessionId.value),
);

async function run(action: () => Promise<void>) {
  if (busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    await action();
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "请求失败，请刷新核对后再试";
  } finally {
    busy.value = false;
  }
}

async function load() {
  const result = await api.projectCollaboration(props.project.id);
  if (result.code !== 0) throw new Error(result.message);
  if (result.data.enabled) {
    result.data.sessions.sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at));
  }
  data.value = result.data;
  if (activeSessionId.value && !result.data.sessions?.some(item => item.id === activeSessionId.value)) {
    activeSessionId.value = "";
    messages.value = [];
    more.value = false;
  }
  person.value = "";
}

function update(id?: string, key?: string) {
  void run(async () => {
    const result = id && key
      ? await api.changeProjectMember(props.project.id, id, key)
      : await api.enableCollaboration(props.project.id);
    if (result.code !== 0) throw new Error(result.message);
    await load();
  });
}

async function fetchMessages(id: string, before?: number) {
  if (!before) {
    messages.value = [];
    more.value = false;
  }
  if (!id) return;
  loadingMessages.value = true;
  error.value = "";
  try {
    const result = await api.projectMessages(id, before);
    if (result.code !== 0) throw new Error(result.message);
    messages.value = before ? [...result.data, ...messages.value] : result.data;
    more.value = (result.data[0]?.event_no ?? 0) > 1;
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "读取会话详情失败，请刷新重试";
  } finally {
    loadingMessages.value = false;
  }
}

function openSessionDetail(item: ProjectSessionSummary) {
  activeSessionId.value = item.id;
  void fetchMessages(item.id);
}

function backToSessionList() {
  activeSessionId.value = "";
  messages.value = [];
  more.value = false;
  error.value = "";
}

function refreshSessionList() {
  void run(async () => {
    await load();
  });
}

function refreshActiveSession() {
  if (!activeSessionId.value) return;
  void run(async () => {
    await load();
    if (activeSessionId.value) {
      await fetchMessages(activeSessionId.value);
    }
  });
}

function authorInitial(name: string) {
  const text = (name || "成").trim();
  return text.slice(0, 1).toUpperCase();
}

async function copyMessage(content: string) {
  try {
    await navigator.clipboard.writeText(content);
    ElMessage.success("已复制到剪贴板");
  } catch {
    ElMessage.warning("复制失败，请手动选中文本复制");
  }
}

const preview = ref<ProjectDocument>();
const body = ref("");
const imageUrl = ref("");
const page = ref(1);
const pageCount = ref(1);

async function original(row: ProjectDocument) {
  const kind = /\.(png|jpe?g|webp)$/i.test(row.name) ? "image" : "file";
  const result = row.own_file_id
    ? await getFileUrl(row.own_file_id)
    : await api.projectOriginal(row.id, kind);
  if (result.code !== 0) throw new Error(result.message);
  return result.data;
}

async function markdown(row: ProjectDocument) {
  const result = await readPublishedMarkdown(row.id);
  if (result.code !== 0) throw new Error(result.message);
  return result.data.content;
}

function viewDocument(row: ProjectDocument, target = 1) {
  void run(async () => {
    let text = "";
    let image = "";
    let pages = 1;
    if (row.own_file_id) {
      await downloadOriginal(row);
      return;
    }
    if (row.kind === "manual") {
      text = await markdown(row);
    } else if (row.has_file && /\.(png|jpe?g|webp)$/i.test(row.name)) {
      image = (await original(row)).url;
    } else {
      const result = await readKnowledgeDocument(row.id, target);
      if (result.code !== 0) throw new Error(result.message);
      const { chunks, total_chunks, page_size } = result.data;
      pages = Math.max(1, Math.ceil(total_chunks / page_size));
      text = chunks.map(chunk => chunk.content + (chunk.truncated ? "…（片段已截断）" : "")).join("\n\n");
    }
    page.value = target;
    pageCount.value = pages;
    body.value = text;
    imageUrl.value = image;
    preview.value = row;
  });
}

async function downloadOriginal(row: ProjectDocument) {
  const file = await original(row);
  const link = document.createElement("a");
  link.href = file.url;
  link.download = file.file_name;
  link.rel = "noopener noreferrer";
  link.target = "_blank";
  link.click();
}

function download(row: ProjectDocument) {
  void run(async () => {
    if (row.kind === "manual") {
      const link = document.createElement("a");
      const blob = new Blob([await markdown(row)], { type: "text/markdown;charset=utf-8" });
      link.href = URL.createObjectURL(blob);
      link.download = /\.md$/i.test(row.name) ? row.name : row.name + ".md";
      link.click();
      URL.revokeObjectURL(link.href);
    } else {
      await downloadOriginal(row);
    }
  });
}

async function save(content: string, task: boolean) {
  const title = await ElMessageBox.prompt(task ? "任务名称" : "资料名称", task ? "创建项目任务" : "保存为知识库草稿", {
    inputValue: content.trim().split("\n")[0].replace(/^[#>*\-\s]+/, "").slice(0, 60),
    inputPattern: /^.{1,200}$/,
    inputErrorMessage: "请输入 1 至 200 字的名称",
  }).then(({ value }) => value.trim()).catch(() => "");
  if (!title || !data.value?.can_write) return;
  const base = data.value.base_id;
  void run(async () => {
    const result = task
      ? await api.saveProjectTask(props.project.id, {
          task_name: title, description: content, status_code: "todo", priority_code: "normal",
          assignee_employee_id: null, planned_start_at: null, planned_end_at: null,
          estimated_hours: 0, actual_hours: 0, tags: [], participant_employee_ids: [],
        })
      : await api.saveProjectAnswer(base, title, content);
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success(task ? "任务已创建" : "已保存草稿，发布后可供检索");
    await load();
  });
}

onMounted(() => run(load));
</script>

<template>
  <el-drawer :model-value="true" :title="project.project_name + ' · 项目协作'" size="min(840px, 100%)" @closed="$emit('close')">
    <div v-loading="busy" class="collab-root">
      <div v-if="error" class="error-banner">
        <el-alert :title="error" type="error" :closable="false" />
        <el-button size="small" @click="activeSessionId ? refreshActiveSession() : run(load)">重试</el-button>
      </div>
      <el-empty v-if="data && !data.enabled" description="项目尚未开通协作">
        <el-button v-if="data.can_enable" type="primary" @click="update()">创建项目知识库并开通协作</el-button>
        <p v-else>请联系知识库管理员在所属组织开通进行中的项目。</p>
      </el-empty>
      <el-tabs v-if="data?.enabled" @tab-change="$event === 'chat' && !activeSessionId && refreshSessionList()">
        <el-tab-pane label="项目成员">
          <el-space v-if="data.can_manage" wrap class="erp-query-form">
            <el-select v-model="person" filterable placeholder="选择组织账号" style="width: 200px">
              <el-option v-for="item in data.options" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
            <el-select v-model="role" style="width: 110px">
              <el-option v-for="item in roles" :key="item.value" v-bind="item" />
            </el-select>
            <el-button type="primary" :disabled="!person" @click="update(person, role)">添加成员</el-button>
          </el-space>
          <el-table :data="data.members">
            <el-table-column prop="name" label="姓名" />
            <el-table-column label="项目角色">
              <template #default="{ row }">
                <el-select v-if="data.can_manage && !row.self" :model-value="row.role_key" @change="update(row.id, $event)">
                  <el-option v-for="item in roles" :key="item.value" v-bind="item" />
                </el-select>
                <span v-else>{{ roles.find(item => item.value === row.role_key)?.label }}</span>
              </template>
            </el-table-column>
            <el-table-column v-if="data.can_manage" label="操作" width="100">
              <template #default="{ row }">
                <el-popconfirm v-if="!row.self" title="移除后将无法访问项目协作内容，确认移除？" @confirm="update(row.id, 'remove')">
                  <template #reference><el-button link type="danger">移除</el-button></template>
                </el-popconfirm>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <el-tab-pane label="项目资料">
          <div class="toolbar">
            <span>最近 20 份资料 · 未发布的本人上传文件可下载查看</span>
            <el-button link type="primary" @click="run(load)">刷新</el-button>
          </div>
          <el-table :data="data.documents" row-key="id" stripe empty-text="暂无项目资料">
            <el-table-column label="资料名称" min-width="165" show-overflow-tooltip>
              <template #default="{ row }">
                <el-button v-if="row.version_no || row.own_file_id" link type="primary" @click="viewDocument(row as ProjectDocument)">{{ row.name }}</el-button>
                <span v-else>{{ row.name }}</span>
              </template>
            </el-table-column>
            <el-table-column label="正式版本" width="100">
              <template #default="{ row }">
                <el-tag :type="row.version_no ? 'success' : 'info'" size="small">{{ row.version_no ? 'V' + row.version_no : row.own_file_id ? '本人上传' : '暂无正式版' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="添加时间" width="156">
              <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="132" fixed="right">
              <template #default="{ row }">
                <el-button v-if="row.version_no" link type="primary" @click="viewDocument(row as ProjectDocument)">查看</el-button>
                <el-button v-if="row.has_file || row.kind === 'manual'" link type="primary" @click="download(row as ProjectDocument)">{{ row.own_file_id ? "下载查看" : "下载" }}</el-button>
                <small v-else-if="!row.version_no">待发布</small>
                <small v-else>无原件</small>
              </template>
            </el-table-column>
          </el-table>
          <el-dialog v-if="preview" :model-value="true" :title="preview.name" append-to-body width="min(780px, 94vw)" @close="preview = undefined">
            <el-alert v-if="error" type="error" :title="error" :closable="false" />
            <el-scrollbar max-height="60vh" v-loading="busy">
              <img v-if="imageUrl" :src="imageUrl" :alt="preview.name" style="max-width: 100%" />
              <MarkdownPreview v-else-if="preview.kind === 'manual' && body" :content="body" preview-only />
              <div v-else class="text">{{ body || '暂无可预览的正文，请下载原件查看。' }}</div>
            </el-scrollbar>
            <template #footer>
              <div class="toolbar">
                <el-pagination v-if="pageCount > 1" layout="prev, pager, next" :current-page="page" :page-count="pageCount" @current-change="preview && viewDocument(preview, $event)" />
                <span v-else>{{ preview.kind === 'file' && !imageUrl ? '知识库正文预览，排版以原件为准' : '' }}</span>
                <el-button v-if="preview.has_file || preview.kind === 'manual'" type="primary" @click="download(preview)">下载</el-button>
              </div>
            </template>
          </el-dialog>
        </el-tab-pane>

        <el-tab-pane label="共享会话" name="chat">
          <!-- 会话列表视图 -->
          <div v-if="!activeSession" class="session-list-view">
            <div class="toolbar">
              <span class="toolbar-summary">
                共 {{ data.sessions.length }} 条共享会话
                <template v-if="sessionQuery.trim()">（筛选出 {{ filteredSessions.length }} 条）</template>
              </span>
              <div class="toolbar-actions">
                <el-input
                  v-if="data.sessions.length > 0"
                  v-model="sessionQuery"
                  clearable
                  size="small"
                  placeholder="搜索会话标题或发起人"
                  :prefix-icon="Search"
                  style="width: 210px"
                />
                <el-button size="small" :icon="Refresh" @click="refreshSessionList">刷新</el-button>
              </div>
            </div>

            <el-empty
              v-if="!busy && !filteredSessions.length"
              :description="data.sessions.length ? '未找到匹配的共享会话' : '项目暂无已同步的共享会话'"
            />

            <div v-else class="session-list">
              <button
                v-for="item in filteredSessions"
                :key="item.id"
                type="button"
                class="session-row"
                @click="openSessionDetail(item)"
              >
                <div class="session-row__icon">
                  <el-icon :size="18"><ChatDotRound /></el-icon>
                </div>
                <div class="session-row__main">
                  <div class="session-row__title" :title="item.title || '未命名会话'">
                    {{ item.title || "未命名会话" }}
                  </div>
                  <div class="session-row__meta">
                    <span v-if="item.created_by_name">{{ item.created_by_name }} 发起</span>
                    <span v-if="item.message_count != null">{{ item.message_count }} 条消息</span>
                    <span>更新于 {{ formatTime(item.updated_at) }}</span>
                  </div>
                </div>
                <div class="session-row__action">
                  <span>查看详情</span>
                  <el-icon><ArrowRight /></el-icon>
                </div>
              </button>
            </div>
          </div>

          <!-- 会话详情视图 -->
          <div v-else class="session-detail-view">
            <div class="detail-header">
              <div class="detail-header__left">
                <el-button size="small" :icon="ArrowLeft" @click="backToSessionList">返回列表</el-button>
                <div class="detail-header__info">
                  <h3 class="detail-header__title" :title="activeSession.title || '未命名会话'">
                    {{ activeSession.title || "未命名会话" }}
                  </h3>
                  <div class="detail-header__meta">
                    <span v-if="activeSession.created_by_name">{{ activeSession.created_by_name }} 发起</span>
                    <span v-if="activeSession.message_count != null">{{ activeSession.message_count }} 条消息</span>
                    <span>更新于 {{ formatTime(activeSession.updated_at) }}</span>
                  </div>
                </div>
              </div>
              <el-button size="small" :icon="Refresh" :loading="loadingMessages" @click="refreshActiveSession">刷新</el-button>
            </div>

            <div v-loading="loadingMessages" class="chat-canvas">
              <div v-if="more && messages.length" class="load-more">
                <el-button size="small" plain :loading="loadingMessages" @click="fetchMessages(activeSession.id, messages[0].event_no)">
                  加载更早消息
                </el-button>
              </div>

              <el-empty v-if="!loadingMessages && !error && !messages.length" description="此会话暂无消息" />

              <div v-else class="message-stream">
                <div
                  v-for="msg in messages"
                  :key="msg.id"
                  class="message-item"
                  :class="msg.role === 'assistant' ? 'message-item--assistant' : 'message-item--user'"
                >
                  <div class="message-avatar" :class="msg.role === 'assistant' ? 'message-avatar--ai' : 'message-avatar--user'">
                    <img v-if="msg.role !== 'assistant' && msg.avatar_url" :src="msg.avatar_url" :alt="msg.author_snapshot" />
                    <span v-else-if="msg.role === 'assistant'">AI</span>
                    <span v-else>{{ authorInitial(msg.author_snapshot) }}</span>
                  </div>

                  <div class="message-content-wrap">
                    <div class="message-meta">
                      <span class="message-author">{{ msg.role === "assistant" ? "AI 助手" : msg.author_snapshot }}</span>
                      <span class="message-time">{{ formatTime(msg.created_at) }}</span>
                    </div>

                    <div class="message-bubble" :class="msg.role === 'assistant' ? 'message-bubble--ai' : 'message-bubble--user'">
                      <div v-if="msg.role === 'assistant'" class="message-markdown">
                        <MarkdownPreview :content="msg.content" preview-only />
                      </div>
                      <div v-else class="message-plain">{{ msg.content }}</div>

                      <div v-if="msg.role === 'assistant'" class="message-actions">
                        <button type="button" class="action-chip" @click="copyMessage(msg.content)">
                          <el-icon><CopyDocument /></el-icon>
                          <span>复制</span>
                        </button>
                        <template v-if="data.can_write">
                          <button type="button" class="action-chip" @click="save(msg.content, false)">
                            <el-icon><DocumentAdd /></el-icon>
                            <span>保存到项目知识库</span>
                          </button>
                          <button type="button" class="action-chip" @click="save(msg.content, true)">
                            <el-icon><Plus /></el-icon>
                            <span>创建项目任务</span>
                          </button>
                        </template>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane v-if="data.usage.length" label="AI 用量">
          <p class="usage-hint">客户端上报的 Token 用量，缺失值留空，不用于结算。</p>
          <el-table :data="data.usage">
            <el-table-column prop="name" label="成员" />
            <el-table-column prop="provider" label="渠道" />
            <el-table-column prop="model" label="模型" />
            <el-table-column prop="calls" label="调用次数" />
            <el-table-column prop="input" label="未缓存输入" />
            <el-table-column prop="output" label="输出" />
            <el-table-column prop="cache_read" label="缓存读" />
            <el-table-column prop="cache_write" label="缓存写" />
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </div>
  </el-drawer>
</template>

<style scoped>
.collab-root {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.error-banner {
  display: flex;
  align-items: center;
  gap: 10px;
}

.error-banner :deep(.el-alert) {
  flex: 1;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

.toolbar-summary {
  white-space: nowrap;
}

.toolbar-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.text {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.75;
  margin: 8px 0;
}

.usage-hint {
  margin: 0 0 12px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}

/* 共享会话列表 */
.session-list {
  display: flex;
  flex-direction: column;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  overflow: hidden;
  background: var(--el-bg-color);
}

.session-row {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  padding: 14px 16px;
  border: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
  background: transparent;
  text-align: left;
  cursor: pointer;
  transition: background-color 0.15s ease;
}

.session-row:last-child {
  border-bottom: 0;
}

.session-row:hover {
  background: var(--el-fill-color-light);
}

.session-row:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}

.session-row__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 36px;
  height: 36px;
  border-radius: 8px;
  background: var(--el-fill-color);
  color: var(--el-color-primary);
}

.session-row__main {
  flex: 1;
  min-width: 0;
}

.session-row__title {
  font-size: 14px;
  font-weight: 500;
  color: var(--el-text-color-primary);
  line-height: 1.45;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.session-row__meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 14px;
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.session-row__action {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.session-row:hover .session-row__action {
  color: var(--el-color-primary);
}

/* 共享会话详情 */
.session-detail-view {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.detail-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-bg-color);
}

.detail-header__left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex: 1;
}

.detail-header__info {
  min-width: 0;
  flex: 1;
}

.detail-header__title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  line-height: 1.4;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.detail-header__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  margin-top: 2px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.chat-canvas {
  min-height: 280px;
  max-height: calc(100vh - 245px);
  overflow-y: auto;
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-fill-color-lighter);
}

.load-more {
  display: flex;
  justify-content: center;
  margin-bottom: 14px;
}

.message-stream {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.message-item {
  display: flex;
  align-items: flex-start;
  gap: 10px;
}

.message-item--user {
  flex-direction: row-reverse;
}

.message-avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  font-size: 12px;
  font-weight: 600;
  overflow: hidden;
  margin-top: 2px;
}

.message-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.message-avatar--user {
  background: var(--el-color-primary-light-8);
  color: var(--el-color-primary);
}

.message-avatar--ai {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  color: var(--el-text-color-primary);
  font-size: 11px;
  letter-spacing: 0.02em;
}

.message-content-wrap {
  display: flex;
  flex-direction: column;
  max-width: min(86%, 640px);
  min-width: 0;
}

.message-item--user .message-content-wrap {
  align-items: flex-end;
}

.message-item--assistant .message-content-wrap {
  flex: 1;
  max-width: min(92%, 680px);
}

.message-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  padding: 0 2px;
  font-size: 12px;
}

.message-item--user .message-meta {
  flex-direction: row-reverse;
}

.message-author {
  font-weight: 500;
  color: var(--el-text-color-regular);
}

.message-time {
  color: var(--el-text-color-placeholder);
  font-variant-numeric: tabular-nums;
}

.message-bubble {
  border-radius: 10px;
  padding: 10px 14px;
  font-size: 14px;
  line-height: 1.65;
  overflow-wrap: anywhere;
}

.message-bubble--user {
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  color: var(--el-text-color-primary);
  border-top-right-radius: 3px;
}

.message-bubble--ai {
  width: 100%;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  color: var(--el-text-color-primary);
  border-top-left-radius: 3px;
  box-shadow: 0 1px 2px rgb(0 0 0 / 3%);
}

.message-plain {
  white-space: pre-wrap;
  word-break: break-word;
}

.message-markdown :deep(.markdown-body) {
  font-size: 14px;
  line-height: 1.7;
  background: transparent;
}

.message-markdown :deep(.markdown-body > *:first-child) {
  margin-top: 0;
}

.message-markdown :deep(.markdown-body > *:last-child) {
  margin-bottom: 0;
}

.message-markdown :deep(blockquote) {
  margin: 8px 0;
  padding: 6px 12px;
  border-left: 3px solid var(--el-border-color-darker);
  background: var(--el-fill-color-lighter);
  border-radius: 0 4px 4px 0;
}

.message-markdown :deep(pre) {
  border-radius: 6px;
  padding: 10px 12px;
  font-size: 13px;
}

.message-markdown :deep(code) {
  padding: 1px 5px;
  border-radius: 4px;
  font-size: 0.9em;
}

.message-markdown :deep(pre code) {
  padding: 0;
  background: transparent;
}

.message-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid var(--el-border-color-extra-light);
}

.action-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 8px;
  border: 0;
  border-radius: 5px;
  background: transparent;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.2;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.action-chip:hover {
  background: var(--el-fill-color);
  color: var(--el-color-primary);
}
</style>
