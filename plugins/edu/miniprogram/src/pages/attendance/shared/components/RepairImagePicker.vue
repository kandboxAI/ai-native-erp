<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from "vue";
import {
  deletePendingRepairImage,
  REPAIR_IMAGE_MAX_MB,
  uploadRepairImage,
  type RepairScene,
  type RepairUploadItem,
} from "@plugins/edu/miniprogram/src/api/eduRepairOrder";

const props = withDefaults(defineProps<{
  modelValue: RepairUploadItem[];
  scene: RepairScene;
  max?: number;
  required?: boolean;
  title?: string;
  disabled?: boolean;
}>(), { max: 6, required: false, title: "图片" });
const emit = defineEmits<{ (event: "update:modelValue", value: RepairUploadItem[]): void }>();
const items = ref<RepairUploadItem[]>([...props.modelValue]);

watch(() => props.modelValue, value => {
  items.value = [...value];
}, { deep: true });

function commit() {
  emit("update:modelValue", [...items.value]);
}

function update(key: string, values: Partial<RepairUploadItem>) {
  const item = items.value.find(row => row.key === key);
  if (!item) return;
  Object.assign(item, values);
  commit();
}

function compress(path: string): Promise<string> {
  const compressImage = (uni as any).compressImage as
    ((options: UniApp.CompressImageOptions) => void) | undefined;
  // H5 端没有实现 compressImage。选择图片时已经请求压缩，此处在不支持的
  // 平台直接上传原图，大小与格式仍由 uploadRepairImage 统一校验。
  if (typeof compressImage !== "function") return Promise.resolve(path);
  return new Promise(resolve => {
    compressImage({
      src: path,
      quality: 80,
      success: result => resolve(result.tempFilePath),
      fail: () => resolve(path),
    });
  });
}

async function startUpload(key: string) {
  if (props.disabled) return;
  const item = items.value.find(row => row.key === key);
  if (!item) return;
  update(key, { status: "uploading", progress: 0, error: undefined });
  try {
    const path = await compress(item.localPath);
    const attachment = await uploadRepairImage(path, props.scene);
    update(key, { status: "ready", progress: 100, attachment });
  } catch (error: any) {
    const message = error?.message || "上传失败，请重试";
    update(key, { status: "failed", error: message });
    uni.showToast({ title: message, icon: "none", duration: 3500 });
  }
}

function chooseImages() {
  if (props.disabled) return;
  const count = props.max - items.value.length;
  if (count <= 0) return;
  uni.chooseImage({
    count,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: result => {
      const paths = Array.isArray(result.tempFilePaths) ? result.tempFilePaths : [result.tempFilePaths];
      const added = paths.slice(0, count).map((localPath: string) => ({
        key: `${Date.now()}-${Math.random()}`,
        localPath,
        status: "pending" as const,
        progress: 0,
      }));
      items.value.push(...added);
      commit();
      void (async () => {
        for (const item of added) await startUpload(item.key);
      })();
    },
  });
}

async function remove(index: number) {
  if (props.disabled) return;
  const item = items.value[index];
  if (!item || item.status === "uploading") return;
  items.value.splice(index, 1);
  commit();
  if (item.attachment) {
    try { await deletePendingRepairImage(item.attachment.id); }
    catch { uni.showToast({ title: "临时图片清理失败，将自动过期", icon: "none" }); }
  }
}

function preview(index: number) {
  const urls = items.value.map(item => item.localPath);
  uni.previewImage({ current: urls[index], urls });
}

onBeforeUnmount(() => {
  for (const item of items.value) {
    if (item.attachment) void deletePendingRepairImage(item.attachment.id).catch(() => undefined);
  }
});
</script>

<template>
  <view class="repair-image-picker">
    <view class="picker-title">
      <text :class="{ required }">{{ title }}</text>
      <text>{{ items.length }}/{{ max }}</text>
    </view>
    <text class="hint">支持 JPG、PNG、WebP，单张不超过{{ REPAIR_IMAGE_MAX_MB }}MB</text>
    <view class="grid">
      <view v-for="(item, index) in items" :key="item.key" class="photo-wrap">
        <image :src="item.localPath" class="photo" mode="aspectFill" @tap="preview(index)" />
        <view v-if="item.status === 'uploading'" class="mask">{{ item.progress }}%</view>
        <view v-else-if="item.status === 'failed'" class="mask failed" @tap="startUpload(item.key)">
          <text class="failure-reason">{{ item.error || "上传失败" }}</text><text>点击重试</text>
        </view>
        <view v-if="item.status !== 'uploading' && !disabled" class="remove" @tap.stop="remove(index)">×</view>
      </view>
      <view v-if="items.length < max && !disabled" class="upload" @tap="chooseImages">
        <text class="plus">＋</text><text>添加图片</text>
      </view>
    </view>
  </view>
</template>

<style scoped lang="scss">
.repair-image-picker{display:block;width:100%;margin-top:12rpx;line-height:normal}.picker-title{display:flex;justify-content:space-between;color:#66768a;font-size:22rpx}.required::after{color:#d34848;content:" *"}.hint{display:block;margin:8rpx 0 14rpx;color:#98a3b1;font-size:19rpx}.grid{display:flex;flex-wrap:wrap;gap:16rpx}.photo-wrap,.photo,.upload{width:176rpx;height:176rpx;border-radius:16rpx}.photo-wrap{position:relative}.photo{display:block}.upload{display:flex;box-sizing:border-box;align-items:center;justify-content:center;color:#718096;border:2rpx dashed #cbd5e1;background:#f8fafc;flex-direction:column;font-size:20rpx}.plus{color:#1769d2;font-size:42rpx}.mask{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#fff;border-radius:16rpx;background:rgba(15,23,42,.58);font-size:22rpx;text-align:center}.mask.failed{gap:5rpx;padding:10rpx;box-sizing:border-box;background:rgba(153,27,27,.78);flex-direction:column}.failure-reason{display:-webkit-box;overflow:hidden;line-height:1.3;-webkit-box-orient:vertical;-webkit-line-clamp:3}.remove{position:absolute;top:-10rpx;right:-10rpx;display:flex;width:38rpx;height:38rpx;align-items:center;justify-content:center;color:#fff;border-radius:50%;background:rgba(15,23,42,.8);font-size:28rpx}
</style>
