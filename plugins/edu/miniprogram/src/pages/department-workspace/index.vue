<script setup lang="ts">
import { onShow } from "@dcloudio/uni-app";
import { computed, ref } from "vue";
import AppTabBar from "@/components/AppTabBar.vue";
import MenuStatus from "@/components/MenuStatus.vue";
import ServiceIcon from "@/components/ServiceIcon.vue";
import FavoriteToggle from "@/components/FavoriteToggle.vue";
import { bootstrapStore } from "@/store/app";
import { menuStore } from "@/store/menus";

bootstrapStore();

const services = menuStore.services;
const keyword = ref("");
const query = computed(() => keyword.value.trim().toLowerCase());
const filteredServices = computed(() => {
  if (!query.value) return services.value;
  return services.value.filter(item =>
    [item.title, item.desc, item.groupName].some(value =>
      value?.toLowerCase().includes(query.value),
    ),
  );
});

onShow(() => {
  void menuStore.refresh();
});
</script>

<template>
  <view class="page-shell workspace-page">
    <view class="workspace-hero">
      <view class="workspace-icon"><ServiceIcon src="/static/service-icons/workspace-white.png" /></view>
      <view class="grow">
        <text class="workspace-title">应用</text>
        <text class="workspace-copy">点击右侧星标，添加或取消常用</text>
      </view>
      <text v-if="services.length" class="workspace-count">{{ services.length }} 项</text>
    </view>

    <view class="search-bar card">
      <view class="search-icon" />
      <input
        v-model="keyword"
        class="search-input"
        type="text"
        confirm-type="search"
        placeholder="搜索应用名称或功能"
        aria-label="搜索应用"
      />
      <view v-if="keyword" class="search-clear" @tap="keyword = ''">清除</view>
    </view>

    <MenuStatus />
    <view v-if="menuStore.state.favoritesError" class="favorites-error" @tap="menuStore.refresh(true)">
      {{ menuStore.state.favoritesError }}，点击重试
    </view>

    <view v-if="filteredServices.length" class="workspace-grid">
      <view
        v-for="item in filteredServices"
        :key="item.url"
        class="workspace-card pressable"
        @tap="menuStore.open(item.url)"
      >
        <view class="favorite-corner" @tap.stop>
          <FavoriteToggle :menu-id="item.id" :title="item.title" />
        </view>
        <view class="service-icon" :class="`service-icon--${item.tone}`">
          <ServiceIcon :src="item.icon" />
        </view>
        <view class="grow">
          <text class="service-title">{{ item.title }}</text>
          <text class="service-copy">{{ item.desc }}</text>
        </view>
      </view>
    </view>

    <view v-if="query && services.length && !filteredServices.length" class="search-empty">
      <text class="search-empty-title">未找到匹配的应用</text>
      <text>试试其他关键词，或清除搜索查看全部应用</text>
    </view>

    <AppTabBar current="secondary" />
  </view>
</template>

<style scoped lang="scss">
.workspace-page {
  padding-top: 30rpx;
  padding-bottom: 48rpx;
}

.search-bar {
  display: flex;
  align-items: center;
  gap: 20rpx;
  margin-top: 24rpx;
  padding: 16rpx 24rpx;
}

.search-icon {
  position: relative;
  width: 28rpx;
  height: 28rpx;
  flex: 0 0 28rpx;
  margin-right: 4rpx;
  border: 3rpx solid #8a98ad;
  border-radius: 50%;
}

.search-icon::after {
  position: absolute;
  right: -9rpx;
  bottom: -5rpx;
  width: 12rpx;
  height: 3rpx;
  background: #8a98ad;
  border-radius: 3rpx;
  content: "";
  transform: rotate(45deg);
}

.search-input {
  min-width: 0;
  height: 58rpx;
  flex: 1;
  color: var(--hq-ink);
  font-size: 26rpx;
}

.search-clear {
  display: flex;
  min-height: 58rpx;
  align-items: center;
  padding: 0 8rpx;
  color: var(--hq-primary);
  font-size: 24rpx;
}

.search-empty {
  display: flex;
  flex-direction: column;
  gap: 12rpx;
  padding: 60rpx 20rpx;
  color: var(--hq-muted);
  font-size: 24rpx;
  line-height: 1.6;
  text-align: center;
}

.search-empty-title {
  color: var(--hq-ink);
  font-size: 28rpx;
  font-weight: 650;
}

.workspace-hero {
  display: flex;
  align-items: center;
  padding: 32rpx;
  color: #fff;
  background: linear-gradient(135deg, #114b9e, #1769e0 65%, #478ce9);
  border-radius: 30rpx;
  box-shadow: 0 18rpx 42rpx rgba(19, 83, 171, 0.2);
}

.workspace-icon {
  display: flex;
  width: 74rpx;
  height: 74rpx;
  flex: 0 0 74rpx;
  align-items: center;
  justify-content: center;
  margin-right: 20rpx;
  background: rgba(255, 255, 255, 0.16);
  border: 1rpx solid rgba(255, 255, 255, 0.24);
  border-radius: 22rpx;
  font-size: 27rpx;
  font-weight: 750;
}

.workspace-title,
.workspace-copy {
  display: block;
}

.workspace-title {
  font-size: 32rpx;
  font-weight: 750;
}

.workspace-copy {
  margin-top: 8rpx;
  color: rgba(255, 255, 255, 0.74);
  font-size: 21rpx;
  line-height: 1.45;
}

.workspace-count {
  flex: 0 0 auto;
  margin-left: 18rpx;
  padding: 7rpx 14rpx;
  background: rgba(255, 255, 255, 0.16);
  border-radius: 99rpx;
  font-size: 20rpx;
}

.workspace-grid {
  display: flex;
  flex-direction: column;
  gap: 16rpx;
  margin-top: 24rpx;
}

.workspace-card {
  position: relative;
  display: flex;
  align-items: center;
  min-height: 132rpx;
  padding: 24rpx 84rpx 24rpx 24rpx;
  background: #fff;
  border: 1rpx solid var(--hq-line);
  border-radius: 24rpx;
  box-shadow: 0 8rpx 24rpx rgba(22, 58, 105, 0.04);
}

.service-icon {
  display: flex;
  width: 62rpx;
  height: 62rpx;
  flex: 0 0 62rpx;
  align-items: center;
  justify-content: center;
  margin-right: 20rpx;
  color: var(--hq-primary);
  background: var(--hq-primary-soft);
  border-radius: 19rpx;
  font-size: 25rpx;
  font-weight: 750;
}

.service-icon--purple {
  color: #7952c7;
  background: #f0eaff;
}

.service-icon--orange {
  color: #dc7a13;
  background: #fff1df;
}

.service-icon--green {
  color: #15895e;
  background: #e4f7ef;
}

.service-title,
.service-copy {
  display: block;
}

.service-title {
  color: var(--hq-ink);
  font-size: 27rpx;
  font-weight: 700;
}

.service-copy {
  margin-top: 7rpx;
  color: var(--hq-muted);
  font-size: 21rpx;
  line-height: 1.45;
}

.favorite-corner {
  position: absolute;
  top: 50%;
  right: 8rpx;
  transform: translateY(-50%);
}

.favorites-error {
  padding: 20rpx;
  color: #a56813;
  font-size: 23rpx;
}
</style>
