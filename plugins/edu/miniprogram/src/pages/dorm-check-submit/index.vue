<script setup lang="ts">
import { computed, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  STUDENT_STATUS_OPTIONS,
  getDormRoom,
  saveRoomCheck,
  statusTone,
  type DormCheckRecord,
  type DormOccupantCheck,
  type DormStudentStatus,
} from "@plugins/edu/miniprogram/src/api/eduDormCheck";
import { uploadPhoto } from "@plugins/edu/miniprogram/src/api/eduFile";

const building = ref("");
const roomId = ref("");
const classId = ref("");
const dutyId = ref("");
const checkId = ref<string | null>(null);
const version = ref<number | null>(null);
const canWrite = ref(false);
const loading = ref(false);
const saving = ref(false);
const error = ref("");
const room = ref("");
const existing = ref<DormCheckRecord | null>(null);
const editing = ref(false);
const remark = ref("");
const photos = ref<string[]>([]);
const people = ref<DormOccupantCheck[]>([]);

const showForm = computed(
  () => canWrite.value && (!existing.value || editing.value),
);
const issuePeople = computed(() =>
  people.value.filter((item) => item.status !== "在寝"),
);

onLoad((options) => {
  roomId.value = String(options?.room_id || "");
  classId.value = String(options?.class_id || "");
  dutyId.value = String(options?.duty_id || "");
  if (!roomId.value) {
    error.value = "缺少房间，请从查寝房间列表进入";
    return;
  }
  refresh();
});
async function refresh() {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const data = await getDormRoom(roomId.value, classId.value, dutyId.value);
    const row = data.items[0];
    if (!row) throw new Error("房间无在住学生或无权查寝");
    building.value = row.building;
    room.value = row.room;
    people.value = row.occupants;
    canWrite.value = row.can_write;
    checkId.value = row.check_id;
    version.value = row.version;
    existing.value = row.record;
    editing.value = !row.check;
    remark.value = row.record?.remark || "";
    photos.value = row.record?.photos || [];
    uni.setNavigationBarTitle({ title: `${row.room} 查寝` });
  } catch (e) {
    error.value = e instanceof Error ? e.message : "查寝名单加载失败";
  } finally {
    loading.value = false;
  }
}

function setStatus(student: string, status: DormStudentStatus) {
  people.value = people.value.map((item) =>
    item.student === student ? { ...item, status } : item,
  );
}

function markAllIn() {
  people.value = people.value.map((item) => ({ ...item, status: "在寝" }));
}

function takePhoto() {
  if (saving.value) return;
  uni.chooseImage({
    count: 1,
    sizeType: ["compressed"],
    sourceType: ["camera"],
    success: (res) => {
      photos.value = (
        Array.isArray(res.tempFilePaths)
          ? res.tempFilePaths
          : [res.tempFilePaths]
      ).slice(0, 1);
    },
    fail: () => {
      uni.showToast({ title: "请用手机摄像头现场拍照", icon: "none" });
    },
  });
}

function preview(src?: string) {
  if (!src) return;
  uni.previewImage({
    current: src,
    urls: photos.value.length ? photos.value : [src],
  });
}

async function startRecheck() {
  await refresh();
  if (error.value) return;
  editing.value = true;
  photos.value = [];
}

