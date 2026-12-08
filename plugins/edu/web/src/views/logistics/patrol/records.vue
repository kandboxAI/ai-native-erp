<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import PatrolSettings from "./points.vue";
import ElevatorSettings from "./elevators.vue";
import ElevatorCycle from "./cycle.vue";
import DetailDialog from "./DetailDialog.vue";
import DetailPhotoGallery from "./DetailPhotoGallery.vue";
import { useRoute } from "vue-router";
import { useMenuNavigation } from "@/utils/menuView";
import ActionButton from "@/components/ActionButton/index.vue";
import { useDutyReviewSource } from "@plugins/edu/web/src/utils/dutyReviewSource";
import { ElMessage, ElMessageBox } from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import {
  deletePatrolRecord,
  exportPatrolElevatorMonth,
  getPatrolElevatorReportOptions,
  getPatrolPoints,
  getPatrolRecord,
  getPatrolRecords,
  listInspectionRecords,
  getInspectionFilters,
  actElevatorCycle,
  getElevatorCycle,
  type InspectionRecord,
  type InspectionOption,
  voidPatrolElevatorRecord,
  type ElevatorOption,
  type PatrolPoint,
  type PatrolRecord,
} from "@plugins/edu/web/src/api/eduPatrol";
import { getHttpErrorMessage } from "@/utils/http/index";

defineOptions({ name: "LogisticsPatrolRecords" });

const props = defineProps<{ student?: boolean }>();
const userStore = useUserStoreHook();
const settingsVisible = ref(false);
const route = useRoute();
const navigateMenu = useMenuNavigation();
const cycleDetail = ref<InstanceType<typeof ElevatorCycle>>();
const settingsTab = ref("points");
const reportVisible = ref(false);
const reportLoading = ref(false);
const exporting = ref(false);
const reportError = ref("");
const reportOptions = ref<ElevatorOption[]>([]);
const report = reactive({ elevator_id: "", month: "" });
const canConfigure = computed(() =>
  userStore.permissions.includes(
    props.student ? "student_patrol_point:list" : "patrol_point:list",
  ),
);
const canReadRecords = computed(() =>
  userStore.permissions.includes(
    props.student ? "student_patrol_record:list" : "patrol_record:list",
  ),
);
const canDelete = computed(() =>
  userStore.permissions.includes(
    props.student ? "student_patrol_record:delete" : "patrol_record:delete",
  ),
);
const canExport = computed(
  () =>
    !props.student &&
    canReadRecords.value &&
    userStore.permissions.includes("patrol_record:export") &&
    userStore.permissions.includes("patrol_hazard:list"),
);
const loading = ref(false);
const detailLoading = ref(false);
const rows = ref<
  (InspectionRecord &
    Pick<
      Partial<PatrolRecord>,
      "department_name" | "range_status_label" | "distance_m"
    >)[]
>([]);
const points = ref<PatrolPoint[]>([]);
const locations = ref<InspectionOption[]>([]);
const elevators = ref<InspectionOption[]>([]);
const total = ref(0);
const detailVisible = ref(false);
const current = ref<PatrolRecord | null>(null);
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  date_range: [] as string[],
  point_id: "",
  result_code: "",
  range_status_code: "",
  inspection_kind: "",
  location_id: "",
  elevator_id: "",
  inspector_name: "",
  status_code: "",
});

function requestParams() {
  return Object.fromEntries(
    Object.entries({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword.trim(),
      date_from: query.date_range?.[0],
      date_to: query.date_range?.[1],
      ...(props.student
        ? {
            point_id: query.point_id,
            range_status_code: query.range_status_code,
          }
        : {
            location_id: query.location_id,
            elevator_id: query.elevator_id,
            inspector_name: query.inspector_name,
            status_code: query.status_code,
          }),
      result_code: query.result_code,
      ...(!props.student ? { inspection_kind: query.inspection_kind } : {}),
    }).filter(([, value]) => value !== "" && value !== undefined),
  );
}

