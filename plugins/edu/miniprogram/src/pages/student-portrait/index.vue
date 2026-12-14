<script setup lang="ts">
import { ref } from "vue";
import { onReachBottom, onShow } from "@dcloudio/uni-app";
import { showApiError } from "@/utils/permissions";
import { listPortraitStudents, type PortraitStudent } from "@plugins/edu/miniprogram/src/api/studentPortrait";

const rows = ref<PortraitStudent[]>([]);
const keyword = ref("");
const loading = ref(false);
const failed = ref(false);
const page = ref(1);
const total = ref(0);
const activeKeyword = ref("");
const canSearch = ref(false);
const opening = ref(false);
let request = 0;

async function load(reset = true) {
  if (!reset && (loading.value || rows.value.length >= total.value)) return;
  const sequence = ++request;
  if (reset) activeKeyword.value = keyword.value.trim();
  const nextPage = reset ? 1 : page.value + 1;
  loading.value = true;
  failed.value = false;
  try {
    const result = await listPortraitStudents(activeKeyword.value, nextPage);
    if (sequence !== request) return;
    canSearch.value = result.can_search;
    rows.value = reset ? result.items : [...rows.value, ...result.items];
    total.value = result.total;
    page.value = nextPage;
    if (reset && !canSearch.value && result.total === 1 && result.items[0]) {
      opening.value = true;
      uni.redirectTo({
        url: detailUrl(result.items[0]),
        fail: () => { opening.value = false; },
      });
    }
  } catch (error) {
    if (sequence !== request) return;
    failed.value = true;
    if (reset) rows.value = [];
    showApiError(error);
  } finally {
    if (sequence === request) loading.value = false;
  }
}

const detailUrl = (student: PortraitStudent) => `/pages/student-portrait/detail?id=${encodeURIComponent(student.id)}`;
const open = (student: PortraitStudent) => uni.navigateTo({ url: detailUrl(student) });

onShow(() => void load());
onReachBottom(() => void load(false));
</script>

<template>
  <view class="portrait-list">
    <view class="list-inner">
      <view v-if="canSearch" class="search">
        <view class="search-icon" aria-hidden="true" />
        <input v-model="keyword" placeholder="搜索姓名或学号" confirm-type="search" @confirm="load()" />
        <button class="search-button" @tap="load()">搜索</button>
      </view>
      <view v-if="rows.length && !opening" class="list-header">
        <text>{{ canSearch ? '学生列表' : '选择学生' }}</text><text class="count">{{ total }} 人</text>
      </view>
      <view v-if="rows.length && !opening" class="student-list">
        <button v-for="student in rows" :key="student.id" class="student" hover-class="student-pressed" @tap="open(student)">
          <view class="initial">{{ student.student_name.slice(0, 1) || '学' }}</view>
          <view class="student-info">
            <text class="name">{{ student.student_name }}</text>
            <text class="student-number">{{ student.student_no }}</text>
          </view>
          <view class="chevron" aria-hidden="true" />
        </button>
      </view>
      <button v-if="failed" class="state state-action" @tap="load()">加载失败，点击重试</button>
      <view v-else-if="loading || opening" class="state">正在加载…</view>
      <view v-else-if="!rows.length" class="state">{{ activeKeyword ? '未找到匹配的学生' : '暂无可查看的学生' }}</view>
      <button v-else-if="rows.length < total" class="state state-action" @tap="load(false)">加载更多</button>
    </view>
  </view>
</template>

<style scoped>
.portrait-list { box-sizing: border-box; min-height: 100vh; padding: 32rpx 30rpx; background: #f4f7fb; color: #172c45; }
.list-inner { max-width: 700px; margin: 0 auto; }
.search, .student { display: flex; align-items: center; gap: 22rpx; }
.search { padding: 12rpx 14rpx 12rpx 26rpx; border: 1px solid #e1e9f3; border-radius: 24rpx; background: #fff; }
.search-icon { position: relative; flex: 0 0 24rpx; height: 24rpx; border: 2rpx solid #55728e; border-radius: 50%; }
.search-icon::after { content: ''; position: absolute; right: -8rpx; bottom: -3rpx; width: 11rpx; height: 2rpx; background: #55728e; transform: rotate(45deg); }
.search input { flex: 1; min-width: 0; font-size: 28rpx; }
.search-button { margin: 0; padding: 0 25rpx; border-radius: 15rpx; background: #215b9a; color: #fff; font-size: 26rpx; line-height: 62rpx; }
.search-button::after, .student::after, .state-action::after { border: 0; }
.list-header { display: flex; align-items: baseline; justify-content: space-between; margin: 36rpx 4rpx 15rpx; font-size: 29rpx; font-weight: 700; }
.count, .student-number { color: #586f88; font-size: 24rpx; font-weight: 400; }
.student-list { overflow: hidden; border: 1px solid #e1e9f3; border-radius: 25rpx; background: #fff; }
.student { width: 100%; margin: 0; padding: 23rpx 26rpx; border-radius: 0; background: #fff; color: inherit; text-align: left; line-height: 1.35; }
.student + .student { border-top: 1px solid #eef2f7; }
.student-pressed { background: #f2f6fc; }
.initial { display: flex; flex: 0 0 76rpx; height: 76rpx; align-items: center; justify-content: center; border-radius: 20rpx; background: #eaf2fc; color: #215b9a; font-size: 30rpx; font-weight: 700; }
.student-info { display: flex; flex: 1; min-width: 0; flex-direction: column; gap: 7rpx; }
.name { font-size: 29rpx; font-weight: 700; overflow-wrap: anywhere; }
.chevron { width: 12rpx; height: 12rpx; border-top: 2rpx solid #68829d; border-right: 2rpx solid #68829d; transform: rotate(45deg); }
.state { padding: 42rpx 24rpx; color: #586f88; font-size: 25rpx; text-align: center; }
.state-action { background: transparent; color: #215b9a; }
</style>
