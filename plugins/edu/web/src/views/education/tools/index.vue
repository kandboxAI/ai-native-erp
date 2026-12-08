<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { message } from "@/utils/message";
import {
  generateSchedule,
  getAttendanceStudents,
  getEduList,
  getEduOptions,
  markAttendance,
  saveAssessmentResults
} from "@plugins/edu/web/src/api/education";

defineOptions({ name: "EduTools" });

const route = useRoute();
const tool = computed(() => String(route.meta.tool || ""));
const options = ref<Record<string, any[]>>({});
const loading = ref(false);

const attendanceForm = reactive({
  student_group: "",
  date: "",
  course_schedule: ""
});
const attendanceRows = ref<any[]>([]);

const scheduleForm = reactive({
  student_group: "",
  program: "",
  course: "",
  instructor: "",
  room: "",
  from_time: "",
  to_time: "",
  dates: [] as string[]
});

const resultForm = reactive({
  assessment_plan: ""
});
const resultRows = ref<
  { student: string; student_name: string; total_score: number }[]
>([]);

const reportForm = reactive({
  student: "",
  program: ""
});
const transcript = ref<any[]>([]);

async function loadOptions() {
  options.value = (await getEduOptions()).data;
}

async function loadAttendance() {
  loading.value = true;
  try {
    attendanceRows.value = (await getAttendanceStudents(attendanceForm)).data;
  } finally {
    loading.value = false;
  }
}

async function submitAttendance() {
  await markAttendance({ ...attendanceForm, rows: attendanceRows.value });
  message(`已保存 ${attendanceRows.value.length} 条考勤`, { type: "success" });
}

async function submitSchedule() {
  const { data } = await generateSchedule(scheduleForm);
  message(`已生成 ${data.length} 节课`, { type: "success" });
}

async function submitResults() {
  await saveAssessmentResults({
    assessment_plan: resultForm.assessment_plan,
    rows: resultRows.value
  });
  message("成绩已录入", { type: "success" });
}

async function loadTranscript() {
  const { data } = await getEduList({
    entity: "assessmentResult",
    page: 1,
    pageSize: 50,
    student: reportForm.student
  });
  transcript.value = data.list;
}

watch(tool, async name => {
  if (name === "attendance") await loadAttendance();
  if (name === "report") await loadTranscript();
});

onMounted(async () => {
  await loadOptions();
  if (tool.value === "attendance") await loadAttendance();
  if (tool.value === "report") await loadTranscript();
});
function searchList3() {
  return loadTranscript();
}

function resetList3() {
  reportForm.student = "";
  reportForm.program = "";
  transcript.value = [];
}
</script>

<template>
  <ReListPresentation>
    <ReListHeading />
  <el-card class="list-page" shadow="never">
    <template v-if="tool === 'attendance'">
      <section class="list-query-panel">
        <el-form :inline="true" class="mb-3 list-filters" data-list-context="attendance-editor">
          <el-form-item label="班级">
            <el-select v-model="attendanceForm.student_group" class="w-45!">
              <el-option
                v-for="opt in options.studentGroup"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="日期">
            <el-date-picker
              v-model="attendanceForm.date"
              value-format="YYYY-MM-DD"
            />
          </el-form-item>
          <el-form-item>
            <el-button data-action="primary" type="primary" @click="loadAttendance">拉取名单</el-button>
            <el-button data-action="primary" type="success" @click="submitAttendance"
              >提交考勤</el-button
            >
          </el-form-item>
        </el-form>
        <ReListTable
          list-compact
          list-key="index-0"
          list-local
          :list-refresh="loadAttendance"
          v-loading="loading"
          :data="attendanceRows"
        >
          <el-table-column prop="student" label="学号" />
          <el-table-column prop="student_name" label="姓名" />
          <el-table-column label="状态">
            <template #default="{ row }">
              <el-radio-group v-model="row.status">
                <el-radio value="出勤">出勤</el-radio>
                <el-radio value="缺勤">缺勤</el-radio>
                <el-radio value="请假">请假</el-radio>
              </el-radio-group>
            </template>
          </el-table-column>
        </ReListTable>
      </section>
    </template>

    <template v-else-if="tool === 'schedule'">
      <el-form label-width="100px" class="max-w-130">
        <el-form-item label="班级">
          <el-select v-model="scheduleForm.student_group">
            <el-option
              v-for="opt in options.studentGroup"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="课程">
          <el-select v-model="scheduleForm.course" filterable>
            <el-option
              v-for="opt in options.course"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="教师">
          <el-select v-model="scheduleForm.instructor">
            <el-option
              v-for="opt in options.instructor"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="教室">
          <el-select v-model="scheduleForm.room">
            <el-option
              v-for="opt in options.room"
              :key="opt.value"
              :label="opt.label"
              :value="opt.value"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="开始">
          <el-time-picker
            v-model="scheduleForm.from_time"
            value-format="HH:mm:ss"
          />
        </el-form-item>
        <el-form-item label="结束">
          <el-time-picker
            v-model="scheduleForm.to_time"
            value-format="HH:mm:ss"
          />
        </el-form-item>
        <el-form-item>
          <el-button data-action="primary" type="primary" @click="submitSchedule">生成课表</el-button>
        </el-form-item>
      </el-form>
    </template>

    <template v-else-if="tool === 'assessment'">
      <section class="list-query-panel">
        <el-form :inline="true" class="mb-3 list-filters" data-list-context="score-editor">
          <el-form-item label="考核计划">
            <el-select v-model="resultForm.assessment_plan" class="w-55!">
              <el-option
                v-for="opt in options.assessmentPlan"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item>
            <el-button data-action="primary" type="primary" @click="submitResults">保存成绩</el-button>
          </el-form-item>
        </el-form>
        <ReListTable list-key="index-2" :list-controls="false" :data="resultRows">
          <el-table-column prop="student_name" label="学生" />
          <el-table-column label="得分">
            <template #default="{ row }">
              <el-input-number v-model="row.total_score" :min="0" :max="100" />
            </template>
          </el-table-column>
        </ReListTable>
      </section>
    </template>

    <template v-else-if="tool === 'report'">
      <section class="list-query-panel">
        <el-form :inline="true" class="mb-3 list-filters">
          <el-form-item label="学生">
            <el-select
              v-model="reportForm.student"
              class="w-50!"
              @change="loadTranscript"
            >
              <el-option
                v-for="opt in options.student"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
          </el-form-item>
        <el-form-item><div class="list-query-actions">
          <el-button data-list-query="search" type="primary" @click="searchList3"
            >查询</el-button
          >
          <el-button data-list-query="reset" @click="resetList3">重置</el-button>
        </div></el-form-item>
</el-form>
        <ReListTable
          list-compact
          list-key="index-3"
          list-local
          :list-refresh="loadTranscript"
          :data="transcript"
        >
          <el-table-column prop="course" label="课程" />
          <el-table-column prop="assessment_group" label="考试" />
          <el-table-column prop="total_score" label="得分" />
          <el-table-column prop="grade" label="等级" />
        </ReListTable>
      </section>
    </template>
  </el-card>

  </ReListPresentation>
</template>
