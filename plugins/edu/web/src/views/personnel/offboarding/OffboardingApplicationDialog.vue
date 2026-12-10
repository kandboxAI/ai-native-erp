<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessageBox } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import { getMyOffboardingApplication, submitMyOffboardingApplication, type OffboardingApplicationOptions } from "@plugins/edu/web/src/api/eduOffboarding";

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ submitted: [] }>();

const details = ref<OffboardingApplicationOptions>();
const leaveDate = ref("");
const reason = ref("");
const loading = ref(false), submitting = ref(false), confirmed = ref(false), errorText = ref("");
const remarks = reactive<Record<string, string>>({});
const application = computed(() => details.value?.application);
const assets = computed(() => (application.value ? details.value?.application_assets : details.value?.assets) || []);
const confirmedCount = computed(() => assets.value.filter(row => row.registration_status_code === "confirmed").length);

async function load() {
  loading.value = true;
  errorText.value = "";
  confirmed.value = false;
  try {
    details.value = await getMyOffboardingApplication();
  } catch (error) {
    errorText.value = getHttpErrorMessage(error, "读取离职申请失败");
  } finally {
    loading.value = false;
  }
}

async function submit() {
  const current = details.value;
  if (!current?.asset_snapshot || submitting.value || loading.value || !leaveDate.value || !confirmed.value) return;
  submitting.value = true;
  try {
    await ElMessageBox.confirm(`确认提交离职日期为 ${leaveDate.value} 的离职申请？`, "发起离职申请", { type: "warning" });
  } catch {
    submitting.value = false;
    return;
  }
  try {
    await submitMyOffboardingApplication({
      leave_date: leaveDate.value,
      reason: reason.value.trim() || undefined,
      asset_snapshot: current.asset_snapshot,
      assets: current.assets.map(row => ({ asset_id: row.asset_id, remark: remarks[row.asset_id]?.trim() || "" }))
    });
    message("离职申请已提交", { type: "success" });
    visible.value = false;
    emit("submitted");
  } catch (error) {
    message(getHttpErrorMessage(error, "提交离职申请失败"), { type: "error" });
  } finally {
    submitting.value = false;
  }
}

onMounted(load);
</script>

