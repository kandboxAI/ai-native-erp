<script setup lang="ts">
import { computed, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  defaultFeeText,
  generateLeagueDoc,
  leagueDocMaterials,
  leagueStudents,
  loadFeeReminders,
  saveFeeReminder,
  type LeagueDocKind,
  type LeagueStage,
  type LeagueStudent
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/data/league";
import { isYouthLeague } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/roles";

const stageFilter = ref<"" | LeagueStage>("");
const selected = ref<string[]>([]);
const remindOpen = ref(false);
const title = ref("本学期团费缴纳提醒");
const content = ref(defaultFeeText());
const docOpen = ref(false);
const docKind = ref<LeagueDocKind>("application");
const docStudent = ref<LeagueStudent | null>(null);
const docText = ref("");
const docMaterials = ref<string[]>([]);
const generating = ref(false);

const stages: Array<"" | LeagueStage> = [
  "",
  "未申请",
  "已交申请书",
  "待写志愿书",
  "已是团员"
];

const list = computed(() =>
  leagueStudents.filter(
    item => !stageFilter.value || item.league_stage === stageFilter.value
  )
);

const members = computed(() =>
  leagueStudents.filter(item => item.league_stage === "已是团员")
);

const remindCount = computed(() => {
  const picked = members.value.filter(item => selected.value.includes(item.name));
  return picked.length || members.value.length;
});

onShow(() => {
  if (!isYouthLeague()) {
    uni.showToast({ title: "仅团委可查看", icon: "none" });
    setTimeout(() => uni.navigateBack(), 600);
  }
});

function toggle(id: string) {
  const idx = selected.value.indexOf(id);
  if (idx >= 0) selected.value.splice(idx, 1);
  else selected.value.push(id);
}

function openRemind() {
  if (!members.value.length) {
    uni.showToast({ title: "当前没有团员", icon: "none" });
    return;
  }
  title.value = "本学期团费缴纳提醒";
  content.value = defaultFeeText();
  remindOpen.value = true;
}

function sendRemind() {
  const targets = selected.value.length
    ? members.value.filter(item => selected.value.includes(item.name))
    : members.value;
  saveFeeReminder({
    title: title.value.trim(),
    content: content.value.trim(),
    recipients: targets.map(item => item.student_name)
  });
  remindOpen.value = false;
  uni.showToast({ title: `已提醒 ${targets.length} 人`, icon: "success" });
}

function openDoc(row: LeagueStudent, kind: LeagueDocKind) {
  docKind.value = kind;
  docStudent.value = row;
  docMaterials.value = leagueDocMaterials(row);
  generating.value = true;
  docText.value = "";
  docOpen.value = true;
  runGenerate();
}

function runGenerate() {
  const row = docStudent.value;
  if (!row) return;
  generating.value = true;
  docText.value = "";
  setTimeout(() => {
    docText.value = generateLeagueDoc(docKind.value, row);
    generating.value = false;
  }, 240);
}

function copyDoc() {
  uni.setClipboardData({
    data: docText.value,
    success: () => uni.showToast({ title: "已复制草稿", icon: "success" })
  });
}

const lastRemind = computed(() => loadFeeReminders()[0] || null);
</script>

<template>
  <view class="page-shell"><view class="card" style="color:#92400e;background:#fffbeb">原型演示：本页包含尚未接入后端的区域，示例记录不代表真实业务数据。</view>
    <view class="card hero">
      <text class="kicker">团委工作</text>
      <text class="title-md">团费提醒 · 按档案起草文书</text>
      <view class="actions">
        <button class="btn-primary mini" @tap="openRemind">提醒缴费</button>
      </view>
    </view>

    <view class="chips">
      <text
        v-for="item in stages"
        :key="item || 'all'"
        class="chip"
        :class="{ active: stageFilter === item }"
        @tap="stageFilter = item"
        >{{ item || "全部" }}</text
      >
    </view>

    <view
      v-for="item in list"
      :key="item.name"
      class="card row-card"
      @tap="item.league_stage === '已是团员' ? toggle(item.name) : undefined"
    >
      <view class="row between">
        <text class="name">{{ item.student_name }}</text>
        <text class="stage">{{ item.league_stage }}</text>
      </view>
      <text class="meta">{{ item.class_name }} · {{ item.teacher }}</text>
      <view class="ops">
        <text
          v-if="item.league_stage === '未申请'"
          class="link"
          @tap.stop="openDoc(item, 'application')"
          >起草申请书</text
        >
        <text
          v-if="item.league_stage === '已交申请书' || item.league_stage === '待写志愿书'"
          class="link"
          @tap.stop="openDoc(item, 'volunteer')"
          >起草志愿书</text
        >
        <text v-if="selected.includes(item.name)" class="picked">已选</text>
      </view>
    </view>

    <text v-if="lastRemind" class="note"
      >最近提醒 {{ lastRemind.sent_at }} · {{ lastRemind.recipients.length }} 人</text
    >
  </view>

  <view v-if="remindOpen" class="mask" @tap="remindOpen = false">
    <view class="sheet" @tap.stop>
      <text class="title-md">团费缴纳提醒</text>
      <text class="hint">将发送给 {{ remindCount }} 名团员。系统只发提醒，不记缴费。</text>
      <input v-model="title" class="input" />
      <textarea v-model="content" class="textarea" />
      <button class="btn-primary" @tap="sendRemind">发送</button>
    </view>
  </view>

  <view v-if="docOpen" class="mask" @tap="docOpen = false">
    <view class="sheet" @tap.stop>
      <text class="title-md">{{
        docKind === "volunteer" ? "起草入团志愿书" : "起草入团申请书"
      }}</text>
      <text v-if="docStudent" class="hint"
        >按 {{ docStudent.student_name }} 的档案起草，生成后可改。这是草稿，不是已交材料。</text
      >
      <view v-if="docMaterials.length" class="materials">
        <text v-for="item in docMaterials" :key="item" class="mat">{{ item }}</text>
      </view>
      <textarea
        v-model="docText"
        class="textarea tall"
        :placeholder="generating ? '正在根据档案起草…' : '草稿可直接修改'"
      />
      <view class="doc-actions">
        <button class="btn-ghost" :disabled="generating" @tap="runGenerate">重新生成</button>
        <button class="btn-primary" :disabled="!docText" @tap="copyDoc">复制草稿</button>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.hero .kicker,
.hero .title-md {
  display: block;
}
.hero .kicker {
  color: #7a8699;
  font-size: 22rpx;
}
.hero .title-md {
  margin-top: 8rpx;
}
.actions {
  margin-top: 18rpx;
}
.mini {
  width: auto;
  padding: 0 28rpx;
  font-size: 26rpx;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin: 18rpx 0 4rpx;
}
.chip {
  padding: 10rpx 20rpx;
  color: #607086;
  background: #fff;
  border-radius: 999rpx;
  font-size: 22rpx;
}
.chip.active {
  color: #1769e0;
  background: #eaf2ff;
  font-weight: 650;
}
.row-card {
  margin-top: 16rpx;
}
.name {
  font-size: 30rpx;
  font-weight: 700;
}
.stage {
  color: #1769e0;
  font-size: 22rpx;
}
.meta,
.note,
.hint {
  display: block;
  color: #7a8699;
  font-size: 22rpx;
}
.meta {
  margin-top: 6rpx;
}
.ops {
  display: flex;
  gap: 20rpx;
  margin-top: 12rpx;
}
.link {
  color: #1769e0;
  font-size: 24rpx;
}
.picked {
  color: #15945f;
  font-size: 22rpx;
}
.note {
  margin-top: 20rpx;
  text-align: center;
}
.mask {
  position: fixed;
  inset: 0;
  z-index: 20;
  display: flex;
  align-items: flex-end;
  background: rgba(0, 0, 0, 0.35);
}
.sheet {
  width: 100%;
  padding: 32rpx 28rpx 48rpx;
  background: #fff;
  border-radius: 28rpx 28rpx 0 0;
}
.hint {
  margin: 10rpx 0 16rpx;
}
.input,
.textarea {
  width: 100%;
  margin-bottom: 16rpx;
  padding: 18rpx 20rpx;
  background: #f6f8fb;
  border-radius: 14rpx;
  font-size: 26rpx;
}
.textarea {
  min-height: 180rpx;
}
.tall {
  min-height: 420rpx;
}
.materials {
  display: flex;
  flex-wrap: wrap;
  gap: 8rpx;
  margin-bottom: 16rpx;
}
.mat {
  max-width: 100%;
  padding: 6rpx 14rpx;
  color: #3d4d63;
  background: #eef3f9;
  border-radius: 999rpx;
  font-size: 20rpx;
}
.doc-actions {
  display: flex;
  gap: 16rpx;
}
.doc-actions .btn-ghost,
.doc-actions .btn-primary {
  flex: 1;
}
</style>
