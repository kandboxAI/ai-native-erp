<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { getEduDashboard } from "@plugins/edu/web/src/api/education";

defineOptions({ name: "EduDashboard" });

const router = useRouter();
const loading = ref(true);
const data = ref<any>({
  stats: [],
  shortcuts: [],
  todaySchedule: [],
  applicants: []
});

onMounted(async () => {
  const res = await getEduDashboard();
  data.value = res.data;
  loading.value = false;
});
</script>

<template>
  <div v-loading="loading" class="edu-dashboard">
    <div class="mb-4">
      <h2 class="text-xl font-semibold">{{ data.school || "Education" }}</h2>
      <p class="text-(--el-text-color-secondary) mt-1">
        {{ data.academicYear }} · {{ data.academicTerm }}
      </p>
    </div>

    <el-row :gutter="16" class="mb-4">
      <el-col
        v-for="item in data.stats"
        :key="item.label"
        :xs="12"
        :sm="8"
        :lg="4"
      >
        <el-card
          shadow="hover"
          class="mb-4 cursor-pointer"
          @click="router.push(item.path)"
        >
          <div class="text-(--el-text-color-secondary) text-sm">
            {{ item.label }}
          </div>
          <div class="text-2xl font-semibold mt-2">{{ item.value }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="mb-4">
      <template #header>快捷入口</template>
      <div class="flex flex-wrap gap-3">
        <el-button
          data-action="view"
          v-for="item in data.shortcuts"
          :key="item.path"
          @click="router.push(item.path)"
        >
          {{ item.title }}
        </el-button>
      </div>
    </el-card>

    <el-row :gutter="16">
      <el-col :lg="14" :xs="24">
        <el-card shadow="never" class="mb-4">
          <template #header>
            <div class="flex justify-between">
              <span>本周一课表</span>
              <el-button
                data-action="neutral"
                link
                type="primary"
                @click="router.push('/education/calendar')"
              >
                课表日历
              </el-button>
            </div>
          </template>
          <el-table :data="data.todaySchedule" stripe>
            <el-table-column prop="from_time" label="时间" width="170">
              <template #default="{ row }"
                >{{ row.from_time }} - {{ row.to_time }}</template
              >
            </el-table-column>
            <el-table-column prop="course" label="课程" />
            <el-table-column prop="student_group" label="班级" />
            <el-table-column prop="room" label="教室" width="100" />
            <el-table-column prop="instructor_name" label="教师" width="100" />
          </el-table>
        </el-card>
      </el-col>
      <el-col :lg="10" :xs="24">
        <el-card shadow="never" class="mb-4">
          <template #header>最近报名</template>
          <el-table :data="data.applicants" stripe>
            <el-table-column prop="title" label="姓名" width="90" />
            <el-table-column prop="program" label="专业" />
            <el-table-column
              prop="admissions_teacher"
              label="招生老师"
              width="100"
            />
            <el-table-column prop="paid" label="缴费" width="90" />
          </el-table>
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>
