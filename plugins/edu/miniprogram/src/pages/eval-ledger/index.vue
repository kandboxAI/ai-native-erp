<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { onShow } from "@dcloudio/uni-app";
import {
  ledgerOptions,
  listLedger,
  saveLedger,
  deleteLedger,
  requestId,
  type LedgerOptions,
  type LedgerRow,
  type Bucket,
} from "@plugins/edu/miniprogram/src/api/eduHomeroomLedger";
const options = ref<LedgerOptions>(),
  formOptions = ref<LedgerOptions>();
const rows = ref<LedgerRow[]>([]),
  page = ref(1),
  total = ref(0),
  loading = ref(false),
  saving = ref(false),
  showForm = ref(false),
  error = ref("");
const month = ref(""),
  classId = ref(""),
  bucket = ref("");
const editing = ref<LedgerRow>();
const form = reactive({
  class_id: "",
  date: "",
  bucket: "quant" as Bucket,
  item_key: "",
  score: "-1",
  note: "",
  request_id: "",
  expected_version: undefined as number | undefined,
});
const formItems = computed(() => formOptions.value?.items[form.bucket] || []);
const classNames = computed(() => [
  "全部班级",
  ...(options.value?.classes.map((c) => c.label) || []),
]);
const scoreText = (score: number) => (score > 0 ? `+${score}` : String(score));
async function refresh() {
  loading.value = true;
  error.value = "";
  try {
    const data = await listLedger({
      month: month.value,
      class_id: classId.value,
      bucket: bucket.value,
      page: page.value,
      page_size: 20,
    });
    rows.value = data.items;
    total.value = data.total;
  } catch (e) {
    rows.value = [];
    total.value = 0;
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
async function reload() {
  if (saving.value || loading.value) return;
  loading.value = true;
  error.value = "";
  rows.value = [];
  try {
    options.value = await ledgerOptions();
    if (!month.value) month.value = options.value.today.slice(0, 7);
    await refresh();
  } catch (e) {
    options.value = undefined;
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
function search() {
  if (loading.value || saving.value) return;
  page.value = 1;
  void refresh();
}
function monthChange(e: { detail: { value: string } }) {
  month.value = e.detail.value.slice(0, 7);
  search();
}
function classChange(e: { detail: { value: string | number } }) {
  classId.value =
    options.value?.classes[Number(e.detail.value) - 1]?.value || "";
  search();
}
function bucketChange(e: { detail: { value: string | number } }) {
  bucket.value = ["", "quant", "routine"][Number(e.detail.value)] || "";
  search();
}
async function open(row?: LedgerRow) {
  if (loading.value || saving.value) return;
  loading.value = true;
  error.value = "";
  try {
    formOptions.value = await ledgerOptions(row ? "update" : "create");
    editing.value = row;
    Object.assign(form, {
      class_id: row?.class_id || "",
      date: row?.date || formOptions.value.today,
      bucket: row?.bucket || "quant",
      item_key: row?.item_key || "",
      score: String(row?.score ?? -1),
      note: row?.note || "",
      request_id: row?.request_id || requestId(),
      expected_version: row?.version,
    });
    showForm.value = true;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
function formClass(e: { detail: { value: string | number } }) {
  form.class_id =
    formOptions.value?.classes[Number(e.detail.value) - 1]?.value || "";
}
function formBucket(e: { detail: { value: string | number } }) {
  form.bucket = Number(e.detail.value) === 0 ? "quant" : "routine";
  form.item_key = "";
}
function formItem(e: { detail: { value: string | number } }) {
  form.item_key = formItems.value[Number(e.detail.value) - 1]?.key || "";
}
async function submit() {
  if (saving.value || loading.value) return;
  let missing = "";
  if (!form.class_id) missing = "班级";
  else if (!form.date) missing = "登记日期";
  else if (form.bucket === "quant" && !form.item_key) missing = "考核项目";
  if (missing) {
    uni.showToast({ title: `请选择${missing}`, icon: "none" });
    return;
  }
  const score = Number(form.score);
  if (
    !/^-?\d+(\.\d{1,2})?$/.test(form.score.trim()) ||
    !Number.isFinite(score) ||
    score === 0 ||
    Math.abs(score) > 1000
  ) {
    uni.showToast({
      title: "请填写非0分值，最多两位小数，范围-1000至1000",
      icon: "none",
    });
    return;
  }
  saving.value = true;
  error.value = "";
  try {
    await saveLedger({ ...form, score }, editing.value?.id);
    showForm.value = false;
    uni.showToast({ title: "已保存", icon: "success" });
    page.value = 1;
    await refresh();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}
function remove(row: LedgerRow) {
  if (loading.value || saving.value) return;
  uni.showModal({
    title: "删除督察记录",
    content: "确认删除这条加扣分记录？",
    success: async (result) => {
      if (!result.confirm) return;
      saving.value = true;
      error.value = "";
      try {
        await deleteLedger(row);
        if (rows.value.length === 1 && page.value > 1) page.value--;
        await refresh();
      } catch (e) {
        error.value = (e as Error).message;
      } finally {
        saving.value = false;
      }
    },
  });
}
function turn(offset: number) {
  if (loading.value || saving.value) return;
  page.value += offset;
  void refresh();
}
onShow(() => {
  if (!showForm.value) void reload();
});
</script>
<template>
  <view class="page-shell">
    <view class="card hero"
      ><text class="title">督察记录</text
      ><view class="muted">加扣分统一登记，请在说明中填写依据。</view></view
    >
    <view v-if="error" class="card"
      ><text class="minus">{{ error }}</text
      ><button
        v-if="!showForm"
        size="mini"
        :disabled="loading || saving"
        @tap="reload"
      >
        重新加载</button
      ><view v-else class="muted"
        >未保存的内容已保留；版本冲突时请取消编辑，刷新后重试。</view
      ></view
    >
    <view v-if="options && !showForm" class="card filters">
      <picker
        mode="date"
        fields="month"
        :value="month"
        :disabled="loading || saving"
        @change="monthChange"
        ><view class="picker">{{ month }} ▾</view></picker
      >
      <picker
        :range="classNames"
        :disabled="loading || saving"
        @change="classChange"
        ><view class="picker"
          >{{
            options.classes.find((c) => c.value === classId)?.label ||
            "全部班级"
          }}
          ▾</view
        ></picker
      >
      <picker
        :range="['全部账本', '班级量化', '常规工作']"
        :disabled="loading || saving"
        @change="bucketChange"
        ><view class="picker"
          >{{
            bucket === "quant"
              ? "班级量化"
              : bucket === "routine"
                ? "常规工作"
                : "全部账本"
          }}
          ▾</view
        ></picker
      >
      <button
        v-if="options.can_create"
        class="btn-primary"
        :disabled="loading || saving"
        @tap="open()"
      >
        新增记分
      </button>
    </view>
    <view v-if="loading" class="card muted">加载中…</view>
    <template v-if="!showForm">
      <view v-for="row in rows" :key="row.id" class="card"
        ><view class="row between"
          ><text class="title">{{ row.class_name }}</text
          ><text class="score" :class="row.score < 0 ? 'minus' : 'plus'">{{
            scoreText(row.score)
          }}</text></view
        ><view class="muted">{{ row.teacher }} · {{ row.date }}</view
        ><view class="muted"
          >{{ row.bucket === "quant" ? "班级量化" : "常规工作" }} ·
          {{ row.item_label }}</view
        ><view class="note">{{ row.note || "无补充说明" }}</view
        ><view class="muted"
          >{{ row.recorder }} ·
          {{ row.source === "mobile" ? "手机登记" : "PC登记" }}</view
        ><view class="actions"
          ><button
            v-if="options?.can_update"
            size="mini"
            :disabled="saving || loading"
            @tap="open(row)"
          >
            编辑</button
          ><button
            v-if="options?.can_delete"
            size="mini"
            :disabled="saving || loading"
            @tap="remove(row)"
          >
            删除
          </button></view
        ></view
      >
      <view
        v-if="options && !loading && !error && !rows.length"
        class="card muted"
        >暂无督察记录</view
      >
      <view v-if="total" class="pagination"
        ><button
          size="mini"
          :disabled="page <= 1 || loading || saving"
          @tap="turn(-1)"
        >
          上一页</button
        ><text>{{ page }} / {{ Math.ceil(total / 20) }} · 共{{ total }}条</text
        ><button
          size="mini"
          :disabled="page * 20 >= total || loading || saving"
          @tap="turn(1)"
        >
          下一页
        </button></view
      >
    </template>
    <view v-if="showForm" class="card">
      <view class="title">{{ editing ? "编辑" : "新增" }}督察记录</view>
      <view class="field"
        ><text class="required">*</text> 登记日期<picker
          mode="date"
          :value="form.date"
          :end="formOptions?.today"
          :disabled="saving"
          @change="form.date = $event.detail.value"
          ><view class="picker">{{ form.date }} ▾</view></picker
        ></view
      >
      <view class="field"
        ><text class="required">*</text> 班级<picker
          :range="[
            { value: '', label: '请选择班级' },
            ...(formOptions?.classes || []),
          ]"
          :value="
            (formOptions?.classes.findIndex((c) => c.value === form.class_id) ??
              -1) + 1
          "
          range-key="label"
          :disabled="saving"
          @change="formClass"
          ><view class="picker"
            >{{
              formOptions?.classes.find((c) => c.value === form.class_id)
                ?.label || "请选择班级"
            }}
            ▾</view
          ></picker
        ></view
      >
      <view class="field"
        ><text class="required">*</text> 账本<picker
          :range="['班级量化', '常规工作']"
          :value="form.bucket === 'quant' ? 0 : 1"
          :disabled="saving"
          @change="formBucket"
          ><view class="picker"
            >{{ form.bucket === "quant" ? "班级量化" : "常规工作" }} ▾</view
          ></picker
        ></view
      >
      <view class="field"
        ><text v-if="form.bucket === 'quant'" class="required">*</text>
        项目<picker
          :range="[
            '请选择（常规工作可不分项）',
            ...formItems.map((i) => i.label),
          ]"
          :disabled="saving"
          @change="formItem"
          ><view class="picker"
            >{{
              formItems.find((i) => i.key === form.item_key)?.label || "请选择"
            }}
            ▾</view
          ></picker
        ></view
      >
      <view class="field"
        ><text class="required">*</text> 分值<input
          v-model="form.score"
          :disabled="saving"
          class="input"
          placeholder="扣分填负数，加分填正数，如 -1.5"
      /></view>
      <view class="field"
        >说明<textarea
          v-model="form.note"
          :disabled="saving"
          :maxlength="5000"
          class="textarea"
          placeholder="加扣分依据（选填）"
        />
      </view>
      <view class="muted">班主任按登记日期的任职关系自动记录。</view
      ><button
        class="btn-primary"
        :loading="saving"
        :disabled="saving"
        @tap="submit"
      >
        保存</button
      ><button :disabled="saving" @tap="showForm = false">取消</button>
    </view>
  </view>
</template>
<style scoped>
.title {
  font-size: 32rpx;
  font-weight: 600;
}
.muted {
  color: #8792a3;
  font-size: 24rpx;
  margin-top: 12rpx;
  line-height: 1.6;
}
.score {
  font-size: 34rpx;
  font-weight: 700;
}
.minus,
.required {
  color: #d4534d;
}
.plus {
  color: #138b5a;
}
.note {
  margin-top: 18rpx;
  white-space: pre-wrap;
}
.field {
  margin-top: 24rpx;
}
.picker,
.input,
.textarea {
  box-sizing: border-box;
  width: 100%;
  padding: 20rpx;
  background: #f6f8fb;
  border-radius: 12rpx;
  margin-top: 12rpx;
}
.textarea {
  height: 180rpx;
}
.actions,
.pagination {
  display: flex;
  align-items: center;
  gap: 18rpx;
  margin-top: 24rpx;
}
.actions button {
  margin: 0;
}
.pagination {
  justify-content: space-between;
  font-size: 24rpx;
}
.btn-primary {
  margin-top: 24rpx;
  margin-bottom: 20rpx;
}
</style>
