<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { onShow } from "@dcloudio/uni-app";
import { workLogTeachers, listWorkLogs, saveWorkLog, deleteWorkLog, type Option, type WorkLog } from "@plugins/edu/miniprogram/src/api/eduAdmission";
import { uploadPhoto, withFileUrls, type FileItem } from "@plugins/edu/miniprogram/src/api/eduFile";
import { hasPermission, confirmAction, showApiError } from "@/utils/permissions";
import { dateKey, dateTimeText, timeText } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";
import AdmissionPicker from "@plugins/edu/miniprogram/src/pages/admissions-info/components/AdmissionPicker.vue";
const teachers = ref<Option[]>([]), teacherId = ref("");
const rows = ref<WorkLog[]>([]), total = ref(0), page = ref(1), loading = ref(false), saving = ref(false), error = ref("");
const location = ref(""), description = ref(""), editing = ref<WorkLog | null>(null);
const photoLimit = 6;
const photos = ref<{ path: string; id?: string }[]>([]);
const showForm = ref(false), workDate = ref(""), workTime = ref("");
const canCreate = computed(() => hasPermission("admission_work_log:create") && !!teacherId.value);
const teacherName = computed(() => teachers.value.find(t => t.value === teacherId.value)?.label || "");
const expandedId = ref("");
let requestNo = 0;
function reset() { showForm.value = false; location.value = ""; description.value = ""; photos.value = []; editing.value = null; }
watch(teacherId, () => { reset(); rows.value = []; total.value = 0; page.value = 1; void load(); });
async function load(append = false) {
  if (append && loading.value) return;
  const request = ++requestNo, selected = teacherId.value;
  if (!selected) { rows.value = []; total.value = 0; loading.value = false; error.value = ""; return; }
  loading.value = true; error.value = "";
  try {
    const result = await listWorkLogs(selected, append ? page.value + 1 : 1);
    if (request !== requestNo) return;
    rows.value = (append ? [...rows.value, ...result.items] : result.items).map(r => ({ ...r, photos: withFileUrls(r.photos) }));
    page.value = result.page; total.value = result.total;
  } catch (e) { if (request === requestNo) { error.value = e instanceof Error ? e.message : "加载失败"; if (!append) { rows.value = []; total.value = 0; } } }
  finally { if (request === requestNo) loading.value = false; }
}
async function refresh() {
  if (!hasPermission("admission_work_log:list")) { rows.value = []; teachers.value = []; error.value = "没有工作记录查看权限"; return; }
  if (showForm.value) return;
  loading.value = true;
  try {
    teachers.value = await workLogTeachers();
    const next = teachers.value.some(t => t.value === teacherId.value)
      ? teacherId.value : teachers.value.length === 1 ? teachers.value[0]!.value : "";
    if (next !== teacherId.value) teacherId.value = next;
    else await load();
  } catch (e) {
    teachers.value = []; rows.value = []; total.value = 0; loading.value = false;
    error.value = e instanceof Error ? e.message : "加载失败";
  }
}
onShow(refresh);
function choose() {
  const count = photoLimit - photos.value.length;
  if (saving.value || count <= 0) return;
  uni.chooseImage({
    count,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: result => {
      const paths = Array.isArray(result.tempFilePaths) ? result.tempFilePaths : [result.tempFilePaths];
      photos.value = [...photos.value, ...paths.map(path => ({ path }))].slice(0, photoLimit);
    },
  });
}
function open(row?: WorkLog) {
  if (saving.value || loading.value) return;
  editing.value = row || null;
  location.value = row?.location || "";
  description.value = row?.description || "";
  photos.value = row?.photos.map(p => ({ path: p.url, id: p.id })) || [];
  const time = row ? new Date(row.punched_at) : new Date();
  workDate.value = dateKey(time);
  workTime.value = timeText(time);
  showForm.value = true;
  uni.pageScrollTo({ scrollTop: 0, duration: 0 });
}
async function submit() {
  if (saving.value) return;
  const missing = [!teacherId.value && "招生老师", !workDate.value && "工作日期", !workTime.value && "工作时间", !description.value.trim() && "工作说明"].filter(Boolean);
  if (missing.length) { showApiError(new Error(`请填写：${missing.join("、")}`)); return; }
  saving.value = true;
  try {
    // 保存上传结果，业务提交失败后重试不重复上传。
    for (const photo of photos.value) if (!photo.id) photo.id = await uploadPhoto(photo.path, "admission_work_log_photo");
    const original = editing.value ? new Date(editing.value.punched_at) : null;
    const punchedAt = original && dateKey(original) === workDate.value && timeText(original) === workTime.value
      ? original.toISOString() : new Date(`${workDate.value}T${workTime.value}:00`).toISOString();
    await saveWorkLog({ teacher_id: teacherId.value, punched_at: punchedAt,
      location: location.value.trim() || null, description: description.value.trim(), photo_ids: photos.value.map(p => p.id!),
      ...(editing.value ? { expected_updated_at: editing.value.updated_at } : {}),
    }, editing.value?.id);
    reset(); uni.showToast({ title: "已保存工作留痕", icon: "success" }); await load();
  } catch (e) { showApiError(e); } finally { saving.value = false; }
}
async function remove(row: WorkLog) {
  if (saving.value || !await confirmAction("删除记录", "确定删除这条工作记录？")) return;
  saving.value = true;
  try { await deleteWorkLog(row); if (editing.value?.id === row.id) reset(); await load(); }
  catch (e) { showApiError(e); } finally { saving.value = false; }
}
function preview(photo: FileItem, all: FileItem[]) { uni.previewImage({ current: photo.url, urls: all.map(p => p.url) }); }
function previewDraft(path: string) { uni.previewImage({ current: path, urls: photos.value.map(photo => photo.path) }); }
</script>
<template>
  <view class="page-shell admission-page" :class="{ 'admission-page--footer': showForm || canCreate }">
    <template v-if="showForm">
      <view class="card admission-card">
        <text class="title-md">{{ editing ? '编辑工作记录' : '新增工作记录' }}</text>
        <text class="hint">{{ teacherName }}</text>
        <view class="date-fields">
          <view>
            <text class="field-label"><text class="error">* </text>工作日期</text>
            <picker mode="date" :value="workDate" :disabled="saving" @change="workDate = String($event.detail.value)"><view class="input">{{ workDate }}</view></picker>
          </view>
          <view>
            <text class="field-label"><text class="error">* </text>工作时间</text>
            <picker mode="time" :value="workTime" :disabled="saving" @change="workTime = String($event.detail.value)"><view class="input">{{ workTime }}</view></picker>
          </view>
        </view>
        <text class="field-label">地点（选填）</text><input v-model="location" :disabled="saving" class="input" maxlength="255" placeholder="宣讲点 / 家访 / 摆点" />
        <text class="field-label"><text class="error">* </text>工作说明</text><textarea v-model="description" :disabled="saving" class="textarea" maxlength="5000" placeholder="今天做了哪些招生工作" />
        <view class="photo-field">
          <view class="photo-heading">
            <text class="field-label">工作照片（选填）</text>
            <text class="hint">{{ photos.length }}/{{ photoLimit }} 张</text>
          </view>
          <view class="photo-grid">
            <view v-for="(photo, index) in photos" :key="`${photo.path}-${index}`" class="photo-tile">
              <image class="draft-photo" :src="photo.path" mode="aspectFill" @tap="previewDraft(photo.path)" />
              <button v-if="!saving" class="photo-remove" :aria-label="`移除第 ${index + 1} 张照片`"
                @tap.stop="photos.splice(index, 1)">×</button>
            </view>
            <button v-if="photos.length < photoLimit" class="photo-add" :disabled="saving" @tap="choose">
              <text class="photo-plus">＋</text>
              <text>拍照/相册</text>
            </button>
          </view>
          <text class="hint photo-hint">单张不超过 10 MB</text>
        </view>
      </view>
      <view class="footer">
        <button class="btn-ghost" :disabled="saving" @tap="reset">返回列表</button>
        <button class="btn-primary" :disabled="saving" :loading="saving" @tap="submit">{{ editing ? '保存修改' : '提交记录' }}</button>
      </view>
    </template>
    <template v-else>
      <view class="card admission-card">
        <view class="heading"><text class="title-md">工作留痕</text><text class="hint">共 {{ total }} 条</text></view>
        <AdmissionPicker v-if="teachers.length > 1" v-model="teacherId" :options="teachers" label="招生老师" :disabled="saving" />
        <text v-else-if="teacherName" class="hint">{{ teacherName }}</text>
      </view>
      <view v-if="error || loading || !rows.length" class="card admission-card">
        <text v-if="error" class="error" @tap="refresh">{{ error }}（点击重试）</text>
        <text v-else class="hint">{{ loading ? '加载中…' : !teachers.length ? (hasPermission('admission_work_log:manage_all') ? '当前授权范围内暂无招生老师' : '当前账号未关联招生档案，请联系招生办登记') : !teacherId ? '请选择招生老师查看工作记录' : '暂无工作记录' }}</text>
      </view>
      <view v-for="row in rows" :key="row.id" class="card admission-card">
        <view class="heading"><text class="title-md">{{ row.location || '招生工作记录' }}</text><text v-if="row.photos.length" class="chip">{{ row.photos.length }} 张照片</text></view>
        <text class="hint">{{ dateTimeText(new Date(row.punched_at)) }}</text>
        <view class="detail">
          <text class="description" :class="{ 'description--preview': expandedId !== row.id }">{{ row.description }}</text>
          <view v-if="expandedId === row.id && row.photos.length" class="photo-row">
            <image v-for="photo in row.photos" :key="photo.id" class="thumb" :src="photo.url" mode="aspectFill" @tap="preview(photo, row.photos)" />
          </view>
        </view>
        <view class="actions">
          <button class="btn-sm btn-secondary" @tap="expandedId = expandedId === row.id ? '' : row.id">{{ expandedId === row.id ? '收起详情' : '查看详情' }}</button>
          <button v-if="hasPermission('admission_work_log:update')" class="btn-sm btn-ghost" :disabled="saving" @tap="open(row)">编辑</button>
          <button v-if="hasPermission('admission_work_log:delete')" class="btn-sm btn-danger" :disabled="saving" @tap="remove(row)">删除</button>
        </view>
      </view>
      <button class="btn-sm btn-ghost load-more" v-if="rows.length && rows.length < total" :disabled="loading" @tap="load(true)">加载更多</button>
      <view v-if="canCreate" class="footer"><button class="btn-primary" :disabled="saving || loading || !!error" @tap="open()">记工作</button></view>
    </template>
  </view>
