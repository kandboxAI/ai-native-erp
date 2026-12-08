<script setup lang="ts">
import { formatQuantity } from "@/utils/quantity";
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import { toUploadFiles, uploadSelectedFiles } from "@/api/systemFile";
import {
  addExitAssetCheckLine,
  getExitAssetCheck,
  inspectExitAssetCheck,
  listExitAssetChecks,
  type ExitAssetCheck,
  type ExitAssetCheckLine
} from "@plugins/edu/web/src/api/eduExitAssetCheck";

defineOptions({ name: "StudentExitAssetChecks" });

const loading = ref(false);
const saving = ref(false);
const rows = ref<ExitAssetCheck[]>([]);
const total = ref(0);
const drawerVisible = ref(false);
const manualVisible = ref(false);
const current = ref<ExitAssetCheck | null>(null);
const uploadFiles = ref<any[]>([]);
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  status_code: ""
});
const form = reactive({ inspection_note: "" });
const manual = reactive({
  category_code: "other",
  item_name_snapshot: "",
  item_no_snapshot: "",
  specification_snapshot: "",
  quantity: 1,
  unit_name_snapshot: "件",
  note: ""
});

const canInspect = computed(() => hasPerms("student:exit:asset_check:inspect"));
const editable = computed(
  () =>
    canInspect.value &&
    ["pending_inspection", "rectification_required"].includes(
      current.value?.status_code || ""
    )
);
const statusLabels: Record<string, string> = {
  pending_homeroom: "待班主任审批",
  pending_inspection: "待宿管/后勤复查",
  rectification_required: "待整改复查",
  cleared: "已核查通过",
  homeroom_rejected: "班主任已驳回",
  cancelled: "已取消"
};
const resultLabels: Record<string, string> = {
  pending: "待核查",
  returned: "已归还",
  normal: "正常",
  damaged: "损坏（记录）",
  missing: "缺失",
  waived: "豁免"
};

function resultOptions(value: unknown) {
  const line = value as ExitAssetCheckLine;
  if (line.source_code === "dorm_shared") {
    return ["normal", "damaged", "waived"];
  }
  if (line.source_code === "inventory_lend") {
    return ["returned", "missing", "waived"];
  }
  return ["returned", "normal", "damaged", "missing", "waived"];
}

function onResultChange(value: unknown) {
  const line = value as ExitAssetCheckLine;
  if (line.result_code === "missing") line.is_blocking = true;
  else if (line.result_code === "damaged") {
    line.is_blocking = line.source_code !== "dorm_shared";
  } else line.is_blocking = false;
}

function statusType(code: string) {
  if (code === "cleared") return "success";
  if (code === "rectification_required") return "warning";
  if (["homeroom_rejected", "cancelled"].includes(code)) return "info";
  return "primary";
}

async function load() {
  loading.value = true;
  try {
    const response = await listExitAssetChecks({
      ...query,
      keyword: query.keyword || undefined,
      status_code: query.status_code || undefined
    });
    rows.value = response.data.items;
    total.value = response.data.total;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "离校资产核查加载失败"));
  } finally {
    loading.value = false;
  }
}

async function openDetail(id: string) {
  try {
    current.value = (await getExitAssetCheck(id)).data;
    form.inspection_note = current.value.inspection_note || "";
    uploadFiles.value = toUploadFiles(current.value.photos);
    drawerVisible.value = true;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "核查单加载失败"));
  }
}

function openManual() {
  Object.assign(manual, {
    category_code: "other",
    item_name_snapshot: "",
    item_no_snapshot: "",
    specification_snapshot: "",
    quantity: 1,
    unit_name_snapshot: "件",
    note: ""
  });
  manualVisible.value = true;
}

async function saveManual() {
  if (!current.value || !manual.item_name_snapshot.trim()) {
    return ElMessage.warning("请填写核查项目名称");
  }
  saving.value = true;
  try {
    current.value = (
      await addExitAssetCheckLine(current.value.id, {
        ...manual,
        source_code: "manual",
        source_id: null,
        item_name_snapshot: manual.item_name_snapshot.trim(),
        item_no_snapshot: manual.item_no_snapshot.trim() || null,
        specification_snapshot: manual.specification_snapshot.trim() || null,
        result_code: "pending",
        is_blocking: false,
        note: manual.note.trim() || null
      })
    ).data;
    manualVisible.value = false;
    ElMessage.success("核查项目已补充");
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "新增核查项目失败"));
  } finally {
    saving.value = false;
  }
}

