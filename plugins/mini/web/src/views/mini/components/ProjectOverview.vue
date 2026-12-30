<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import {
  useSampleApi,
  type ProjectProfile,
} from "@plugins/mini/web/src/api/mini";
import { reportHtml } from "./dailyReportContent";
import ProjectSchedule from "./ProjectSchedule.vue";

import type {
  ProjectTaskPage,
  ProjectTaskRow,
} from "@plugins/mini/web/src/api/mini";

const props = defineProps<{
  data: ProjectTaskPage;
  focusAnalysis?: boolean;
  project: ProjectTaskPage["projects"][number];
  statuses: Array<{ value: string; label: string; color: string }>;
}>();
defineEmits<{
  inspect: [status: string];
  detail: [task: ProjectTaskRow];
}>();
const { getProjectProfile } = useSampleApi();
const profile = ref<ProjectProfile>();
const failed = ref(false);
const retry = ref(0);
const analysis = ref<HTMLElement>();
watch([analysis, () => props.focusAnalysis], async ([card, focus]) => {
  if (!card || !focus) return;
  await nextTick();
  card.scrollIntoView({ block: "nearest" });
});
watch(
  [() => props.project, retry],
  async ([project], _, onCleanup) => {
    let active = true;
    onCleanup(() => {
      active = false;
    });
    failed.value = false;
    const result = await getProjectProfile(project.id).catch(() => null);
    if (!active) return;
    if (result?.code === 0) profile.value = result.data;
    else {
      profile.value = undefined;
      failed.value = true;
    }
  },
  { immediate: true },
);
const completion = computed(() => {
  return props.data.summary.progress_rate ?? 0;
});
const members = computed(() => {
  const names = new Map(
    props.data.assignees
      .filter((person) => person.org_id === props.project.org_id)
      .map((person) => [person.id, person.full_name]),
  );
  return (props.project.member_employee_ids ?? []).map((id) => ({
    id,
    name: names.get(id) || "人员已移除",
  }));
});
</script>

