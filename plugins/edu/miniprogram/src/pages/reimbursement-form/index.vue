<script setup lang="ts">
import { reactive, ref } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import { bootstrapStore } from "@/store/app";
import { hasPermission } from "@/utils/permissions";
import { uploadPhoto, uploadAnyFile, discardFile } from "@/api/systemFile";
import {
  getClaim,
  saveClaim,
  claimAction,
  today,
  amountError,
} from "@plugins/edu/miniprogram/src/api/eduReimbursement";
bootstrapStore();
const editable = ref(hasPermission("finance_reimbursement:create"));
const id = ref(""),
  form = reactive({
    title: "",
    description: "",
    expense_date: today(),
    amount: "",
  });
type Attachment = {
  id: string;
  name: string;
  url: string;
  image: boolean;
  isNew: boolean;
};
const files = ref<Attachment[]>([]),
  busy = ref(false),
  uploading = ref(false),
  loading = ref(false),
  error = ref("");
const scene = "finance_reimbursement_receipt",
  maxBytes = 20 * 1024 * 1024;
function fail(e: unknown, fallback: string) {
  error.value = e instanceof Error ? e.message : fallback;
}
function preview(f: Attachment) {
  if (f.image)
    uni.previewImage({
      current: f.url,
      urls: files.value.filter((x) => x.image).map((x) => x.url),
    });
}
function photos() {
  if (uploading.value || busy.value || loading.value || !editable.value) return;
  if (files.value.length >= 10) {
    error.value = "最多上传10个单据文件";
    return;
  }
  uni.chooseImage({
    count: 10 - files.value.length,
    sizeType: ["compressed"],
    sourceType: ["camera", "album"],
    success: async (result) => {
      uploading.value = true;
      error.value = "";
      try {
        for (const path of result.tempFilePaths) {
          const fileId = await uploadPhoto(path, scene, undefined, maxBytes);
          files.value.push({
            id: fileId,
            name: `单据照片 ${files.value.length + 1}`,
            url: path,
            image: true,
            isNew: true,
          });
        }
      } catch (e) {
        fail(e, "照片上传失败，请重试");
      } finally {
        uploading.value = false;
      }
    },
    fail: (e) => {
      if (!e.errMsg?.includes("cancel")) error.value = "无法选择照片，请重试";
    },
  });
}
function pdf() {
  if (uploading.value || busy.value || loading.value || !editable.value) return;
  if (files.value.length >= 10) {
    error.value = "最多上传10个单据文件";
    return;
  }
  const picker = uni as unknown as {
    chooseMessageFile?: (options: unknown) => void;
    chooseFile?: (options: unknown) => void;
  };
  const select = picker.chooseMessageFile || picker.chooseFile;
  if (!select) {
    error.value = "当前客户端暂不支持选择PDF，请使用拍照或相册上传";
    return;
  }
  select({
    count: 1,
    type: "file",
    extension: ["pdf"],
    success: async (result: {
      tempFiles: {
        path?: string;
        tempFilePath?: string;
        name: string;
        size?: number;
      }[];
    }) => {
      const f = result.tempFiles[0],
        path = f?.path || f?.tempFilePath;
      if (!path || !f.name.toLowerCase().endsWith(".pdf")) {
        error.value = "请选择PDF单据";
        return;
      }
      uploading.value = true;
      error.value = "";
      try {
        const fileId = await uploadAnyFile(
          path,
          scene,
          "application/pdf",
          maxBytes,
          f.name,
        );
        files.value.push({
          id: fileId,
          name: f.name,
          url: path,
          image: false,
          isNew: true,
        });
      } catch (e) {
        fail(e, "PDF上传失败");
      } finally {
        uploading.value = false;
      }
    },
    fail: (e: { errMsg?: string }) => {
      if (!e.errMsg?.includes("cancel")) error.value = "选择文件失败，请重试";
    },
  });
}
async function remove(index: number) {
  if (uploading.value || busy.value || loading.value || !editable.value) return;
  const file = files.value[index];
  if (!file) return;
  files.value.splice(index, 1);
  if (file.isNew) await discardFile(file.id).catch(() => undefined);
}
async function save(submit: boolean) {
  if (busy.value || uploading.value || loading.value || !editable.value) return;
  if (!hasPermission("finance_reimbursement:create")) {
    error.value = "当前账号没有报销申请权限";
    return;
  }
  error.value = !form.title.trim()
    ? "请填写报销事项"
    : !form.expense_date
      ? "请选择费用发生日期"
      : amountError(form.amount);
  if (!error.value && submit && !files.value.length)
    error.value = "请先拍照或上传纸质单据";
  if (error.value) return;
  busy.value = true;
  try {
    const result = await saveClaim(id.value, {
      ...form,
      title: form.title.trim(),
      file_ids: files.value.map((f) => f.id),
    });
    id.value = result.id;
    files.value = files.value.map((f) => ({ ...f, isNew: false }));
    if (submit) await claimAction(result.id, "submit");
    uni.showToast({
      title: submit ? "已提交审批" : "草稿已保存",
      icon: "success",
    });
    uni.redirectTo({
      url: `/pages/reimbursement-detail/index?id=${encodeURIComponent(result.id)}`,
    });
  } catch (e) {
    fail(e, "保存失败，请重试");
  } finally {
    busy.value = false;
  }
}
onLoad(async (options) => {
  if (!options?.id) return;
  id.value = String(options.id);
  loading.value = true;
  try {
    const row = await getClaim(id.value);
    editable.value = row.can_edit;
    if (!row.can_edit) {
      error.value = "当前申请不可修改";
      return;
    }
    Object.assign(form, {
      title: row.title,
      description: row.description,
      expense_date: row.expense_date,
      amount: String(row.amount),
    });
    files.value = row.files.map((f) => ({
      id: f.id,
      name: f.file_name,
      url: f.url,
      image: f.file_kind === "image",
      isNew: false,
    }));
  } catch (e) {
    fail(e, "报销申请加载失败");
  } finally {
    loading.value = false;
  }
});
</script>
<template>
  <view class="page">
    <view class="heading">{{ id ? "修改报销" : "申请报销" }}</view
    ><text class="muted">填写报销事项，拍照上传纸质单据</text>
    <view v-if="error" class="error">{{ error }}</view
    ><view v-if="loading" class="empty">正在加载申请…</view>
    <view v-else class="card"
      ><text class="label" style="margin-top: 0"
        >报销事项 <text class="required">*</text></text
      ><view class="field"
        ><input
          v-model="form.title"
          maxlength="200"
          placeholder="例如：外出培训交通费" /></view
      ><text class="label">费用发生日期 <text class="required">*</text></text
      ><picker
        mode="date"
        :value="form.expense_date"
        @change="form.expense_date = $event.detail.value"
        ><view class="field row"
          ><text>{{ form.expense_date }}</text
          ><text class="muted">选择日期 ›</text></view
        ></picker
      ><text class="label">报销金额（元） <text class="required">*</text></text
      ><view class="field row"
        ><text class="money-input">¥</text
        ><input
          v-model="form.amount"
          class="money-input"
          type="digit"
          placeholder="0.00"
          maxlength="19"
          style="flex: 1; min-width: 0" /></view
      ><text class="label">事项说明</text
      ><textarea
        v-model="form.description"
        class="field textarea"
        placeholder="补充报销用途、人数等情况（选填）"
        maxlength="2000"
        :auto-height="false"
      />
    </view>
    <view class="card"
      ><view class="row" style="margin-bottom: 24rpx"
        ><text class="section-title" style="margin: 0"
          >纸质单据 <text class="required">*</text></text
        ><text class="muted">{{ files.length }} / 10</text></view
      ><view class="receipts"
        ><view v-for="(file, index) in files" :key="file.id" class="receipt"
          ><image
            v-if="file.image"
            :src="file.url"
            mode="aspectFill"
            @tap="preview(file)"
          /><text v-else class="file-label">PDF · {{ file.name }}</text
          ><text class="remove" @tap.stop="remove(index)">×</text></view
        ></view
      ><view class="split" style="margin-top: 24rpx"
        ><button
          class="button ghost"
          :disabled="uploading || busy || loading || !editable"
          @tap="photos"
        >
          拍照 / 相册</button
        ><button class="button ghost" :disabled="uploading || busy || loading || !editable" @tap="pdf">
          上传PDF
        </button></view
      ><text class="muted" style="display: block; margin-top: 18rpx">{{
        uploading ? "正在上传，请稍候…" : "支持图片、PDF，单个不超过20MB。"
      }}</text></view
    >
    <view class="bottom-actions"
      ><button
        class="button ghost"
        :disabled="busy || uploading || loading || !editable"
        @tap="save(false)"
      >
        保存草稿</button
      ><button
        class="button primary"
        :loading="busy"
        :disabled="busy || uploading || loading || !editable"
        @tap="save(true)"
      >
        提交审批
      </button></view
    >
  </view>
</template>
<style lang="scss" scoped>
@use "../reimbursement/mobile.scss";
</style>