function linePayload(line: ExitAssetCheckLine) {
  return {
    id: line.id,
    source_code: line.source_code,
    source_id: line.source_id,
    category_code: line.category_code,
    item_no_snapshot: line.item_no_snapshot,
    item_name_snapshot: line.item_name_snapshot,
    specification_snapshot: line.specification_snapshot,
    quantity: line.quantity,
    unit_name_snapshot: line.unit_name_snapshot,
    result_code: line.result_code,
    is_blocking: line.is_blocking,
    note: line.note
  };
}

async function submitInspection(rectification: boolean) {
  if (!current.value) return;
  const pending = current.value.lines.some(
    line => line.result_code === "pending"
  );
  if (!rectification && pending) {
    return ElMessage.warning("请先完成全部项目核查");
  }
  const recordedIssue = current.value.lines.some(
    line =>
      ["damaged", "missing"].includes(line.result_code) && !line.is_blocking
  );
  saving.value = true;
  try {
    current.value = (
      await inspectExitAssetCheck(current.value.id, {
        expected_version: current.value.version_no,
        result_code: rectification
          ? "rectification_required"
          : recordedIssue
            ? "passed_with_record"
            : "passed",
        inspection_note: form.inspection_note.trim() || null,
        lines: current.value.lines.map(linePayload),
        photo_ids: await uploadSelectedFiles(
          uploadFiles.value,
          "student_exit_asset_check_photo"
        )
      })
    ).data;
    uploadFiles.value = toUploadFiles(current.value.photos);
    ElMessage.success(
      rectification ? "已记录整改要求" : "核查已通过并完成退宿"
    );
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "核查提交失败"));
  } finally {
    saving.value = false;
  }
}

onMounted(load);
function searchList() {
  query.page = 1;
  return load();
}

