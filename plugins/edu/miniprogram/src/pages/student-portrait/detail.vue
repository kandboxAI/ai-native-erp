<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad, onReachBottom } from "@dcloudio/uni-app";
import { showApiError } from "@/utils/permissions";
import { portraitGrowthSections, usePortraitArchive } from "@plugins/edu/miniprogram/src/api/portraitDisplay";
import { fileUrl } from "@/api/systemFile";
import { getLog, type ClassLog } from "@plugins/edu/miniprogram/src/api/eduClassLog";
import {
  editPortrait, generatePortrait, getPortraitDetail, getPortraitVersion,
  listPortraitVersions, sendPortrait, type PortraitDetail, type PortraitVersion,
} from "@plugins/edu/miniprogram/src/api/studentPortrait";

declare const wx: Pick<Uni, "getFileSystemManager" | "shareFileMessage"> & {
  env: { USER_DATA_PATH: string };
};

const tabs = [
  { key: "growth", title: "成长研判" },
  { key: "archive", title: "在校数据" },
  { key: "versions", title: "画像版本" },
] as const;
type Tab = (typeof tabs)[number]["key"];
const studentId = ref("");
const detail = ref<PortraitDetail>();
const tab = ref<Tab>("growth");
const expandedArchive = ref("最近成绩");
const loading = ref(false);
const failed = ref(false);
const versions = ref<PortraitVersion[]>([]);
const versionPage = ref(0);
const versionTotal = ref(0);
const versionsLoading = ref(false);
const versionsFailed = ref(false);
const selected = ref<PortraitVersion>();
const source = ref<ClassLog>();
const editing = ref<PortraitVersion>();
const draft = ref("");
const busy = ref(false);

const student = computed(() => detail.value?.student);
const latest = computed(() => detail.value?.latest);
const { studentFacts, metrics, archiveCards } = usePortraitArchive(() => detail.value);
const growthSections = computed(() => portraitGrowthSections(latest.value));
const enrollmentLabels: Record<string, string> = {
  enrolled: "在籍", active: "在籍", suspended: "休学", graduated: "毕业",
  transferred_out: "转学", withdrawn: "退学",
};
const enrollment = computed(() => enrollmentLabels[student.value?.registration_status_code || ""]);
function dateText(value?: string) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

async function load() {
  if (!studentId.value) { failed.value = true; return; }
  loading.value = true;
  failed.value = false;
  try { detail.value = await getPortraitDetail(studentId.value); }
  catch (error) { failed.value = true; detail.value = undefined; showApiError(error); }
  finally { loading.value = false; }
}

async function loadVersions(reset = false) {
  if (versionsLoading.value || (!reset && versionPage.value && versions.value.length >= versionTotal.value)) return;
  versionsLoading.value = true;
  versionsFailed.value = false;
  const page = reset ? 1 : versionPage.value + 1;
  try {
    const result = await listPortraitVersions(studentId.value, page);
    versions.value = reset ? result.items : [...versions.value, ...result.items];
    versionTotal.value = result.total;
    versionPage.value = page;
  } catch (error) { versionsFailed.value = true; showApiError(error); }
  finally { versionsLoading.value = false; }
}

function selectTab(next: Tab) {
  tab.value = next;
  if (next === "versions" && !versionPage.value) void loadVersions(true);
}

async function openVersion(row: PortraitVersion) {
  if (busy.value) return;
  busy.value = true;
  try { selected.value = await getPortraitVersion(studentId.value, row.id); }
  catch (error) { showApiError(error); }
  finally { busy.value = false; }
}

async function openSource(id: string) {
  if (busy.value) return;
  busy.value = true;
  try { source.value = await getLog(id); }
  catch (error) { showApiError(error); }
  finally { busy.value = false; }
}

function confirm(title: string, content: string) {
  return new Promise<boolean>(resolve => uni.showModal({ title, content, success: result => resolve(result.confirm), fail: () => resolve(false) }));
}

async function save(regenerate: boolean) {
  if (busy.value || !detail.value?.can_manage) return;
  const base = editing.value;
  if (!regenerate && (!base || !draft.value.trim())) return;
  busy.value = true;
  try {
    if (regenerate) {
      if (!await confirm("生成画像", "生成成功后将成为最新画像。")) return;
      await generatePortrait(studentId.value);
    } else if (base) {
      await editPortrait(studentId.value, base.id, draft.value.trim());
      editing.value = undefined;
    }
    versionPage.value = 0;
    versions.value = [];
    await load();
    if (tab.value === "versions") await loadVersions(true);
    uni.showToast({ title: "画像已更新", icon: "success" });
  } catch (error) { showApiError(error); }
  finally { busy.value = false; }
}

