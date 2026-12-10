<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  getUnifiedWarnings,
  type UnifiedWarning,
  type WarningDomain
} from "@plugins/edu/web/src/api/eduRiskWarning";
import { useUserStoreHook } from "@/store/modules/user";
import { message } from "@/utils/message";
import StudentWarningHelp from "../education/warning/index.vue";

defineOptions({ name: "RiskWarningCenter" });

type DomainFilter = "all" | WarningDomain;

const route = useRoute();
// 已开通租户可能仍把 /ai 绑定到此旧组件，统一复用完整帮扶页。
const isStudentWarningPage = computed(() => route.path === "/risk-warning/ai");
const router = useRouter();
const userStore = useUserStoreHook();
const loading = ref(false);
const rows = ref<UnifiedWarning[]>([]);
const current = ref<UnifiedWarning>();
const drawerVisible = ref(false);
const keyword = ref("");
const status = ref("");
const severity = ref("");
const category = ref("");
const activeDomain = ref<DomainFilter>("all");

const canViewSensitive = computed(() =>
  userStore.permissions.includes("student_warning:list") || userStore.permissions.includes("*:*:*")
);
const pageCopy = computed(() => {
  if (activeDomain.value === "education") {
    return {
      eyebrow: "学生成长 · 预警帮扶",
      title: "学业预警与帮扶",
      description:
        "核实连续缺勤、成绩不及格和作业长期未交，制定帮扶计划，执行措施并复查结案。"
    };
  }
  if (activeDomain.value === "logistics") {
    return {
      eyebrow: "校园运行 · 安全闭环",
      title: "校园安全预警",
      description:
        "汇聚宿舍、门禁、物资、食堂与水电异常，统一研判、派单和归档。"
    };
  }
  return {
    eyebrow: "全校态势 · 统一治理",
    title: "风险预警总览",
    description:
      "一个入口查看学生成长与校园安全风险，统一等级、责任、时限和流转留痕。"
  };
});

const accessibleRows = computed(() => rows.value);
const domainRows = computed(() =>
  activeDomain.value === "all"
    ? accessibleRows.value
    : accessibleRows.value.filter(row => row.domain === activeDomain.value)
);
const categories = computed(() => [
  ...new Set(domainRows.value.map(row => row.category).filter(Boolean))
]);
const filteredRows = computed(() => {
  const search = keyword.value.trim().toLowerCase();
  return domainRows.value.filter(row => {
    const visibleStudent = canViewSensitive.value ? row.studentName : "";
    const haystack = [
      row.name,
      row.title,
      row.rule,
      row.sourceNo,
      row.location,
      visibleStudent
    ]
      .join(" ")
      .toLowerCase();
    return (
      (!search || haystack.includes(search)) &&
      (!status.value || row.status === status.value) &&
      (!severity.value || row.severity === severity.value) &&
      (!category.value || row.category === category.value)
    );
  });
});
const auditLogs = computed(() => {
  if (!current.value) return [];
  if (current.value.domain === "logistics")
    return current.value.raw.audit_logs || [];
  return [
    {
      time: current.value.triggeredAt,
      action: "规则触发学业预警",
      operator: "预警引擎",
      role: "系统",
      note: current.value.rule
    },
    ...(current.value.raw.followups || []).map((item: Record<string, any>) => ({
      time: item.date,
      action: "登记学生跟进",
      operator: item.visitor,
      role: "班主任/教务",
      note: item.content
    }))
  ];
});

const evidenceRows = computed(() => {
  const evidence = current.value?.raw.evidence;
  if (!evidence) return [];
  if (!canViewSensitive.value && current.value?.domain === "education")
    return [];
  return Object.entries(evidence).map(([key, value]) => ({
    key,
    label:
      (
        {
          window: "统计窗口",
          absent_count: "缺勤次数",
          leave_count: "请假次数",
          attendance_rate: "窗口出勤率",
          dates: "涉及日期",
          courses: "涉及课程或作业",
          can_close: "是否可以解除",
          owner: "建议责任人",
          fee_name: "学费单",
          status: "缴费状态",
          grand_total: "应缴金额",
          outstanding_amount: "欠费金额",
          due_date: "应缴日期",
          overdue_days: "逾期天数"
        } as Record<string, string>
      )[key] || key,
    value: Array.isArray(value) ? value.join("、") : String(value ?? "-")
  }));
});

