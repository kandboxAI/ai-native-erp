<script setup lang="ts">
import { ref } from "vue";
import { onShow, onReachBottom } from "@dcloudio/uni-app";
import { listLogs, parentFacingText } from "@plugins/edu/miniprogram/src/api/eduClassLog";
import { listNotifications, readNotification } from "@/api/inbox";
import { showApiError } from "@/utils/permissions";
import AppTabBar from "@/components/AppTabBar.vue";
type FeedTab = "logs" | "portraits";
type FeedRow = {
  id: string;
  type: string;
  time: string;
  title: string;
  body: string;
  meta: string;
  unread?: boolean;
};
const activeTab = ref<FeedTab>("logs");
const rows = ref<FeedRow[]>([]),
  page = ref(1),
  total = ref(0),
  loading = ref(false);
const tabs = [
  { key: "logs", label: "班务日志" },
  { key: "portraits", label: "学生画像" },
] as const;
let generation = 0;
async function load(reset = true) {
  if (!reset && (loading.value || rows.value.length >= total.value)) return;
  const request = ++generation,
    next = reset ? 1 : page.value + 1;
  const tab = activeTab.value;
  if (reset) rows.value = [];
  loading.value = true;
  try {
    let items: FeedRow[];
    let count: number;
    if (tab === "portraits") {
      const data = await listNotifications(next, false, 20, "student_portrait.household");
      count = data.total;
      items = data.items.map((row) => ({
        id: row.recipient_id,
        type: "学生画像",
        time: row.occurred_at || row.created_at,
        title: row.title,
        body: row.content || "",
        meta: "",
        unread: row.status_code === "unread",
      }));
    } else {
      const data = await listLogs({ page: next, page_size: 20 }, true);
      count = data.total;
      items = data.items.map((row) => ({
        id: row.id,
        type: row.log_type,
        time: row.published_at || row.date,
        title: row.title,
        body: parentFacingText(row),
        meta: [row.class_name, row.teacher, row.photos.length ? `${row.photos.length} 张照片` : ""].filter(Boolean).join(" · "),
      }));
    }
    if (request === generation) {
      rows.value = reset ? items : [...rows.value, ...items];
      total.value = count;
      page.value = next;
    }
  } catch (error) {
    if (request === generation) showApiError(error);
  } finally {
    if (request === generation) loading.value = false;
  }
}
onShow(() => load());
onReachBottom(() => load(false));
function selectTab(tab: FeedTab) {
  if (activeTab.value === tab) return;
  activeTab.value = tab;
  void load();
}
async function openDetail(row: FeedRow) {
  if (activeTab.value === "logs") {
    uni.navigateTo({ url: `/pages/parent-feed-detail/index?id=${row.id}` });
    return;
  }
  try {
    if (row.unread) await readNotification(row.id);
    if (activeTab.value !== "portraits") return;
    uni.navigateTo({ url: `/pages/notice-detail/index?recipient_id=${encodeURIComponent(row.id)}` });
  } catch (error) {
    showApiError(error);
  }
}
</script>

<template>
  <view class="page-shell">
    <view class="card hero">
      <text class="title">家校动态</text>
      <text class="hint">已绑定学生的家校动态</text>
      <view class="feed-tabs">
        <button v-for="tab in tabs" :key="tab.key" size="mini"
          :class="{ active: activeTab === tab.key }" @tap="selectTab(tab.key)">
          {{ tab.label }}
        </button>
      </view>
    </view>

    <view v-if="!rows.length" class="empty muted">
      {{ loading ? "正在加载…" : activeTab === "portraits" ? "暂无学生画像" : "暂无班务日志" }}
    </view>
    <view
      v-for="row in rows"
      :key="row.id"
      class="card row-card pressable"
      @tap="openDetail(row)"
    >
      <view class="row between">
        <text class="type">{{ row.type }}<text v-if="row.unread" class="unread"> · 未读</text></text>
        <text class="muted">{{ row.time }}</text>
      </view>
      <text class="name">{{ row.title }}</text>
      <text class="body">{{ row.body }}</text>
      <text v-if="row.meta" class="meta">{{ row.meta }}</text>
    </view>
    <AppTabBar current="home" />
  </view>
</template>

<style scoped lang="scss">
.page-shell {
  padding: 16px 16px 32px;
}
.card {
  background: #fff;
  border-radius: 16px;
  padding: 16px;
  margin-bottom: 12px;
}
.hero .title {
  display: block;
  margin-top: 6px;
  font-size: 18px;
  font-weight: 700;
}
.hero .hint,
.meta,
.muted,
.empty {
  color: #8792a3;
  font-size: 12px;
}
.hero .hint {
  display: block;
  margin-top: 8px;
}
.feed-tabs {
  display: flex;
  gap: 8px;
  margin-top: 14px;
}
.feed-tabs button {
  margin: 0;
}
.feed-tabs .active {
  color: #1769e0;
  background: #eaf2ff;
}
.unread {
  font-weight: 600;
}
.row-card .name {
  display: block;
  margin-top: 8px;
  font-size: 16px;
  font-weight: 650;
}
.row-card .body {
  display: -webkit-box;
  margin-top: 8px;
  overflow: hidden;
  color: #374151;
  font-size: 13px;
  line-height: 1.5;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.type {
  color: #1769e0;
  font-size: 12px;
}
.row.between {
  display: flex;
  justify-content: space-between;
}
.meta {
  display: block;
  margin-top: 8px;
}
.empty {
  margin-top: 48px;
  text-align: center;
}
</style>
