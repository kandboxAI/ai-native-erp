<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { Bell } from "@element-plus/icons-vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { DISPLAY_DATETIME_MINUTE_FMT, PICKER_DATETIME_FORMAT, formatTime } from "@/utils/datetime";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import {
  insurancePurchaseNoticeOptions, insuranceTypeLabels, listInsurancePurchaseNotices,
  listInsurancePurchaseWaivers, publishInsurancePurchaseNotice,
  type InsurancePurchaseNotice, type InsurancePurchaseWaiver, type InsuranceTypeCode
} from "@plugins/edu/web/src/api/education";

const report = (error: unknown, fallback: string) =>
  message(getHttpErrorMessage(error, fallback), { type: "error" });
const publisherVisible = ref(false);
const saving = ref(false);
const classes = ref<{ id: string; class_name: string; org_name: string }[]>([]);
const form = reactive({
  class_ids: [] as string[], insurance_year: new Date().getFullYear(), insurance_type_code: "" as InsuranceTypeCode | "",
  closes_at: "", purchase_instructions: ""
});
const allClassesSelected = computed(() => classes.value.length > 0 && form.class_ids.length === classes.value.length);

function selectAllClasses(checked: boolean | string | number) {
  form.class_ids = checked === true ? classes.value.map(row => row.id) : [];
}

async function openPublisher() {
  try {
    classes.value = (await insurancePurchaseNoticeOptions()).data;
    Object.assign(form, {
      class_ids: [], insurance_year: new Date().getFullYear(), insurance_type_code: "",
      closes_at: "", purchase_instructions: ""
    });
    publisherVisible.value = true;
  } catch (error) {
    report(error, "班级选项加载失败");
  }
}