let listSeq = 0;
async function load() {
  if (!canReadRecords.value) return;
  const request = ++listSeq;
  loading.value = true;
  try {
    if (props.student) {
      const { data } = await getPatrolRecords(requestParams(), true);
      if (request !== listSeq) return;
      rows.value = data.list.map((row) => ({
        ...row,
        id: row.id,
        inspection_kind: "ordinary",
        inspection_type_label: "普通巡查",
        inspection_date: row.checked_at.slice(0, 10),
        recorded_at: row.checked_at,
        location_id: row.location_id || null,
        location_name: row.point_name,
        elevator_id: null,
        elevator_name: null,
        inspector_name: row.inspector_name,
        result_code: row.result_code,
        result_label: row.result_label,
        status_code: "recorded",
        status_label: "有效",
        remark: row.remark || null,
        hazard_count: null,
      }));
      total.value = data.total;
    } else {
      const { data } = await listInspectionRecords(requestParams());
      if (request !== listSeq) return;
      rows.value = data.list;
      total.value = data.total;
    }
  } catch (error) {
    if (request === listSeq) ElMessage.error(getHttpErrorMessage(error));
  } finally {
    if (request === listSeq) loading.value = false;
  }
}

async function loadPoints() {
  if (!props.student) {
    if (!canReadRecords.value) return;
    try {
      const { data } = await getInspectionFilters();
      locations.value = data.locations;
      elevators.value = data.elevators;
    } catch (error) {
      ElMessage.error(getHttpErrorMessage(error));
    }
    return;
  }
  if (!canConfigure.value) return;
  try {
    points.value = (
      await getPatrolPoints({ page: 1, page_size: 200 }, props.student)
    ).data.list;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  }
}

async function openDetail(
  row: Pick<InspectionRecord, "id" | "inspection_kind">,
) {
  if (row.inspection_kind === "weekly" || row.inspection_kind === "monthly") {
    await cycleDetail.value?.open(row.id);
    return;
  }
  current.value = null;
  detailVisible.value = true;
  detailLoading.value = true;
  try {
    current.value = (await getPatrolRecord(row.id, props.student)).data;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    detailLoading.value = false;
  }
}

async function remove(row: InspectionRecord) {
  try {
    if (row.inspection_kind === "weekly" || row.inspection_kind === "monthly") {
      const { value } = await ElMessageBox.prompt(
        "请填写作废原因",
        "作废巡查记录",
        {
          inputType: "textarea",
          inputValidator: (value) =>
            (!!value?.trim() && value.trim().length <= 2000) ||
            "请填写作废原因（最多 2000 字）",
        },
      );
      const detail = (await getElevatorCycle(row.id)).data;
      await actElevatorCycle(detail, "void", value.trim());
      ElMessage.success("巡查记录已作废");
      await load();
      return;
    }
    if (row.inspection_kind === "daily") {
      const { value } = await ElMessageBox.prompt(
        `确认作废 ${row.elevator_name}（${row.inspection_date}）的日管控记录？`,
        "作废电梯日管控",
        {
          type: "warning",
          confirmButtonText: "作废",
          inputType: "textarea",
          inputPlaceholder: "请输入作废原因",
          inputValidator: (value) => {
            const reason = value?.trim();
            return !!reason && reason.length <= 1000
              ? true
              : "请填写作废原因（最多 1000 字）";
          },
        },
      );
      await voidPatrolElevatorRecord(row.id, value.trim());
      ElMessage.success("电梯日管控记录已作废");
      if (current.value?.id === row.id) detailVisible.value = false;
      await load();
      return;
    }
    await ElMessageBox.confirm(
      `确认永久删除 ${row.inspector_name} 在“${row.location_name}”的巡查记录？此操作不可恢复。`,
      "删除巡查记录",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning",
        confirmButtonText: "确认删除",
      },
    );
    await deletePatrolRecord(row.id, props.student);
    ElMessage.success("巡查记录已删除");
    if (current.value?.id === row.id) detailVisible.value = false;
    await load();
  } catch (error: any) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error));
  }
}

async function openReport() {
  reportVisible.value = true;
  reportLoading.value = true;
  reportError.value = "";
  reportOptions.value = [];
  report.elevator_id = "";
  report.month = "";
  try {
    const { data } = await getPatrolElevatorReportOptions();
    reportOptions.value = data.list;
    report.month = data.month;
  } catch (error) {
    reportError.value = getHttpErrorMessage(error, "电梯导出选项加载失败");
  } finally {
    reportLoading.value = false;
  }
}

