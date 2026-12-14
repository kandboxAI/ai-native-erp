<script setup lang="ts">
import { onScopeDispose, ref, watch } from "vue";
import { onPullDownRefresh, onShow } from "@dcloudio/uni-app";
import { campaignOptions, flattenOptions, listCampaigns, type Campaign, type AdmissionOptions } from "@plugins/edu/miniprogram/src/api/eduAdmission";
import { hasPermission } from "@/utils/permissions";
import AdmissionPicker from "../admissions-info/components/AdmissionPicker.vue";
const rows = ref<Campaign[]>([]), options = ref<AdmissionOptions>({ campaign: [] });
const page = ref(1), total = ref(0), loading = ref(false), error = ref("");
const label = (key: string, value: string) => flattenOptions(options.value[key]).find(o => o.value === value)?.label || '—';
const statuses: Record<string, string> = { draft: '草稿', active: '开放', closed: '关闭' };
const statusOptions = Object.entries(statuses).map(([value, label]) => ({ value, label }));
const status = ref(""), keyword = ref(""), expandedId = ref("");
let requestNo = 0;
let appliedKeyword = "";
let searchTimer: ReturnType<typeof setTimeout> | undefined;
async function load(append = false) {
  if (append && loading.value) return;
  if (!hasPermission('admission_campaign:list')) { rows.value = []; error.value = '没有招生名额查看权限'; return; }
  const request = ++requestNo;
  if (!append) {
    clearTimeout(searchTimer);
    appliedKeyword = keyword.value.trim();
    expandedId.value = "";
    rows.value = []; total.value = 0;
  }
  loading.value = true; error.value = '';
  try {
    const [result, nextOptions] = await Promise.all([
      listCampaigns(append ? page.value + 1 : 1, appliedKeyword || undefined, status.value || undefined),
      append ? options.value : campaignOptions(),
    ]);
    if (request !== requestNo) return;
    options.value = nextOptions;
    rows.value = append ? [...rows.value, ...result.items] : result.items;
    page.value = result.page; total.value = result.total;
  } catch (e) {
    if (request !== requestNo) return;
    error.value = e instanceof Error ? e.message : '加载失败';
    if (!append) { rows.value = []; total.value = 0; }
  } finally { if (request === requestNo) loading.value = false; }
}
watch(keyword, () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => void load(), 300);
}, { flush: "sync" });
onScopeDispose(() => clearTimeout(searchTimer));
onShow(() => load());
onPullDownRefresh(async () => {
  try { await load(); } finally { uni.stopPullDownRefresh(); }
});
</script>
<template>
  <view class="page-shell admission-page">
    <view class="card admission-card">
      <view class="heading"><text class="title-md">招生名额</text><text class="hint">共 {{ total }} 个</text></view>
      <view class="search"><input v-model="keyword" class="input" maxlength="128" placeholder="搜索招生名额名称" confirm-type="search" @confirm="load()" /></view>
      <AdmissionPicker v-model="status" :options="statusOptions" label="开放状态" empty-label="全部状态" @update:model-value="load()" />
    </view>
    <view v-if="error || loading || !rows.length" class="card admission-card">
      <text v-if="error" class="error" @tap="load()">{{ error }}（点击重试）</text>
      <text v-else class="hint">{{ loading ? '加载中…' : '暂无符合条件的招生名额' }}</text>
    </view>
    <view v-for="row in rows" :key="row.id" class="card admission-card">
      <view class="heading">
        <text class="title-md">{{ row.campaign_name }}</text>
        <text class="chip" :class="row.status_code === 'active' ? 'chip--success' : 'chip--muted'">{{ statuses[row.status_code] || row.status_code }}</text>
      </view>
      <text class="hint">{{ label('academicYear', row.academic_year_id) }} · {{ label('organization', row.org_id) }}</text>
      <text class="hint">{{ row.start_date }} 至 {{ row.end_date }}</text>
      <view class="heading detail">
        <text class="hint">{{ row.quotas.length }} 个专业</text>
        <text class="quota-count">剩余 {{ row.remaining_count }} 人</text>
      </view>
      <view v-if="expandedId === row.id" class="detail">
        <text v-if="row.introduction" class="introduction">{{ row.introduction }}</text>
        <view v-for="quota in row.quotas" :key="quota.major_id" class="quota">
          <view class="heading">
            <text>{{ label('major', quota.major_id) }}</text>
            <text class="chip" :class="{ 'chip--muted': quota.remaining_count <= 0 }">{{ quota.remaining_count > 0 ? '剩余 ' + quota.remaining_count : '无剩余名额' }}</text>
          </view>
          <text class="hint">总名额 {{ quota.quota }} · 已占 {{ quota.used_count }}</text>
        </view>
      </view>
      <view class="actions"><button class="btn-sm btn-secondary" @tap="expandedId = expandedId === row.id ? '' : row.id">{{ expandedId === row.id ? '收起专业明细' : '查看专业明细' }}</button></view>
    </view>
    <button class="btn-sm btn-ghost load-more" v-if="rows.length < total" :disabled="loading" @tap="load(true)">加载更多</button>
    <text v-if="rows.length" class="hint">剩余名额以提交招生申请时的校验结果为准。</text>
  </view>
</template>
<style scoped lang="scss">
@use "../admissions-info/admission-page";
.introduction { display: block; white-space: pre-wrap; line-height: 1.7; margin-bottom: 18rpx; }
.quota { padding: 16rpx 0; border-bottom: 1px solid var(--hq-line); }
.quota-count { color: var(--hq-primary-dark); font-weight: 700; }
</style>
