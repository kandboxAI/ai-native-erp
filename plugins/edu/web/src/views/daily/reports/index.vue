<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { message } from "@/utils/message";
import {
  getDailyList,
  getDailyOptions,
  getDailyReport
} from "@plugins/edu/web/src/api/eduDailyManagement";
import { getUnifiedWarnings } from "@plugins/edu/web/src/api/eduRiskWarning";
import { mergeDailyOptions } from "@plugins/edu/web/src/views/daily/options";
import { today } from "@plugins/edu/web/src/views/admissions/shared/utils/management";

defineOptions({ name: "DailyReports" });

const loading = ref(false);
const data = ref<Record<string, any>>({
  overview: {},
  classStats: [],
  trend: []
});
const options = ref<Record<string, any[]>>(mergeDailyOptions());
const query = reactive({
  dateRange: [`${today().slice(0, 8)}01`, today()],
  campus: "主校区",
  grade: "",
  class_name: ""
});

const filteredStats = computed(() =>
  data.value.classStats.filter(
    row => !query.class_name || row.class_name === query.class_name
  )
);

const metricCards = computed(() => [
  {
    label: "学生出勤率",
    value:
      data.value.overview.attendance_rate == null
        ? "--"
        : `${data.value.overview.attendance_rate}%`,
    desc: "按已登记考勤计算",
    icon: "ri:user-follow-line",
    tone: "blue"
  },
  {
    label: "请假申请",
    value: data.value.overview.leave_count || 0,
    desc: "统计周期内申请数",
    icon: "ri:calendar-event-line",
    tone: "orange"
  },
  {
    label: "查寝异常",
    value: data.value.overview.dorm_abnormal_count || 0,
    desc: "晚归、未归及违纪",
    icon: "ri:hotel-bed-line",
    tone: "red"
  },
  {
    label: "通知阅读率",
    value: `${data.value.overview.notice_read_rate || 0}%`,
    desc: "已发布站内通知",
    icon: "ri:notification-badge-line",
    tone: "green"
  },
  {
    label: "待闭环事项",
    value: data.value.overview.pending_affair_count || 0,
    desc: "待处理、处理中及待验收",
    icon: "ri:task-line",
    tone: "violet"
  }
]);