</template>
<style scoped lang="scss">
@use "../admissions-info/admission-page";
.date-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 16rpx; }
.textarea { width: auto; height: 220rpx; }
.photo-row { display: flex; gap: 16rpx; flex-wrap: wrap; margin-top: 18rpx; }
.thumb { width: 140rpx; height: 140rpx; border-radius: 16rpx; }
.photo-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 12rpx; }
.photo-grid { display: flex; flex-wrap: wrap; gap: 16rpx; }
.photo-tile, .draft-photo, .photo-add { width: 160rpx; height: 160rpx; border-radius: 16rpx; }
.photo-tile { position: relative; }
.draft-photo { display: block; }
.photo-add { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8rpx;
  margin: 0; padding: 0; border: 2rpx dashed #ccd6e2; background: #f7f9fc; color: #6e7d91;
  font-size: 20rpx; line-height: 1.3; }
.photo-plus { color: #1769e0; font-size: 40rpx; line-height: 1; }
.photo-remove { position: absolute; top: 5rpx; right: 5rpx; display: flex; align-items: center; justify-content: center;
  width: 46rpx; height: 46rpx; margin: 0; padding: 0; border-radius: 50%; background: rgb(15 23 42 / 75%);
  color: #fff; font-size: 32rpx; line-height: 1; }
.photo-add::after, .photo-remove::after { border: 0; }
.photo-hint { margin-top: 10rpx; }
.description { display: block; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.65; }
.description--preview { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow: hidden; }
</style>
