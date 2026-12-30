<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { useSampleApi, type MemberProject } from "@plugins/mini/web/src/api/mini";
import { getHttpErrorMessage } from "@/utils/http";
import BusinessTable from "./BusinessTable.vue";
import { projectLocation } from "./projectNavigation";

const router = useRouter();
const { memberProjects } = useSampleApi();
const projects = ref<MemberProject[]>([]);
const loading = ref(false);
const error = ref("");
const mine = ref(false);
const visible = computed(() => projects.value.filter(p => !mine.value || p.is_manager));
const statuses: Record<string, string> = {
  active: "进行中", closed: "结项", abandoned: "放弃", voided: "废止",
};
const columns = [
  { label: "项目编号", prop: "project_no", minWidth: 130 },
  { label: "项目名称", slot: "project", minWidth: 190 },
  { label: "我的身份", slot: "identity", width: 110 },
  { label: "状态", slot: "status", width: 100 },
  { label: "计划结束", prop: "planned_end_date", minWidth: 120 },
  { label: "操作", slot: "actions", width: 210 },
];
async function load() {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const result = await memberProjects();
    if (result.code !== 0) throw new Error(result.message);
    projects.value = result.data;
  } catch (e) {
    projects.value = [];
    error.value = getHttpErrorMessage(e, "项目加载失败，请刷新重试");
  } finally {
    loading.value = false;
  }
}
onMounted(load);
</script>

<template>
  <ReListPresentation title="项目中心" page-key="mini.project" data-source="live">
    <section class="sample-page">
      <el-alert v-if="error" type="error" :title="error" :closable="false" />
      <BusinessTable title="项目中心" :data="visible" :loading="loading" :columns="columns"
        :organization-filter-visible="false" @refresh="load" @reset="mine = false">
        <template #leading>
          <el-form-item label="项目范围">
            <el-radio-group v-model="mine">
              <el-radio-button :value="false">我参与的</el-radio-button>
              <el-radio-button :value="true">我负责的</el-radio-button>
            </el-radio-group>
          </el-form-item>
        </template>
        <template #project="{ row }">
          <el-button link type="primary" @click="router.push(projectLocation(router, row.id, 'overview'))">
            {{ row.project_name }}
          </el-button>
        </template>
        <template #identity="{ row }">
          <el-tag :type="row.is_manager ? 'primary' : 'info'" effect="plain">{{ row.is_manager ? "负责人" : "成员" }}</el-tag>
        </template>
        <template #status="{ row }">{{ statuses[row.status_code] || row.status_code }}</template>
        <template #actions="{ row }">
          <el-button link type="primary" @click="router.push(projectLocation(router, row.id, 'list'))">任务列表</el-button>
          <el-button v-if="row.is_manager" link type="primary" @click="router.push(projectLocation(router, row.id, 'overview', { analysis: '1' }))">分析与周报</el-button>
        </template>
      </BusinessTable>
    </section>
  </ReListPresentation>
</template>
