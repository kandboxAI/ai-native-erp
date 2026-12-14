<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute } from "vue-router";
import dayjs from "dayjs";
import {
  ElMessage,
  type UploadRawFile,
  type UploadRequestOptions,
  type UploadUserFile,
} from "element-plus";
import { hasPerms } from "@/utils/auth";
import { getHttpErrorMessage } from "@/utils/http";
import {
  uploadFile,
  discardFile,
  type FileItem,
} from "@plugins/edu/web/src/api/eduFile";
import {
  resourceContext,
  resourceWorkspace,
  resourceLessonOptions,
  confirmLessonResources,
  saveLessonResources,
  adjustLessonResources,
  reportLessonFault,
  newResourceRequestKey,
  lessonFaultProgress,
  decideLessonFault,
  type LessonResources,
  type ResourceRequirement,
  type ResourceDevice,
  type LessonRef,
} from "@plugins/edu/web/src/api/eduLessonResources";
import LessonRequirementEditor from "../components/LessonRequirementEditor.vue";
import RepairProgressDrawer from "../usage/repair-progress.vue";

defineOptions({ name: "EduLessonResources" });
const route = useRoute();
const initialDay = String(route?.query.day || "");
const day = ref(
    /^\d{4}-\d{2}-\d{2}$/.test(initialDay)
      ? initialDay
      : dayjs().format("YYYY-MM-DD"),
  ),
  orgId = ref("");
const loading = ref(false),
  saving = ref(false),
  error = ref("");
const rows = ref<LessonResources[]>([]),
  devices = ref<ResourceDevice[]>([]);
const rooms = ref<{ value: string; label: string }[]>([]);
const canReserve = ref(false),
  selected = ref<LessonResources | null>(null);
const mode = ref<"confirm" | "equipment" | "adjust" | "fault">("confirm");
const dialog = ref(false),
  dialogLoading = ref(false),
  dialogError = ref("");
const progressVisible = ref(false);
const progressFault = ref<{
  id: string;
  ticketNo: string;
  description: string;
} | null>(null);
const progressRef = ref<LessonRef | null>(null);
function openProgress(id: string, key: string) {
  const lesson = rows.value.find((row) => row.occurrence_key === key);
  const fault = lesson?.faults.find(
    (row) => row.id === id && row.can_view_progress,
  );
  if (!lesson || !fault) return;
  progressRef.value = fault.lesson_ref || refFor(lesson);
  progressFault.value = {
    id: fault.id,
    ticketNo: fault.fault_no,
    description: "",
  };
  progressVisible.value = true;
}
async function loadProgress(id: string) {
  if (!progressRef.value) throw new Error("请重新选择课程故障");
  const { data } = await lessonFaultProgress(id, progressRef.value);
  if (progressFault.value?.id === id)
    progressFault.value.description = data.fault_description;
  return { success: true, data };
}
async function decideProgress(
  id: string,
  approved: boolean,
  version: number,
  note: string,
) {
  if (!progressRef.value) throw new Error("请重新选择课程故障");
  await decideLessonFault(id, approved, {
    ...progressRef.value,
    version_no: version,
    note,
  });
  return { success: true };
}
const requirements = ref<ResourceRequirement[]>([]);
const types = ref<{ value: string; label: string }[]>([]),
  slots = ref<{ value: string; label: string }[]>([]);
const faultTypes = ref<{ value: string; label: string }[]>([]);
const quantities = ref<
  { requirement_id: string; available_quantity: number | undefined }[]
>([]);
const note = ref("");
const faultFiles = ref<UploadUserFile[]>([]);
const fault = reactive({
  device_id: "",
  fault_type_code: "hardware",
  description: "",
  contact_name: "",
  contact_phone: "",
});
const adjustment = reactive({
  change_kind_code: "move" as "move" | "cancelled",
  target_date: "",
  target_room_id: "",
  target_slot_ids: [] as string[],
  reason: "",
});
const adjustmentRequestKey = ref("");
let generation = 0,
  dialogGeneration = 0;
