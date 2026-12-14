<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import type { UploadFile, UploadInstance } from "element-plus";
import dayjs from "dayjs";
import ListPagination from "@/components/ListPagination/index.vue";
import ActionButton from "@/components/ActionButton/index.vue";
import { getHttpErrorMessage, http } from "@/utils/http";
import { message } from "@/utils/message";
import { readRegistrationExcel } from "./compareExcel";

const visible = defineModel<boolean>({ required: true });

type Group = "system" | "excel" | "review";
type Difference = {
  side_key: "system" | "excel";
  result_key: "missing" | "review";
  full_name: string;
  student_no: string | null;
  registration_no: string | null;
  class_name: string | null;
  excel_row_no: number | null;
  reason: string | null;
};
type Result = {
  file_name: string;
  compared_at: string;
  operator_name: string | null;
  system_count: number;
  excel_count: number;
  matched_count: number;
  differences: Difference[];
};

const url = "/api/education/registration-comparison";
const orgId = ref("");
const organizations = ref<{ value: string; label: string }[]>([]);
const uploadRef = ref<UploadInstance>();
const file = ref<File>();
const result = ref<Result | null>(null);
const loading = ref(false);
const loadingOrganizations = ref(false);
const loadedLatest = ref(false);
const comparing = ref(false);
const busy = computed(() => loading.value || loadingOrganizations.value || comparing.value);
const group = ref<Group>("system");
const groups = {
  system: { label: "仅在校内学生信息中", hint: "请按校内班级查找学生，确认国家学籍信息中是否有对应记录。", empty: "没有仅在校内学生信息中的记录" },
  excel: { label: "仅在国家学籍信息中", hint: "请按原表行号核对学生，确认其是否已在校内建档、仍在校且归属当前学校或校区。", empty: "没有仅在国家学籍信息中的记录" },
  review: { label: "需要人工核对", hint: "请按下方原因检查姓名或身份证号，两边都有疑点时会各显示一条。", empty: "没有需要人工核对的记录" }
};
const page = ref(1);
const size = ref(20);
const buckets = computed(() => {
  const records: Record<Group, Difference[]> = { system: [], excel: [], review: [] };
  for (const row of result.value?.differences ?? []) {
    records[row.result_key === "review" ? "review" : row.side_key].push(row);
  }
  return records;
});
const rows = computed(() => buckets.value[group.value].slice((page.value - 1) * size.value, page.value * size.value));

function selectFile(upload: UploadFile) {
  file.value = upload.raw;
  uploadRef.value?.clearFiles();
}

watch([group, size, result], () => { page.value = 1; });
watch(orgId, () => {
  file.value = undefined;
  result.value = null;
  loadedLatest.value = false;
});

function showResult(data: Result | null) {
  result.value = data;
  group.value = (["system", "excel", "review"] as const).find(key => buckets.value[key].length) ?? "system";
}

async function loadLatest() {
  if (!orgId.value || busy.value) return;
  loading.value = true;
  try {
    const { data } = await http.request<{ data: Result | null }>("get", `${url}/${orgId.value}`);
    showResult(data);
    loadedLatest.value = true;
  } catch (error) {
    message(getHttpErrorMessage(error, "上次结果载入失败，请重试"), { type: "error" });
  } finally {
    loading.value = false;
  }
}

onMounted(async () => {
  loadingOrganizations.value = true;
  try {
    const { data } = await http.request<{ data: typeof organizations.value }>("get", `${url}/organizations`);
    organizations.value = data;
    if (data.length === 1) orgId.value = data[0].value;
  } catch (error) {
    message(getHttpErrorMessage(error, "学校或校区加载失败"), { type: "error" });
  } finally {
    loadingOrganizations.value = false;
  }
});

async function runComparison() {
  const selected = file.value;
  if (!orgId.value || !selected || busy.value) return;
  comparing.value = true;
  try {
    const rows = await readRegistrationExcel(selected);
    const { data } = await http.request<{ data: Result }>("post", url, {
      data: { org_id: orgId.value, file_name: selected.name, rows },
      timeout: 60000
    });
    showResult(data);
    file.value = undefined;
    message("对比完成，结果已保存", { type: "success" });
  } catch (error) {
    message(getHttpErrorMessage(error, error instanceof Error ? error.message : "学籍对比失败"), { type: "error" });
  } finally {
    comparing.value = false;
  }
}
</script>

