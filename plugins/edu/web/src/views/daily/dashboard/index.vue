<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { getDailyDashboard } from "@plugins/edu/web/src/api/eduDailyManagement";
import { message } from "@/utils/message";
import { statusTagType } from "@plugins/edu/web/src/views/daily/schemas";
import DailyReports from "@plugins/edu/web/src/views/daily/reports/index.vue";
import { listIncidents, type SafetyIncident } from "@plugins/edu/web/src/api/eduSafetyIncident";
import { hasPerms } from "@/utils/auth";

defineOptions({ name: "DailyDashboard" });

const router = useRouter();
const loading = ref(false);
const reportSection = ref<HTMLElement>();
const openIncidents = ref<SafetyIncident[]>([]);
const data = ref<Record<string, any>>({
  metrics: [],
  pendingLeaves: [],
  pendingAffairs: [],
  recentInspections: [],
  notices: []
});

const metricIcons: Record<string, string> = {
  attendance: "ri:user-follow-line",
  leave: "ri:calendar-event-line",
  dorm: "ri:hotel-bed-line",
  affair: "ri:task-line",
  notice: "ri:notification-3-line"
};

const quickLinks = [
  {
    title: "本班学生",
    desc: "查看所带班级学生档案",
    icon: "ri:user-search-line",
    path: "/students/list"
  },
  {
    title: "请假审批",
    desc: "处理待审批申请",
    icon: "ri:file-list-3-line",
    path: "/students/leave/applications"
  },
  {
    title: "发起查寝",
    desc: "学工登记，异常转后勤处置",
    icon: "ri:hotel-bed-line",
    path: "/students/dormitory/checks"
  },
  {
    title: "发布通知",
    desc: "站内通知与公告",
    icon: "ri:send-plane-line",
    path: "/system/notice/index"
  },
  {
    title: "班务日志",
    desc: "访谈、家访、班会留痕",
    icon: "ri:book-read-line",
    path: "/students/tasks"
  },
  {
    title: "安全事件",
    desc: "打架等事件登记与处置",
    icon: "ri:alarm-warning-line",
    path: "/students/safety-incidents"
  }
];

async function loadData() {
  loading.value = true;
  try {
    const result = await getDailyDashboard();
    if (!result.success || !result.data)
      throw new Error(result.message || "日常工作台数据加载失败");
    data.value = result.data;
    openIncidents.value = hasPerms("safety_incident:list")
      ? (await listIncidents({ open_only: true, page: 1, page_size: 20 })).data
          .items
      : [];
  } catch (error) {
    message(error instanceof Error ? error.message : "日常工作台数据加载失败", {
      type: "error"
    });
  } finally {
    loading.value = false;
  }
}

function scrollToReports() {
  reportSection.value?.scrollIntoView({ behavior: "smooth", block: "start" });
}

onMounted(loadData);
</script>

<template>
  <div v-loading="loading" class="daily-dashboard">
    <section class="hero-panel">
      <div>
        <div class="hero-label">学生工作台</div>
        <h1>日常事务工作台</h1>
        <p>聚合学生考勤、请假、查寝、通知、班务日志和安全事件。</p>
      </div>
      <el-button data-action="view" type="primary" plain @click="scrollToReports">
        查看数据报表
      </el-button>
    </section>

    <section class="metric-grid">
      <article
        v-for="item in data.metrics"
        :key="item.key"
        :class="['metric-card', `tone-${item.tone}`]"
      >
        <div class="metric-icon">
          <IconifyIconOnline :icon="metricIcons[item.key]" />
        </div>
        <div>
          <p>{{ item.title }}</p>
          <strong>{{ item.value }}</strong>
          <small>{{ item.hint }}</small>
        </div>
      </article>
    </section>

    <section class="panel quick-panel">
      <div class="panel-title">
        <div>
          <h2>快捷办理</h2>
          <p>常用业务一步直达</p>
        </div>
      </div>
      <div class="quick-grid">
        <button
          v-for="item in quickLinks"
          :key="item.path"
          type="button"
          class="quick-item"
          @click="router.push(item.path)"
        >
          <span><IconifyIconOnline :icon="item.icon" /></span>
          <div>
            <b>{{ item.title }}</b>
            <small>{{ item.desc }}</small>
          </div>
          <IconifyIconOnline icon="ri:arrow-right-s-line" />
        </button>
      </div>
    </section>

    <section class="content-grid">
      <el-card shadow="never">
        <template #header>
          <div class="card-header">
            <span>待处置安全事件</span>
            <el-button
              data-action="neutral"
              link
              type="primary"
              @click="router.push('/students/safety-incidents')"
            >
              全部事件
            </el-button>
          </div>
        </template>
        <el-table :data="openIncidents" max-height="310">
          <el-table-column prop="title" label="事件" min-width="180" />
          <el-table-column prop="class_name" label="班级" min-width="150" />
          <el-table-column label="学生" min-width="140">
            <template #default="{ row }">
              {{ row.student_names.join("、") }}
            </template>
          </el-table-column>
          <el-table-column prop="category" label="类型" width="100" />
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="statusTagType(row.status)" effect="plain">
                {{ row.status }}
              </el-tag>
            </template>
          </el-table-column>
        </el-table>
      </el-card>

      <el-card shadow="never">
        <template #header>
          <div class="card-header">
            <span>请假审批与查寝动态</span>
            <el-button data-action="primary" link type="primary" @click="loadData">刷新</el-button>
          </div>
        </template>
        <div class="timeline-list">
          <div
            v-for="item in data.pendingLeaves"
            :key="item.name"
            class="timeline-item"
          >
            <span class="dot warning" />
            <div>
              <b>{{ item.student_name }}提交{{ item.leave_type }}</b>
              <p>
                {{ item.class_name }} · {{ item.days }}天 ·
                {{ item.current_handler }}审批
              </p>
            </div>
            <el-tag type="warning" effect="plain">{{ item.status }}</el-tag>
          </div>
          <div
            v-for="item in data.recentInspections"
            :key="item.name"
            class="timeline-item"
          >
            <span
              :class="['dot', item.result === '正常' ? 'success' : 'danger']"
            />
            <div>
              <b
                >{{ item.building }} {{ item.room_no }} 查寝{{ item.result }}</b
              >
              <p>{{ item.date }} · {{ item.inspector }}</p>
            </div>
            <el-tag :type="statusTagType(item.result)" effect="plain">{{
              item.result
            }}</el-tag>
          </div>
        </div>
      </el-card>
    </section>

    <section ref="reportSection" class="report-section">
      <div class="section-heading">
        <div>
          <h2>管理数据报表</h2>
          <p>按统计周期、年级和行政班查看运行指标，并导出完整管理台账。</p>
        </div>
        <span>统计分析</span>
      </div>
      <DailyReports />
    </section>
  </div>
