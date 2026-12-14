<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import {
  enrollApplicants,
  getEduList,
  previewEnrollment,
  type EnrollmentPreviewRow
} from "@plugins/edu/web/src/api/education";

type Candidate = { id: string; full_name: string; application_no: string; cohort: number };
const props = defineProps<{ filters: Record<string, unknown> }>();
const emit = defineEmits<{ closed: []; enrolled: [] }>();
const batchLimit = 200;
const visible = ref(true);
const busy = ref(false);
const candidates = ref<Candidate[]>([]);
const selected = ref<string[]>([]);
const enrollmentDate = ref("");
const preview = ref<{ items: EnrollmentPreviewRow[]; preview_key: string | null }>();
const error = ref("");
const allSelected = computed(() => !!candidates.value.length && selected.value.length === candidates.value.length);

async function loadCandidates() {
  busy.value = true;
  error.value = "";
  try {
    const rows = new Map<string, Candidate>();
    let page = 1;
    while (true) {
      const { data } = await getEduList({
        ...props.filters, entity: "studentApplicant",
        enrollment_candidates_only: true, page, pageSize: 100
      });
      for (const row of data.list) rows.set(row.id, row);
      if (page * 100 >= data.total || !data.list.length) break;
      page += 1;
    }
    candidates.value = [...rows.values()];
    selected.value = [...rows.keys()];
  } catch (cause) {
    error.value = getHttpErrorMessage(cause, "加载待入学名单失败");
  } finally {
    busy.value = false;
  }
}

function selectAll(value: unknown) {
  selected.value = value ? candidates.value.map(row => row.id) : [];
}

function selectRow(id: string, checked: unknown) {
  selected.value = checked
    ? [...selected.value, id]
    : selected.value.filter(value => value !== id);
}

function request() {
  return { application_ids: selected.value, enrollment_date: enrollmentDate.value };
}

async function generatePreview() {
  busy.value = true;
  error.value = "";
  try {
    preview.value = (await previewEnrollment(request())).data;
  } catch (cause) {
    error.value = getHttpErrorMessage(cause, "生成分配预览失败");
  } finally {
    busy.value = false;
  }
}

async function confirmEnrollment() {
  const key = preview.value?.preview_key;
  if (!key || busy.value) return;
  busy.value = true;
  error.value = "";
  try {
    const { data } = await enrollApplicants({ ...request(), preview_key: key });
    message(`已办理 ${data.count} 人入学`, { type: "success" });
    emit("enrolled");
    visible.value = false;
  } catch (cause) {
    preview.value = undefined;
    error.value = getHttpErrorMessage(cause, "办理入学失败，请重新预览");
  } finally {
    busy.value = false;
  }
}

onMounted(loadCandidates);
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="preview ? '预览入学分配' : '批量入学'"
    width="min(850px, 94vw)"
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
    :show-close="!busy"
    append-to-body
    @closed="emit('closed')"
  >
    <div v-loading="busy">
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <template v-if="!preview">
        <el-form inline class="mt-3">
          <el-form-item label="入学日期" required>
            <el-date-picker v-model="enrollmentDate" value-format="YYYY-MM-DD" />
          </el-form-item>
        </el-form>
        <p class="mb-2">
          已选 {{ selected.length }} / {{ candidates.length }} 人
          <span v-if="selected.length > batchLimit">，每批最多 {{ batchLimit }} 人，请缩小本批名单。</span>
        </p>
        <el-table :data="candidates" row-key="id" max-height="420" empty-text="当前筛选范围内暂无可办理的申请">
          <el-table-column width="52">
            <template #header>
              <el-checkbox :model-value="allSelected" :indeterminate="!!selected.length && !allSelected" aria-label="全选申请人" @change="selectAll" />
            </template>
            <template #default="{ row }">
              <el-checkbox :model-value="selected.includes(row.id)" :aria-label="`选择${row.full_name}`" @change="value => selectRow(row.id, value)" />
            </template>
          </el-table-column>
          <el-table-column prop="full_name" label="姓名" />
          <el-table-column prop="application_no" label="申请编号" />
          <el-table-column prop="cohort" label="届" width="90" />
        </el-table>
      </template>
      <template v-else>
        <p class="mb-3">入学日期 {{ enrollmentDate }} · 共 {{ preview.items.length }} 人</p>
        <el-alert v-if="!preview.preview_key" title="请返回调整名单，或处理下方问题后重新预览。" type="warning" :closable="false" show-icon />
        <el-table :data="preview.items" row-key="application_id" max-height="420">
          <el-table-column prop="name" label="姓名" />
          <el-table-column prop="guardian_name" label="家长姓名" />
          <el-table-column prop="guardian_mobile" label="家长手机号" min-width="135" />
          <el-table-column prop="class_name" label="拟分配班级" />
          <el-table-column label="拟分配床位">
            <template #default="{ row }">
              {{ row.is_boarding ? (row.room_name ? `${row.room_name} · ${row.bed_no}` : "待分配") : "走读" }}
            </template>
          </el-table-column>
          <el-table-column label="预览结果" min-width="200">
            <template #default="{ row }">{{ row.problem || "可办理" }}</template>
          </el-table-column>
        </el-table>
      </template>
    </div>
    <template #footer>
      <el-button :disabled="busy" @click="visible = false">取消</el-button>
      <template v-if="preview">
        <el-button :disabled="busy" @click="preview = undefined">返回选人</el-button>
        <el-button type="primary" :loading="busy" :disabled="!preview.preview_key" @click="confirmEnrollment">确认入学</el-button>
      </template>
      <el-button
        v-else
        type="primary"
        :loading="busy"
        :disabled="!enrollmentDate || !selected.length || selected.length > batchLimit"
        @click="generatePreview"
      >预览分配</el-button>
    </template>
  </el-dialog>
</template>
