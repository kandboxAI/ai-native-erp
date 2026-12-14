<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { hasPermission } from "@/utils/permissions";
import { getPortraitDetail, type PortraitDetail } from "@plugins/edu/miniprogram/src/api/studentPortrait";
import { portraitGrowthSections, usePortraitArchive } from "@plugins/edu/miniprogram/src/api/portraitDisplay";

const props = defineProps<{ studentId: string; inSession?: boolean }>();
const detail = ref<PortraitDetail>();
const portrait = computed(() => detail.value?.latest);
const tab = ref<"growth" | "archive">("growth");
const { studentFacts, metrics, archiveCards } = usePortraitArchive(() => detail.value, true);
const open = ref(false);
const loading = ref(false);
const failed = ref(false);
const canRead = computed(() => !!props.studentId && hasPermission("student_portrait:mobile"));
const growthSections = computed(() => portraitGrowthSections(portrait.value));

watch(
  () => [props.studentId, canRead.value] as const,
  async ([studentId, allowed], _, onCleanup) => {
    let current = true;
    onCleanup(() => { current = false; });
    open.value = false;
    detail.value = undefined;
    tab.value = "growth";
    failed.value = false;
    loading.value = allowed;
    if (!allowed) return;
    try {
      const result = await getPortraitDetail(studentId);
      if (current) detail.value = result;
    } catch {
      if (current) failed.value = true;
    } finally {
      if (current) loading.value = false;
    }
  },
  { immediate: true },
);
</script>

<template>
  <view class="portrait-card" :class="{ 'in-session': inSession }">
    <view v-if="inSession" class="portrait-heading">学生AI成长画像</view>
    <button v-else class="portrait-heading portrait-toggle" :disabled="!detail"
      :aria-expanded="open" @tap="open = !open">
      <text>学生AI成长画像</text>
      <text v-if="detail" class="portrait-action">{{ open ? "收起画像" : "查看画像" }}</text>
    </button>
    <template v-if="detail && (inSession || open)">
      <view class="portrait-tabs">
        <button :class="{ selected: tab === 'growth' }" @tap="tab = 'growth'">成长研判</button>
        <button :class="{ selected: tab === 'archive' }" @tap="tab = 'archive'">在校数据</button>
      </view>
      <scroll-view scroll-y class="portrait-scroll">
        <view class="portrait-content">
          <text v-if="portrait?.requires_regeneration" class="portrait-hint">画像取数范围已变化，当前为历史画像，请重新生成。</text>
          <view v-if="tab === 'growth'">
            <view v-for="section in growthSections" :key="section.kind" class="data-group">
              <text class="data-title">{{ section.title }}</text>
              <text v-if="!section.items.length" class="muted">{{ portrait ? section.empty : "该学生暂无成长画像" }}</text>
              <text v-for="(item, index) in section.items" :key="index" class="data-copy">• {{ item }}</text>
            </view>
          </view>
          <view v-else>
            <view class="data-group">
              <text class="data-title">学籍信息</text>
              <text class="data-copy">{{ [detail.student.student_name, detail.student.student_no, detail.student.class_name, detail.student.major_name].filter(Boolean).join(" · ") }}</text>
              <text v-for="fact in studentFacts" :key="fact.label" class="data-copy">{{ fact.label }} {{ fact.value }}</text>
            </view>
            <view class="metrics">
              <view v-for="metric in metrics" :key="metric.title">
                <text class="data-title">{{ metric.value }}</text>
                <text class="muted">{{ metric.title }}</text>
              </view>
            </view>
            <view v-for="group in archiveCards" :key="group.title" class="data-group">
              <text class="data-title">{{ group.title }}</text>
              <text v-if="!group.rows.length" class="muted">{{ group.empty || "暂无记录" }}</text>
              <view v-for="(row, index) in group.rows" :key="index" class="data-copy">
                <text>{{ row.title || "—" }}</text>
                <text v-if="row.meta" class="muted" :class="{ failed: 'failed' in row && row.failed }">{{ row.meta }}</text>
              </view>
            </view>
          </view>
        </view>
      </scroll-view>
    </template>
    <text v-else-if="!detail" class="portrait-hint">{{
      loading ? "正在读取学生画像…" : failed ? "暂时无法读取学生画像" :
      !studentId ? "选择学生后查看成长画像" : !canRead ? "需要学生画像查看权限" : "该学生暂无成长画像"
    }}</text>
  </view>
</template>

<style scoped>
.portrait-card {
  margin-bottom: 24rpx;
  border: 1rpx solid #dce8fa;
  border-radius: 18rpx;
  overflow: hidden;
  background: #f6f9ff;
}
.portrait-heading {
  margin: 0;
  padding: 22rpx;
  background: #1768c3;
  color: #fff;
  font-size: 27rpx;
  font-weight: 600;
  line-height: 1.4;
}
.portrait-toggle {
  display: flex;
  width: 100%;
  justify-content: space-between;
  gap: 16rpx;
  border-radius: 0;
  text-align: left;
}
.portrait-toggle::after { border: 0; }
.portrait-toggle[disabled], .in-session .portrait-heading { background: #e9f2fc; color: #20548c; }
.portrait-action { font-size: 24rpx; font-weight: 400; }
.portrait-hint, .portrait-content { display: block; padding: 18rpx 22rpx; }
.portrait-hint { color: #718299; font-size: 22rpx; }
.portrait-scroll { height: 520rpx; max-height: 44vh; background: #fff; }
.portrait-tabs, .metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10rpx; }
.portrait-tabs { padding: 8rpx 16rpx; flex: none; }
.portrait-tabs button { margin: 0; padding: 0; color: #435a74; background: transparent; font-size: 24rpx; line-height: 54rpx; }
.portrait-tabs button::after { border: 0; }
.portrait-tabs .selected { color: #1859a9; background: #e6effd; font-weight: 600; }
.data-group { padding: 14rpx 0; border-bottom: 1rpx solid #e4ecf7; }
.data-title, .data-copy, .muted { display: block; overflow-wrap: anywhere; line-height: 1.55; }
.data-title { color: #203c5c; font-size: 26rpx; font-weight: 600; }
.data-copy { margin-top: 8rpx; color: #304c6a; font-size: 25rpx; white-space: pre-wrap; }
.muted { color: #637791; font-size: 22rpx; }
.failed { color: #bd303a; }
.metrics { margin-top: 12rpx; padding: 14rpx; background: #f2f6fc; border-radius: 12rpx; }
.in-session { display: flex; flex-direction: column; box-sizing: border-box; height: 100%; margin: 0; }
.in-session .portrait-scroll { flex: 1; height: 0; max-height: none; }
</style>