async function publish() {
  if (saving.value) return;
  if (!form.class_ids.length || !form.insurance_year || !form.insurance_type_code || !form.closes_at || !form.purchase_instructions.trim()) {
    message("请填写年度、险种、班级、通知内容和确认截止时间", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const { data } = await publishInsurancePurchaseNotice({
      ...form, insurance_type_code: form.insurance_type_code,
      purchase_instructions: form.purchase_instructions.trim()
    });
    const summary = [
      `已发布 ${data.published_class_count} 个班级，覆盖 ${data.student_count} 名学生，家长站内通知 ${data.notification_count} 人次`
    ];
    if (data.already_published_class_count) summary.push(`跳过 ${data.already_published_class_count} 个已发布班级`);
    if (data.empty_class_count) summary.push(`跳过 ${data.empty_class_count} 个无在读学生的班级`);
    if (data.published_class_count) publisherVisible.value = false;
    message(summary.join("。"), {
      type: data.notification_count && summary.length === 1 ? "success" : "warning"
    });
  } catch (error) {
    report(error, "保险购买通知发布失败");
  } finally {
    saving.value = false;
  }
}

const pageSize = 20;
const historyVisible = ref(false);
const notices = ref<InsurancePurchaseNotice[]>([]);
const page = ref(1);
const noticeTotal = ref(0);
const loading = ref(false);
const selectedNotice = ref<InsurancePurchaseNotice>();
const waivers = ref<InsurancePurchaseWaiver[]>([]);
const waiverPage = ref(1);
const waiverTotal = ref(0);
const waiverLoading = ref(false);

async function loadNotices() {
  loading.value = true;
  try {
    const { data } = await listInsurancePurchaseNotices({ page: page.value, page_size: pageSize });
    notices.value = data.list;
    noticeTotal.value = data.total;
  } catch (error) {
    report(error, "通知记录加载失败");
  } finally {
    loading.value = false;
  }
}

function openHistory() {
  selectedNotice.value = undefined;
  page.value = 1;
  historyVisible.value = true;
  void loadNotices();
}

async function loadWaivers() {
  const notice = selectedNotice.value;
  if (!notice) return;
  waiverLoading.value = true;
  try {
    const { data } = await listInsurancePurchaseWaivers(notice.id, { page: waiverPage.value, page_size: pageSize });
    if (selectedNotice.value !== notice) return;
    waivers.value = data.list;
    waiverTotal.value = data.total;
  } catch (error) {
    if (selectedNotice.value === notice) report(error, "不购买名单加载失败");
  } finally {
    if (selectedNotice.value === notice) waiverLoading.value = false;
  }
}

function openWaivers(notice: InsurancePurchaseNotice) {
  selectedNotice.value = notice;
  waivers.value = [];
  waiverPage.value = 1;
  waiverTotal.value = 0;
  void loadWaivers();
}
</script>

<template>
  <el-button data-action="neutral" @click="openHistory">通知记录</el-button>
  <el-button type="primary" plain :icon="Bell" @click="openPublisher">发保险通知</el-button>

  <el-dialog v-model="publisherVisible" title="发保险购买通知" width="min(600px, 94vw)" append-to-body
    :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving">
    <el-form label-position="top" :model="form" :disabled="saving" @submit.prevent="publish">
      <div class="grid grid-cols-1 gap-x-5 sm:grid-cols-2">
        <el-form-item label="保险年度" required>
          <el-input-number v-model="form.insurance_year" :min="2000" :max="2200" :precision="0" controls-position="right" />
        </el-form-item>
        <el-form-item label="险种" required>
          <el-select v-model="form.insurance_type_code" placeholder="选择险种">
            <el-option v-for="(name, code) in insuranceTypeLabels" :key="code" :label="name" :value="code" />
          </el-select>
        </el-form-item>
      </div>
      <el-form-item label="班级" required>
        <div class="w-full">
          <el-checkbox :model-value="allClassesSelected" :disabled="!classes.length"
            :indeterminate="form.class_ids.length > 0 && !allClassesSelected" @change="selectAllClasses">
            选择所有班级
          </el-checkbox>
          <el-select v-model="form.class_ids" multiple collapse-tags collapse-tags-tooltip filterable clearable placeholder="选择班级">
            <el-option v-for="row in classes" :key="row.id" :value="row.id" :label="row.org_name + ' · ' + row.class_name" />
          </el-select>
        </div>
      </el-form-item>
      <el-form-item label="通知内容" required>
        <el-input v-model="form.purchase_instructions" type="textarea" :rows="4" maxlength="1000" show-word-limit
          placeholder="填写保费、线下收款方式、办理地点或联系人等通知内容" />
      </el-form-item>
      <el-form-item label="不购买确认截止时间" required>
        <el-date-picker v-model="form.closes_at" type="datetime" :value-format="PICKER_DATETIME_FORMAT"
          :format="DISPLAY_DATETIME_MINUTE_FMT" placeholder="请选择截止时间" class="w-full!" />
      </el-form-item>
      <footer class="erp-form-actions">
        <div class="erp-form-actions__primary">
          <el-button :disabled="saving" @click="publisherVisible = false">取消</el-button>
          <el-button type="primary" native-type="submit" :loading="saving">发布通知</el-button>
        </div>
      </footer>
    </el-form>
  </el-dialog>

  <el-dialog v-model="historyVisible" :title="selectedNotice ? '保险购买通知详情' : '保险购买通知记录'"
    width="min(870px, 94vw)" append-to-body>
    <div v-if="selectedNotice" class="mb-5">
      <p class="mt-0">{{ selectedNotice.class_name }} · {{ selectedNotice.insurance_year }} 年 · {{ selectedNotice.insurance_type_name }}</p>
      <p class="whitespace-pre-wrap break-words">{{ selectedNotice.purchase_instructions }}</p>
      <p>不购买确认截止 {{ formatTime(selectedNotice.closes_at) }}</p>
    </div>
    <div class="erp-list-panel">
      <template v-if="selectedNotice">
        <el-table v-loading="waiverLoading" :data="waivers" row-key="student_id" max-height="440" empty-text="暂无已确认不购买的学生">
          <el-table-column prop="student_no" label="学号" min-width="95" />
          <el-table-column prop="student_name" label="姓名" min-width="95" />
          <el-table-column prop="guardian_name" label="确认人" min-width="95" />
          <el-table-column prop="confirmed_at" label="确认时间" width="170" />
          <el-table-column prop="statement" label="声明原文" min-width="170" show-overflow-tooltip />
        </el-table>
        <ListPagination v-model:current-page="waiverPage" :page-size="pageSize" :total="waiverTotal"
          layout="total, prev, pager, next" :disabled="waiverLoading" @current-change="loadWaivers" />
      </template>
      <template v-else>
        <el-table v-loading="loading" :data="notices" row-key="id" max-height="440" empty-text="暂无保险购买通知">
          <el-table-column prop="insurance_year" label="年度" width="90" />
          <el-table-column prop="insurance_type_name" label="险种" width="110" />
          <el-table-column prop="class_name" label="班级" min-width="125" />
          <el-table-column label="不购买确认截止" width="170">
            <template #default="{ row }">{{ formatTime(row.closes_at) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="145">
            <template #default="{ row }">
              <el-button link type="primary" @click="openWaivers(row as InsurancePurchaseNotice)">查看详情</el-button>
            </template>
          </el-table-column>
        </el-table>
        <ListPagination v-model:current-page="page" :page-size="pageSize" :total="noticeTotal"
          layout="total, prev, pager, next" :disabled="loading" @current-change="loadNotices" />
      </template>
    </div>
    <footer class="erp-form-actions">
      <div class="erp-form-actions__primary">
        <el-button v-if="selectedNotice" @click="selectedNotice = undefined">返回通知记录</el-button>
        <el-button @click="historyVisible = false">关闭</el-button>
      </div>
    </footer>
  </el-dialog>
</template>