async function downloadReport() {
  if (exporting.value || !report.elevator_id || !report.month) return;
  const data = { ...report };
  exporting.value = true;
  reportError.value = "";
  try {
    const blob = await exportPatrolElevatorMonth(data);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    const equipmentNo = reportOptions.value.find(
      (item) => item.id === data.elevator_id,
    )?.equipment_no;
    link.download = `电梯安全检查记录本_${equipmentNo || "电梯"}_${data.month}.xlsx`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    reportVisible.value = false;
  } catch (error) {
    let message = getHttpErrorMessage(error, "导出电梯日管控失败");
    const response = (error as { response?: { data?: unknown } })?.response
      ?.data;
    if (response instanceof Blob) {
      try {
        message = JSON.parse(await response.text()).message || message;
      } catch {
        // 保留统一错误提示。
      }
    }
    reportError.value = message;
  } finally {
    exporting.value = false;
  }
}

function resetQuery() {
  Object.assign(query, {
    page: 1,
    keyword: "",
    date_range: [],
    point_id: "",
    result_code: "",
    range_status_code: "",
    inspection_kind: "",
    location_id: "",
    elevator_id: "",
    inspector_name: "",
    status_code: "",
  });
  load();
}

useDutyReviewSource((params) => {
  Object.assign(query, {
    page: 1,
    date_range: [params.date_from || "", params.date_to || ""],
    keyword: "",
    point_id: "",
    result_code: "",
    range_status_code: "",
    inspection_kind: "",
    location_id: "",
    elevator_id: "",
    inspector_name: "",
    status_code: "",
  });
}, load);
onMounted(async () => {
  await Promise.all([loadPoints(), load()]);
  if (
    !props.student &&
    typeof route.query.record_id === "string" &&
    ["daily", "weekly", "monthly"].includes(String(route.query.inspection_kind))
  ) {
    await openDetail({
      id: route.query.record_id,
      inspection_kind: route.query
        .inspection_kind as InspectionRecord["inspection_kind"],
    });
  }
});

function search() {
  query.page = 1;
  load();
}
function canView(row: InspectionRecord) {
  return (
    row.inspection_kind === "weekly" ||
    row.inspection_kind === "monthly" ||
    userStore.permissions.includes(
      props.student ? "student_patrol_record:detail" : "patrol_record:detail",
    )
  );
}
function openHazards(row: InspectionRecord) {
  try {
    if (
      !navigateMenu("hazards", {
        source_record_id: row.id,
        inspection_kind: row.inspection_kind,
        source_name: `${row.inspection_type_label} · ${row.inspection_date}`,
      })
    ) {
      ElMessage.warning("请先同步巡查菜单并重新登录");
    }
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  }
}
</script>