async function submit() {
  if (saving.value || loading.value || !canWrite.value || error.value) return;
  if (!photos.value.length) {
    uni.showToast({ title: "请先拍摄查寝现场照片", icon: "none" });
    return;
  }
  if (!people.value.length) {
    uni.showToast({ title: "本间无在住学生", icon: "none" });
    return;
  }
  saving.value = true;
  try {
    const path = photos.value[0]!;
    if (path.startsWith("data:") || path.startsWith("http"))
      throw new Error("重新登记请重新现场拍照");
    await saveRoomCheck({
      duty_id: dutyId.value || undefined,
      room_id: roomId.value,
      ...(classId.value ? { class_id: classId.value } : {}),
      check_id: checkId.value,
      version: version.value,
      remark: remark.value.trim(),
      photo_id: await uploadPhoto(path, "dorm_mobile_photo"),
      occupants: people.value.map((p) => ({
        student_id: p.student,
        status: p.status,
        can_use_in_portrait: p.can_use_in_portrait,
      })),
    });
    uni.showToast({ title: "本间已提交", icon: "success" });
    await refresh();
  } catch (e) {
    const text = e instanceof Error ? e.message : "提交失败，请重试";
    if (
      [403, 404, 409].includes(
        (e as { statusCode?: number } | null)?.statusCode || 0,
      )
    )
      error.value = text;
    uni.showToast({ title: text, icon: "none" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <view class="page-shell">
    <view v-if="loading" class="card">正在加载…</view>
    <view v-if="error" class="card" @tap="refresh"
      >{{ error }} · 点击重新加载</view
    >
    <text v-if="!loading && !error && !canWrite" class="hint"
      >当前账号仅可查看</text
    >
    <view class="card">
      <text class="kicker">{{ building }}</text>
      <text class="title-md">{{ room }} 室 · {{ people.length }} 人在住</text>
    </view>

    <view v-if="!showForm && !loading && !error && people.length" class="card">
      <view class="row between">
        <text class="title-md">{{
          existing
            ? issuePeople.length
              ? `${issuePeople.length} 人异常`
              : "全部在寝"
            : "尚未登记"
        }}</text>
        <text class="muted">{{ existing?.checked_at }}</text>
      </view>
      <text class="hint"
        >{{ existing?.inspector || "" }} {{ existing ? "登记" : "" }}</text
      >
      <view v-for="item in people" :key="item.student" class="person">
        <view class="person-main">
          <text class="bed">{{ item.bed_no }}</text>
          <view class="grow">
            <text class="name">{{ item.student_name }}</text>
            <text class="meta"
              >{{ item.class_name }} · {{ item.student_no }}</text
            >
          </view>
          <text class="tag" :class="statusTone(item.status)">{{
            item.checked ? item.status : "未登记"
          }}</text>
        </view>
      </view>
      <text v-if="existing?.remark" class="body"
        >备注：{{ existing.remark }}</text
      >
      <image
        v-if="existing?.photos?.[0]"
        :src="existing?.photos?.[0]"
        class="shot"
        mode="aspectFill"
        @tap="preview(existing?.photos?.[0])"
      />
      <button v-if="canWrite" class="btn-secondary recheck" @tap="startRecheck">
        重新现场拍照
      </button>
    </view>

    <view v-if="showForm && !error && !loading" class="card">
      <view class="row between">
        <text class="field-label no-margin">本间在住学生</text>
        <text class="link" @tap="markAllIn">全部在寝</text>
      </view>
      <view v-for="item in people" :key="item.student" class="person edit">
        <checkbox-group @change="item.can_use_in_portrait = $event.detail.value.includes('yes')"><label><checkbox value="yes" :checked="item.can_use_in_portrait !== false" />纳入学生画像</label></checkbox-group>
        <view class="person-main">
          <text class="bed">{{ item.bed_no }}</text>
          <view class="grow">
            <text class="name">{{ item.student_name }}</text>
            <text class="meta"
              >{{ item.class_name }} · {{ item.student_no }}</text
            >
          </view>
        </view>
        <view class="options">
          <text
            v-for="status in STUDENT_STATUS_OPTIONS"
            :key="status"
            class="opt"
            :class="[statusTone(status), { active: item.status === status }]"
            @tap="setStatus(item.student, status)"
            >{{ status }}</text
          >
        </view>
      </view>

      <text class="field-label field-required">现场照片</text>
      <view v-if="photos[0]" class="shot-wrap">
        <image
          :src="photos[0]"
          class="shot"
          mode="aspectFill"
          @tap="preview(photos[0])"
        />
        <button class="btn-ghost retake" @tap="takePhoto">重拍</button>
      </view>
      <view v-else class="shutter pressable" @tap="takePhoto">
        <text class="cam">拍照</text>
        <text class="shutter-title">打开摄像头</text>
        <text class="shutter-hint">必须现场实拍，不能从相册选图</text>
      </view>

      <text class="field-label">备注（选填）</text>
      <textarea
        v-model="remark"
        :maxlength="500"
        class="textarea"
        placeholder="补充现场情况即可，不用写学生姓名"
      />
    </view>

    <button
      v-if="showForm && !error && !loading"
      class="btn-primary submit"
      :loading="saving"
      :disabled="saving"
      @tap="submit"
    >
      提交本间查寝
    </button>
  </view>
</template>

<style scoped lang="scss">
.kicker {
  display: block;
  color: #7a8699;
  font-size: 22rpx;
}
.hint,
.body {
  display: block;
  margin-top: 10rpx;
  color: #607086;
  font-size: 24rpx;
  line-height: 1.5;
}
.field-label {
  display: block;
  margin: 8rpx 0 12rpx;
}
.no-margin {
  margin: 0;
}
.link {
  color: #1769e0;
  font-size: 24rpx;
}
.person {
  padding: 16rpx 0;
  border-bottom: 1rpx solid #edf0f4;
}
.person:last-of-type {
  border-bottom: 0;
}
.person.edit {
  padding-bottom: 20rpx;
}
.person-main {
  display: flex;
  align-items: center;
  gap: 14rpx;
}
.bed {
  display: flex;
  width: 56rpx;
  height: 56rpx;
  align-items: center;
  justify-content: center;
  color: #39485f;
  background: #eef2f7;
  border-radius: 14rpx;
  font-size: 22rpx;
  font-weight: 700;
}
.name {
  display: block;
  font-size: 28rpx;
  font-weight: 650;
}
.meta {
  display: block;
  margin-top: 4rpx;
  color: #8b95a4;
  font-size: 20rpx;
}
.tag {
  font-size: 24rpx;
  font-weight: 650;
}
.tag.ok {
  color: #15945f;
}
.tag.leave {
  color: #1769e0;
}
.tag.issue {
  color: #d4534b;
}
.options {
  display: flex;
  flex-wrap: wrap;
  gap: 10rpx;
  margin-top: 12rpx;
  margin-left: 70rpx;
}
.opt {
  padding: 8rpx 16rpx;
  color: #607086;
  background: #f2f5f9;
  border-radius: 999rpx;
  font-size: 22rpx;
}
.opt.active.ok {
  color: #15945f;
  background: #e6f7ef;
  font-weight: 650;
}
.opt.active.leave {
  color: #1769e0;
  background: #eaf2ff;
  font-weight: 650;
}
.opt.active.issue {
  color: #d4534b;
  background: #fff0f1;
  font-weight: 650;
}
.shutter {
  display: flex;
  height: 240rpx;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  margin-bottom: 22rpx;
  color: #fff;
  background: linear-gradient(160deg, #2c3a4f, #1a2433);
  border-radius: 24rpx;
}
.cam {
  display: flex;
  width: 88rpx;
  height: 88rpx;
  align-items: center;
  justify-content: center;
  margin-bottom: 12rpx;
  border: 6rpx solid #fff;
  border-radius: 50%;
  font-size: 22rpx;
  font-weight: 700;
}
.shutter-title {
  font-size: 30rpx;
  font-weight: 700;
}
.shutter-hint {
  margin-top: 8rpx;
  color: rgba(255, 255, 255, 0.7);
  font-size: 22rpx;
}
.shot-wrap {
  margin-bottom: 22rpx;
}
.shot {
  width: 100%;
  height: 320rpx;
  margin-top: 16rpx;
  border-radius: 20rpx;
  background: #eef1f5;
}
.retake,
.recheck {
  margin-top: 16rpx;
}
.submit {
  margin-top: 24rpx;
}
</style>
