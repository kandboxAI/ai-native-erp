<script setup lang="ts">
import { ref } from "vue";
import { getHttpErrorMessage } from "@/utils/http";
import { ElMessage, ElMessageBox } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { useUserStoreHook } from "@/store/modules/user";
import { useSampleApi, type BankEvidence } from "@plugins/mini/web/src/api/mini";

const props = defineProps<{ bank: BankEvidence; entryId?: string }>();
const user = useUserStoreHook();
const api = useSampleApi();
const downloading = ref(false);

const sharing = ref(false);
async function share() {
  if (!props.entryId || sharing.value) return;
  sharing.value = true;
  try {
    await ElMessageBox.confirm("将提交整份 Excel（包括交易对方、账号等原始信息）。发布后知识引擎可处理整份文件，财务知识库授权人员可查阅。", "提交财务知识库", {confirmButtonText:"确认提交"});
    const result = await api.bank.share(props.entryId);
    if (result.code !== 0) throw new Error(result.message);
    ElMessage.success(result.data.existing ? "该原件已关联财务知识库" : "原件已提交，请在财务知识库查看发布状态");
  } catch (e) {
    if (e !== "cancel" && e !== "close") ElMessage.error(getHttpErrorMessage(e, "提交失败"));
  } finally { sharing.value = false; }
}

async function download() {
  if (!props.entryId || downloading.value) return;
  downloading.value = true;
  try {
    const { blob, name } = await api.bank.download(props.entryId);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  } catch {
    ElMessage.error("原件下载失败，请检查原件权限和文件存储");
  } finally {
    downloading.value = false;
  }
}
</script>

<template>
  <el-popover trigger="click" :width="380" placement="left" title="银行交易明细">
    <template #reference>
      <el-button link type="primary">银行明细</el-button>
    </template>
    <el-descriptions :column="1" size="small" border class="bank-evidence">
      <el-descriptions-item :label="entryId ? '首次导入行号' : '原表行号'">{{ bank.row_no }}</el-descriptions-item>
      <el-descriptions-item label="交易时间">{{ bank.occurred_at }}</el-descriptions-item>
      <el-descriptions-item label="凭证号">{{ bank.voucher_no || "—" }}</el-descriptions-item>
      <el-descriptions-item label="对方">{{ bank.counterparty || "—" }}</el-descriptions-item>
      <el-descriptions-item label="对方行号">{{ bank.counterparty_bank_no || "—" }}</el-descriptions-item>
      <el-descriptions-item label="银行摘要">{{ bank.bank_summary || "—" }}</el-descriptions-item>
      <el-descriptions-item label="银行用途">{{ bank.bank_purpose || "—" }}</el-descriptions-item>
      <el-descriptions-item label="交易后余额">{{ bank.balance }} 元</el-descriptions-item>
      <el-descriptions-item label="个性化信息">{{ bank.bank_extra_masked || "—" }}</el-descriptions-item>
    </el-descriptions>
    <div v-if="entryId" class="mt-3">
        <ActionButton v-if="user.permissions.includes('mini:bank:archive')" intent="download"
          size="small" :loading="downloading" @click="download">下载整份银行原件</ActionButton>
        <span v-else>需要银行原件权限才能下载</span>
        <el-button v-if="user.permissions.includes('mini:bank:archive') && user.permissions.includes('knowledge:authorization:manage')"
          link type="primary" :loading="sharing" @click="share">提交财务知识库</el-button>
    </div>
  </el-popover>
</template>

<style scoped>
.bank-evidence {
  max-height: 55vh;
  overflow: auto;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.bank-evidence :deep(.el-descriptions__label) {
  width: 96px;
}
</style>