let openedTodoKey = "";
const dialogTitle = computed(
  () =>
    ({
      confirm: "课前资源确认",
      equipment: "本次课程设备安排",
      adjust: "申请教学调整",
      fault: "上报本次课程设备故障",
    })[mode.value],
);
const targetDevices = computed(() =>
  devices.value.filter(
    (d) =>
      d.room_id ===
      (mode.value === "adjust" && adjustment.target_room_id
        ? adjustment.target_room_id
        : selected.value?.room_id),
  ),
);
const resourceRoomName = computed(() =>
  mode.value === "adjust"
    ? rooms.value.find((room) => room.value === adjustment.target_room_id)
        ?.label || "待选择场地"
    : selected.value?.room_name || "当前场地",
);
watch(
  () => adjustment.target_room_id,
  () => {
    if (mode.value !== "adjust") return;
    const allowed = new Set(targetDevices.value.map((device) => device.id));
    requirements.value = requirements.value.map((row) =>
      row.device_id && !allowed.has(row.device_id)
        ? { ...row, device_id: "" }
        : row,
    );
  },
);
const statusLabels: Record<string, string> = {
  ready: "已确认满足教学",
  shortage: "资源异常",
  unconfirmed: "待确认",
};
function deviceTypeLabel(code?: string) {
  return types.value.find((type) => type.value === code)?.label || "设备";
}
function deviceLabel(id?: string) {
  const device = devices.value.find((row) => row.id === id);
  return (
    device?.label || device?.machine_no || device?.asset_no || "原指定机器"
  );
}
function refFor(row: LessonResources): LessonRef {
  return {
    org_id: orgId.value,
    day: day.value,
    occurrence_key: row.occurrence_key,
  };
}
async function load() {
  const request = ++generation;
  loading.value = true;
  error.value = "";
  try {
    if (!orgId.value) orgId.value = (await resourceContext()).data.org_id;
    const { data } = await resourceWorkspace(orgId.value, day.value);
    if (request !== generation) return;
    rows.value = data.lessons;
    devices.value = data.devices;
    rooms.value = data.rooms;
    canReserve.value = data.can_reserve;
    const key = String(route?.query.occurrence_key || "");
    if (key && key !== openedTodoKey && data.lessons.some(row => row.occurrence_key === key && row.can_confirm)) {
      openedTodoKey = key;
      await open(key, "confirm");
    }
  } catch (reason) {
    if (request === generation) {
      error.value = getHttpErrorMessage(reason, "课程资源加载失败");
      rows.value = [];
    }
  } finally {
    if (request === generation) loading.value = false;
  }
}
async function open(key: string, action: typeof mode.value) {
  const row = rows.value.find((item) => item.occurrence_key === key);
  if (!row) return;
  selected.value = row;
  mode.value = action;
  dialog.value = true;
  dialogLoading.value = true;
  dialogError.value = "";
  const request = ++dialogGeneration;
  note.value = "";
  faultFiles.value = [];
  requirements.value = row.assessment.quantities.map((q) => ({
    device_type_code: q.device_type_code,
    quantity: q.required_quantity,
    ...(q.device_id ? { device_id: q.device_id } : {}),
  }));
  quantities.value = row.assessment.quantities.map((q) => ({
    requirement_id: q.requirement_id,
    available_quantity: undefined,
  }));
  Object.assign(adjustment, {
    change_kind_code: "move",
    target_date: day.value,
    target_room_id: row.room_id,
    target_slot_ids: [],
    reason: "",
  });
  adjustmentRequestKey.value =
    action === "adjust" ? newResourceRequestKey() : "";
  Object.assign(fault, {
    device_id: "",
    fault_type_code: "hardware",
    description: "",
    contact_name: "",
    contact_phone: "",
  });
  try {
    const { data } = await resourceLessonOptions(refFor(row));
    if (request !== dialogGeneration || !dialog.value) return;
    types.value = data.device_types;
    faultTypes.value = data.fault_types;
    fault.fault_type_code = data.fault_types[0]?.value || "";
    slots.value = data.slots;
    Object.assign(fault, data.contact);
  } catch (reason) {
    if (request === dialogGeneration)
      dialogError.value = getHttpErrorMessage(reason, "课程选项加载失败");
  } finally {
    if (request === dialogGeneration) dialogLoading.value = false;
  }
}
function beforeUpload(file: UploadRawFile) {
  if (
    !["image/jpeg", "image/png", "image/webp"].includes(file.type) ||
    file.size > 10 * 1024 * 1024
  ) {
    ElMessage.warning("请选择 JPG、PNG 或 WebP 图片，单张不超过10MB");
    return false;
  }
  return true;
}
function uploadPhoto(options: UploadRequestOptions) {
  return uploadFile(options.file, "repair_report");
}
async function removePhoto(file: UploadUserFile) {
  const id = (file.response as FileItem | undefined)?.id;
  if (id) await discardFile(id);
}
function validRequirements() {
  return requirements.value.every(
    (row) => row.device_type_code && row.quantity > 0 && row.device_id !== "",
  );
}
async function submit() {
  const row = selected.value;
  if (!row || saving.value || dialogLoading.value || dialogError.value) return;
  saving.value = true;
  try {
    const base = {
      ...refFor(row),
      expected_version_no: row.version_no,
      expected_lesson_token: row.lesson_token,
    };
    if (mode.value === "confirm") {
      if (
        !row.booking_id ||
        quantities.value.some((q) => q.available_quantity == null)
      ) {
        ElMessage.warning("请按现场情况填写每项设备的可用数量");
        return;
      }
      await confirmLessonResources({
        ...base,
        booking_id: row.booking_id,
        quantities: quantities.value.map((q) => ({
          requirement_id: q.requirement_id,
          available_quantity: Number(q.available_quantity),
        })),
        note: note.value,
      });
      ElMessage.success("课前确认已记录；发现具体设备故障时请继续上报维修");
    } else if (mode.value === "equipment") {
      if (!validRequirements()) {
        ElMessage.warning("请补齐设备类型、预留数量及指定机器");
        return;
      }
      await saveLessonResources({
        ...base,
        expected_booking_id: row.booking_id,
        requirements: requirements.value,
      });
      ElMessage.success("本次课程设备安排已更新，并已通知相关师生");
    } else if (mode.value === "adjust") {
      if (
        !adjustment.reason.trim() ||
        (adjustment.change_kind_code === "move" &&
          (!adjustment.target_date ||
            !adjustment.target_room_id ||
            !adjustment.target_slot_ids.length ||
            !validRequirements()))
      ) {
        ElMessage.warning("请填写调整原因和完整目标安排");
        return;
      }
      await adjustLessonResources({
        ...base,
        ...adjustment,
        expected_booking_id: row.booking_id,
        requirements:
          adjustment.change_kind_code === "cancelled" ? [] : requirements.value,
        request_key: adjustmentRequestKey.value,
      });
      ElMessage.success("教学调整已送审，批准后生效并通知相关师生");
    } else {
      if (
        !fault.device_id ||
        !fault.fault_type_code ||
        !fault.description.trim() ||
        !fault.contact_name.trim() ||
        !fault.contact_phone.trim() ||
        !faultFiles.value.length ||
        faultFiles.value.some((f) => f.status !== "success")
      ) {
        ElMessage.warning("请填写故障设备、描述和联系方式，并完成现场照片上传");
        return;
      }
      const { data } = await reportLessonFault({
        ...fault,
        lab_id: row.lab_id,
        target_type_code: "device",
        urgency_code: "normal",
        image_file_ids: faultFiles.value.map(
          (f) => (f.response as FileItem).id,
        ),
        lesson_ref: refFor(row),
      });
      ElMessage.success(`故障已关联本次课程，后勤工单 ${data.repair_order_no}`);
    }
    dialog.value = false;
    await load();
  } catch (reason) {
    ElMessage.error(getHttpErrorMessage(reason, "操作失败，请刷新核对后重试"));
  } finally {
    saving.value = false;
  }
}
onMounted(load);
watch(
  () => route?.query.day,
  (value) => {
    const next = String(value || "");
    if (/^\d{4}-\d{2}-\d{2}$/.test(next) && next !== day.value) {
      day.value = next;
      void load();
    }
  },
);
</script>