async function loadData() {
  loading.value = true;
  try {
    const [report, optionResult] = await Promise.all([
      getDailyReport({
        start_date: query.dateRange?.[0] || "",
        end_date: query.dateRange?.[1] || "",
        campus: query.campus,
        grade: query.grade,
        class_name: query.class_name
      }),
      getDailyOptions()
    ]);
    if (!report.success || !report.data)
      throw new Error(report.message || "基础报表数据加载失败");
    if (!optionResult.success || !optionResult.data)
      throw new Error(optionResult.message || "报表筛选项加载失败");
    data.value = report.data;
    options.value = mergeDailyOptions(optionResult.data);
  } catch (error) {
    message(error instanceof Error ? error.message : "基础报表数据加载失败", {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
}

async function exportReport() {
  const [attendance, leaves, dormInspections, profiles, alerts] =
    await Promise.all([
      getDailyList({ entity: "attendance", page: 1, pageSize: 1000 }),
      getDailyList({ entity: "leaveRequest", page: 1, pageSize: 1000 }),
      getDailyList({ entity: "dormInspection", page: 1, pageSize: 1000 }),
      getDailyList({ entity: "studentProfile", page: 1, pageSize: 1000 }),
      getUnifiedWarnings()
    ]);
  const XLSX = await import("xlsx");
  const exportRows = filteredStats.value.map(row => ({
    行政班: row.class_name,
    考勤记录: row.attendance_count,
    考勤异常: row.attendance_abnormal_count,
    "出勤率(%)": row.attendance_rate ?? "--",
    请假数: row.leave_count,
    查寝异常数: row.dorm_abnormal_count,
    班级事务数: row.affair_count,
    "事务完成率(%)": row.affair_completion_rate ?? "--"
  }));
  const worksheet = XLSX.utils.json_to_sheet(exportRows);
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, worksheet, "班级闭环汇总");

  const inScope = (row: Record<string, any>, dateField?: string) => {
    const date = dateField ? String(row[dateField] || "").slice(0, 10) : "";
    return (
      (!query.campus || row.campus === query.campus) &&
      (!query.class_name || row.class_name === query.class_name) &&
      (!dateField ||
        ((!query.dateRange?.[0] || date >= query.dateRange[0]) &&
          (!query.dateRange?.[1] || date <= query.dateRange[1])))
    );
  };
  const appendSheet = (name: string, rows: Record<string, any>[]) => {
    XLSX.utils.book_append_sheet(
      workbook,
      XLSX.utils.json_to_sheet(
        rows.length ? rows : [{ 说明: "当前筛选无数据" }]
      ),
      name
    );
  };

  appendSheet(
    "考勤台账",
    attendance.data.list.filter(row => inScope(row, "date"))
  );
  appendSheet(
    "请假台账",
    leaves.data.list.filter(row => inScope(row, "from_date"))
  );
  appendSheet(
    "查寝台账",
    dormInspections.data.list.filter(row => inScope(row, "date"))
  );
  appendSheet(
    "学生档案",
    profiles.data.list.filter(row => inScope(row))
  );
  appendSheet(
    "预警闭环台账",
    alerts
      .filter(
        row =>
          ["考勤", "请假", "未点名"].includes(row.sourceType) &&
          inScope(
            {
              ...row,
              class_name: row.className,
              triggered_at: row.triggeredAt
            },
            "triggered_at"
          )
      )
      .map(row => ({
        预警编号: row.name,
        标题: row.title,
        状态: row.status,
        触发时间: row.triggeredAt
      }))
  );
  XLSX.writeFile(workbook, `学校日常管理台账_${today()}.xlsx`);
  message("已导出汇总、考勤、请假、查寝、学生档案和预警台账", {
    type: "success"
  });
}

onMounted(loadData);
function resetSearch() {
  Object.assign(query, {
    dateRange: [`${today().slice(0, 8)}01`, today()],
    campus: "主校区",
    grade: "",
    class_name: ""
  });
  return loadData();
}
</script>

<template>
  <div v-loading="loading" class="daily-page">
    <el-card shadow="never" class="filter-card">
      <el-form :inline="true" :model="query">
        <el-form-item label="统计周期">
          <el-date-picker
            v-model="query.dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
          />
        </el-form-item>
        <el-form-item label="校区">
          <el-select v-model="query.campus" class="w-35!">
            <el-option label="主校区" value="主校区" />
          </el-select>
        </el-form-item>
        <el-form-item label="年级">
          <el-select v-model="query.grade" clearable class="w-32.5!">
            <el-option
              v-for="item in options.grade"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="行政班">
          <el-select v-model="query.class_name" clearable class="w-50!">
            <el-option
              v-for="item in options.class"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="loadData"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetSearch"
              >重置</el-button
            >
          </div>
          <el-button data-action="export" v-perms="['daily:report:export']" @click="exportReport"
            >导出日常管理台账</el-button
          >
        </el-form-item>
      </el-form>
    </el-card>

    <section class="metric-grid">
      <article
        v-for="item in metricCards"
        :key="item.label"
        :class="['metric-card', `tone-${item.tone}`]"
      >
        <span class="metric-icon"><IconifyIconOnline :icon="item.icon" /></span>
        <div>
          <p>{{ item.label }}</p>
          <strong>{{ item.value }}</strong
          ><small>{{ item.desc }}</small>
        </div>
      </article>
    </section>

    <section class="report-grid">
      <el-card shadow="never">
        <template #header><b>班级管理闭环统计</b></template>
        <el-table :data="filteredStats" stripe>
          <el-table-column prop="class_name" label="行政班" min-width="170" />
          <el-table-column
            prop="attendance_count"
            label="考勤记录"
            width="90"
          />
          <el-table-column
            prop="attendance_abnormal_count"
            label="考勤异常"
            width="90"
          />
          <el-table-column label="出勤率" min-width="150">
            <template #default="{ row }">
              <el-progress
                v-if="row.attendance_rate != null"
                :percentage="row.attendance_rate"
              />
              <span v-else class="muted">--</span>
            </template>
          </el-table-column>
          <el-table-column prop="leave_count" label="请假" width="70" />
          <el-table-column
            prop="dorm_abnormal_count"
            label="查寝异常"
            width="90"
          />
          <el-table-column prop="affair_count" label="班级事务" width="90" />
          <el-table-column label="事务完成率" min-width="150">
            <template #default="{ row }">
              <el-progress
                v-if="row.affair_completion_rate != null"
                :percentage="row.affair_completion_rate"
                status="success"
              />
              <span v-else class="muted">--</span>
            </template>
          </el-table-column>
        </el-table>
      </el-card>

      <el-card shadow="never">
        <template #header><b>近五日运行趋势</b></template>
        <div class="trend-list">
          <div v-for="item in data.trend" :key="item.date" class="trend-row">
            <span class="trend-date">{{ item.date }}</span>
            <div class="trend-value">
              <div>
                <span>出勤率</span
                ><el-progress
                  :percentage="item.attendance_rate ?? 0"
                  :stroke-width="8"
                />
              </div>
              <small
                >查寝异常 {{ item.dorm_abnormal }} · 已闭环事项
                {{ item.affairs_closed }}</small
              >
            </div>
          </div>
        </div>
      </el-card>
    </section>
  </div>
</template>

<style scoped>
.daily-page {
  padding: 18px;
}

.filter-card :deep(.el-card__body) {
  padding-bottom: 2px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin: 14px 0;
}

.metric-card {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 18px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.metric-icon {
  display: grid;
  flex: 0 0 42px;
  place-items: center;
  height: 42px;
  font-size: 22px;
  color: #2468a8;
  background: #eaf4ff;
  border-radius: 10px;
}

.metric-card p,
.metric-card small {
  display: block;
  margin: 0;
  color: var(--el-text-color-secondary);
}

.metric-card strong {
  display: block;
  margin: 3px 0;
  font-size: 24px;
}

.tone-orange .metric-icon {
  color: #b56a0a;
  background: #fff3df;
}

.tone-red .metric-icon {
  color: #c53b45;
  background: #ffebed;
}

.tone-green .metric-icon {
  color: #198768;
  background: #e4f7f0;
}

.tone-violet .metric-icon {
  color: #7048b7;
  background: #f2edff;
}

.report-grid {
  display: grid;
  grid-template-columns: minmax(0, 3fr) minmax(300px, 2fr);
  gap: 14px;
}

.trend-row {
  display: flex;
  gap: 14px;
  padding: 11px 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.trend-date {
  flex: 0 0 48px;
  font-weight: 600;
}

.trend-value {
  flex: 1;
}

.trend-value > div {
  display: grid;
  grid-template-columns: 55px 1fr;
  align-items: center;
}

.trend-value small {
  color: var(--el-text-color-secondary);
}

.muted {
  color: var(--el-text-color-placeholder);
}

@media (width <= 1000px) {
  .metric-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .report-grid {
    grid-template-columns: 1fr;
  }
}
</style>
