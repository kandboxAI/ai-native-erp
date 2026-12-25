<script setup lang="ts">
import { computed, ref } from "vue";
import Bell from "~icons/ri/notification-3-line";
import channels from "virtual:browser-notices";
import { hasPerms } from "@/utils/auth";
import {
  noticeState as state,
  clearNotices,
  readAllNotices,
  showNotices,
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
  return `桌面通知（${status}），${state.unread} 条未读提醒`;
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
          v-if="state.failed || state.unread"
          class="notice-count"
          aria-hidden="true"
        >
          {{ state.failed ? "!" : state.unread > 99 ? "99+" : state.unread }}
        </span>
      </button>
    </template>
    <div class="notice-status">
      <div class="notice-heading">
        <strong>消息提醒</strong>
        <div>
          <el-button
            type="primary"
            link
            :disabled="!state.unread || state.updating"
            @click="readAllNotices"
            >全部已读</el-button
          >
          <el-popconfirm
            title="清空本账号所有已读和未读提醒？所有设备同步清空，工作台待办保留。"
            confirm-button-text="清空"
            cancel-button-text="取消"
            :width="260"
            @confirm="clearNotices"
          >
            <template #reference>
              <el-button
                type="danger"
                link
                :disabled="
                  state.updating || (!state.total && state.filter === 'all')
                "
                >清空提醒</el-button
              >
            </template>
          </el-popconfirm>
        </div>
      </div>
      <span>{{ hints[state.permission] }}</span>
      <span v-if="state.feedback">{{ state.feedback }}</span>
      <el-divider />
      <el-text v-if="state.failed" type="danger"
        >读取业务提醒失败，请稍后重试。</el-text
      >
      <span v-if="state.checked">上次同步 {{ state.checked }}</span>
      <el-radio-group
        :model-value="state.filter"
        size="small"
        @change="(value) => showNotices(value as typeof state.filter)"
      >
        <el-radio-button value="all">全部</el-radio-button>
        <el-radio-button value="unread"
          >未读 ({{ state.unread }})</el-radio-button
        >
        <el-radio-button value="read">已读</el-radio-button>
      </el-radio-group>
      <div v-if="state.items.length" class="notice-list">
        <button
          type="button"
          v-for="item in state.items"
          :key="item.id"
          @click="openItem(item)"
        >
          <strong :class="{ read: item.status === 'read' }">{{
            item.title
          }}</strong>
          <small
            >{{ item.status === "read" ? "已读" : "未读" }} ·
            {{ new Date(item.occurred_at).toLocaleString() }}</small
          >
          <span>{{ item.body }}</span>
        </button>
      </div>
      <span v-else-if="!state.failed">{{
        state.checked ? "暂无符合条件的提醒" : "正在检查业务提醒…"
      }}</span>
      <el-pagination
        v-if="state.total > 10"
        size="small"
        layout="prev, pager, next"
        :pager-count="5"
        :page-size="10"
        :total="state.total"
        :current-page="state.page"
        @current-change="(page) => showNotices(state.filter, page)"
      />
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
          >刷新</el-button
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
.notice-list small,
.notice-list .read {
  color: var(--el-text-color-secondary);
  font-weight: normal;
}
.notice-list button:hover {
  text-decoration: underline;
}
</style>