<template>
  <ReListPresentation>
    <main class="resource-page list-page" v-loading="loading">
      <header class="resource-header">
        <div>
          <h2>课程资源保障</h2>
        </div>
        <div class="resource-toolbar">
          <el-date-picker
            v-model="day"
            type="date"
            value-format="YYYY-MM-DD"
            :clearable="false"
            @change="load"
          /><el-button @click="load">刷新</el-button>
        </div>
      </header>
      <el-alert v-if="error" :title="error" type="warning" :closable="false" />
      <ReListTable
        v-else
        list-key="education-lesson-resources"
        list-title="课程资源保障"
        :list-heading="false"
        :data="rows"
        :list-local-data="rows"
        stripe
      >
        <el-table-column label="课程 / 班级" min-width="170"
          ><template #default="{ row }"
            ><strong>{{ row.course_name }}</strong>
            <div>{{ row.class_name }}</div></template
          ></el-table-column
        >
        <el-table-column prop="room_name" label="场地" min-width="130" />
        <el-table-column label="上课时间" min-width="150"
          ><template #default="{ row }"
            >{{ dayjs(row.starts_at).format("HH:mm") }}–{{
              dayjs(row.ends_at).format("HH:mm")
            }}</template
          ></el-table-column
        >
        <el-table-column label="资源情况" min-width="230"
          ><template #default="{ row }">
            <el-tag v-if="!row.is_requirements_confirmed" type="info"
              >尚未配置资源需求</el-tag
            >
            <el-tag
              v-else
              :type="row.assessment.ready ? 'success' : 'danger'"
              >{{
                row.assessment.ready ? "系统校验满足需求" : "资源异常"
              }}</el-tag
            >
            <div
              v-for="issue in row.assessment.issues"
              :key="issue"
              class="issue"
            >
              {{ issue }}
            </div>
            <div
              v-for="faultRow in row.faults"
              :key="faultRow.id"
              class="issue"
            >
              <el-button
                v-if="faultRow.can_view_progress"
                link
                type="primary"
                @click="openProgress(faultRow.id, row.occurrence_key)"
                >维修进度：{{ faultRow.fault_no }}</el-button
              >
              <span v-else>已报障：{{ faultRow.fault_no }}</span>
            </div>
            <el-tag v-if="row.pending_adjustments?.length" type="warning"
              >教学调整待审批</el-tag
            >
          </template></el-table-column
        >
        <el-table-column label="课前确认" min-width="150"
          ><template #default="{ row }">{{
            statusLabels[row.check_status]
          }}</template></el-table-column
        >
        <el-table-column label="操作" fixed="right" min-width="245"
          ><template #default="{ row }">
            <el-button
              v-if="row.can_confirm"
              link
              type="primary"
              @click="open(row.occurrence_key, 'confirm')"
              >课前确认</el-button
            >
            <el-button
              v-if="row.can_report_fault && hasPerms('education:lab:fault')"
              link
              type="danger"
              @click="open(row.occurrence_key, 'fault')"
              >上报故障</el-button
            >
            <el-button
              v-if="canReserve"
              link
              type="primary"
              @click="open(row.occurrence_key, 'equipment')"
              >设备安排</el-button
            >
            <el-button
              v-if="canReserve && hasPerms('education:schedule:publish')"
              link
              type="primary"
              @click="open(row.occurrence_key, 'adjust')"
              >教学调整</el-button
            >
          </template></el-table-column
        >
      </ReListTable>
      <el-dialog
        v-model="dialog"
        :class="{
          'resource-confirm-dialog': mode === 'confirm',
          'resource-fault-dialog': mode === 'fault',
          'resource-workflow-dialog': mode === 'confirm' || mode === 'fault',
        }"
        :title="dialogTitle"
        width="min(780px, calc(100vw - 24px))"
        :close-on-click-modal="!saving"
        :close-on-press-escape="!saving"
        :show-close="!saving"
      >
        <div v-loading="dialogLoading">
          <p v-if="selected && mode !== 'confirm' && mode !== 'fault'">
            {{ selected.class_name }} · {{ selected.course_name }} ·
            {{ selected.room_name }}
          </p>
          <section
            v-if="selected && (mode === 'confirm' || mode === 'fault')"
            class="confirm-course"
          >
            <div class="confirm-course__name">{{ selected.course_name }}</div>
            <div class="confirm-course__details">
              <span>{{ selected.class_name }}</span>
              <span>{{ selected.room_name }}</span>
              <span
                >{{ dayjs(selected.starts_at).format("YYYY-MM-DD HH:mm") }}–{{
                  dayjs(selected.ends_at).format("HH:mm")
                }}</span
              >
            </div>
          </section>
          <el-alert
            v-if="dialogError"
            :title="dialogError"
            type="warning"
            :closable="false"
          />
          <template v-else-if="mode === 'confirm'">
            <el-alert
              class="confirm-notice"
              title="请现场核实后填写，系统数量仅供参考。"
              description="确认记录将保留；课程或设备安排变化后，需重新确认。"
              type="info"
              :closable="false"
              show-icon
            />
            <el-form class="confirm-form" label-position="top">
              <div class="confirm-section-heading">
                <h3>设备可用数量核对</h3>
                <span>请逐项填写</span>
              </div>
              <p v-if="quantities.length" class="confirm-reservation-hint">
                按类型预留的数量不包含另行指定的机器，两种方式的需求数量需合计。
              </p>
              <div class="confirm-resources">
                <section
                  v-for="(quantity, index) in quantities"
                  :key="quantity.requirement_id"
                  class="confirm-resource"
                >
                  <div class="confirm-resource__info">
                    <div class="confirm-resource__heading">
                      <span class="confirm-resource__name">{{
                        deviceTypeLabel(
                          selected?.assessment.quantities[index]
                            .device_type_code,
                        )
                      }}</span>
                      <el-tag
                        size="small"
                        effect="plain"
                        :type="
                          selected?.assessment.quantities[index].device_id
                            ? 'primary'
                            : 'info'
                        "
                      >
                        {{
                          selected?.assessment.quantities[index].device_id
                            ? "指定机器预留"
                            : "按类型和数量预留"
                        }}
                      </el-tag>
                    </div>
                    <div
                      v-if="selected?.assessment.quantities[index].device_id"
                      class="confirm-resource__device"
                    >
                      {{
                        deviceLabel(
                          selected?.assessment.quantities[index].device_id,
                        )
                      }}
                    </div>
                    <div class="confirm-resource__source">
                      来源：{{ selected?.room_name }}的{{
                        deviceTypeLabel(
                          selected?.assessment.quantities[index]
                            .device_type_code,
                        )
                      }}台账
                      <span
                        v-if="!selected?.assessment.quantities[index].device_id"
                      >
                        · 不固定机器编号</span
                      >
                    </div>
                    <div class="confirm-resource__counts">
                      <span
                        >课程需要
                        <strong>{{
                          selected?.assessment.quantities[index]
                            .required_quantity
                        }}</strong>
                        台</span
                      >
                      <span
                        >系统参考
                        {{
                          selected?.assessment.quantities[index]
                            .available_quantity
                        }}
                        台</span
                      >
                    </div>
                  </div>
                  <el-form-item
                    label="现场可用数量"
                    required
                    class="confirm-resource__field"
                  >
                    <div class="confirm-quantity">
                      <el-input-number
                        v-model="quantity.available_quantity"
                        :min="0"
                        :max="
                          selected?.assessment.quantities[index].device_id
                            ? 1
                            : 10000
                        "
                        :step="1"
                        :precision="0"
                        :aria-label="`${deviceTypeLabel(selected?.assessment.quantities[index].device_type_code)}${selected?.assessment.quantities[index].device_id ? ' · ' + deviceLabel(selected?.assessment.quantities[index].device_id) : ' · 按类型和数量预留'}现场可用数量`"
                        placeholder="请填写"
                      />
                      <span>台</span>
                    </div>
                    <div class="confirm-resource__hint">
                      {{
                        selected?.assessment.quantities[index].device_id
                          ? "可用填 1，不可用填 0"
                          : "填写现场实际可用台数"
                      }}
                    </div>
                  </el-form-item>
                </section>
              </div>
              <el-empty
                v-if="!quantities.length"
                description="本次课程仅使用场地，无需核对设备数量"
                :image-size="56"
              />
              <el-form-item class="confirm-note">
                <template #label>
                  <span>现场情况</span>
                  <span class="confirm-note__hint">资源异常时必填</span>
                </template>
                <el-input
                  v-model="note"
                  type="textarea"
                  :rows="3"
                  maxlength="2000"
                  show-word-limit
                  placeholder="如设备无法开机、可用台数不足，请说明现场情况"
                />
              </el-form-item>
            </el-form>
          </template>
          <template v-else-if="mode === 'fault'">
            <el-form class="fault-form" label-position="top">
              <section class="fault-section">
                <h3>故障详情</h3>
                <div class="fault-grid">
                  <el-form-item label="故障设备" required>
                    <el-select
                      v-model="fault.device_id"
                      aria-label="故障设备"
                      filterable
                      placeholder="选择本场地的故障设备"
                    >
                      <el-option
                        v-for="device in targetDevices"
                        :key="device.id"
                        :value="device.id"
                        :label="device.label || device.asset_no || device.id"
                      />
                    </el-select>
                  </el-form-item>
                  <el-form-item label="故障类型" required>
                    <el-select
                      v-model="fault.fault_type_code"
                      aria-label="故障类型"
                      placeholder="选择故障类型"
                    >
                      <el-option
                        v-for="type in faultTypes"
                        :key="type.value"
                        :label="type.label"
                        :value="type.value"
                      />
                    </el-select>
                  </el-form-item>
                </div>
                <el-form-item label="故障描述" required>
                  <el-input
                    v-model="fault.description"
                    aria-label="故障描述"
                    type="textarea"
                    :rows="3"
                    maxlength="2000"
                    show-word-limit
                    placeholder="请描述故障现象，如无法开机、黑屏或操作无响应"
                  />
                </el-form-item>
              </section>
              <section class="fault-section">
                <h3>联系信息</h3>
                <div class="fault-grid">
                  <el-form-item label="联系人" required>
                    <el-input
                      v-model="fault.contact_name"
                      aria-label="联系人"
                      placeholder="填写现场联系人"
                    />
                  </el-form-item>
                  <el-form-item label="联系电话" required>
                    <el-input
                      v-model="fault.contact_phone"
                      aria-label="联系电话"
                      type="tel"
                      placeholder="填写便于维修人员联系的电话"
                    />
                  </el-form-item>
                </div>
              </section>
              <section class="fault-section">
                <h3>现场照片</h3>
                <el-form-item
                  label="故障现场照片"
                  required
                  class="fault-photos"
                >
                  <el-upload
                    v-model:file-list="faultFiles"
                    list-type="picture-card"
                    :limit="6"
                    :before-upload="beforeUpload"
                    :http-request="uploadPhoto"
                    :on-remove="removePhoto"
                    accept="image/jpeg,image/png,image/webp"
                  >
                    <div class="fault-upload-trigger">
                      <span aria-hidden="true">＋</span>
                      <span>上传照片</span>
                    </div>
                    <template #tip>
                      <div class="fault-upload-tip">
                        上传 1～6 张照片，支持 JPG、PNG、WebP，单张不超过 10MB。
                      </div>
                    </template>
                  </el-upload>
                </el-form-item>
              </section>
            </el-form>
          </template>
          <template v-else>
            <el-form v-if="mode === 'adjust'" label-width="100px">
              <el-form-item label="调整方式"
                ><el-select v-model="adjustment.change_kind_code"
                  ><el-option
                    label="更换场地 / 调整时间"
                    value="move" /><el-option
                    label="停课"
                    value="cancelled" /></el-select
              ></el-form-item>
              <template v-if="adjustment.change_kind_code === 'move'">
                <el-form-item label="目标日期" required
                  ><el-date-picker
                    v-model="adjustment.target_date"
                    type="date"
                    value-format="YYYY-MM-DD"
                /></el-form-item>
                <el-form-item label="目标场地" required
                  ><el-select v-model="adjustment.target_room_id" filterable
                    ><el-option
                      v-for="room in rooms"
                      :key="room.value"
                      :value="room.value"
                      :label="room.label" /></el-select
                ></el-form-item>
                <el-form-item label="目标节次" required
                  ><el-select v-model="adjustment.target_slot_ids" multiple
                    ><el-option
                      v-for="slot in slots"
                      :key="slot.value"
                      :value="slot.value"
                      :label="slot.label" /></el-select
                ></el-form-item>
              </template>
              <el-form-item label="调整原因" required
                ><el-input
                  v-model="adjustment.reason"
                  type="textarea"
                  maxlength="2000"
              /></el-form-item>
            </el-form>
            <LessonRequirementEditor
              v-if="mode !== 'adjust' || adjustment.change_kind_code === 'move'"
              v-model="requirements"
              :devices="targetDevices"
              :types="types"
              :room-name="resourceRoomName"
            />
          </template>
        </div>
        <template #footer
          ><el-button :disabled="saving" @click="dialog = false">取消</el-button
          ><el-button
            type="primary"
            :loading="saving"
            :disabled="dialogLoading || Boolean(dialogError)"
            @click="submit"
            >{{
              mode === "adjust"
                ? "校验并送审"
                : mode === "fault"
                  ? "提交报修"
                  : "确认提交"
            }}</el-button
          ></template
        >
      </el-dialog>
      <RepairProgressDrawer
        v-model="progressVisible"
        :fault="progressFault"
        :progress-loader="loadProgress"
        :decision-handler="decideProgress"
        @updated="load"
      />
    </main>
  </ReListPresentation>
