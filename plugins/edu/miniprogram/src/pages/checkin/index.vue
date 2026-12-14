<template>
  <view class="page-shell placeholder-page">
    <view class="placeholder-card card">
      <view class="placeholder-icon">签</view>
      <text class="placeholder-tag">功能说明</text>
      <text class="placeholder-title">教职工签到尚未接入</text>
      <text class="placeholder-copy">
        本插件的学生考勤由教师通过课堂点名登记。此页面不提供本地模拟打卡。
      </text>
      <view class="placeholder-note">
        <view class="note-dot" />
        <text>请从已授权的考勤入口进入实际业务页面</text>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.placeholder-page {
  display: flex;
  min-height: 100vh;
  align-items: flex-start;
  justify-content: center;
  padding-top: 90rpx;
}

.placeholder-card {
  display: flex;
  width: 100%;
  min-height: 500rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 54rpx 40rpx;
  text-align: center;
}

.placeholder-icon {
  display: flex;
  width: 94rpx;
  height: 94rpx;
  align-items: center;
  justify-content: center;
  color: var(--hq-primary);
  background: var(--hq-primary-soft);
  border-radius: 30rpx;
  font-size: 36rpx;
  font-weight: 750;
}

.placeholder-tag {
  margin-top: 24rpx;
  padding: 6rpx 14rpx;
  color: var(--hq-primary);
  background: var(--hq-primary-soft);
  border-radius: 99rpx;
  font-size: 20rpx;
}

.placeholder-title {
  margin-top: 18rpx;
  color: var(--hq-ink);
  font-size: 32rpx;
  font-weight: 750;
}

.placeholder-copy {
  max-width: 560rpx;
  margin-top: 18rpx;
  color: var(--hq-body);
  font-size: 24rpx;
  line-height: 1.75;
}

.placeholder-note {
  display: flex;
  align-items: center;
  margin-top: 34rpx;
  padding: 17rpx 20rpx;
  color: var(--hq-muted);
  background: #f6f8fb;
  border-radius: 18rpx;
  font-size: 21rpx;
}

.note-dot {
  width: 9rpx;
  height: 9rpx;
  margin-right: 11rpx;
  background: var(--hq-warning);
  border-radius: 50%;
}
</style>
