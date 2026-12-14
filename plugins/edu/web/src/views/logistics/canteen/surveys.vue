<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import dayjs from "dayjs";
import { ElMessage, ElMessageBox } from "element-plus";
import ReQrcode from "@/components/ReQrcode/index";
import {
  closeCanteenSurvey,
  createCanteenSurvey,
  deleteCanteenSurvey,
  getCanteenOptions,
  getCanteenSurvey,
  getCanteenSurveyRespondents,
  getCanteenSurveys,
  getSurveyMenuOptions,
  publishCanteenSurvey,
  updateCanteenSurvey,
  type CanteenOption,
  type Dish,
  type Survey,
  type SurveyMenuOptions,
  type SurveyRespondent
} from "@plugins/edu/web/src/api/eduCanteen";
import { getHttpErrorMessage } from "@/utils/http";
import { hasPerms } from "@/utils/auth";

defineOptions({ name: "LogisticsCanteenSurveys" });
const router = useRouter();
const canListSurveys = hasPerms("canteen:survey:list");
const canManageSurveys = hasPerms("canteen:survey:manage");
const canViewAnalytics = hasPerms("canteen:analytics:view");
const loading = ref(false),
  saving = ref(false),
  total = ref(0);
const rows = ref<Survey[]>([]);
const assistantFilters = ref<Record<string, string | null>>({});
const dishes = ref<Dish[]>([]);
const organizations = ref<CanteenOption[]>([]);
const defaultOrgId = ref("");
const mealTypes = ref<any[]>([]);
const query = reactive({
  page: 1,
  page_size: 20,
  date_from: "",
  date_to: "",
  meal_type_code: "",
  status_code: "",
  keyword: ""
});
const formVisible = ref(false),
  editingId = ref("");
const menuMatching = ref(false);
const menuSuggestion = ref<SurveyMenuOptions>();
let menuRequestSequence = 0;
const form = reactive({
  org_id: "",
  title: "",
  service_date: "",
  meal_type_code: "lunch",
  meal_standard: 10,
  start_at: "",
  end_at: "",
  dish_ids: [] as string[]
});
const detailVisible = ref(false),
  detail = ref<Survey>();
const detailLoading = ref(false);
const detailTab = ref("dishes");
const respondents = ref<SurveyRespondent[]>([]);
const qrVisible = ref(false),
  qrRow = ref<Survey>(),
  qrDataUrl = ref("");
const statusType = (value: string): any =>
  value === "published" ? "primary" : "info";
const scoreType = (value: number | null): any =>
  value == null ? "info" : value >= 4 ? "success" : value >= 3 ? "warning" : "danger";
const saltinessLabels: Record<string, string> = {
  light: "偏淡",
  suitable: "适中",
  salty: "偏咸"
};
const oilinessLabels: Record<string, string> = {
  light: "清淡",
  suitable: "适中",
  oily: "偏油"
};
function defaultOrganizationId(items: CanteenOption[]): string {
  if (items.some(item => item.value === defaultOrgId.value)) return defaultOrgId.value;
  if (items.length === 1) return items[0].value;
  return "";
}
const selectedDishes = computed(() =>
  dishes.value.filter(item => item.org_id === form.org_id && form.dish_ids.includes(item.id))
);
const openTimeRange = computed<any>({
  get: () => (form.start_at && form.end_at ? [form.start_at, form.end_at] : []),
  set: value => {
    form.start_at = value?.[0] || "";
    form.end_at = value?.[1] || "";
  }
});

