<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ElMessage, ElMessageBox } from "element-plus";
import { actOnTicket, commentTicket, createTicket, getTicket, getTicketOptions, listTickets, runTicketAutomationCheck, type TicketOptions, type TicketRow } from "@plugins/tkt/web/src/api/tkt";
import { getHttpErrorMessage } from "@/utils/http";

defineOptions({ name: "TktTicketList" });
const route = useRoute();
const router = useRouter();
const loading = ref(false);
const saving = ref(false);
const detailLoading = ref(false);
const rows = ref<TicketRow[]>([]);
const total = ref(0);
const selected = ref<TicketRow>();
const detailOpen = ref(false);
const createOpen = ref(false);
const page = ref(1);
const options = ref<TicketOptions>({ statuses: [], priorities: [], types: [], assignees: [] });
const filters = reactive({ keyword: "", status_code: "", ticket_type_code: "", priority_code: "", mine: false });
const form = reactive({ ticket_type_code: "service_request", title: "", description: "", priority_code: "normal", due_at: "", owner_user_id: "" });
const comment = ref("");
const statusTag = computed(() => (status: string) => ["completed", "closed"].includes(status) ? "success" : ["cancelled", "rejected"].includes(status) ? "info" : status === "pending_review" ? "warning" : "primary");

async function load() {
  loading.value = true;
  try { const response = await listTickets({ ...filters, page: page.value, page_size: 20 }); rows.value = response.data.items; total.value = response.data.total; }
  catch (error) { ElMessage.error(getHttpErrorMessage(error, "工单加载失败")); }
  finally { loading.value = false; }
}
async function openDetail(row: TicketRow) {
  detailOpen.value = true; detailLoading.value = true;
  try { selected.value = (await getTicket(row.id)).data; await router.replace({ query: { id: row.id } }); }
  catch (error) { ElMessage.error(getHttpErrorMessage(error, "工单详情加载失败")); }
  finally { detailLoading.value = false; }
}
async function create() {
  if (!form.title.trim()) return ElMessage.warning("请填写工单标题");
  if (!form.owner_user_id) return ElMessage.warning("请选择责任人");
  saving.value = true;
  try { const response = await createTicket({ ...form, due_at: form.due_at || undefined }); ElMessage.success("工单已创建，并已向负责人发送待办"); createOpen.value = false; form.title = ""; form.description = ""; await load(); await openDetail(response.data); }
  catch (error) { ElMessage.error(getHttpErrorMessage(error, "创建工单失败")); }
  finally { saving.value = false; }
}
async function act(action: string) {
  if (!selected.value) return;
  try {
    const note = action === "submit" || action === "reject" ? (await ElMessageBox.prompt("请填写办理说明", "提交操作", { inputType: "textarea", inputValidator: value => !!value?.trim() || "请填写说明" })).value : undefined;
    await actOnTicket(selected.value.id, { action, version_no: selected.value.version_no, note }); ElMessage.success("工单状态已更新"); await load(); await openDetail(selected.value);
  } catch (error) { if (error !== "cancel") ElMessage.error(getHttpErrorMessage(error, "操作失败，请刷新后重试")); }
}
async function addComment() {
  if (!selected.value || !comment.value.trim()) return;
  try { await commentTicket(selected.value.id, { content: comment.value }); comment.value = ""; selected.value = (await getTicket(selected.value.id)).data; ElMessage.success("评论已添加"); }
  catch (error) { ElMessage.error(getHttpErrorMessage(error, "评论失败")); }
}
async function checkByAi() {
  if (!selected.value) return;
  try { const result = await runTicketAutomationCheck(selected.value.id); ElMessage.success(result.data.auto_completed ? "AI 已确认并完成待办" : result.data.summary); selected.value = (await getTicket(selected.value.id)).data; }
  catch (error) { ElMessage.error(getHttpErrorMessage(error, "自动检查失败")); }
}
function resetForm() { form.ticket_type_code = options.value.types[0]?.code || "service_request"; form.title = ""; form.description = ""; form.priority_code = "normal"; form.due_at = ""; form.owner_user_id = ""; }
onMounted(async () => { try { options.value = (await getTicketOptions()).data; await load(); if (typeof route.query.id === "string") { const row = rows.value.find(item => item.id === route.query.id); if (row) await openDetail(row); } } catch (error) { ElMessage.error(getHttpErrorMessage(error, "工单页面初始化失败")); } });
</script>