function resetList() {
  Object.assign(query, { keyword: "", status_code: "" });
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <main class="page list-page list-presentation-container">
    <section class="list-section">
      <ReListHeading data-list-key="index-0">
        <template #title>离校资产核查</template>
      </ReListHeading>
      <section class="list-query-panel">
        <div class="toolbar list-filters">
          <el-input
            v-model="query.keyword"
            clearable
            placeholder="请输入学生姓名、学号或班级"
            @keyup.enter="searchList"
          />
          <el-select v-model="query.status_code" clearable placeholder="请选择核查状态">
            <el-option
              v-for="(label, value) in statusLabels"
              :key="value"
              :label="label"
              :value="value"
            />
          </el-select>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div>
        </div>
        <ReListTable
          :list-heading="false"
          list-key="index-0"
          :list-refresh="load"
          v-loading="loading"
          :data="rows"
          row-key="id"
          border
        >
          <el-table-column prop="student_no" label="学号" min-width="140" />
          <el-table-column prop="student_name" label="学生" min-width="110" />
          <el-table-column
            prop="class_name_snapshot"
            label="班级"
            min-width="150"
          />
          <el-table-column prop="dorm_room_snapshot" label="宿舍" min-width="150">
            <template #default="{ row }">{{
              row.dorm_room_snapshot || "未住宿"
            }}</template>
          </el-table-column>
          <el-table-column prop="lines" label="核查项目" width="100">
            <template #default="{ row }">{{ row.lines.length }} 项</template>
          </el-table-column>
          <el-table-column prop="status_code" label="状态" min-width="150">
            <template #default="{ row }">
              <el-tag :type="statusType(row.status_code)">
                {{ statusLabels[row.status_code] || row.status_code }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="100" fixed="right">
            <template #default="{ row }">
              <el-button data-action="primary" link type="primary" @click="openDetail(row.id)">
                {{
                  ["pending_inspection", "rectification_required"].includes(
                    row.status_code,
                  ) && canInspect
                    ? "办理"
                    : "查看"
                }}
              </el-button>
            </template>
          </el-table-column>

          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              @change="load"
          /></template>
        </ReListTable>
      </section>
    </section>

    <el-drawer v-model="drawerVisible" title="离校资产核查" size="82%">
      <template v-if="current">
        <el-descriptions :column="3" border>
          <el-descriptions-item label="学生">{{
            current.student_name
          }}</el-descriptions-item>
          <el-descriptions-item label="学号">{{
            current.student_no
          }}</el-descriptions-item>
          <el-descriptions-item label="班级">{{
            current.class_name_snapshot || "-"
          }}</el-descriptions-item>
          <el-descriptions-item label="宿舍">{{
            current.dorm_room_snapshot || "未住宿"
          }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{
            statusLabels[current.status_code]
          }}</el-descriptions-item>
          <el-descriptions-item label="核查结果">{{
            current.result_code || "-"
          }}</el-descriptions-item>
        </el-descriptions>
        <div class="section-title">
          <strong>核查清单</strong>
          <el-button data-action="primary" v-if="editable" link type="primary" @click="openManual"
            >补充项目</el-button
          >
        </div>
        <ReListTable
          list-key="index-1"
          :list-controls="false"
          :data="current.lines"
          row-key="id"
          border
        >
          <el-table-column
            prop="item_name_snapshot"
            label="项目"
            min-width="150"
          />
          <el-table-column prop="source_code" label="来源" width="120">
            <template #default="{ row }">
              {{
                row.source_code === "inventory_lend"
                  ? "库存借用"
                  : row.source_code === "dorm_shared"
                    ? "宿舍共享"
                    : row.source_code === "manual"
                      ? "人工补充"
                      : "标准清单"
              }}
            </template>
          </el-table-column>
          <el-table-column prop="quantity" label="数量" width="100">
            <template #default="{ row }"
              >{{ formatQuantity(row.quantity) }} {{ row.unit_name_snapshot }}</template
            >
          </el-table-column>
          <el-table-column prop="result_code" label="核查结果" width="170">
            <template #default="{ row }">
              <el-select
                v-if="editable"
                v-model="row.result_code"
                @change="onResultChange(row)"
              >
                <el-option
                  v-for="code in resultOptions(row)"
                  :key="code"
                  :label="resultLabels[code]"
                  :value="code"
                />
              </el-select>
              <span v-else>{{
                resultLabels[row.result_code] || row.result_code
              }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="is_blocking" label="阻断离校" width="110">
            <template #default="{ row }">
              <el-switch v-if="editable" v-model="row.is_blocking" />
              <el-tag v-else :type="row.is_blocking ? 'danger' : 'success'">
                {{ row.is_blocking ? "是" : "否" }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="note" label="记录说明" min-width="220">
            <template #default="{ row }">
              <el-input
                v-if="editable"
                v-model="row.note"
                placeholder="损坏情况、归还说明等"
              />
              <span v-else>{{ row.note || "-" }}</span>
            </template>
          </el-table-column>
        </ReListTable>
        <div class="section-title"><strong>现场照片与复查意见</strong></div>
        <el-upload
          v-model:file-list="uploadFiles"
          action="#"
          list-type="picture-card"
          :auto-upload="false"
          :disabled="!editable"
          multiple
          :limit="6"
          accept="image/jpeg,image/png,image/webp,image/jpg"
        >
          <span>拍照/上传</span>
        </el-upload>
        <el-input
          v-model="form.inspection_note"
          :disabled="!editable"
          type="textarea"
          :rows="3"
          maxlength="2000"
          placeholder="填写复查结论或整改要求"
          class="note"
        />
      </template>
      <template #footer>
        <el-space v-if="editable">
          <el-button
            data-action="warning"
            :loading="saving"
            type="warning"
            @click="submitInspection(true)"
            >要求整改</el-button
          >
          <el-button
            data-action="success"
            :loading="saving"
            type="primary"
            @click="submitInspection(false)"
            >核查通过并退宿</el-button
          >
        </el-space>
      </template>
    </el-drawer>

    <el-dialog v-model="manualVisible" title="补充核查项目" width="560px">
      <el-form label-width="100px">
        <el-form-item label="项目名称" required
          ><el-input v-model="manual.item_name_snapshot"
        /></el-form-item>
        <el-form-item label="项目编号"
          ><el-input v-model="manual.item_no_snapshot"
        /></el-form-item>
        <el-form-item label="规格"
          ><el-input v-model="manual.specification_snapshot"
        /></el-form-item>
        <el-form-item label="数量/单位">
          <el-input-number v-model="manual.quantity" :min="0.01" />
          <el-input v-model="manual.unit_name_snapshot" class="unit" />
        </el-form-item>
        <el-form-item label="备注"
          ><el-input v-model="manual.note" type="textarea"
        /></el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="manualVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="saveManual"
          >保存</el-button
        >
      </template>
    </el-dialog>
  </main>
  </ReListPresentation>
</template>

<style scoped>
.page {
  padding: 20px;
}

.hero {
  padding: 24px;
  margin-bottom: 16px;
  color: white;
  background: linear-gradient(120deg, #235f91, #25877c);
  border-radius: 14px;
}

.hero p,
.hero h1 {
  margin: 0 0 8px;
}

.toolbar {
  display: flex;
  gap: 12px;
  margin-bottom: 16px;
}

.toolbar .el-input {
  width: 280px;
}

.toolbar .el-select {
  width: 190px;
}

.el-pagination {
  justify-content: flex-end;
  margin-top: 16px;
}

.section-title {
  display: flex;
  justify-content: space-between;
  margin: 20px 0 10px;
}

.note {
  margin-top: 16px;
}

.unit {
  width: 100px;
  margin-left: 10px;
}
</style>