function compact(obj: any) {
  return Object.fromEntries(
    Object.entries(obj).filter(([, v]) => v !== "" && v !== undefined)
  );
}
async function load() {
  loading.value = true;
  const requestedFilters = { date_from: query.date_from || null, date_to: query.date_to || null,
    meal_type_code: query.meal_type_code || null, status_code: query.status_code || null };
  try {
    const { data } = await getCanteenSurveys(compact(query));
    rows.value = data.list;
    total.value = data.total;
    assistantFilters.value = requestedFilters;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    loading.value = false;
  }
}
function setDefaultTimes(day: string, meal: string) {
  const ranges: any = {
    breakfast: ["06:00", "10:00"],
    lunch: ["10:30", "15:00"],
    dinner: ["16:30", "21:30"]
  };
  const [start, end] = ranges[meal] || ranges.lunch;
  form.start_at = `${day}T${start}:00`;
  form.end_at = `${day}T${end}:00`;
}
function mergeDishOptions(items: Dish[]) {
  const byId = new Map(dishes.value.map(item => [item.id, item]));
  items.forEach(item => byId.set(item.id, item));
  dishes.value = [...byId.values()];
}
async function loadMealMenu(preserveSelection = false) {
  const requestSequence = ++menuRequestSequence;
  menuSuggestion.value = undefined;
  menuMatching.value = false;
  if (!preserveSelection) form.dish_ids = [];
  if (
    !form.org_id ||
    !form.service_date ||
    !form.meal_type_code
  )
    return;
  menuMatching.value = true;
  try {
    const { data } = await getSurveyMenuOptions({
      service_date: form.service_date,
      meal_type_code: form.meal_type_code,
      org_id: form.org_id
    });
    if (requestSequence !== menuRequestSequence) return;
    menuSuggestion.value = data;
    mergeDishOptions(data.dishes);
    if (!preserveSelection && data.auto_apply) form.dish_ids = [...data.dish_ids];
  } catch (e) {
    if (requestSequence === menuRequestSequence) {
      menuSuggestion.value = undefined;
      ElMessage.error(getHttpErrorMessage(e));
    }
  } finally {
    if (requestSequence === menuRequestSequence) menuMatching.value = false;
  }
}
async function openCreate() {
  const day = dayjs().format("YYYY-MM-DD");
  editingId.value = "";
  menuSuggestion.value = undefined;
  Object.assign(form, {
    org_id: (() => {
      return defaultOrganizationId(organizations.value);
    })(),
    title: "",
    service_date: day,
    meal_type_code: "lunch",
    meal_standard: 10,
    dish_ids: []
  });
  setDefaultTimes(day, "lunch");
  formVisible.value = true;
  await loadMealMenu();
}
async function openEdit(row: any) {
  try {
    const data = (await getCanteenSurvey(row.id)).data;
    editingId.value = row.id;
    mergeDishOptions((data.dishes || []).map((item: any) => ({
      id: item.dish_id, org_id: data.org_id, dish_name: item.dish_name,
      dish_no: item.dish_no
    } as Dish)));
    Object.assign(form, {
      org_id: data.org_id,
      title: data.title,
      service_date: data.service_date,
      meal_type_code: data.meal_type_code,
      meal_standard: data.meal_standard,
      start_at: data.start_at_value,
      end_at: data.end_at_value,
      dish_ids: (data.dishes || []).map((x: any) => x.dish_id)
    });
    formVisible.value = true;
    await loadMealMenu(true);
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  }
}
async function serviceDateChanged(value: string) {
  if (value) setDefaultTimes(value, form.meal_type_code);
  await loadMealMenu();
}
async function mealChanged(value: string) {
  form.meal_standard = value === "breakfast" ? 5 : 10;
  if (form.service_date) setDefaultTimes(form.service_date, value);
  await loadMealMenu();
}
async function organizationChanged() {
  form.dish_ids = [];
  menuSuggestion.value = undefined;
  await loadMealMenu();
}
async function save() {
  if (menuMatching.value || saving.value) return;
  if (
    !form.org_id ||
    !form.service_date ||
    !form.start_at ||
    !form.end_at ||
    !form.dish_ids.length
  )
    return ElMessage.warning(
      "请选择供餐学校、日期和餐次，填写开放时间，并确保已匹配到供应菜品"
    );
  saving.value = true;
  try {
    editingId.value
      ? await updateCanteenSurvey(editingId.value, form)
      : await createCanteenSurvey(form);
    ElMessage.success("保存成功");
    formVisible.value = false;
    await load();
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    saving.value = false;
  }
}
async function action(row: any, type: "publish" | "close" | "delete") {
  try {
    const label =
      type === "publish" ? "发布" : type === "close" ? "提前结束" : "删除";
    await ElMessageBox.confirm(`确定${label}“${row.title}”？`, `${label}确认`, {
      confirmButtonClass:
        type === "delete"
          ? "app-button-danger"
          : type === "close"
            ? "app-button-warning"
            : "app-button-success",
      type: type === "delete" ? "warning" : "info"
    });
    if (type === "publish") await publishCanteenSurvey(row.id);
    else if (type === "close") await closeCanteenSurvey(row.id);
    else await deleteCanteenSurvey(row.id);
    ElMessage.success(`${label}成功`);
    await load();
  } catch (e: any) {
    if (e !== "cancel") ElMessage.error(getHttpErrorMessage(e));
  }
}
async function openDetail(row: any) {
  detail.value = undefined;
  respondents.value = [];
  detailTab.value = "dishes";
  detailVisible.value = true;
  detailLoading.value = true;
  try {
    const [detailResponse, respondentResponse] = await Promise.all([
      getCanteenSurvey(row.id),
      canManageSurveys
        ? getCanteenSurveyRespondents(row.id)
        : Promise.resolve(null)
    ]);
    detail.value = detailResponse.data;
    respondents.value = respondentResponse?.data.list || [];
  } catch (e) {
    detailVisible.value = false;
    ElMessage.error(getHttpErrorMessage(e));
  } finally {
    detailLoading.value = false;
  }
}
function openQr(row: any) {
  qrRow.value = row;
  qrDataUrl.value = "";
  qrVisible.value = true;
}
function downloadQr() {
  if (!qrDataUrl.value || !qrRow.value) return;
  const a = document.createElement("a");
  a.href = qrDataUrl.value;
  a.download = `${qrRow.value.service_date}-${qrRow.value.meal_type_label}-口味调研二维码.png`;
  a.click();
}
onMounted(async () => {
  if (!canListSurveys && canViewAnalytics) {
    await router.replace("/logistics/canteen/analytics");
    return;
  }
  try {
    const { data } = await getCanteenOptions();
    dishes.value = data.dishes;
    organizations.value = data.organizations;
    defaultOrgId.value = data.default_org_id || "";
    mealTypes.value = data.meal_types;
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e));
  }
  await load();
});
</script>

