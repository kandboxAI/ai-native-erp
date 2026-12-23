<script setup lang="ts">
import {
  noticeState as state,
  enableNotices,
  openRecentNotice,
  refreshNotices,
  testNotice,
} from "@/utils/browserNotify";

const origin = window.location.origin;
const hints = {
  insecure: "请使用 HTTPS 或本机 localhost 地址访问。",
  unsupported: "当前浏览器不支持桌面通知。",
  denied: "通知已被阻止。请在地址栏左侧的站点权限中允许通知，再刷新页面。",
  default: "尚未授权，当前只显示页面提醒。",
  granted: "当前站点已允许桌面通知。",
};
</script>

<template>
  <el-popover
    trigger="click"
    placement="bottom-end"
    :width="340"
    @show="refreshNotices"
  >
    <template #reference>
      <el-button
        :type="
          state.failed || state.permission === 'denied' ? 'warning' : 'default'
        "
        plain
      >
        桌面通知{{
          state.failed
            ? " · 同步失败"
            : state.permission === "granted"
              ? ""
              : " · 未开启"
        }}
      </el-button>
    </template>
    <div class="notice-status">
      <strong>{{ origin }}</strong>
      <span>{{ hints[state.permission] }}</span>
      <span v-if="state.feedback">{{ state.feedback }}</span>
      <el-divider />
      <el-text v-if="state.failed" type="danger"
        >读取业务提醒失败，请稍后重试。</el-text
      >
      <span v-if="state.checked">上次同步 {{ state.checked }}</span>
      <div v-if="state.items.length" class="notice-list">
        <button
          type="button"
          v-for="item in state.items"
          :key="item.id"
          @click="openRecentNotice(item)"
        >
          {{ item.body }}
        </button>
      </div>
      <span v-else-if="!state.failed">{{
        state.checked ? "当前账号暂无业务提醒" : "正在检查业务提醒…"
      }}</span>
      <div>
        <el-button
          v-if="state.permission === 'default'"
          type="primary"
          @click="enableNotices"
          >开启桌面通知</el-button
        >
        <el-button
          v-if="state.permission === 'granted'"
          type="primary"
          @click="testNotice"
          >测试通知</el-button
        >
        <el-button :disabled="state.loading" @click="refreshNotices"
          >立即同步</el-button
        >
      </div>
    </div>
  </el-popover>
</template>

<style scoped>
.notice-status {
  display: grid;
  gap: 10px;
  overflow-wrap: anywhere;
}
.notice-status .el-divider {
  margin: 2px 0;
}
.notice-list {
  max-height: 210px;
  overflow-y: auto;
}
.notice-list button {
  display: block;
  width: 100%;
  padding: 6px 0;
  text-align: left;
  color: var(--el-color-primary);
  background: none;
  border: none;
  cursor: pointer;
}
.notice-list button:hover {
  text-decoration: underline;
}
</style>