<template>
  <div class="overview">
    <section class="materials" v-loading="!profile && !failed">
      <div class="materials-body">
        <el-button v-if="failed" link type="danger" @click="retry++"
          >加载失败，点击重试</el-button
        >
        <div v-if="profile" class="profile">
          <div>
            <h3>项目基本信息</h3>
            <ProjectSchedule
              expanded
              :project="profile"
              :manager="
                members.find((person) => person.id === profile.manager_employee_id)
                  ?.name
              "
              :total="data.summary.total"
              :done="data.summary.done"
            />
          </div>
          <div class="brief">
            <h3>{{ profile.goal || !profile.description ? "项目目标" : "项目描述" }}</h3>
            <span v-if="!profile.goal && !profile.description" class="empty-goal">暂未填写项目目标</span>
            <p v-if="profile.goal">{{ profile.goal }}</p>
            <strong v-if="profile.goal && profile.description">项目描述</strong>
            <div
              v-if="profile.description"
              v-html="reportHtml(profile.description)"
            />
          </div>
          <div v-if="profile.can_analyze" ref="analysis" class="analysis">
            <slot name="analysis" />
          </div>
        </div>
      </div>
      <dl class="hours">
        <div>
          <dt>已完成 / 最末级任务</dt>
          <dd>{{ data.summary.done }} / {{ data.summary.total }}</dd>
        </div>
        <div>
          <dt>预计总工时</dt>
          <dd>{{ data.summary.estimated_hours }} <small>小时</small></dd>
        </div>
        <div>
          <dt>实际总工时</dt>
          <dd>{{ data.summary.actual_hours }} <small>小时</small></dd>
        </div>
      </dl>
    </section>
    <section>
      <h3>任务进度</h3>
      <div class="progress">
        <el-progress
          type="circle"
          :percentage="completion"
          :width="124"
          :stroke-width="10"
        >
          <strong>{{ data.summary.total ? completion + "%" : "—" }}</strong>
          <small title="按最末级任务等权计算">执行进度</small>
        </el-progress>
        <div class="distribution">
          <button
            v-for="status in statuses"
            :key="status.value"
            class="link-item"
            @click="$emit('inspect', status.value)"
          >
            <i :style="{ background: status.color }" />
            {{ status.label }}
            <b>{{
              data.summary.status_counts?.[status.value] ??
              (data.summary.status_counts ? 0 : "—")
            }}</b>
          </button>
        </div>
      </div>
    </section>
    <section>
      <h3>项目成员 · {{ members.length }}</h3>
      <div class="members">
        <el-tag v-for="member in members" :key="member.id" effect="plain" round>
          {{ member.name }}
        </el-tag>
        <span v-if="!members.length">暂未添加成员</span>
      </div>
    </section>
    <section class="recent">
      <h3>
        最近创建的任务
        <el-button link type="primary" @click="$emit('inspect', '')"
          >全部任务</el-button
        >
      </h3>
      <el-empty
        v-if="!data.items.length"
        description="还没有任务"
        :image-size="68"
      />
      <div v-for="task in data.items" :key="task.id" class="task">
        <button class="link-item" @click="$emit('detail', task)">
          {{ task.task_name }}
        </button>
        <span>{{ task.assignee_name || "未分配" }}</span>
        <span>{{
          statuses.find((item) => item.value === task.status_code)?.label ||
          task.status_code
        }}</span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.materials {
  display: grid;
  grid-column: 1 / -1;
  grid-template-columns: minmax(0, 1fr) 196px;
  gap: 20px 28px;
  align-items: start;
}
.materials-body {
  container-type: inline-size;
  min-width: 0;
}
.hours {
  display: grid;
  gap: 14px;
  margin: 0;
  padding-left: 20px;
  border-left: 1px solid var(--el-border-color-lighter);
}
.hours div {
  min-width: 0;
}
.hours dt {
  margin: 0;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  font-weight: 400;
}
.hours dd {
  margin: 4px 0 0;
  color: var(--el-text-color-primary);
  font-size: 20px;
  font-weight: 600;
  line-height: 28px;
}
.hours small {
  font-size: 13px;
  font-weight: 400;
}
.profile {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  align-items: start;
  gap: 20px 28px;
}
.profile > div {
  min-width: 0;
}
.empty-goal {
  color: var(--el-text-color-secondary);
}
.analysis {
  grid-column: 1 / -1;
}
@container (min-width: 940px) {
  .profile:has(.analysis) {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  .analysis {
    grid-column: auto;
  }
}
@container (max-width: 565px) {
  .profile {
    grid-template-columns: minmax(0, 1fr);
  }
}
.brief {
  max-height: 240px;
  overflow: auto;
}
.brief p,
.brief div {
  line-height: 1.7;
}
.brief p {
  margin-bottom: 12px;
  white-space: pre-wrap;
}
.overview {
  display: grid;
  grid-template-columns: minmax(0, 3fr) minmax(0, 2fr);
  gap: 18px;
}
section {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  padding: 20px;
  border-radius: 8px;
  overflow-wrap: anywhere;
}
h3,
.progress,
.distribution button,
.members {
  display: flex;
  align-items: center;
  gap: 10px;
}
h3 {
  justify-content: space-between;
  font-size: 16px;
  margin: 0 0 18px;
}
.progress {
  flex-wrap: wrap;
  gap: 28px;
  justify-content: center;
}
.progress strong {
  display: block;
  font-size: 24px;
  margin-bottom: 6px;
}
small,
.task span,
.members {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}
.distribution {
  flex: 1 1 150px;
}
.distribution button {
  width: 100%;
  padding: 7px 0;
}
.link-item {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--el-color-primary);
  font: inherit;
  font-weight: 600;
  text-align: left;
}
.link-item:hover {
  color: var(--el-color-primary-dark-2);
  text-decoration: underline;
}
i {
  width: 9px;
  height: 9px;
  border-radius: 50%;
}
b {
  margin-left: auto;
}
.members {
  flex-wrap: wrap;
}
.recent {
  grid-column: 1 / -1;
}
.task {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(72px, 22%) 64px;
  gap: 8px;
  padding: 14px 0;
  border-top: 1px solid var(--el-border-color-lighter);
}
@media (max-width: 760px) {
  .overview,
  .materials {
    grid-template-columns: minmax(0, 1fr);
  }
  .hours {
    padding-top: 12px;
    padding-left: 0;
    border-top: 1px solid var(--el-border-color-lighter);
    border-left: 0;
  }
}
</style>