<template>
  <ReListPresentation :filters="assistantFilters">
  <div class="canteen-page list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="surveys-v2">
        <template #title>口味调研</template>
      </ReListHeading>
      <section class="list-query-panel">
        <el-form inline class="filters list-filters"
          ><el-form-item label="日期"
            ><el-date-picker
              v-model="query.date_from"
              value-format="YYYY-MM-DD"
              placeholder="请选择开始日期"
              style="width: 140px" /><span class="dash">—</span
            ><el-date-picker
              v-model="query.date_to"
              value-format="YYYY-MM-DD"
              placeholder="请选择结束日期"
              style="width: 140px" /></el-form-item
          ><el-form-item label="餐次"
            ><el-select
              v-model="query.meal_type_code"
              clearable
              style="width: 120px"
              ><el-option
                v-for="item in mealTypes"
                :key="item.value"
                :label="item.label"
                :value="item.value" /></el-select></el-form-item
          ><el-form-item label="状态"
            ><el-select v-model="query.status_code" clearable style="width: 120px"
              ><el-option label="草稿" value="draft" /><el-option
                label="进行中"
                value="published" /><el-option
                label="已结束"
                value="closed" /></el-select></el-form-item
          ><el-form-item
            ><el-button data-list-query="search" type="primary" @click="load"
              >查询</el-button
            ><el-button
              data-list-query="reset"
              @click="
                Object.assign(query, {
                  date_from: '',
                  date_to: '',
                  meal_type_code: '',
                  status_code: '',
                  keyword: '',
                  page: 1,
                });
                load();
              "
              >重置</el-button
            ></el-form-item
          ></el-form
        >
        <ReListTable
          :list-heading="false"
          list-key="surveys-v2"
          :list-refresh="load"
          v-loading="loading"
          :data="rows"
          stripe
          ><el-table-column prop="title" label="调研名称" min-width="240" fixed="left">
            <template #default="{ row }"><ReListIdentity :primary="row.title" /></template>
          </el-table-column>
          <el-table-column
            prop="service_date"
            label="供餐日期"
            width="110"
          /><el-table-column
            prop="meal_type_label"
            label="餐次"
            width="80"
          /><el-table-column prop="meal_standard" label="餐标" width="90" align="right"
            ><template #default="{ row }"
              >¥{{ row.meal_standard }}</template
            ></el-table-column
          ><el-table-column prop="dish_count" label="菜品数" width="100" align="right"
            ><template #default="{ row }"
              >{{ row.dish_count }} 道</template
            ></el-table-column
          ><el-table-column prop="submission_count" label="答卷数" width="100" align="right">
            <template #default="{ row }"><span>{{ row.submission_count }} 份</span><div v-if="row.submission_count === 0" class="list-cell-secondary">暂无答卷</div></template>
          </el-table-column
          ><el-table-column
            prop="end_at"
            label="截止时间"
            width="165"
          /><el-table-column prop="status_label" label="状态" width="90"
            ><template #default="{ row }"
              ><el-tag :type="statusType(row.status_code)">{{
                row.status_label
              }}</el-tag></template
            ></el-table-column
          >
          <el-table-column label="操作" width="200" fixed="right"
            ><template #default="{ row }"
              ><el-button data-action="view" link type="primary" @click="openDetail(row)"
                >详情</el-button
              ><el-button
                data-list-action="edit"
                v-if="canManageSurveys && row.status_code === 'draft'"
                link
                type="primary"
                @click="openEdit(row)"
                >编辑</el-button
              ><el-button
                data-action="success"
                v-if="canManageSurveys && row.status_code === 'draft'"
                link
                type="success"
                @click="action(row, 'publish')"
                >发布</el-button
              ><el-button
                data-action="view"
                v-if="row.status_code !== 'draft'"
                link
                @click="openQr(row)"
                >二维码</el-button
              ><el-button
                data-action="warning"
                v-if="canManageSurveys && row.status_code === 'published'"
                link
                type="warning"
                @click="action(row, 'close')"
                >结束</el-button
              ><el-button
                data-list-action="delete"
                v-if="
                  canManageSurveys &&
                  (row.status_code === 'draft' ||
                    (row.status_code === 'closed' && row.submission_count === 0))
                "
                link
                type="danger"
                @click="action(row, 'delete')"
                >删除</el-button
              ></template
            ></el-table-column
          >

          <template #list-actions
            ><div class="header-actions">
              <el-button
                data-action="neutral"
                v-if="canViewAnalytics"
                @click="router.push('/logistics/canteen/analytics')"
                >月度汇总分析</el-button
              >
              <el-button
                data-list-action="create"
                v-if="canManageSurveys"
                type="primary"
                @click="openCreate"
                >新建调研</el-button
              >
            </div></template
          >

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              class="pagination"
              :total="total"
              @change="load"
          /></template>
        </ReListTable>
      </section>
    </section>
    <el-dialog
      v-model="formVisible"
      :title="editingId ? '编辑调研' : '新建调研'"
      width="760px"
      class="survey-form-dialog"
      :close-on-click-modal="false"
      align-center
      destroy-on-close
    >
      <el-form class="survey-form" label-position="top">
        <el-form-item label="供餐学校/校区" required>
          <el-select
            v-model="form.org_id"
            :disabled="Boolean(editingId)"
            filterable
            clearable
            placeholder="请选择调研所属学校或校区"
            style="width: 100%"
            @change="organizationChanged"
          >
            <el-option
              v-for="item in organizations"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
          <div class="hint dish-hint">选择学校时覆盖本校及下属校区；选择校区时仅面向该校区的在校学生。</div>
        </el-form-item>
        <el-row :gutter="20">
          <el-col :xs="24" :sm="12">
            <el-form-item label="供餐日期" required>
              <el-date-picker
                v-model="form.service_date"
                value-format="YYYY-MM-DD"
                placeholder="请选择供餐日期"
                style="width: 100%"
                @change="serviceDateChanged"
              />
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="6">
            <el-form-item label="餐次" required>
              <el-select
                v-model="form.meal_type_code"
                style="width: 100%"
                @change="mealChanged"
              >
                <el-option
                  v-for="item in mealTypes"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :xs="24" :sm="6">
            <el-form-item label="餐标（元/人）" required>
              <el-input-number
                v-model="form.meal_standard"
                :min="0.01"
                :precision="2"
                :step="1"
                style="width: 100%"
              />
            </el-form-item>
          </el-col>
        </el-row>

        <el-form-item label="调研名称">
          <el-input
            v-model="form.title"
            maxlength="160"
            placeholder="选填；留空则按供餐日期和餐次自动生成"
          />
        </el-form-item>

        <el-form-item label="开放时间" required>
          <el-date-picker
            v-model="openTimeRange"
            type="datetimerange"
            value-format="YYYY-MM-DDTHH:mm:ss"
            format="YYYY-MM-DD HH:mm"
            range-separator="至"
            start-placeholder="开始时间"
            end-placeholder="截止时间"
            style="width: 100%"
          />
        </el-form-item>

        <div v-loading="menuMatching" class="menu-match-panel">
          <el-alert
            v-if="menuSuggestion"
            :title="menuSuggestion.message"
            :type="
              menuSuggestion.source_code === 'official'
                ? 'success'
                : menuSuggestion.source_code === 'none'
                  ? 'info'
                  : 'warning'
            "
            :closable="false"
            show-icon
          />
        </div>

        <el-form-item label="供应菜品" required>
          <div class="supplied-dishes">
            <el-tag v-for="item in selectedDishes" :key="item.id">{{ item.dish_name }}</el-tag>
            <span v-if="!selectedDishes.length" class="hint">{{ menuMatching ? "正在匹配供应菜品…" : "暂无匹配的供应菜品，请检查该学校、日期和餐次的已确认菜谱计划" }}</span>
          </div>
          <div class="hint dish-hint">
            共 {{ selectedDishes.length }} 道；按供餐学校、日期和餐次自动带出，学生只需评价自己吃过的菜。
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="formVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" :disabled="menuMatching" @click="save">
          保存草稿
        </el-button>
      </template>
    </el-dialog>
    <el-dialog
      v-model="qrVisible"
      title="学生扫码参与调研"
      width="420px"
      align-center
      ><div v-if="qrRow" class="qr-panel">
        <h3>{{ qrRow.title }}</h3>
        <ReQrcode
          :text="qrRow.qr_content"
          :width="240"
          tag="img"
          @done="qrDataUrl = $event"
        />
        <p>学生进入小程序“菜品口味调研”，点击“扫码参与”识别此二维码。</p>
        <el-tag
          :type="qrRow.status_code === 'published' ? 'success' : 'info'"
          >{{ qrRow.status_label }}</el-tag
        >
      </div>
      <template #footer
        ><el-button data-action="neutral" @click="qrVisible = false">关闭</el-button
        ><el-button data-action="export" type="primary" :disabled="!qrDataUrl" @click="downloadQr"
          >下载二维码</el-button
        ></template
      ></el-dialog
    >
    <el-drawer
      v-model="detailVisible"
      title="调研结果"
      size="82%"
      class="survey-result-drawer"
      destroy-on-close
    >
      <div v-loading="detailLoading" class="result-shell">
        <template v-if="detail">
          <section class="result-hero">
            <div>
              <div class="result-eyebrow">
                {{ detail.service_date }} · {{ detail.meal_type_label }} · 餐标
                ¥{{ detail.meal_standard }}
              </div>
              <h2>{{ detail.title }}</h2>
              <p>开放时间：{{ detail.start_at }} 至 {{ detail.end_at }}</p>
            </div>
            <el-tag :type="statusType(detail.status_code)" effect="light" round>
              {{ detail.status_label }}
            </el-tag>
          </section>

          <section class="result-metrics">
            <div class="metric-card">
              <span>整体满意度</span>
              <strong>{{ detail.overall_average || "-" }}</strong>
              <small>满分 5 分</small>
            </div>
            <div class="metric-card">
              <span>有效答卷</span>
              <strong>{{ detail.submission_count }}</strong>
              <small>份</small>
            </div>
            <div class="metric-card">
              <span>供应菜品</span>
              <strong>{{ detail.dish_count }}</strong>
              <small>道</small>
            </div>
            <div class="metric-card">
              <span>有文字意见</span>
              <strong>{{ detail.comments?.length || 0 }}</strong>
              <small>条</small>
            </div>
          </section>

          <el-tabs v-model="detailTab" class="result-tabs">
            <el-tab-pane label="菜品汇总" name="dishes">
              <ReListTable
                list-key="surveys-1"
                :list-controls="false"
                :data="detail.dishes"
                stripe
                class="detail-table"
                empty-text="暂无菜品评价"
              >
                <el-table-column
                  prop="dish_name"
                  label="菜品"
                  min-width="150"
                />
                <el-table-column
                  prop="response_count"
                  label="评价数"
                  width="82"
                />
                <el-table-column prop="overall_rating" label="口味" width="88">
                  <template #default="{ row }">
                    <el-tag
                      v-if="row.response_count"
                      :type="scoreType(row.overall_rating)"
                      effect="plain"
                    >
                      {{ row.overall_rating }} 分
                    </el-tag>
                    <span v-else>-</span>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="temperature_rating"
                  label="温度"
                  width="76"
                />
                <el-table-column
                  prop="portion_rating"
                  label="分量"
                  width="76"
                />
                <el-table-column
                  prop="appearance_rating"
                  label="外观"
                  width="76"
                />
                <el-table-column prop="positive_rate" label="好评率" width="92">
                  <template #default="{ row }"
                    >{{ row.positive_rate }}%</template
                  >
                </el-table-column>
                <el-table-column
                  prop="wish_repeat_rate"
                  label="再供应意愿"
                  width="112"
                >
                  <template #default="{ row }">
                    {{ row.wish_repeat_rate == null ? "-" : `${row.wish_repeat_rate}%` }}
                  </template>
                </el-table-column>
              </ReListTable>
            </el-tab-pane>

            <el-tab-pane
              v-if="canManageSurveys"
              :label="`学生答卷（${respondents.length}）`"
              name="respondents"
            >
              <el-alert
                title="实名信息仅向具备调研管理权限的后勤人员展示"
                type="info"
                :closable="false"
                show-icon
                class="identity-alert"
              />
              <ReListTable
                list-key="surveys-2"
                :list-controls="false"
                :data="respondents"
                row-key="submission_id"
                empty-text="暂无学生答卷"
              >
                <el-table-column type="expand" width="46">
                  <template #default="{ row }">
                    <div class="response-expand">
                      <div v-if="row.comment" class="overall-comment">
                        <strong>整体意见</strong>
                        <span>{{ row.comment }}</span>
                      </div>
                      <div class="dish-answer-grid">
                        <article
                          v-for="item in row.dish_ratings"
                          :key="item.dish_name"
                          class="dish-answer-card"
                        >
                          <header>
                            <strong>{{ item.dish_name }}</strong>
                            <el-tag
                              :type="scoreType(item.overall_rating)"
                              size="small"
                            >
                              {{ item.overall_rating }} 分
                            </el-tag>
                          </header>
                          <div class="answer-metrics">
                            <span
                              >咸淡：{{
                                (item.saltiness_code && saltinessLabels[item.saltiness_code]) || "未填写"
                              }}</span
                            >
                            <span
                              >油腻：{{
                                (item.oiliness_code && oilinessLabels[item.oiliness_code]) || "未填写"
                              }}</span
                            >
                            <span>温度：{{ item.temperature_rating ?? "未填写" }}</span>
                            <span>分量：{{ item.portion_rating ?? "未填写" }}</span>
                            <span>外观：{{ item.appearance_rating ?? "未填写" }}</span>
                            <span
                              >再供应：{{
                                item.wish_repeat == null ? "未填写" : item.wish_repeat ? "愿意" : "不愿意"
                              }}</span
                            >
                          </div>
                          <p v-if="item.comment">{{ item.comment }}</p>
                        </article>
                      </div>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="student_name"
                  label="学生"
                  min-width="165"
                >
                  <template #default="{ row }">
                    <div class="student-cell">
                      <strong>{{ row.student_name }}</strong>
                      <span>{{ row.student_no }}</span>
                    </div>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="class_name"
                  label="班级"
                  min-width="130"
                />
                <el-table-column
                  prop="overall_rating"
                  label="整体评分"
                  width="96"
                  align="center"
                >
                  <template #default="{ row }">
                    <el-tag
                      :type="scoreType(row.overall_rating)"
                      effect="plain"
                    >
                      {{ row.overall_rating == null ? "未填写" : `${row.overall_rating} 分` }}
                    </el-tag>
                  </template>
                </el-table-column>
                <el-table-column
                  prop="rated_dish_count"
                  label="评价菜品"
                  width="92"
                  align="center"
                />
                <el-table-column
                  prop="submitted_at"
                  label="提交时间"
                  width="168"
                />
                <el-table-column
                  prop="comment"
                  label="整体意见"
                  min-width="180"
                  show-overflow-tooltip
                >
                  <template #default="{ row }">{{
                    row.comment || "-"
                  }}</template>
                </el-table-column>
              </ReListTable>
            </el-tab-pane>

            <el-tab-pane
              :label="`文字意见（${detail.comments?.length || 0}）`"
              name="comments"
            >
              <el-empty
                v-if="!detail.comments?.length"
                description="暂无文字意见"
                :image-size="80"
              />
              <div v-else class="comment-list">
                <div
                  v-for="(item, index) in detail.comments"
                  :key="index"
                  class="comment-card"
                >
                  <span>{{ index + 1 }}</span>
                  <p>{{ item }}</p>
                </div>
              </div>
            </el-tab-pane>
          </el-tabs>
        </template>
      </div>
    </el-drawer>
  </div>
  </ReListPresentation>
