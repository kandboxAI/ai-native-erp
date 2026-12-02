<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { listTicketTypes, saveTicketType } from "@plugins/tkt/web/src/api/tkt";
import { getHttpErrorMessage } from "@/utils/http";

const rows = ref<Array<{ code: string; name: string; description: string; automation_policy_key: string; source: string }>>([]);
const loading = ref(false);
const dialog = ref(false);
const form = ref({ type_code: "", type_name: "", description: "", automation_policy_key: "human_required" });
async function load() { loading.value = true; try { rows.value = (await listTicketTypes()).data; } catch (error) { ElMessage.error(getHttpErrorMessage(error, "类型加载失败")); } finally { loading.value = false; } }
async function save() { try { await saveTicketType(form.value); dialog.value = false; ElMessage.success("工单类型已保存"); await load(); } catch (error) { ElMessage.error(getHttpErrorMessage(error, "保存失败")); } }
onMounted(load);
</script>
<template><div class="page-content"><el-card shadow="never"><div class="flex items-center justify-between"><div><h2 class="m-0 text-xl font-semibold">工单类型</h2><p class="mt-2 mb-0 text-sm text-[var(--el-text-color-secondary)]">配置类型字段和 AI 自动检查策略。</p></div><el-button type="primary" @click="form = { type_code: '', type_name: '', description: '', automation_policy_key: 'human_required' }; dialog = true">新增类型</el-button></div></el-card><el-card shadow="never" class="mt-4"><el-table v-loading="loading" :data="rows" stripe><el-table-column prop="code" label="编码" width="200" /><el-table-column prop="name" label="名称" width="180" /><el-table-column prop="description" label="说明" min-width="280" /><el-table-column prop="automation_policy_key" label="自动检查策略" width="180" /><el-table-column prop="source" label="来源" width="100" /></el-table></el-card><el-dialog v-model="dialog" title="保存工单类型" width="520px"><el-form label-width="110px"><el-form-item label="编码"><el-input v-model="form.type_code" /></el-form-item><el-form-item label="名称"><el-input v-model="form.type_name" /></el-form-item><el-form-item label="说明"><el-input v-model="form.description" type="textarea" /></el-form-item><el-form-item label="检查策略"><el-select v-model="form.automation_policy_key"><el-option label="仅建议" value="advisory" /><el-option label="允许自动完成" value="auto_complete" /><el-option label="必须人工确认" value="human_required" /></el-select></el-form-item></el-form><template #footer><el-button @click="dialog = false">取消</el-button><el-button type="primary" @click="save">保存</el-button></template></el-dialog></div></template>
