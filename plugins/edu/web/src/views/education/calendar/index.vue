<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { getEduList } from "@plugins/edu/web/src/api/education";

defineOptions({ name: "EduCalendar" });

const loading = ref(false);
const list = ref<any[]>([]);
const hours = ["08:00", "10:00", "14:00", "16:00"].map(value => ({ value }));
const days = computed(() => {
  const set = [...new Set(list.value.map(i => i.schedule_date))].sort();
  return set.length
    ? set
    : ["2026-09-07", "2026-09-08", "2026-09-09", "2026-09-10"];
});

function cell(day: string, hour: string) {
  return list.value.filter(
    item =>
      item.schedule_date === day && String(item.from_time).startsWith(hour)
  );
}

onMounted(async () => {
  loading.value = true;
  const { data } = await getEduList({
    entity: "courseSchedule",
    page: 1,
    pageSize: 100
  });
  list.value = data.list;
  loading.value = false;
});
</script>

<template>
  <el-card v-loading="loading" shadow="never">
    <template #header>课表日历（Desk Calendar）</template>
    <el-table :data="hours" border>
      <el-table-column label="时间" width="100">
        <template #default="{ row }">{{ row.value }}</template>
      </el-table-column>
      <el-table-column
        v-for="day in days"
        :key="day"
        :label="day"
        min-width="180"
      >
        <template #default="{ row }">
          <div
            v-for="item in cell(day, row.value)"
            :key="item.name"
            class="rounded px-2 py-1 mb-1 text-white text-sm"
            :style="{ background: item.class_schedule_color || '#409EFF' }"
          >
            <div>{{ item.course }}</div>
            <div>{{ item.student_group }} · {{ item.room }}</div>
            <div>{{ item.instructor_name }}</div>
          </div>
        </template>
      </el-table-column>
    </el-table>
  </el-card>
</template>
