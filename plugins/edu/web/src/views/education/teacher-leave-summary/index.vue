<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import dayjs from "dayjs";
import { ElMessage } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getLeaveSummary,
  exportLeaveSummary,
  type LeaveSummaryRow,
} from "@plugins/edu/web/src/api/educationTeacherLeaveSummary";

defineOptions({ name: "EduTeacherLeaveSummary" });
const currentMonth = () => dayjs().format("YYYY-MM");
const query = reactive({
  month: currentMonth(),
  keyword: "",
  page: 1,
  page_size: 20,
});
const rows = ref<LeaveSummaryRow[]>([]);
const total = ref(0);
const loading = ref(false);
const exporting = ref(false);
const summary = ref({
  teacher_count: 0,
  leave_count: 0,
  leave_days: 0,
  leave_hours: 0,
  affected_lesson_count: 0,
  affected_period_count: 0,
});
const selected = ref<LeaveSummaryRow>();
const detailVisible = ref(false);
function showDetails(row: unknown) {
  selected.value = row as LeaveSummaryRow;
  detailVisible.value = true;
}
const types = [
  ["personal", "事假"],
  ["sick", "病假"],
  ["annual", "年假"],
  ["marriage", "婚假"],
  ["bereavement", "丧假"],
  ["maternity", "产假"],
  ["official", "公假/出差"],
  ["other", "其他"],
];
let requestVersion = 0;
async function load() {
  const version = ++requestVersion;
  loading.value = true;
  try {
    const { data } = await getLeaveSummary({ ...query });
    if (version !== requestVersion) return;
    rows.value = data.items;
    total.value = data.total;
    summary.value = data.summary;
  } catch (error) {
    if (version === requestVersion)
      ElMessage.error(getHttpErrorMessage(error, "加载请假汇总失败"));
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}
function search() {
  query.page = 1;
  load();
}
function reset() {
  Object.assign(query, { month: currentMonth(), keyword: "", page: 1 });
  load();
}
async function download() {
  exporting.value = true;
  try {
    const blob = await exportLeaveSummary({ ...query });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `教师请假汇总-${query.month}.xlsx`;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "导出失败"));
  } finally {
    exporting.value = false;
  }
}
onMounted(load);
</script>

<template>
  <ReListPresentation>
    <main class="list-page list-presentation-container">
      <ReListHeading />
      <section class="list-page-summary">
        <div>
          请假教师 <strong>{{ summary.teacher_count }}</strong> 人
        </div>
        <div>
          已批准请假 <strong>{{ summary.leave_count }}</strong> 次
        </div>
        <div>
          <span title="仅统计已批准请假；周一至周五按天计，不足一天按一天计。跨月分月统计，总天数按日期去重。">请假合计</span> <strong>{{ summary.leave_days }}</strong> 天
        </div>
        <div>
          <span title="时长为起止时间间隔（含夜间、周末），不代表扣薪工时。">请假时长</span> <strong>{{ summary.leave_hours }}</strong> 小时
        </div>
        <div>
          <span title="影响课次按申请快照统计，连排一课次可占多节。">影响课次</span> <strong>{{ summary.affected_lesson_count }}</strong> 课次 /
          {{ summary.affected_period_count }} 节
        </div>
      </section>
      <section class="list-query-panel">
        <el-form inline class="list-filters" @submit.prevent="search">
          <el-form-item label="统计月份">
            <el-date-picker
              v-model="query.month"
              type="month"
              value-format="YYYY-MM"
              format="YYYY年MM月"
              :clearable="false"
            />
          </el-form-item>
          <el-form-item label="教师">
            <el-input
              v-model="query.keyword"
              placeholder="教师姓名或编号"
              clearable
            />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="loading" native-type="submit"
              >查询</el-button
            >
            <el-button @click="reset">重置</el-button>
          </el-form-item>
        </el-form>
        <ReListTable
          :data="rows"
          v-loading="loading"
          list-key="teacher-leave-month-summary"
          :list-heading="false"
          list-title="教师请假汇总"
          :list-refresh="load"
        >
          <template #list-actions>
            <el-button
              v-if="hasPerms('education:teacher-leave-summary:export')"
              :loading="exporting"
              @click="download"
              >导出数据</el-button
            >
          </template>
          <el-table-column
            prop="teacher_name"
            label="教师姓名"
            min-width="130"
            fixed="left"
          />
          <el-table-column prop="teacher_no" label="教师编号" min-width="120" />
          <el-table-column
            prop="leave_count"
            label="请假次数"
            min-width="100"
            align="right"
          />
          <el-table-column
            prop="leave_days"
            label="请假总天数"
            min-width="120"
            align="right"
          />
          <el-table-column
            prop="leave_hours"
            label="请假时长（小时）"
            min-width="150"
            align="right"
          />
          <el-table-column
            prop="affected_lesson_count"
            label="影响课次"
            min-width="150"
            align="right"
          >
            <template #default="{ row }"
              >{{ row.affected_lesson_count }} 课次 /
              {{ row.affected_period_count }} 节</template
            >
          </el-table-column>
          <el-table-column
            v-for="[key, label] in types"
            :key="key"
            :prop="`${key}_days`"
            :label="`${label}（天）`"
            min-width="110"
            align="right"
          />
          <el-table-column label="操作" width="100" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="showDetails(row)"
                >查看明细</el-button
              >
            </template>
          </el-table-column>
          <template #list-pagination>
            <ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              :page-sizes="[10, 20, 50, 100]"
              @current-change="load"
              @size-change="search"
            />
          </template>
        </ReListTable>
      </section>
      <el-dialog
        v-model="detailVisible"
        :title="`${selected?.teacher_name || ''} · ${selected?.month || ''} 请假明细`"
        width="1100px"
        destroy-on-close
      >
        <el-table :data="selected?.details || []" max-height="480">
          <el-table-column prop="leave_type" label="请假类型" width="110" />
          <el-table-column prop="from_at" label="开始时间" min-width="170" />
          <el-table-column prop="to_at" label="结束时间" min-width="170" />
          <el-table-column
            prop="month_days"
            label="本月天数"
            width="110"
            align="right"
          />
          <el-table-column
            prop="leave_hours"
            label="本月时长（小时）"
            min-width="150"
            align="right"
          />
          <el-table-column
            prop="affected_lesson_count"
            label="本月影响课次"
            min-width="160"
            align="right"
          >
            <template #default="{ row }"
              >{{ row.affected_lesson_count }} 课次 /
              {{ row.affected_period_count }} 节</template
            >
          </el-table-column>
        </el-table>
        <template #footer
          ><el-button @click="detailVisible = false">关闭</el-button></template
        >
      </el-dialog>
    </main>
  </ReListPresentation>
</template>