<template>
  <ReListPresentation>
    <div class="patrol-page list-page list-presentation-container">
      <section class="list-section">
        <ReListHeading data-list-key="patrol-inspections-v2" />
        <section v-if="canReadRecords" class="list-query-panel">
          <el-form inline class="list-filters" @submit.prevent="search">
            <el-form-item label="关键词"
              ><el-input
                v-model="query.keyword"
                clearable
                placeholder="请输入地点 / 电梯 / 人员 / 说明"
            /></el-form-item>
            <el-form-item v-if="!props.student" label="检查类型"
              ><el-select
                v-model="query.inspection_kind"
                clearable
                placeholder="请选择检查类型"
              >
                <el-option label="普通巡查" value="ordinary" /><el-option
                  label="日管控"
                  value="daily"
                /><el-option label="周排查" value="weekly" /><el-option
                  label="月调度"
                  value="monthly"
                /> </el-select
            ></el-form-item>
            <el-form-item label="检查日期"
              ><el-date-picker
                v-model="query.date_range"
                type="daterange"
                value-format="YYYY-MM-DD"
                start-placeholder="开始日期"
                end-placeholder="结束日期"
            /></el-form-item>
            <el-form-item v-if="!props.student" label="巡查地点"
              ><el-select
                v-model="query.location_id"
                filterable
                clearable
                placeholder="请选择巡查地点"
                ><el-option
                  v-for="item in locations"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id" /></el-select
            ></el-form-item>
            <el-form-item v-else-if="canConfigure" label="巡查地点"
              ><el-select v-model="query.point_id" filterable clearable
                ><el-option
                  v-for="item in points"
                  :key="item.id"
                  :label="item.point_name"
                  :value="item.id" /></el-select
            ></el-form-item>
            <el-form-item v-if="!props.student" label="电梯"
              ><el-select
                v-model="query.elevator_id"
                filterable
                clearable
                placeholder="请选择电梯"
                ><el-option
                  v-for="item in elevators"
                  :key="item.id"
                  :label="item.name"
                  :value="item.id" /></el-select
            ></el-form-item>
            <el-form-item v-if="!props.student" label="巡查人员"
              ><el-input
                v-model="query.inspector_name"
                clearable
                placeholder="请输入人员姓名"
            /></el-form-item>
            <el-form-item label="检查结果"
              ><el-select
                v-model="query.result_code"
                clearable
                placeholder="请选择检查结果"
                ><el-option label="正常" value="normal" /><el-option
                  label="异常"
                  value="abnormal" /><el-option
                  v-if="!props.student"
                  label="未完成"
                  value="pending" /></el-select
            ></el-form-item>
            <el-form-item v-if="!props.student" label="记录状态"
              ><el-select
                v-model="query.status_code"
                clearable
                placeholder="请选择记录状态"
                ><el-option label="有效" value="recorded" /><el-option
                  label="已作废"
                  value="voided" /><el-option
                  label="历史未完成"
                  value="incomplete" /></el-select
            ></el-form-item>
            <el-form-item v-else label="定位"
              ><el-select v-model="query.range_status_code" clearable
                ><el-option label="范围内" value="inside" /><el-option
                  label="范围外"
                  value="outside" /></el-select
            ></el-form-item>
            <el-form-item
              ><div class="list-query-actions">
                <el-button
                  data-list-query="search"
                  type="primary"
                  native-type="submit"
                  :loading="loading"
                  >查询</el-button
                ><el-button data-list-query="reset" @click="resetQuery"
                  >重置</el-button
                >
              </div></el-form-item
            >
          </el-form>

          <ReListTable
            :list-heading="false"
            list-key="patrol-inspections-v2"
            :list-refresh="load"
            v-loading="loading"
            :data="rows"
            stripe
          >
            <el-table-column
              v-if="!props.student"
              prop="inspection_date"
              label="检查日期"
              min-width="120"
            />
            <el-table-column
              v-else
              prop="recorded_at"
              label="打卡时间"
              min-width="170"
            />
            <el-table-column
              v-if="!props.student"
              prop="inspection_kind"
              label="检查类型"
              min-width="110"
              ><template #default="{ row }">{{
                row.inspection_type_label
              }}</template></el-table-column
            >
            <el-table-column
              prop="location_name"
              label="巡查地点"
              min-width="160"
              show-overflow-tooltip
            />
            <el-table-column
              v-if="!props.student"
              prop="elevator_name"
              label="电梯"
              min-width="160"
              show-overflow-tooltip
              ><template #default="{ row }">{{
                row.elevator_name || "—"
              }}</template></el-table-column
            >
            <el-table-column
              prop="inspector_name"
              label="巡查人员"
              min-width="120"
            />
            <el-table-column
              v-if="props.student"
              prop="department_name"
              label="部门"
              min-width="130"
            />
            <el-table-column
              v-if="props.student"
              prop="range_status_label"
              label="定位状态"
              min-width="110"
            />
            <el-table-column
              v-if="props.student"
              prop="distance_m"
              label="距离"
              min-width="100"
              ><template #default="{ row }"
                >{{ row.distance_m }} 米</template
              ></el-table-column
            >
            <el-table-column prop="result_code" label="检查结果" min-width="100"
              ><template #default="{ row }"
                ><el-tag
                  :type="
                    row.result_code === 'normal'
                      ? 'success'
                      : row.result_code === 'abnormal'
                        ? 'danger'
                        : 'info'
                  "
                  >{{ row.result_label }}</el-tag
                ></template
              ></el-table-column
            >
            <el-table-column
              v-if="
                !props.student &&
                userStore.permissions.includes('patrol_hazard:list')
              "
              prop="hazard_count"
              label="关联隐患"
              min-width="110"
              ><template #default="{ row }"
                ><el-button
                  v-if="row.hazard_count > 0"
                  link
                  type="primary"
                  @click="openHazards(row as InspectionRecord)"
                  >{{ row.hazard_count }} 项</el-button
                ><span v-else>{{ row.hazard_count ?? "—" }}</span></template
              ></el-table-column
            >
            <el-table-column
              v-if="!props.student"
              prop="status_code"
              label="记录状态"
              min-width="110"
              ><template #default="{ row }"
                ><el-tag
                  :type="row.status_code === 'recorded' ? 'success' : 'info'"
                  >{{ row.status_label }}</el-tag
                ></template
              ></el-table-column
            >
            <el-table-column
              v-if="!props.student"
              prop="recorded_at"
              label="登记时间"
              min-width="170"
              list-hidden
            />
            <el-table-column
              prop="remark"
              label="情况说明"
              min-width="220"
              show-overflow-tooltip
              :list-hidden="!props.student"
            />
            <el-table-column
              label="操作"
              :width="canDelete ? 150 : 80"
              fixed="right"
              ><template #default="{ row }">
                <el-button
                  v-if="canView(row as InspectionRecord)"
                  data-action="view"
                  link
                  type="primary"
                  @click="openDetail(row as InspectionRecord)"
                  >详情</el-button
                >
                <el-button
                  v-if="canDelete && row.status_code !== 'voided'"
                  :data-action="
                    row.inspection_kind === 'ordinary' ? 'delete' : 'void'
                  "
                  link
                  type="danger"
                  @click="remove(row as InspectionRecord)"
                  >{{
                    row.inspection_kind === "ordinary" ? "删除" : "作废"
                  }}</el-button
                >
              </template></el-table-column
            >

            <template #list-actions>
              <ActionButton
                v-if="canExport"
                intent="download"
                @click="openReport"
                >导出电梯记录本</ActionButton
              >
              <el-button
                v-if="canConfigure"
                data-action="neutral"
                @click="settingsVisible = true"
                >巡查设置</el-button
              >
            </template>
            <template #list-pagination
              ><ReListPagination
                v-model:current-page="query.page"
                v-model:page-size="query.page_size"
                :total="total"
                @change="load"
            /></template>
          </ReListTable>
        </section>
        <section v-else-if="canConfigure" class="list-query-panel">
          <el-button data-action="neutral" @click="settingsVisible = true"
            >巡查设置</el-button
          >
        </section>
      </section>

      <ElevatorCycle v-if="!props.student" ref="cycleDetail" @changed="load" />
      <el-drawer
        v-model="settingsVisible"
        title="巡查设置"
        size="min(1000px, 100vw)"
        destroy-on-close
      >
        <PatrolSettings
          v-if="props.student"
          student
          embedded
          @changed="loadPoints"
        />
        <el-tabs v-else v-model="settingsTab">
          <el-tab-pane label="巡查位置" name="points" lazy>
            <PatrolSettings embedded @changed="loadPoints" />
          </el-tab-pane>
          <el-tab-pane label="电梯档案" name="elevators" lazy>
            <ElevatorSettings />
          </el-tab-pane>
        </el-tabs>
      </el-drawer>

      <el-dialog
        v-if="canExport"
        v-model="reportVisible"
        title="导出电梯安全检查记录本"
        width="min(480px, 96vw)"
        append-to-body
      >
        <el-form
          v-loading="reportLoading"
          label-width="72px"
          @submit.prevent="downloadReport"
        >
          <el-alert
            v-if="reportError"
            :title="reportError"
            type="error"
            :closable="false"
          />
          <el-form-item label="电梯" required>
            <el-select
              v-model="report.elevator_id"
              filterable
              placeholder="请选择电梯"
              no-data-text="暂无可导出的电梯记录"
            >
              <el-option
                v-for="item in reportOptions"
                :key="item.id"
                :value="item.id"
                :label="item.elevator_name"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="月份" required>
            <el-date-picker
              v-model="report.month"
              type="month"
              value-format="YYYY-MM"
              placeholder="请选择月份"
            />
          </el-form-item>
          <div class="erp-form-actions">
            <div class="erp-form-actions__primary">
              <el-button :disabled="exporting" @click="reportVisible = false"
                >取消</el-button
              >
              <ActionButton
                intent="download"
                :loading="exporting"
                :disabled="
                  reportLoading || !report.elevator_id || !report.month
                "
                @click="downloadReport"
                >导出 Excel</ActionButton
              >
            </div>
          </div>
        </el-form>
      </el-dialog>

      <DetailDialog v-model="detailVisible" title="巡查记录详情" width="960px">
        <el-skeleton v-if="detailLoading" :rows="8" animated />
        <template v-else-if="current">
          <section class="patrol-detail-section">
            <div class="patrol-section-heading">
              <h3>基本信息</h3>
              <el-tag
                :type="
                  current.elevator?.voided_at
                    ? 'info'
                    : current.result_code === 'normal'
                      ? 'success'
                      : 'danger'
                "
                >{{
                  current.elevator?.voided_at ? "已作废" : current.result_label
                }}</el-tag
              >
            </div>
            <dl class="patrol-detail-meta">
              <div>
                <dt>巡查地点</dt>
                <dd>{{ current.point_name }}</dd>
              </div>
              <div>
                <dt>巡查人员</dt>
                <dd>{{ current.inspector_name }}</dd>
              </div>
              <div>
                <dt>所属部门</dt>
                <dd>{{ current.department_name || "—" }}</dd>
              </div>
              <div>
                <dt>打卡时间</dt>
                <dd>{{ current.checked_at }}</dd>
              </div>
              <template v-if="current.elevator">
                <div>
                  <dt>电梯名称</dt>
                  <dd>{{ current.elevator.elevator_name }}</dd>
                </div>
                <div>
                  <dt>检查日期</dt>
                  <dd>{{ current.elevator.inspection_date }}</dd>
                </div>
              </template>
            </dl>
          </section>
          <section v-if="current.elevator" class="patrol-detail-section">
            <div class="patrol-section-heading">
              <h3>
                日管控检查项目
                <small>共 {{ current.elevator.items.length }} 项</small>
              </h3>
            </div>
            <el-table
              :data="current.elevator.items"
              class="patrol-detail-table"
              border
            >
              <el-table-column type="index" label="序号" width="58" />
              <el-table-column
                prop="item_name"
                label="检查项目"
                min-width="160"
              />
              <el-table-column label="检查结果" width="110"
                ><template #default="{ row }"
                  ><el-tag
                    :type="row.result_label === '正常' ? 'success' : 'warning'"
                    >{{ row.result_label }}</el-tag
                  ></template
                ></el-table-column
              >
            </el-table>
          </section>
          <section class="patrol-detail-section">
            <div class="patrol-section-heading"><h3>情况说明</h3></div>
            <p class="patrol-note">{{ current.remark || "未填写情况说明" }}</p>
            <p v-if="current.elevator?.handling_result" class="patrol-note">
              处理结果：{{ current.elevator.handling_result }}
            </p>
            <p v-if="current.elevator?.backfill_reason" class="patrol-note">
              补录原因：{{ current.elevator.backfill_reason }}
            </p>
            <p v-if="current.elevator?.voided_at" class="patrol-note">
              作废原因：{{ current.elevator.void_reason || "—" }}
            </p>
          </section>
          <section class="patrol-detail-section">
            <div class="patrol-section-heading"><h3>定位信息</h3></div>
            <dl class="patrol-detail-meta">
              <div>
                <dt>定位状态</dt>
                <dd>
                  <el-tag
                    :type="
                      current.range_status_code === 'inside'
                        ? 'success'
                        : 'warning'
                    "
                    effect="plain"
                    >{{ current.range_status_label }}</el-tag
                  >
                </dd>
              </div>
              <div>
                <dt>现场距离</dt>
                <dd>{{ current.distance_m }} 米</dd>
              </div>
              <div>
                <dt>定位精度</dt>
                <dd>
                  {{
                    current.location_accuracy_m == null
                      ? "—"
                      : `${current.location_accuracy_m} 米`
                  }}
                </dd>
              </div>
              <div>
                <dt>纬度</dt>
                <dd>{{ current.latitude }}</dd>
              </div>
              <div>
                <dt>经度</dt>
                <dd>{{ current.longitude }}</dd>
              </div>
              <div>
                <dt>允许半径</dt>
                <dd>
                  {{
                    current.radius_m_snapshot == null
                      ? "—"
                      : `${current.radius_m_snapshot} 米`
                  }}
                </dd>
              </div>
              <div
                v-if="current.range_status_code === 'outside'"
                class="patrol-meta-wide"
              >
                <dt>范围外原因</dt>
                <dd>{{ current.outside_reason || "—" }}</dd>
              </div>
            </dl>
          </section>
          <section class="patrol-detail-section">
            <div class="patrol-section-heading"><h3>现场照片</h3></div>
            <DetailPhotoGallery :photos="current.photos || []" />
          </section>
        </template>
        <el-empty v-else description="暂无可查看的详情" />
      </DetailDialog>
    </div>
  </ReListPresentation>
</template>