</template>

<style scoped>
.canteen-page {
  padding: 4px;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
}

.header h2 {
  margin: 0 0 6px;
  font-size: 20px;
}

.header p,
.hint,
.qr-panel p {
  margin: 0;
  color: var(--el-text-color-secondary);
}

.filters {
  margin-bottom: 8px;
}

.dash {
  margin: 0 8px;
  color: #999;
}

.pagination {
  justify-content: flex-end;
  margin-top: 18px;
}

.qr-panel {
  text-align: center;
}

.qr-panel h3 {
  margin-top: 0;
}

.qr-panel p {
  margin: 12px 24px;
}

.result-shell {
  min-height: 280px;
}

.result-hero {
  display: flex;
  gap: 24px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 22px 24px;
  color: #fff;
  background: linear-gradient(135deg, #0f766e 0%, #0891b2 100%);
  border-radius: 12px;
  box-shadow: 0 8px 24px rgb(15 118 110 / 14%);
}

.result-hero h2 {
  margin: 6px 0 8px;
  font-size: 22px;
  line-height: 1.35;
}

.result-hero p {
  margin: 0;
  color: rgb(255 255 255 / 78%);
}

.result-eyebrow {
  font-size: 13px;
  color: rgb(255 255 255 / 78%);
}

.result-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin: 16px 0 8px;
}

