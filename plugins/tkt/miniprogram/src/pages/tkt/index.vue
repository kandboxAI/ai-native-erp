<script setup lang="ts">
import { ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import { requestApi } from "@/api/client";
const status = ref("正在检查插件入口");
onShow(async () => { try { await requestApi({ path: "/api/tkt/status" }); status.value = "插件入口已接通，业务功能待实现"; } catch { status.value = "入口不可访问，请检查权限和租户启用状态"; } });
</script>
<template><view class="page-shell"><view class="page-title">工单</view><text>{{ status }}</text><view class="page-note">统一处理报修、服务请求和巡检整改；创建工单后，负责人会收到待办。</view></view></template>