<template>
  <div class="page-content">
    <el-card shadow="never" class="mb-4"><div class="flex items-center justify-between gap-4"><div><h2 class="m-0 text-xl font-semibold">工单列表</h2><p class="mt-2 mb-0 text-sm text-[var(--el-text-color-secondary)]">统一管理报修、服务请求、巡检整改和行政事项。</p></div><el-button type="primary" @click="resetForm(); createOpen = true"><el-icon><Plus /></el-icon>新建工单</el-button></div></el-card>
    <el-card shadow="never">
      <el-form :inline="true" class="mb-2" @submit.prevent="load"><el-form-item label="关键词"><el-input v-model="filters.keyword" placeholder="工单号、标题" clearable @keyup.enter="load" /></el-form-item><el-form-item label="状态"><el-select v-model="filters.status_code" clearable placeholder="全部" class="w-32"><el-option v-for="item in options.statuses" :key="item.code" :label="item.name" :value="item.code" /></el-select></el-form-item><el-form-item label="类型"><el-select v-model="filters.ticket_type_code" clearable placeholder="全部" class="w-40"><el-option v-for="item in options.types" :key="item.code" :label="item.name" :value="item.code" /></el-select></el-form-item><el-form-item><el-checkbox v-model="filters.mine">只看我的</el-checkbox></el-form-item><el-form-item><el-button type="primary" plain @click="page = 1; load()">查询</el-button></el-form-item></el-form>
      <el-table v-loading="loading" :data="rows" stripe><el-table-column prop="ticket_no" label="工单号" width="170" /><el-table-column prop="title" label="标题" min-width="260" show-overflow-tooltip /><el-table-column prop="ticket_type_name" label="类型" width="120" /><el-table-column prop="priority_name" label="优先级" width="90" /><el-table-column label="状态" width="110"><template #default="scope"><el-tag :type="statusTag(scope.row.status_code)">{{ scope.row.status_name }}</el-tag></template></el-table-column><el-table-column prop="requester_name" label="发起人" width="110" /><el-table-column prop="updated_at" label="更新时间" width="180" /><el-table-column label="操作" width="100" fixed="right"><template #default="scope"><el-button link type="primary" @click="openDetail(scope.row as TicketRow)">详情</el-button></template></el-table-column></el-table>
      <div class="flex justify-end mt-4"><el-pagination v-model:current-page="page" :page-size="20" layout="total, prev, pager, next" :total="total" @current-change="load" /></div>
    </el-card>
    <el-drawer v-model="detailOpen" title="工单详情" size="560px"><el-skeleton v-if="detailLoading" :rows="8" animated /><template v-else-if="selected"><div class="flex items-start justify-between gap-3"><div><div class="text-xs text-[var(--el-text-color-secondary)]">{{ selected.ticket_no }} · {{ selected.ticket_type_name }}</div><h2 class="mt-2 mb-0 text-lg">{{ selected.title }}</h2></div><el-tag :type="statusTag(selected.status_code)">{{ selected.status_name }}</el-tag></div><div class="mt-5 flex flex-wrap gap-2"><el-button v-if="['assigned', 'open'].includes(selected.status_code)" type="primary" @click="act('accept')">开始处理</el-button><el-button v-if="selected.status_code === 'in_progress'" type="primary" @click="act('submit')">提交验收</el-button><el-button v-if="selected.status_code === 'pending_review'" type="success" @click="act('approve')">验收通过</el-button><el-button v-if="selected.status_code === 'pending_review'" type="warning" @click="act('reject')">退回处理</el-button><el-button type="info" plain @click="checkByAi">运行 AI 检查</el-button></div><el-descriptions :column="1" border class="mt-5"><el-descriptions-item label="描述">{{ selected.description || "—" }}</el-descriptions-item><el-descriptions-item label="发起人">{{ selected.requester_name || "—" }}</el-descriptions-item><el-descriptions-item label="截止时间">{{ selected.due_at || "未设置" }}</el-descriptions-item><el-descriptions-item label="负责人">{{ selected.assignments?.filter(item => item.role_code === 'owner').map(item => item.user_name).join('、') || "—" }}</el-descriptions-item></el-descriptions><el-divider content-position="left">进度记录</el-divider><el-timeline><el-timeline-item v-for="event in selected.events || []" :key="event.id" :timestamp="event.created_at">{{ event.note || event.event_type_code }}</el-timeline-item></el-timeline><el-divider content-position="left">评论</el-divider><div class="flex gap-2"><el-input v-model="comment" type="textarea" :rows="2" placeholder="添加内部评论" /><el-button type="primary" @click="addComment">发送</el-button></div><div v-for="item in selected.comments || []" :key="item.id" class="mt-3 rounded bg-[var(--el-fill-color-light)] p-3"><div class="text-xs text-[var(--el-text-color-secondary)]">{{ item.author_name || "用户" }} · {{ item.created_at }}</div><div class="mt-1">{{ item.content }}</div></div></template></el-drawer>
    <el-dialog v-model="createOpen" title="新建工单" width="620px"><el-form label-width="90px"><el-form-item label="工单类型"><el-select v-model="form.ticket_type_code" class="w-full"><el-option v-for="item in options.types" :key="item.code" :label="item.name" :value="item.code" /></el-select></el-form-item><el-form-item label="责任人" required><el-select v-model="form.owner_user_id" class="w-full" filterable placeholder="请选择负责处理此工单的人员"><el-option v-for="item in options.assignees" :key="item.id" :label="item.department_name ? `${item.name}（${item.department_name}）` : item.name" :value="item.id" /></el-select></el-form-item><el-form-item label="标题" required><el-input v-model="form.title" maxlength="256" show-word-limit /></el-form-item><el-form-item label="优先级"><el-radio-group v-model="form.priority_code"><el-radio-button v-for="item in options.priorities" :key="item.code" :label="item.code">{{ item.name }}</el-radio-button></el-radio-group></el-form-item><el-form-item label="截止时间"><el-date-picker v-model="form.due_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ssZ" placeholder="可选" /></el-form-item><el-form-item label="说明"><el-input v-model="form.description" type="textarea" :rows="5" maxlength="20000" /></el-form-item></el-form><template #footer><el-button @click="createOpen = false">取消</el-button><el-button type="primary" :loading="saving" @click="create">创建并派发待办</el-button></template></el-dialog>
  </div>
</template>