</template>

<style scoped>
.daily-dashboard {
  padding: 18px;
  background: var(--el-bg-color-page);
}

.hero-panel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 26px 30px;
  color: white;
  background: linear-gradient(120deg, #174f8b, #2477b9 58%, #21a0a0);
  border-radius: 14px;
  box-shadow: 0 12px 28px rgb(23 79 139 / 18%);
}

.hero-panel h1 {
  margin: 4px 0 6px;
  font-size: 26px;
}

.hero-panel p,
.hero-label {
  margin: 0;
  opacity: 0.86;
}

.hero-label {
  font-size: 13px;
  letter-spacing: 0.16em;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 14px;
  margin: 16px 0;
}

.metric-card {
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 20px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.metric-icon {
  display: grid;
  flex: 0 0 46px;
  place-items: center;
  height: 46px;
  font-size: 23px;
  color: #2468a8;
  background: #e9f3ff;
  border-radius: 12px;
}

.metric-card p,
.metric-card small {
  display: block;
  margin: 0;
  color: var(--el-text-color-secondary);
}

.metric-card strong {
  display: block;
  margin: 4px 0;
  font-size: 25px;
}

.tone-orange .metric-icon {
  color: #b56a0a;
  background: #fff3df;
}

.tone-violet .metric-icon {
  color: #7048b7;
  background: #f2edff;
}

.tone-red .metric-icon {
  color: #c53b45;
  background: #ffebed;
}

.tone-green .metric-icon {
  color: #198768;
  background: #e4f7f0;
}

.panel {
  padding: 20px;
  margin-bottom: 16px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 12px;
}

.panel-title h2,
.panel-title p {
  margin: 0;
}

.panel-title p {
  margin-top: 4px;
  color: var(--el-text-color-secondary);
}

.quick-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin-top: 16px;
}

.quick-item {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 14px;
  text-align: left;
  cursor: pointer;
  background: var(--el-fill-color-light);
  border: 1px solid transparent;
  border-radius: 10px;
}

.quick-item:hover {
  border-color: var(--el-color-primary-light-5);
}

.quick-item > span {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  font-size: 20px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 9px;
}

.quick-item div {
  flex: 1;
}

.quick-item small {
  display: block;
  margin-top: 3px;
  color: var(--el-text-color-secondary);
}

.content-grid {
  display: grid;
  grid-template-columns: 1.15fr 0.85fr;
  gap: 16px;
}

.report-section {
  padding-top: 18px;
  scroll-margin-top: 16px;
}

.section-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20px 22px 2px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-bottom: 0;
  border-radius: 12px 12px 0 0;
}

.section-heading h2,
.section-heading p {
  margin: 0;
}

.section-heading p {
  margin-top: 5px;
  color: var(--el-text-color-secondary);
}

.section-heading > span {
  padding: 5px 10px;
  font-size: 12px;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 999px;
}

.report-section :deep(.daily-page) {
  padding-top: 14px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-top: 0;
  border-radius: 0 0 12px 12px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
}

.timeline-item {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 12px 2px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.timeline-item:last-child {
  border-bottom: 0;
}

.timeline-item > div {
  flex: 1;
}

.timeline-item p {
  margin: 3px 0 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
}

.dot.warning {
  background: var(--el-color-warning);
}

.dot.success {
  background: var(--el-color-success);
}

.dot.danger {
  background: var(--el-color-danger);
}

@media (width <= 1100px) {
  .metric-grid,
  .quick-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .content-grid {
    grid-template-columns: 1fr;
  }
}

@media (width <= 640px) {
  .daily-dashboard {
    padding: 10px;
  }

  .hero-panel {
    gap: 16px;
    align-items: flex-start;
    padding: 20px;
  }

  .section-heading {
    align-items: flex-start;
  }

  .metric-grid,
  .quick-grid {
    grid-template-columns: 1fr;
  }
}
</style>
