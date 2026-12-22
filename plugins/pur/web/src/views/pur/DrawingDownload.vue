<script setup lang="ts">
import { ref } from "vue";
import { ElMessage } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import { getHttpErrorMessage, http } from "@/utils/http";

const props = defineProps<{
  order: boolean;
  id: string;
  number: string;
  link?: boolean;
  packageUrl?: string;
}>();
const downloading = ref(false);

async function download() {
  if (downloading.value) return;
  const { order, id, number } = props;
  downloading.value = true;
  try {
    const path = order ? `orders/${id}/drawings` : `demands/${id}/drawings/zip`;
    const blob = await http.request<Blob>(
      "get",
      props.packageUrl || "/api/pur/" + path,
      {
        responseType: "blob",
      },
    );
    if (blob.type !== "application/zip" || !blob.size)
      throw new Error("未获取到图纸包");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = number + ".zip";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 30000);
  } catch (error) {
    const body = (error as { response?: { data?: unknown } })?.response?.data;
    if (body instanceof Blob && body.type.includes("json")) {
      const payload = await body
        .text()
        .then(JSON.parse)
        .catch(() => null);
      if (payload?.message) {
        ElMessage.error(payload.message);
        return;
      }
    }
    ElMessage.error(getHttpErrorMessage(error, "下载图纸包失败，请稍后重试"));
  } finally {
    downloading.value = false;
  }
}
</script>
<template>
  <el-button
    v-if="link"
    link
    type="success"
    :title="order ? '下载整张采购单的图纸' : '下载本工单的图纸'"
    :loading="downloading"
    @click="download"
  >
    下载图纸包
  </el-button>
  <ActionButton
    v-else
    intent="download"
    :title="order ? '下载整张采购单的图纸' : '下载本工单的图纸'"
    :loading="downloading"
    @click="download"
  >
    <slot>下载图纸包</slot>
  </ActionButton>
</template>