async function send() {
  const version = selected.value;
  if (busy.value || !detail.value?.can_send || !version?.plain_text?.trim()) return;
  busy.value = true;
  try {
    if (!await confirm("发送家长", `将 v${version.version_no} 完整报告发送给已绑定家长。请确认正文可以公开给家长。`)) return;
    const result = await sendPortrait(studentId.value, version.id);
    uni.showToast({ title: result.status === "already_sent" ? "该版本已发送" : `已发送给 ${result.recipient_count} 位家长`, icon: "none" });
  } catch (error) { showApiError(error); }
  finally { busy.value = false; }
}

function openEditor() {
  if (busy.value || !latest.value?.editable_text) return;
  draft.value = latest.value.editable_text;
  editing.value = latest.value;
}

function exportText() {
  const version = selected.value;
  if (!version?.plain_text) return;
  const name = `学生画像-v${version.version_no}.txt`;
  // #ifdef H5
  const url = URL.createObjectURL(new Blob([version.plain_text], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  // #endif
  // #ifdef MP-WEIXIN
  const path = `${wx.env.USER_DATA_PATH}/${name}`;
  const fs = wx.getFileSystemManager();
  fs.writeFile({ filePath: path, data: version.plain_text, encoding: "utf8", success: () => {
    wx.shareFileMessage({ filePath: path, fileName: name, complete: () => fs.unlink({ filePath: path }) });
  }, fail: error => showApiError(new Error(error.errMsg || "导出失败")) });
  // #endif
}

onLoad(query => { studentId.value = String(query?.id || ""); void load(); });
onReachBottom(() => { if (tab.value === "versions") void loadVersions(); });
</script>

<template>
  <view class="portrait-page">
    <view class="portrait-inner">
      <view v-if="failed" class="state" @tap="load">画像加载失败，点击重试</view>
      <view v-else-if="loading && !student" class="state">正在加载…</view>
      <template v-else-if="student && detail">
        <view class="hero">
          <view class="identity">
            <image v-if="student.avatar_url" :src="fileUrl(student.avatar_url)" mode="aspectFill" class="avatar" />
            <view v-else class="avatar initial">{{ student.student_name.slice(0, 1) || '学' }}</view>
            <view class="identity-copy">
              <view class="name-line">
                <text class="student-name">{{ student.student_name }}</text>
                <text v-if="enrollment" class="enrollment">{{ enrollment }}</text>
              </view>
              <text v-if="student.class_name" class="hero-class">{{ student.class_name }}</text>
              <text class="hero-meta">{{ [student.student_no, student.major_name].filter(Boolean).join(" · ") }}</text>
            </view>
          </view>
          <view v-if="detail.can_manage" class="actions hero-actions">
            <button class="button button-secondary" :disabled="busy || !latest?.editable_text" @tap="openEditor">编辑画像</button>
            <button class="button button-primary" :disabled="busy" @tap="save(true)">{{ busy && !editing ? '处理中…' : '生成画像' }}</button>
          </view>
        </view>

        <view v-if="latest?.requires_regeneration" class="state">画像取数范围已变化，现有画像仍为历史内容，请重新生成。</view>
        <view class="tabs">
          <button v-for="item in tabs" :key="item.key" :class="{ active: item.key === tab }" @tap="selectTab(item.key)">{{ item.title }}</button>
        </view>

        <template v-if="tab === 'growth'">
          <view v-if="detail.changed_interviews" class="update-note">有 {{ detail.changed_interviews }} 条访谈依据已新增或变化，可重新生成画像。</view>
          <view v-if="!latest" class="card state">暂无学生画像</view>
          <template v-else>
            <view v-for="section in growthSections" :key="section.kind" class="card growth-card" :class="section.kind">
              <view class="growth-heading"><view class="section-mark" /><text class="heading">{{ section.title }}</text></view>
              <text v-if="!section.items.length" class="growth-empty muted">{{ section.empty }}</text>
              <view v-for="(item, index) in section.items" :key="index" class="growth-entry">
                <view class="bullet" aria-hidden="true" /><text>{{ item }}</text>
              </view>
            </view>
            <button class="card report-link version-row" :disabled="busy" @tap="openVersion(latest)">
              <view><text class="heading">查看完整画像</text><text class="muted">{{ dateText(latest.generated_at) }}</text></view>
              <view class="arrow-circle"><view class="chevron" /></view>
            </button>
          </template>
        </template>

        <template v-if="tab === 'archive'">
          <view class="card archive-summary">
            <text class="heading">学籍信息</text>
            <view v-if="studentFacts.length" class="student-facts">
              <view v-for="fact in studentFacts" :key="fact.label"><text class="muted">{{ fact.label }}</text><text>{{ fact.value }}</text></view>
            </view>
            <text v-else class="muted">暂无学籍信息</text>
          </view>
          <view class="card metrics">
            <view v-for="metric in metrics" :key="metric.title" class="metric">
              <text class="metric-value">{{ metric.value }}</text><text class="muted">{{ metric.title }}</text>
            </view>
          </view>
          <view class="card archive-list">
            <view v-for="card in archiveCards" :key="card.title" class="archive-group">
              <button class="archive-toggle version-row" :aria-expanded="expandedArchive === card.title" @tap="expandedArchive = expandedArchive === card.title ? '' : card.title">
                <text class="heading">{{ card.title }}</text>
                <view class="archive-tail"><text class="muted">{{ card.rows.length }} 条</text><view class="chevron" :class="{ expanded: expandedArchive === card.title }" /></view>
              </button>
              <view v-if="expandedArchive === card.title" class="archive-items">
                <text v-if="!card.rows.length" class="entry muted">{{ card.empty || "暂无记录" }}</text>
                <view v-for="(row, index) in card.rows" :key="index" class="entry">
                  <text>{{ row.title || "—" }}</text><text v-if="row.meta" class="muted" :class="{ 'failed-score': 'failed' in row && row.failed }">{{ row.meta }}</text>
                </view>
              </view>
            </view>
          </view>
        </template>

        <template v-if="tab === 'versions'">
          <view v-if="versions.length" class="card version-list">
            <button v-for="row in versions" :key="row.id" class="version-item version-row" :disabled="busy" @tap="openVersion(row)">
              <text class="version-number">v{{ row.version_no }}</text>
              <view class="version-copy"><text class="version-date">{{ dateText(row.generated_at) }}</text><text v-if="row.source_counts" class="muted">{{ row.source_counts.interviews || 0 }} 条访谈依据</text></view>
              <view class="chevron" />
            </button>
          </view>
          <view v-if="versionsLoading" class="state">正在加载…</view>
          <view v-else-if="versionsFailed" class="state" @tap="loadVersions(!versionPage)">加载失败，点击重试</view>
          <view v-else-if="!versions.length" class="state">暂无画像版本</view>
          <view v-else-if="versions.length < versionTotal" class="state" @tap="loadVersions()">加载更多</view>
        </template>
      </template>
    </view>

    <view v-if="selected" class="overlay" @tap.self="selected = undefined">
      <view class="sheet">
        <view class="sheet-header version-row">
          <view><text class="sheet-title">画像 v{{ selected.version_no }}</text><text class="muted">{{ dateText(selected.generated_at) }}</text></view>
          <button class="close-button" @tap="selected = undefined">关闭</button>
        </view>
        <scroll-view scroll-y class="sheet-scroll" :show-scrollbar="false">
          <view class="sheet-content">
            <text class="report" selectable>{{ selected.plain_text || "本版暂无纯文本" }}</text>
            <view v-if="selected.source_cutoff_at || selected.source_log_ids?.length" class="report-sources">
              <text v-if="selected.source_cutoff_at" class="muted">取数时间 {{ dateText(selected.source_cutoff_at) }}</text>
              <button v-for="(id, index) in selected.source_log_ids" :key="id" class="source-button" :disabled="busy" @tap="openSource(id)">访谈依据 {{ index + 1 }}</button>
            </view>
          </view>
        </scroll-view>
        <view class="actions sheet-actions">
          <button class="button button-secondary" :disabled="!selected.plain_text" @tap="exportText">导出纯文本</button>
          <button v-if="detail?.can_send" class="button button-primary" :disabled="busy || !selected.plain_text" @tap="send">发送家长</button>
        </view>
      </view>
    </view>

    <view v-if="source" class="overlay" @tap.self="source = undefined">
      <view class="sheet">
        <view class="sheet-header version-row"><text class="sheet-title">访谈总结</text><button class="close-button" @tap="source = undefined">关闭</button></view>
        <scroll-view scroll-y class="sheet-scroll">
          <view class="sheet-content">
            <text class="heading">{{ source.title }}</text><text class="muted">{{ source.date }}</text>
            <text class="report source-report" selectable>{{ source.portrait_summary || source.content || "未填写" }}</text>
          </view>
        </scroll-view>
      </view>
    </view>

    <view v-if="editing" class="overlay">
      <view class="sheet">
        <view class="sheet-header"><text class="sheet-title">编辑画像</text></view>
        <view class="sheet-content">
          <text class="muted">保留「已形成优势」和「下一步成长建议」两个章节，每条单独一行。</text>
          <textarea v-model="draft" class="editor" :maxlength="20000" :disabled="busy" :fixed="true" />
        </view>
        <view class="actions sheet-actions"><button class="button button-secondary" :disabled="busy" @tap="editing = undefined">取消</button><button class="button button-primary" :disabled="busy || !draft.trim()" @tap="save(false)">保存新版本</button></view>
      </view>
    </view>
  </view>
</template>

<style scoped>
.portrait-page { box-sizing: border-box; min-height: 100vh; padding: 26rpx 28rpx 48rpx; background: #f4f7fb; color: #172c45; }
.portrait-inner { max-width: 700px; margin: 0 auto; }
.hero { padding: 32rpx; border: 1px solid #dce8f7; border-radius: 30rpx; background: linear-gradient(125deg, #e8f2ff, #f9fcff 80%); }
.identity, .name-line, .actions, .version-row { display: flex; align-items: center; gap: 16rpx; }
.identity { gap: 23rpx; }
.identity-copy, .version-copy { min-width: 0; flex: 1; overflow-wrap: anywhere; }
.name-line { flex-wrap: wrap; gap: 8rpx 14rpx; }
.avatar { display: block; box-sizing: border-box; flex: 0 0 104rpx; width: 104rpx; height: 104rpx; border: 4rpx solid #fff; border-radius: 27rpx; box-shadow: 0 5rpx 14rpx rgb(34 89 150 / 12%); }
.initial { display: flex; align-items: center; justify-content: center; background: #215b9a; color: #fff; font-size: 39rpx; font-weight: 700; }
.student-name { display: block; font-size: 40rpx; font-weight: 750; line-height: 1.2; }
.enrollment { padding: 4rpx 12rpx; border-radius: 20rpx; background: #fff; color: #315f8c; font-size: 21rpx; }
.hero-class, .hero-meta { display: block; margin-top: 8rpx; color: #365573; font-size: 25rpx; line-height: 1.35; }
.hero-meta { color: #586f88; font-size: 23rpx; }
.hero-actions { justify-content: flex-end; margin-top: 26rpx; padding-top: 22rpx; border-top: 1px solid #dce8f7; }
.button { display: block; min-width: 156rpx; margin: 0; padding: 0 23rpx; border-radius: 15rpx; font-size: 25rpx; font-weight: 650; line-height: 66rpx; }
.button::after, .tabs button::after, .report-link::after, .version-item::after, .archive-toggle::after, .close-button::after, .source-button::after { border: 0; }
.button-primary { background: #215b9a; color: #fff; }
.button-secondary { border: 1px solid #d5e2f2; background: #fff; color: #215b9a; }
.button[disabled] { opacity: .58; }
.tabs { display: flex; gap: 5rpx; margin: 23rpx 0 24rpx; padding: 6rpx; border: 1px solid #e1e9f3; border-radius: 20rpx; background: #eaf0f8; }
.tabs button { flex: 1; min-width: 0; margin: 0; padding: 0 4rpx; border-radius: 14rpx; background: transparent; color: #4a6580; font-size: 26rpx; line-height: 65rpx; }
.tabs .active { background: #fff; box-shadow: 0 3rpx 10rpx rgb(30 65 103 / 10%); color: #215b9a; font-weight: 700; }
.card { box-sizing: border-box; margin: 0 0 20rpx; padding: 26rpx; border: 1px solid #e1e9f3; border-radius: 23rpx; background: #fff; }
.heading { display: block; color: #172c45; font-size: 29rpx; font-weight: 700; line-height: 1.35; }
.muted, .state { display: block; color: #586f88; font-size: 24rpx; line-height: 1.5; }
.state { padding: 40rpx 26rpx; text-align: center; }
.update-note { margin-bottom: 18rpx; padding: 18rpx 22rpx; border-radius: 15rpx; background: #edf4ff; color: #315f8c; font-size: 24rpx; line-height: 1.5; }
.growth-card { --accent: #287b69; --tint: #eef7f4; }
.growth-card.plan { --accent: #215b9a; --tint: #eef4fe; }
.growth-heading { display: flex; align-items: center; gap: 13rpx; margin: -12rpx -12rpx 12rpx; padding: 16rpx 14rpx; border-radius: 14rpx; background: var(--tint); }
.section-mark { width: 6rpx; height: 27rpx; border-radius: 4rpx; background: var(--accent); }
.growth-entry { display: flex; align-items: flex-start; gap: 15rpx; padding: 14rpx 1rpx; color: #30455c; font-size: 28rpx; line-height: 1.65; overflow-wrap: anywhere; }
.growth-entry + .growth-entry { border-top: 1px solid #eef2f7; }
.growth-entry text { flex: 1; min-width: 0; }
.bullet { flex: 0 0 10rpx; height: 10rpx; margin-top: 18rpx; border-radius: 50%; background: var(--accent); }
.growth-empty { padding: 10rpx 2rpx 2rpx; }
.version-row { justify-content: space-between; }
.report-link, .version-item, .archive-toggle { width: 100%; color: inherit; text-align: left; line-height: 1.4; }
.report-link { padding: 23rpx 25rpx; background: #edf4ff; border-color: #dce8fb; }
.report-link .muted { margin-top: 5rpx; }
.arrow-circle { display: flex; flex: 0 0 53rpx; height: 53rpx; align-items: center; justify-content: center; border-radius: 50%; background: #fff; }
.chevron { flex: 0 0 11rpx; width: 11rpx; height: 11rpx; margin-right: 5rpx; border-top: 2rpx solid #57789b; border-right: 2rpx solid #57789b; transform: rotate(45deg); }
.student-facts, .metrics { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.student-facts { gap: 18rpx 26rpx; margin-top: 17rpx; }
.student-facts > view { display: flex; flex-direction: column; gap: 5rpx; font-size: 27rpx; overflow-wrap: anywhere; }
.metrics { gap: 1px; overflow: hidden; padding: 0; background: #e1e9f3; }
.metric { display: flex; flex-direction: column; gap: 4rpx; padding: 22rpx 26rpx; background: #fff; }
.metric-value { color: #215b9a; font-size: 33rpx; font-weight: 700; }
.archive-list, .version-list { overflow: hidden; padding: 0; }
.archive-group + .archive-group, .version-item + .version-item { border-top: 1px solid #edf1f6; }
.archive-toggle, .version-item { margin: 0; padding: 22rpx 26rpx; border-radius: 0; background: #fff; }
.archive-tail { display: flex; flex-shrink: 0; align-items: center; gap: 17rpx; }
.archive-tail .chevron { transform: rotate(135deg); }
.archive-tail .expanded { transform: rotate(-45deg); }
.archive-items { padding: 0 26rpx 12rpx; background: #f8fafd; }
.entry { display: block; padding: 16rpx 0 10rpx; font-size: 27rpx; line-height: 1.5; overflow-wrap: anywhere; }
.entry + .entry { border-top: 1px solid #edf1f6; }
.entry .muted { margin-top: 5rpx; }
.entry .failed-score { color: #c03636; font-weight: 600; }
.version-number { flex: 0 0 auto; min-width: 62rpx; padding: 10rpx 12rpx; border-radius: 13rpx; background: #eaf2fd; color: #215b9a; font-size: 26rpx; font-weight: 700; text-align: center; }
.version-date { display: block; color: #263e58; font-size: 27rpx; }
.overlay { position: fixed; z-index: 10; inset: 0; display: flex; align-items: flex-end; justify-content: center; background: rgb(15 32 53 / 52%); }
.sheet { box-sizing: border-box; width: 100%; max-width: 700px; overflow: hidden; padding-bottom: env(safe-area-inset-bottom); border-radius: 28rpx 28rpx 0 0; background: #fff; }
.sheet-header, .sheet-content, .sheet-actions { padding: 24rpx 28rpx; }
.sheet-header { border-bottom: 1px solid #e8eef5; }
.sheet-title { display: block; margin-bottom: 4rpx; color: #172c45; font-size: 32rpx; font-weight: 700; }
.close-button, .source-button { margin: 0; padding: 0 18rpx; border-radius: 13rpx; background: #edf4ff; color: #215b9a; font-size: 24rpx; line-height: 58rpx; }
.sheet-scroll { display: block; height: 55vh; }
.sheet-actions { justify-content: flex-end; border-top: 1px solid #e8eef5; }
.report { display: block; color: #30455c; font-size: 28rpx; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.75; }
.source-report, .report-sources { margin-top: 20rpx; }
.report-sources { padding-top: 16rpx; border-top: 1px solid #e8eef5; }
.source-button { display: inline-block; margin: 12rpx 12rpx 0 0; }
.editor { box-sizing: border-box; width: 100%; height: 44vh; margin-top: 16rpx; padding: 18rpx; border: 1px solid #dce8f7; border-radius: 15rpx; background: #f4f7fb; font-size: 27rpx; }
</style>