</template>
<style scoped>
.resource-page {
  min-width: 0;
  padding: 20px;
}
.resource-header {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 20px;
}
.resource-header h2 {
  margin: 0 0 8px;
  font-size: 20px;
}
.resource-header p {
  margin: 0;
  color: var(--el-text-color-secondary);
  line-height: 1.7;
}
.resource-toolbar {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  flex-shrink: 0;
}
.issue {
  margin-top: 6px;
  color: var(--el-color-danger);
  font-size: 12px;
}
.confirm-course {
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  background: var(--el-fill-color-light);
}
.confirm-course__name {
  color: var(--el-text-color-primary);
  font-size: 16px;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.confirm-course__details {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 20px;
  margin-top: 10px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.confirm-notice {
  margin: 12px 0 20px;
}
.confirm-section-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.confirm-section-heading h3 {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 600;
}
.confirm-section-heading > span,
.confirm-resource__hint,
.confirm-note__hint {
  color: var(--el-text-color-secondary);
  font-size: 12px;
}
.confirm-resources {
  display: grid;
  gap: 12px;
}
.confirm-resource {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 208px;
  align-items: center;
  gap: 16px 24px;
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}
.confirm-resource__info {
  min-width: 0;
}
.confirm-resource__heading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.confirm-resource__name {
  color: var(--el-text-color-primary);
  font-weight: 600;
  overflow-wrap: anywhere;
}
.confirm-resource__device {
  margin-top: 8px;
  overflow-wrap: anywhere;
}
.confirm-reservation-hint,
.confirm-resource__source {
  margin: 8px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.confirm-reservation-hint {
  margin: 0 0 12px;
}
.confirm-resource__counts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 20px;
  margin-top: 10px;
  color: var(--el-text-color-secondary);
  font-size: 13px;
}
.confirm-resource__counts strong {
  color: var(--el-text-color-primary);
  font-size: 16px;
}
.confirm-resource__field.el-form-item {
  margin-bottom: 0;
}
.confirm-resource__field :deep(.el-form-item__content) {
  display: block;
}
.confirm-quantity {
  display: flex;
  align-items: center;
  gap: 10px;
}
.confirm-quantity :deep(.el-input-number) {
  width: 180px;
  max-width: calc(100% - 24px);
}
.confirm-resource__hint {
  margin-top: 6px;
  line-height: 1.5;
}
.confirm-note.el-form-item {
  margin: 20px 0 0;
}
.confirm-note__hint {
  margin-left: 10px;
}
.fault-form {
  display: grid;
  gap: 16px;
  margin-top: 16px;
}
.fault-section {
  min-width: 0;
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}
.fault-section h3 {
  margin: 0 0 16px;
  color: var(--el-text-color-primary);
  font-size: 14px;
  font-weight: 600;
}
.fault-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}
.fault-form .el-form-item {
  min-width: 0;
  margin-bottom: 16px;
}
.fault-section > .el-form-item:last-child,
.fault-section:last-child .el-form-item,
.fault-section .fault-grid:last-child .el-form-item {
  margin-bottom: 0;
}
.fault-form :deep(.el-select) {
  width: 100%;
}
.fault-photos :deep(.el-form-item__content) {
  display: block;
}
.fault-photos :deep(.el-upload-list--picture-card) {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}
.fault-photos :deep(.el-upload--picture-card),
.fault-photos :deep(.el-upload-list__item) {
  width: 96px;
  height: 96px;
  margin: 0;
}
.fault-upload-trigger {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  line-height: 1.5;
}
.fault-upload-trigger > span:first-child {
  font-size: 26px;
  line-height: 1;
}
.fault-upload-tip {
  margin-top: 10px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.6;
}
:global(.resource-workflow-dialog) {
  display: flex;
  flex-direction: column;
  max-height: calc(100dvh - 48px);
  margin-top: 24px;
  margin-bottom: 24px;
}
:global(.resource-workflow-dialog .el-dialog__body) {
  min-height: 0;
  overflow-y: auto;
}
:global(.resource-workflow-dialog .el-dialog__header),
:global(.resource-workflow-dialog .el-dialog__footer) {
  flex-shrink: 0;
}
@media (width <= 560px) {
  .fault-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 0;
  }
  .fault-section {
    padding: 12px;
  }
  .fault-section .fault-grid:last-child .el-form-item:not(:last-child) {
    margin-bottom: 16px;
  }
  .confirm-resource {
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
    padding: 12px;
  }
  .confirm-resource__field :deep(.el-form-item__label) {
    margin-bottom: 6px;
  }
  .confirm-quantity :deep(.el-input-number) {
    flex: 1;
    width: auto;
  }
  .confirm-course {
    padding: 12px;
  }
}
@media (width <= 800px) {
  .resource-header {
    flex-direction: column;
  }
  .resource-page {
    padding: 12px;
  }
}
</style>