<template>
  <el-dialog v-model="visible" :title="application ? '当前离职申请' : '发起离职申请'"
    width="min(1080px, calc(100vw - 32px))" top="5vh" append-to-body
    :close-on-click-modal="false" :close-on-press-escape="!submitting" :show-close="!submitting">
    <div v-loading="loading" class="application-body">
      <el-alert v-if="errorText" :title="errorText" type="error" :closable="false" show-icon />
      <el-button v-if="errorText" class="retry" @click="load">重新加载</el-button>
      <template v-else-if="details">
        <section class="application-overview">
          <div>
            <p class="eyebrow">申请人信息</p>
            <h2>{{ details.teacher_name }}</h2>
            <p class="hint">{{ details.org_name || '所属机构未登记' }}<template v-if="details.department_name"> · {{ details.department_name }}</template></p>
          </div>
          <dl class="identity">
            <div><dt>教师编号</dt><dd>{{ details.teacher_no || '—' }}</dd></div>
            <div><dt>申请来源</dt><dd>{{ application && !application.assets_checked ? '教务登记' : '教师本人' }}</dd></div>
          </dl>
        </section>
        <template v-if="application">
          <el-descriptions class="section" :column="3" border>
            <el-descriptions-item label="申请单号">{{ application.offboarding_no }}</el-descriptions-item>
            <el-descriptions-item label="离职日期">{{ application.leave_date }}</el-descriptions-item>
            <el-descriptions-item label="办理状态">{{ application.status_label }}</el-descriptions-item>
            <el-descriptions-item v-if="application.receiver_name" label="接任教师">{{ application.receiver_name }}</el-descriptions-item>
            <el-descriptions-item v-if="application.reason" label="离职原因" :span="3">{{ application.reason }}</el-descriptions-item>
          </el-descriptions>
        </template>
        <section v-else class="section">
          <h3>申请信息</h3>
          <el-form label-position="top" class="application-form">
            <el-form-item label="计划离职日期" required>
              <el-date-picker v-model="leaveDate" type="date" value-format="YYYY-MM-DD" :disabled="submitting" placeholder="请选择离职日期" />
            </el-form-item>
            <el-form-item label="离职原因（选填）">
              <el-input v-model="reason" type="textarea" :rows="2" :maxlength="500" show-word-limit :disabled="submitting" placeholder="可简要说明离职原因，供教务处办理时查阅" />
            </el-form-item>
          </el-form>
        </section>
        <section class="section">
          <div class="asset-heading">
            <div><h3>{{ application ? "已提交的资产核对" : "核对名下资产" }}</h3>
              <p v-if="!application" class="hint">请对照台账逐项核对，可备注损坏、位置变动或数量差异。</p></div>
            <el-button v-if="!application" :disabled="submitting || loading" @click="load">刷新清单</el-button>
          </div>
          <div class="asset-metrics" aria-label="资产核对概况">
            <el-tag type="info" effect="plain">资产 {{ assets.length }} 项</el-tag>
            <el-tag type="success" effect="plain">登记已确认 {{ confirmedCount }} 项</el-tag>
            <el-tag v-if="assets.length > confirmedCount" type="warning" effect="plain">待确认登记 {{ assets.length - confirmedCount }} 项</el-tag>
          </div>
          <el-table :data="assets" row-key="asset_id" border max-height="300"
            :empty-text="application ? (application.assets_checked ? '提交时已核对，名下无资产' : '该单未记录资产核对明细') : '目前未查到你名下的资产，请确认核对结果'">
          <el-table-column prop="asset_no" label="资产编号" min-width="120" />
          <el-table-column prop="name" label="资产名称" min-width="145" />
          <el-table-column prop="specification" label="规格型号" min-width="110" />
          <el-table-column prop="quantity" label="数量" width="80" />
          <el-table-column label="登记状态" width="110">
            <template #default="{ row }">{{ row.registration_status_code === 'confirmed' ? '已确认' : '待确认登记' }}</template>
          </el-table-column>
          <el-table-column label="情况说明" min-width="200">
            <template #default="{ row }">
              <span v-if="application">{{ row.remark || '—' }}</span>
              <el-input v-else v-model="remarks[row.asset_id]" :disabled="submitting" :maxlength="500" placeholder="选填，如损坏、位置变动或数量差异" />
            </template>
          </el-table-column>
          </el-table>
        </section>
        <p v-if="!application" class="next-step">提交后由教务处选择接任教师并办理交接。</p>
      </template>
    </div>
    <template #footer>
      <div class="actions">
        <el-checkbox v-if="details && !application && !errorText" v-model="confirmed" :disabled="submitting || loading">我已核对资产清单，确认申请信息无误</el-checkbox>
        <div class="action-buttons">
          <el-button :disabled="submitting" @click="visible = false">{{ application ? "关闭" : "取消" }}</el-button>
          <el-button v-if="details && !application && !errorText" type="primary" :loading="submitting"
            :disabled="loading || !leaveDate || !confirmed" @click="submit">提交申请</el-button>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.application-body { min-height: 84px; max-height: 73vh; overflow: auto; padding: 0 2px 4px; }
.application-overview { display: flex; justify-content: space-between; gap: 16px; flex-wrap: wrap; padding: 18px 20px; border: 1px solid var(--el-border-color-lighter); border-radius: 8px; background: var(--el-fill-color-light); }
h2, h3 { margin: 0; color: var(--el-text-color-primary); }
h2 { font-size: 21px; }
h3 { font-size: 15px; }
.eyebrow, .hint { margin: 0 0 4px; color: var(--el-text-color-secondary); }
.hint { margin: 5px 0 0; }
.identity { display: flex; align-items: center; gap: 24px; margin: 0; }
.identity dt { color: var(--el-text-color-secondary); font-size: 12px; }
.identity dd { margin: 4px 0 0; color: var(--el-text-color-primary); font-weight: 600; }
.section { margin-top: 20px; }
.application-form { display: grid; grid-template-columns: minmax(190px, 1fr) minmax(0, 3fr); gap: 16px; margin-top: 10px; }
.application-form :deep(.el-form-item) { margin-bottom: 0; }
.asset-heading, .actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.asset-metrics { display: flex; gap: 8px; flex-wrap: wrap; margin: 10px 0; }
.next-step { margin: 14px 0 0; color: var(--el-text-color-secondary); }
.action-buttons { margin-left: auto; }
.retry { margin-top: 12px; }
@media (max-width: 600px) { .application-form { grid-template-columns: 1fr; } }
</style>