<template>
  <el-dialog
    v-model="visible"
    title="学籍对比"
    width="min(1080px, calc(100vw - 32px))"
    :close-on-click-modal="false"
    :close-on-press-escape="!busy"
    :show-close="!busy"
  >
    <el-form class="erp-query-form" inline @submit.prevent="loadLatest">
      <el-form-item label="学校或校区">
        <el-select v-model="orgId" :loading="loadingOrganizations" :disabled="busy" class="w-56" placeholder="请选择">
          <el-option v-for="org in organizations" :key="org.value" :label="org.label" :value="org.value" />
        </el-select>
      </el-form-item>
      <el-form-item>
        <el-button type="primary" native-type="submit" :loading="loading" :disabled="!orgId || busy">
          载入上次结果
        </el-button>
      </el-form-item>
    </el-form>

    <div class="space-y-5">
      <el-upload
        ref="uploadRef"
        drag
        accept=".xls,.xlsx"
        :disabled="!orgId || busy"
        :auto-upload="false"
        :show-file-list="false"
        :on-change="selectFile"
      >
        <div>{{ file ? file.name : "拖入国家学籍信息文件，或点击选择" }}</div>
        <template #tip>
          <p class="el-upload__tip">
            请上传所选学校或校区的完整国家学籍信息（Excel 格式，支持 .xls、.xlsx）。姓名和身份证号都一致才算匹配，身份证号列请用文本格式。
            每个学校或校区保留最近一次成功结果。
          </p>
        </template>
      </el-upload>

      <el-alert v-if="loadedLatest && !result" title="该学校或校区还没有保存过对比结果。请先上传国家学籍信息并开始对比。" :closable="false" show-icon />

      <section v-if="result" class="erp-list-panel">
        <div class="px-4 pt-4">
          <p class="break-all">国家学籍信息文件：{{ result.file_name }}</p>
          <p class="mt-1 text-sm text-(--el-text-color-secondary)">
            {{ dayjs(result.compared_at).format("YYYY-MM-DD HH:mm") }}
            <template v-if="result.operator_name"> · {{ result.operator_name }}</template>
            · 校内学生信息 {{ result.system_count }} 人 · 国家学籍信息 {{ result.excel_count }} 条 · 成功匹配 {{ result.matched_count }} 人
          </p>
          <el-tabs v-model="group">
            <el-tab-pane v-for="(item, key) in groups" :key="key" :name="key" :label="`${item.label}（${buckets[key].length}${key === 'review' ? '条' : '人'}）`" />
          </el-tabs>
          <p v-if="buckets[group].length" class="mb-3 text-sm text-(--el-text-color-secondary)">{{ groups[group].hint }}</p>
          <p v-else-if="!result.differences.length" class="mb-3 text-sm">国家学籍信息与校内学生信息中的学生均已匹配。</p>
        </div>
        <el-table :data="rows" :empty-text="groups[group].empty" stripe>
          <el-table-column v-if="group === 'review'" label="来源" width="130">
            <template #default="{ row }">{{ row.side_key === "system" ? "校内学生信息" : "国家学籍信息" }}</template>
          </el-table-column>
          <el-table-column label="姓名" min-width="105">
            <template #default="{ row }">{{ row.full_name || "未填写" }}</template>
          </el-table-column>
          <el-table-column :label="group === 'system' ? '校内班级' : group === 'excel' ? '学籍登记班级' : '班级'" min-width="140" show-overflow-tooltip>
            <template #default="{ row }">{{ row.class_name || (row.side_key === "system" ? "未分班" : "未填写") }}</template>
          </el-table-column>
          <el-table-column prop="student_no" label="学号" min-width="110" />
          <el-table-column prop="registration_no" label="全国学籍号" min-width="155" />
          <el-table-column v-if="group !== 'system'" prop="excel_row_no" label="Excel 行号" width="100" />
          <el-table-column v-if="group === 'review'" label="需要核对什么" min-width="205">
            <template #default="{ row }">{{ row.reason?.replace(/^系统/, "校内") }}</template>
          </el-table-column>
        </el-table>
        <ListPagination v-if="buckets[group].length" v-model:current-page="page" v-model:page-size="size" :total="buckets[group].length" />
      </section>
    </div>
    <template #footer>
      <div class="erp-form-actions">
        <div class="erp-form-actions__primary">
          <el-button :disabled="busy" @click="visible = false">关闭</el-button>
          <ActionButton intent="import" :disabled="!orgId || !file || busy" :loading="comparing" @click="runComparison">
            开始对比
          </ActionButton>
        </div>
      </div>
    </template>
  </el-dialog>
</template>