function syncDomain() {
  const queryDomain = String(route.query.domain || "");
  const pathDomain = route.path.endsWith("/ai")
    ? "education"
    : route.path.endsWith("/safety")
      ? "logistics"
      : "all";
  const value = (queryDomain || pathDomain) as DomainFilter;
  activeDomain.value = ["education", "logistics"].includes(value)
    ? value
    : "all";
  category.value = "";
}

function switchDomain(value: DomainFilter) {
  const paths: Record<DomainFilter, string> = {
    all: "/risk-warning/center",
    education: "/risk-warning/ai",
    logistics: "/risk-warning/safety"
  };
  router.push(paths[value]);
}

async function load() {
  loading.value = true;
  try {
    rows.value = await getUnifiedWarnings();
    if (current.value) {
      current.value = rows.value.find(row => row.uid === current.value?.uid);
      if (!current.value) drawerVisible.value = false;
    }
  } catch (error) {
    message(error instanceof Error ? error.message : "预警数据加载失败", {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
}

function openDetail(row: Record<string, any>) {
  if (row.domain === "education") {
    router.push({ path: "/risk-warning/ai", query: { ticket_id: row.raw.id } });
    return;
  }
  current.value = row as UnifiedWarning;
  drawerVisible.value = true;
}

function maskedName(row: Record<string, any>) {
  if (!row.studentName) return "—";
  return canViewSensitive.value ? row.studentName : "受限信息";
}

function visibleTitle(row: Record<string, any>) {
  if (row.domain !== "education" || canViewSensitive.value) return row.title;
  return `受限学生 · ${row.rule}`;
}

function severityType(value: string) {
  if (["高", "重大"].includes(value)) return "danger";
  if (value === "中") return "warning";
  return "info";
}

function statusType(value: string) {
  if (value === "已关闭") return "success";
  if (["处置中", "待验证"].includes(value)) return "warning";
  return "danger";
}

function goToSource(row: UnifiedWarning) {
  if (row.domain === "education") {
    if (row.student) router.push(`/students/list/profile/${row.student}`);
    return;
  }
  const paths: Record<string, string> = {
    考勤: "/students/rollcall",
    请假: "/students/rollcall",
    未点名: "/students/rollcall",
    物资: "/logistics-management/warehouse/materials",
    食堂: "/logistics/canteen",
    宿舍: "/students/dormitory/checks",
    工单: "/logistics-management/repair-orders"
  };
  const path = paths[row.sourceType];
  if (path) router.push({ path, query: { source: row.sourceNo } });
}

watch(() => [route.path, route.query.domain], syncDomain, {
  immediate: true
});
watch(isStudentWarningPage, value => {
  if (!value) load();
});
onMounted(() => {
  if (!isStudentWarningPage.value) load();
});
function searchList() {
  return load();
}

function resetList() {
  keyword.value = "";
  status.value = "";
  severity.value = "";
  category.value = "";
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <StudentWarningHelp class="list-page" v-if="isStudentWarningPage" />
    <main v-else v-loading="loading" class="risk-warning-page list-page">


<el-alert
      v-if="activeDomain !== 'education'"
      title="校园安全预警尚未接入；当前仅展示已接入的学业预警数据。"
      type="info"
      :closable="false"
      show-icon
      class="mb-4"
    />

    <section class="list-section">
      <ReListHeading data-list-key="index-0">
        <template #title>
          {{ route.meta.title || pageCopy.title }}
        </template>
      </ReListHeading>
      <section class="list-query-panel">
        <div class="toolbar list-filters">
          <el-input
            v-model="keyword"
            clearable
            placeholder="请输入预警、规则、来源或位置"
            class="search-input"
          />
          <el-select v-model="status" clearable placeholder="请选择预警状态">
            <el-option
              v-for="item in ['待研判', '处置中', '待验证', '已关闭']"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
          <el-select v-model="severity" clearable placeholder="请选择预警等级">
            <el-option
              v-for="item in ['低', '中', '高', '重大']"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
          <el-select v-model="category" clearable placeholder="请选择业务类型">
            <el-option
              v-for="item in categories"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div>
          <div class="toolbar-spacer" />
          <el-tag type="success" effect="plain">已启用来源去重</el-tag>
        </div>

        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="load"
          :data="filteredRows"
          stripe
          class="warning-table"
        >
          <el-table-column prop="name" label="预警编号" min-width="145" />
          <el-table-column prop="domainLabel" label="业务域" width="125">
            <template #default="{ row }">
              <el-tag
                :type="row.domain === 'education' ? 'primary' : 'success'"
                effect="plain"
              >
                {{ row.domainLabel }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="预警内容" min-width="240" show-overflow-tooltip>
            <template #default="{ row }">{{ visibleTitle(row) }}</template>
          </el-table-column>
          <el-table-column prop="category" label="类型" width="90" />
          <el-table-column prop="severity" label="等级" width="80">
            <template #default="{ row }">
              <el-tag :type="severityType(row.severity)" effect="plain">
                {{ row.severity }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="关联学生" width="105">
            <template #default="{ row }">{{ maskedName(row) }}</template>
          </el-table-column>
          <el-table-column prop="owner" label="当前责任人" width="115" />
          <el-table-column prop="triggeredAt" label="触发时间" min-width="145" />
          <el-table-column prop="status" label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="statusType(row.status)" effect="plain">
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="85" fixed="right">
            <template #default="{ row }">
              <el-button data-action="view" link type="primary" @click="openDetail(row)"
                >详情</el-button
              >
            </template>
          </el-table-column>

          <template #list-actions
            ><div class="hero-actions">
              <el-button data-action="neutral" plain @click="router.push('/risk-warning/rules')">
                预警规则
              </el-button>
              <el-button data-action="primary" type="primary" @click="load">刷新数据</el-button>
            </div></template
          >
        </ReListTable>
      </section>
    </section>

    <el-drawer
      v-model="drawerVisible"
      :title="current ? `预警处置 · ${current.name}` : '预警详情'"
      size="620px"
    >
      <template v-if="current">
        <div class="detail-tags">
          <el-tag
            :type="current.domain === 'education' ? 'primary' : 'success'"
          >
            {{ current.domainLabel }}
          </el-tag>
          <el-tag :type="severityType(current.severity)"
            >{{ current.severity }}风险</el-tag
          >
          <el-tag :type="statusType(current.status)" effect="plain">{{
            current.status
          }}</el-tag>
          <el-tag effect="plain">来源等级：{{ current.sourceLevel }}</el-tag>
        </div>

        <el-descriptions :column="2" border size="small" class="detail-block">
          <el-descriptions-item label="预警内容" :span="2">
            {{ visibleTitle(current) }}
          </el-descriptions-item>
          <el-descriptions-item label="来源系统">{{
            current.sourceSystem
          }}</el-descriptions-item>
          <el-descriptions-item label="来源记录"
            >{{ current.sourceType }} /
            {{ current.sourceNo }}</el-descriptions-item
          >
          <el-descriptions-item label="关联学生">{{
            maskedName(current)
          }}</el-descriptions-item>
          <el-descriptions-item label="班级/位置">
            {{
              canViewSensitive
                ? current.className || current.location || "—"
                : current.location || "受限信息"
            }}
          </el-descriptions-item>
          <el-descriptions-item label="责任人/时限" :span="2">
            {{ current.owner }} / {{ current.deadline }}
          </el-descriptions-item>
          <el-descriptions-item label="触发规则" :span="2">{{
            current.rule
          }}</el-descriptions-item>
          <el-descriptions-item label="来源状态">{{
            current.sourceStatus
          }}</el-descriptions-item>
          <el-descriptions-item label="去重标识">{{
            current.idempotencyKey
          }}</el-descriptions-item>
        </el-descriptions>

        <h3>协同任务</h3>
        <ReListTable
          list-key="index-1"
          :list-controls="false"
          :list-refresh="load"
          :data="current.tasks"
          size="small"
          border
          class="detail-block"
        >
          <el-table-column prop="name" label="任务" min-width="150" />
          <el-table-column prop="department" label="责任部门" min-width="125" />
          <el-table-column prop="owner" label="责任人" width="100" />
          <el-table-column prop="status" label="状态" width="105" />
        </ReListTable>
        <template v-if="evidenceRows.length">
          <h3>规则证据</h3>
          <el-descriptions :column="1" border size="small" class="detail-block">
            <el-descriptions-item
              v-for="item in evidenceRows"
              :key="item.key"
              :label="item.label"
            >
              {{ item.value }}
            </el-descriptions-item>
          </el-descriptions>
        </template>

        <template v-if="current.domain === 'education' && canViewSensitive">
          <h3>规则依据</h3>
          <el-alert
            :title="current.raw.ai?.summary || '暂无研判摘要'"
            type="warning"
            :closable="false"
            class="detail-block"
          />
          <el-descriptions :column="1" border size="small" class="detail-block">
            <el-descriptions-item label="主因判断">{{
              current.raw.ai?.root_cause || "—"
            }}</el-descriptions-item>
            <el-descriptions-item label="建议责任人">{{
              current.raw.ai?.owner || "—"
            }}</el-descriptions-item>
            <el-descriptions-item label="模型/置信度">
              {{ current.raw.ai?.model || "—" }} /
              {{ Math.round(Number(current.raw.ai?.confidence || 0) * 100) }}%
            </el-descriptions-item>
          </el-descriptions>
        </template>

        <h3>流转留痕</h3>
        <el-timeline v-if="auditLogs.length">
          <el-timeline-item
            v-for="(item, index) in auditLogs"
            :key="`${item.time}-${index}`"
            :timestamp="item.time"
            placement="top"
          >
            <strong>{{ item.action }}</strong>
            <div class="muted">
              {{ item.operator || "系统" }} · {{ item.role || "系统" }}
            </div>
            <div v-if="item.note">{{ item.note }}</div>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无流转记录" :image-size="70" />
      </template>

      <template #footer>
        <div v-if="current" class="drawer-footer">
          <el-button data-action="view" @click="goToSource(current)">查看来源</el-button>
          <el-button
            data-action="view"
            v-if="current.workOrderNo"
            @click="
              router.push({
                path: '/logistics/work-orders',
                query: { id: current.workOrderNo },
              })
            "
          >
            查看工单
          </el-button>
          <div class="toolbar-spacer" />
          <el-button
            data-action="view"
            v-if="current.domain === 'education'"
            type="primary"
            @click="openDetail(current)"
            >进入帮扶详情</el-button
          >
        </div>
      </template>
    </el-drawer>
  </main>

  </ReListPresentation>
</template>

<style scoped>
.risk-warning-page {
  display: grid;
  gap: 16px;
  padding: 18px;
}

.hero {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 132px;
  padding: 26px 30px;
  color: #fff;
  background:
    radial-gradient(circle at 82% 0, rgb(255 206 84 / 30%), transparent 30%),
    linear-gradient(120deg, #263b70, #315f88 55%, #197f83);
  border-radius: 16px;
  box-shadow: 0 12px 28px rgb(32 76 105 / 18%);
}

.hero p,
.hero h1,
.hero span {
  margin: 0;
}

.hero p {
  margin-bottom: 7px;
  font-size: 12px;
  letter-spacing: 0.12em;
  opacity: 0.82;
}

.hero h1 {
  margin-bottom: 8px;
  font-size: 28px;
}

.hero span {
  font-size: 14px;
  opacity: 0.88;
}

.hero-actions {
  display: flex;
  gap: 10px;
}

.domain-tabs {
  padding: 0 16px;
  background: var(--el-bg-color);
  border-radius: 10px;
}

.toolbar,
.drawer-footer,
.detail-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.toolbar :deep(.el-select) {
  width: 130px;
}

.search-input {
  width: 260px;
}

.toolbar-spacer {
  flex: 1;
}

.warning-table {
  margin-top: 16px;
}

.detail-tags,
.detail-block {
  margin-bottom: 18px;
}

h3 {
  margin: 0 0 10px;
  font-size: 15px;
}

.muted {
  margin: 3px 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

@media (width <= 700px) {
  .hero {
    flex-direction: column;
    gap: 18px;
    align-items: flex-start;
  }
}
</style>
