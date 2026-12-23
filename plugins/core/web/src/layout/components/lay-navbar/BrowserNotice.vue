<script setup lang="ts">
import { computed, ref } from "vue";
import Bell from "~icons/ri/notification-3-line";
import channels from "virtual:browser-notices";
import { hasPerms } from "@/utils/auth";
import {
  noticeState as state,
  clearNotices,
  enableNotices,
  openRecentNotice,
  refreshNotices,
  testNotice,
} from "@/utils/browserNotify";

const emit = defineEmits<{ visibleChange: [visible: boolean] }>();
const popover = ref<{ hide: () => void }>();
const available = computed(() =>
  channels.some((source) => hasPerms(source.permission)),
);
const title = computed(() => {
  const status = state.failed
    ? "同步失败"
    : state.permission === "granted"
      ? "已开启"
      : "未开启";
  return `桌面通知（${status}），${state.items.length} 条业务提醒`;
});
function showPanel() {
  emit("visibleChange", true);
  void refreshNotices();
}
function openItem(item: (typeof state.items)[number]) {
  popover.value?.hide();
  openRecentNotice(item);
}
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
    v-if="available"
    ref="popover"
    trigger="click"
    placement="bottom-end"
    width="min(360px, 94vw)"
    @before-enter="showPanel"
    @after-leave="emit('visibleChange', false)"
  >
    <template #reference>
      <button
        type="button"
        class="notice-trigger navbar-bg-hover"
        :title="title"
        :aria-label="title"
      >
        <IconifyIconOffline :icon="Bell" />
        <span
          v-if="state.failed || state.items.length"
          class="notice-count"
          aria-hidden="true"
        >
          {{
            state.failed
              ? "!"
              : state.items.length > 99
                ? "99+"
                : state.items.length
          }}
        </span>
      </button>
    </template>
    <div class="notice-status">
      <div class="notice-heading">
        <strong>桌面通知</strong>
        <el-button
          type="primary"
          link
          :disabled="!state.items.length"
          title="清空当前账号在本浏览器中的提醒，保留工作台待办"
          @click="clearNotices"
          >清空</el-button
        >
      </div>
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
          @click="openItem(item)"
        >
          <strong>{{ item.title }}</strong>
          <span>{{ item.body }}</span>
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
.notice-trigger {
  position: relative;
  display: grid;
  flex: 0 0 40px;
  height: 100%;
  padding: 0;
  font-size: 17px;
  color: inherit;
  cursor: pointer;
  background: transparent;
  border: 0;
  place-items: center;
}
.notice-count {
  position: absolute;
  top: calc(50% - 16px);
  left: 53%;
  min-width: 15px;
  padding: 0 4px;
  font-size: 10px;
  line-height: 15px;
  color: white;
  background: var(--el-color-danger);
  border-radius: 10px;
}
.notice-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.notice-status {
  display: grid;
  gap: 10px;
  max-height: 72vh;
  overflow-y: auto;
  line-height: 1.5;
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
  display: grid;
  gap: 2px;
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