.metric-card {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 3px 10px;
  align-items: end;
  padding: 16px 18px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.metric-card span {
  grid-column: 1 / -1;
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.metric-card strong {
  font-size: 26px;
  line-height: 1.15;
  color: var(--el-text-color-primary);
}

.metric-card small {
  padding-bottom: 3px;
  color: var(--el-text-color-secondary);
}

.result-tabs {
  margin-top: 14px;
}

.detail-table {
  width: 100%;
}

.identity-alert {
  margin-bottom: 14px;
}

.student-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.student-cell span {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.response-expand {
  padding: 10px 18px 18px 56px;
  background: var(--el-fill-color-lighter);
}

.overall-comment {
  display: flex;
  gap: 14px;
  padding: 10px 12px;
  margin-bottom: 12px;
  background: var(--el-bg-color);
  border-left: 3px solid var(--el-color-primary);
  border-radius: 4px;
}

.overall-comment span {
  color: var(--el-text-color-regular);
}

.dish-answer-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.dish-answer-card {
  padding: 14px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.dish-answer-card header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.answer-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 7px 12px;
  font-size: 13px;
  color: var(--el-text-color-regular);
}

.dish-answer-card p {
  padding-top: 9px;
  margin: 10px 0 0;
  color: var(--el-text-color-secondary);
  border-top: 1px dashed var(--el-border-color-lighter);
}

.comment-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.comment-card {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: 16px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.comment-card > span {
  display: grid;
  flex: 0 0 26px;
  place-items: center;
  height: 26px;
  font-size: 12px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 50%;
}

.comment-card p {
  margin: 2px 0 0;
  line-height: 1.65;
}

.survey-form {
  padding-top: 2px;
}

.survey-form :deep(.el-form-item) {
  margin-bottom: 20px;
}

.survey-form :deep(.el-form-item__label) {
  height: auto;
  padding-bottom: 8px;
  font-weight: 500;
  line-height: 20px;
}

.menu-match-panel {
  min-height: 40px;
  margin-bottom: 20px;
}

.supplied-dishes {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.dish-hint {
  width: 100%;
  margin-top: 7px;
  font-size: 13px;
  line-height: 20px;
}

:global(.survey-form-dialog) {
  max-width: calc(100vw - 32px);
}

:global(.survey-form-dialog .el-dialog__body) {
  padding: 18px 28px 6px;
}

:global(.survey-form-dialog .el-dialog__footer) {
  padding: 14px 28px 20px;
  border-top: 1px solid var(--el-border-color-lighter);
}

:global(.survey-result-drawer) {
  max-width: 1120px;
}

:global(.survey-result-drawer .el-drawer__header) {
  padding: 20px 24px 14px;
  margin-bottom: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

:global(.survey-result-drawer .el-drawer__body) {
  padding: 20px 24px 28px;
}

@media (width <= 767px) {
  .result-hero {
    padding: 18px;
  }

  .result-metrics,
  .dish-answer-grid,
  .comment-list {
    grid-template-columns: 1fr;
  }

  .result-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .answer-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .response-expand {
    padding: 10px 12px 16px;
  }

  :global(.survey-result-drawer) {
    width: 100% !important;
  }

  :global(.survey-result-drawer .el-drawer__body) {
    padding: 14px;
  }

  :global(.survey-form-dialog .el-dialog__body) {
    max-height: calc(100vh - 150px);
    padding: 16px 18px 4px;
    overflow-y: auto;
  }

  :global(.survey-form-dialog .el-dialog__footer) {
    padding: 12px 18px 16px;
  }
}
</style>
