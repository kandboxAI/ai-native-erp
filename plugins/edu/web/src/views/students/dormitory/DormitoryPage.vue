<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { useDutyReviewSource } from "@plugins/edu/web/src/utils/dutyReviewSource";
import { ElMessageBox } from "element-plus";
import { PureTableBar } from "@/components/RePureTableBar";
import { hasPerms } from "@/utils/auth";
import { message } from "@/utils/message";
import { getHttpErrorMessage } from "@/utils/http";
import type { EducationImportResult } from "@plugins/edu/web/src/api/education";
import {
  dormOptions,
  dormStudents,
  dormList,
  dormRoster,
  dormCheck,
  dormWrite,
  dormSave,
  dormRemove,
  dormCancelStay,
  dormImportTemplate,
  dormImport,
  dormCheckInImportTemplate,
  dormCheckInImport,
  type DormRow,
  type DormView,
  type DormOptions
} from "@plugins/edu/web/src/api/eduStudentDormitory";

const props = defineProps<{ view: DormView }>();
const route = useRoute();
const router = useRouter();
const can = (action: string) => hasPerms(`dormitory:${action}`);
const canWrite = computed(() =>
  can(
    {
      overview: "room:manage",
      records: "checkin",
      adjustments: "transfer",
      stays: "stay:manage",
      checks: "check:manage",
      absences: "check:manage"
    }[props.view]
  )
);
const titles: Record<DormView, string> = {
  overview: "宿舍总览",
  records: "入住记录",
  adjustments: "调整记录",
  stays: "周末留宿",
  checks: "查寝记录",
  absences: "缺寝记录"
};
const kind = computed(
  () =>
    ({
      overview: "rooms",
      records: "assignments",
      adjustments: "adjustments",
      stays: "stays",
      checks: "checks",
      absences: "absences"
    })[props.view]
);
const statuses = ["在寝", "晚归", "未归", "请假不在"];
const rows = ref<DormRow[]>([]);
const options = ref<DormOptions>({ rooms: [], classes: [], teachers: [] });
const students = ref<DormRow[]>([]);
const loading = ref(false);
const saving = ref(false);
const importVisible = ref(false);
const importing = ref(false);
const importInput = ref<HTMLInputElement>();
const importResult = ref<EducationImportResult>();
function saveDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
const importingCheckIn = computed(() => props.view === "records");
async function downloadTemplate() {
  try {
    saveDownload(
      await (importingCheckIn.value
        ? dormCheckInImportTemplate()
        : dormImportTemplate()),
      importingCheckIn.value ? "入住导入模板.xlsx" : "宿舍导入模板.xlsx"
    );
  } catch (e) {
    message(getHttpErrorMessage(e, "模板下载失败"), { type: "error" });
  }
}
function openImport() {
  importResult.value = undefined;
  importVisible.value = true;
}
async function uploadRooms(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = "";
  if (!file || importing.value) return;
  if (
    !file.name.toLowerCase().endsWith(".xlsx") ||
    file.size > 5 * 1024 * 1024
  ) {
    message("请选择不超过 5MB 的 .xlsx 文件", { type: "warning" });
    return;
  }
  importing.value = true;
  importResult.value = undefined;
  try {
    const { data } = await (importingCheckIn.value
      ? dormCheckInImport(file)
      : dormImport(file));
    importResult.value = data;
    if (data.created) {
      message(
        importingCheckIn.value
          ? `成功新增 ${data.created} 条入住记录`
          : `成功新增 ${data.created} 间宿舍`,
        { type: "success" }
      );
      await loadOptions();
      await refresh(true);
    }
  } catch (e) {
    message(
      getHttpErrorMessage(
        e,
        importingCheckIn.value ? "入住导入失败" : "宿舍导入失败"
      ),
      { type: "error" }
    );
  } finally {
    importing.value = false;
  }
}
function downloadImportErrors() {
  const text =
    importResult.value?.errors
      .map(e => `第 ${e.row} 行：${e.message}`)
      .join("\n") || "";
  saveDownload(
    new Blob(["\uFEFF", text], { type: "text/plain;charset=utf-8" }),
    importingCheckIn.value ? "入住导入错误明细.txt" : "宿舍导入错误明细.txt"
  );
}
const query = reactive({
  keyword: "",
  building: "",
  gender: "",
  full: "",
  status: "",
  date: "",
  weekend_friday: "",
  class_name: "",
  check_id: ""
});
const pagination = reactive({
  total: 0,
  pageSize: 20,
  currentPage: 1,
  background: true
});
const headerStyle = {
  background: "var(--el-fill-color-light)",
  color: "var(--el-text-color-primary)"
};
const buildings = computed(() => [
  ...new Set(options.value.rooms.map(r => r.room.building))
]);
const columns = computed<TableColumnList>(() => {
  const col = (label: string, prop: string, minWidth = 100) => ({
    label,
    prop,
    minWidth
  });
  const student = [
    col("学生", "student_name"),
    col("学号", "student_no", 130),
    col("班级", "class_name", 140)
  ];
  const operation = {
    label: "操作",
    slot: "operation",
    width: 170,
    fixed: "right" as const
  };
  if (props.view === "overview")
    return [
      col("楼栋", "room.building"),
      col("楼层", "room.floor", 80),
      col("房间", "room.room_no"),
      col("性别", "room.gender", 70),
      { label: "入住 / 床位", slot: "occupancy", minWidth: 110 },
      col("空位", "vacant", 70),
      { label: "入住率", slot: "rate", minWidth: 90 },
      { label: "班级", slot: "classes", minWidth: 150 },
      { label: "班主任", slot: "teachers", minWidth: 110 },
      col("宿管", "room.manager"),
      col("状态", "room.status"),
      { ...operation, width: 220 }
    ];
  if (props.view === "records")
    return [
      ...student,
      col("班主任", "homeroom", 120),
      col("楼栋", "building"),
      col("房间", "room_no"),
      col("床位", "bed_no", 70),
      col("入住日期", "check_in_date", 110),
      col("状态", "status"),
      operation
    ];
  if (props.view === "adjustments")
    return [
      col("调整时间", "operated_at", 165),
      ...student,
      col("类型", "type", 70),
      col("调整前", "before_bed", 160),
      col("调整后", "after_bed", 160),
      col("原因", "reason", 180),
      col("操作人", "operator")
    ];
  if (props.view === "stays")
    return [
      col("周末（周五）", "weekend_friday", 130),
      ...student,
      col("楼栋", "building"),
      col("房间", "room_no"),
      col("床位", "bed_no", 70),
      col("备注", "reason", 180),
      col("登记人", "operator"),
      operation
    ];
  if (props.view === "checks")
    return [
      col("日期", "date", 110),
      col("楼栋", "building"),
      col("房间", "room"),
      col("在住", "occupant_count", 70),
      col("在寝", "present_count", 70),
      col("缺寝", "absent_count", 70),
      col("结果", "result", 200),
      col("登记人", "inspector"),
      col("登记时间", "checked_at", 165),
      operation
    ];
  return [
    col("日期", "date", 110),
    ...student,
    col("楼栋", "building"),
    col("房间", "room"),
    col("床位", "bed_no", 70),
    col("状态", "status"),
    col("登记人", "inspector"),
    col("登记时间", "checked_at", 165),
    operation
  ];
});
function fail(error: unknown) {
  message(getHttpErrorMessage(error, "操作失败，请重试"), { type: "error" });
}
let listRequest = 0;
async function refresh(reset = false) {
  if (reset) pagination.currentPage = 1;
  const request = ++listRequest;
  loading.value = true;
  try {
    const result = await dormList(kind.value, {
      ...query,
      page: pagination.currentPage,
      page_size: pagination.pageSize
    });
    if (request === listRequest) {
      rows.value = result.data.items;
      pagination.total = result.data.total;
    }
  } catch (e) {
    if (request === listRequest) fail(e);
  } finally {
    if (request === listRequest) loading.value = false;
  }
}
async function loadOptions() {
  const data = (await dormOptions(props.view === "stays" ? "stay" : undefined)).data;
  options.value = {
    rooms: data.rooms || [],
    classes: data.classes || [],
    teachers: data.teachers || []
  };
}
async function searchStudents(keyword = "", forCheckin = false) {
  students.value = (await dormStudents(keyword, forCheckin, props.view === "stays" ? "stay" : undefined)).data;
}
const selectedStudent = computed(() =>
  students.value.find(s => s.student_id === form.student_id)
);
const checkinHint = computed(() => {
  const student = selectedStudent.value;
  if (modal.value !== "checkin" || !student) return "";
  if (student.is_active === false || student.status_code !== "enrolled")
    return "只有启用的在校学生可办理入住。请先在学生档案里启用该学生。";
  if (!student.gender) return "该学生还没有填写性别，不能分配宿舍。";
  return "";
});
function studentOptionLabel(student: DormRow) {
  const notes = [
    student.is_active === false || student.status_code !== "enrolled"
      ? "已停用或不在校"
      : "",
    student.gender ? "" : "未填性别"
  ].filter(Boolean);
  const suffix = notes.length ? ` · ${notes.join("，")}` : "";
  return `${student.student_name}（${student.student_no}）${suffix}`;
}
function reset() {
  Object.assign(query, {
    keyword: "",
    building: "",
    gender: "",
    full: "",
    status: "",
    date: "",
    weekend_friday: "",
    class_name: "",
    check_id: ""
  });
  refresh(true);
}
function pageSize(size: number) {
  pagination.pageSize = size;
  refresh(true);
}
function pageCurrent(page: number) {
  pagination.currentPage = page;
  refresh();
}
const modal = ref<"" | "room" | "checkin" | "transfer" | "stay" | "check">("");
const form = reactive({
  id: "",
  building: "",
  floor: "",
  room_no: "",
  gender: "男",
  manager: "",
  status: "启用",
  bindings: [] as Array<{
    class_id: string;
    head_teacher_id: string;
    class_name?: string;
    head_teacher_name?: string;
  }>,
  bed_count: 8,
  student_id: "",
  student_ids: [] as string[],
  room_id: "",
  bed_id: "",
  reason: "",
  date: "",
  weekend_friday: "",
  version: undefined as number | undefined,
  remark: "",
  occupants: [] as DormRow[]
});
const today = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};
function weekend() {
  const d = new Date();
  const day = d.getDay();
  d.setDate(d.getDate() + (day === 0 ? -2 : day === 6 ? -1 : 5 - day));
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
const beds = computed(
  () =>
    options.value.rooms
      .find(r => r.room.id === form.room_id)
      ?.beds.filter(b => b.available) || []
);
const stayStudents = computed(() =>
  students.value.filter(s => s.lodging === "boarding")
);
const rosterLoading = ref(false);
let rosterRequest = 0;
async function loadRoster() {
  const request = ++rosterRequest;
  form.occupants = [];
  if (!form.room_id || !form.date) return;
  rosterLoading.value = true;
  try {
    const data = (await dormRoster(form.room_id, form.date)).data;
    if (request === rosterRequest) form.occupants = data.map(row => ({ ...row, can_use_in_portrait: row.can_use_in_portrait ?? true }));
  } catch (e) {
    if (request === rosterRequest) fail(e);
  } finally {
    if (request === rosterRequest) rosterLoading.value = false;
  }
}
async function open(type: typeof modal.value, row?: DormRow) {
  Object.assign(form, {
    id: row?.id || "",
    building: "",
    floor: "",
    room_no: "",
    gender: row?.gender || "男",
    manager: "",
    status: "启用",
    bindings: [],
    bed_count: 8,
    student_id: "",
    student_ids: row ? [row.student] : [],
    room_id: "",
    bed_id: "",
    reason: row?.reason || "",
    date: type === "check" && query.date ? query.date : today(),
    weekend_friday: row?.weekend_friday || weekend(),
    version: undefined,
    remark: "",
    occupants: []
  });
  if (type === "room" && row?.room) {
    Object.assign(form, {
      id: row.room.id,
      building: row.room.building,
      floor: row.room.floor,
      room_no: row.room.room_no,
      gender: row.room.gender || "男",
      manager: row.room.manager || "",
      status: row.room.status || "启用",
      bindings: (row.room.bindings || []).map((item: DormRow) => ({
        class_id: item.class_id || "",
        head_teacher_id: item.head_teacher_id || "",
        class_name: item.class_name || "",
        head_teacher_name: item.head_teacher_name || ""
      })),
      bed_count: row.room.bed_count || 1
    });
  }
  try {
    await loadOptions();
    if (type === "room") {
      for (const binding of form.bindings) {
        if (
          binding.class_id &&
          !options.value.classes.some(item => item.value === binding.class_id)
        ) {
          options.value.classes = [
            ...options.value.classes,
            {
              value: binding.class_id,
              label: binding.class_name || "已指定班级",
              teacher: binding.head_teacher_name || "",
              teacher_id: binding.head_teacher_id
            }
          ];
        }
        if (
          binding.head_teacher_id &&
          !options.value.teachers.some(
            item => item.value === binding.head_teacher_id
          )
        ) {
          options.value.teachers = [
            ...options.value.teachers,
            {
              value: binding.head_teacher_id,
              label: binding.head_teacher_name || "已指定班主任"
            }
          ];
        }
      }
    }
    if (type === "checkin" || type === "stay")
      await searchStudents("", type === "checkin");
    modal.value = type;
  } catch (e) {
    fail(e);
  }
}
async function submit() {
  if (saving.value || rosterLoading.value) return;
  const type = modal.value;
  let path = "",
    data: DormRow = {};
  if (type === "room") {
    if (!form.building.trim() || !form.floor.trim() || !form.room_no.trim())
      return message("请填写楼栋、楼层和房间号", { type: "warning" });
    path = "rooms";
    data = {
      building: form.building,
      floor: form.floor,
      room_no: form.room_no,
      gender: form.gender,
      bed_count: form.bed_count,
      manager: form.manager,
      status: form.status,
      bindings: form.bindings
        .filter(item => item.class_id)
        .map(item => ({
          class_id: item.class_id,
          head_teacher_id: item.head_teacher_id || null
        }))
    };
    if (
      new Set(data.bindings.map((item: DormRow) => item.class_id)).size !==
      data.bindings.length
    )
      return message("同一宿舍不能重复绑定班级", { type: "warning" });
  } else if (type === "checkin") {
    path = "assignments";
    data = { student_id: form.student_id, bed_id: form.bed_id };
  } else if (type === "transfer") {
    path = `assignments/${form.id}/transfer`;
    data = { bed_id: form.bed_id, reason: form.reason };
  } else if (type === "stay") {
    path = "stays";
    data = {
      id: form.id || undefined,
      student_ids: form.student_ids,
      weekend_friday: form.weekend_friday,
      reason: form.reason
    };
  } else if (type === "check") {
    path = "checks";
    data = {
      room_id: form.room_id,
      date: form.date,
      remark: form.remark,
      occupants: form.occupants.map(i => ({
        student_id: i.student_id,
        status: i.status, can_use_in_portrait: i.can_use_in_portrait
      }))
    };
  }
  if (
    (type === "checkin" && !form.student_id) ||
    ((type === "checkin" || type === "transfer") && !form.bed_id)
  )
    return message("请选择学生和目标床位", { type: "warning" });
  if (type === "checkin" && checkinHint.value)
    return message(checkinHint.value, { type: "warning" });
  if (type === "transfer" && !form.reason.trim())
    return message("请填写调宿原因", { type: "warning" });
  if (type === "stay" && (!form.student_ids.length || !form.weekend_friday))
    return message("请选择留宿学生和周末", { type: "warning" });
  if (type === "check" && (!form.room_id || !form.occupants.length))
    return message("请选择宿舍并加载查寝名单", { type: "warning" });
  saving.value = true;
  try {
    if (type === "room" && form.id) await dormSave(path + "/" + form.id, data, "put");
    else await dormWrite(path, data);
    modal.value = "";
    message("保存成功", { type: "success" });
    await Promise.all([refresh(), loadOptions()]);
  } catch (e) {
    fail(e);
  } finally {
    saving.value = false;
  }
}
const managerOptions = computed(() => [
  ...new Set(
    [...options.value.teachers.map(item => item.label), form.manager].filter(
      Boolean
    )
  )
]);
const dialogTitle = computed(() => {
  if (modal.value === "room") return form.id ? "编辑宿舍" : "新增宿舍";
  return (
    {
      checkin: "办理入住",
      transfer: "调宿",
      stay: "周末留宿登记",
      check: "登记查寝"
    }[modal.value] || ""
  );
});
function addBinding() {
  form.bindings.push({ class_id: "", head_teacher_id: "" });
}
function onBindingClass(binding: { class_id: string; head_teacher_id: string }) {
  const chosen = options.value.classes.find(
    item => item.value === binding.class_id
  );
  if (chosen?.teacher_id) binding.head_teacher_id = chosen.teacher_id;
}
async function removeRoom(row: DormRow) {
  try {
    await ElMessageBox.confirm(
      `删除 ${row.room.building} ${row.room.room_no}？已有入住或查寝记录的宿舍不能删除，可以改为停用。`,
      "删除宿舍",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      }
    );
    await dormRemove(`rooms/${row.room.id}`);
    message("已删除宿舍", { type: "success" });
    await Promise.all([refresh(), loadOptions()]);
  } catch (e) {
    if (e !== "cancel" && e !== "close") fail(e);
  }
}
async function checkout(row: DormRow) {
  try {
    const { value } = await ElMessageBox.prompt(
      `填写 ${row.student_name} 的退宿原因`,
      "办理退宿",
      {
        confirmButtonClass: "app-button-warning",
        inputValidator: v => Boolean(v?.trim()) || "请填写退宿原因"
      }
    );
    await dormWrite(`assignments/${row.id}/checkout`, { reason: value });
    message("已办理退宿", { type: "success" });
    await Promise.all([refresh(), loadOptions()]);
  } catch (e) {
    if (e !== "cancel" && e !== "close") fail(e);
  }
}
async function cancelStay(row: DormRow) {
  try {
    await ElMessageBox.confirm(
      `删除 ${row.student_name} 的周末留宿登记？`,
      "删除登记",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning"
      }
    );
    await dormCancelStay(row.id);
    await refresh();
  } catch (e) {
    if (e !== "cancel" && e !== "close") fail(e);
  }
}
const detail = ref<DormRow | null>(null);
const detailRows = ref<DormRow[]>([]);
const detailVisible = ref(false);
async function showDetail(row: DormRow) {
  try {
    if (props.view === "overview") {
      detail.value = {
        title: `${row.room.building} ${row.room.room_no} 入住详情`
      };
      let page = 1,
        total = 1;
      const items: DormRow[] = [];
      while (items.length < total) {
        const data = (
          await dormList("assignments", {
            building: row.room.building,
            page,
            page_size: 200
          })
        ).data;
        items.push(...data.items);
        total = data.total;
        page++;
        if (!data.items.length) break;
      }
      detailRows.value = items.filter(r => r.room_no === row.room.room_no);
    } else {
      detail.value = (await dormCheck(row.id || row.check_id)).data;
      detailRows.value = detail.value.occupants.map(i => ({ ...i }));
    }
    detailVisible.value = true;
  } catch (e) {
    fail(e);
  }
}
async function saveDetail() {
  if (!detail.value || saving.value) return;
  saving.value = true;
  try {
    detail.value = (
      await dormWrite("checks", {
        id: detail.value.id,
        room_id: detail.value.room_id,
        date: detail.value.date,
        version: detail.value.version,
        remark: detail.value.remark,
        photo: detail.value.photo,
        occupants: detailRows.value.map(i => ({
          student_id: i.student_id,
          status: i.status, can_use_in_portrait: i.can_use_in_portrait
        }))
      })
    ).data;
    detailRows.value = detail.value.occupants.map(i => ({ ...i }));
    message("查寝已更新，缺勤记录同步更新", { type: "success" });
    await refresh();
  } catch (e) {
    fail(e);
  } finally {
    saving.value = false;
  }
}
watch(
  () => props.view,
  () => reset()
);
watch(
  () => route.query.check_id,
  id => {
    query.check_id = String(id || "");
    refresh(true);
  }
);
watch(
  () => route.query.id,
  async id => {
    if (id && props.view === "checks") await showDetail({ id: String(id) });
  }
);
let reviewCreate = false;
async function openReviewCreate() {
  if (!reviewCreate) return;
  reviewCreate = false;
  if (can("check:manage")) await open("check");
  else fail(new Error("当前账号没有登记查寝的权限"));
}
useDutyReviewSource(params => {
  Object.assign(query, { date: params.date || "", class_name: params.class_name || "", check_id: "", keyword: "" });
  pagination.currentPage = 1;
  reviewCreate = params.open_create === "1" && props.view === "checks";
}, async () => { await refresh(true); await openReviewCreate(); });
onMounted(async () => {
  query.check_id = String(route.query.check_id || "");
  try {
    await Promise.all([loadOptions(), refresh()]);
    await openReviewCreate();
    if (route.query.id && props.view === "checks")
      await showDetail({ id: String(route.query.id) });
  } catch (e) {
    fail(e);
  }
});
</script>

<template>
  <div class="daily-page list-page">
    <PureTableBar
      :title="titles[view]"
      :table-key="`student-dormitory-${view}`"
      :columns="columns"
      @refresh="refresh()"
    >
      <template #buttons>
        <el-button
          data-list-action="create"
          v-if="view === 'overview' && can('room:manage')"
          type="primary"
          @click="open('room')"
          >新增宿舍</el-button
        >
        <template v-if="view === 'overview' && can('room:manage')">
          <el-button data-list-action="export" @click="downloadTemplate"
            >下载模板</el-button
          >
          <el-button data-list-action="import" @click="openImport"
            >导入宿舍</el-button
          >
        </template>
        <el-button
          data-action="primary"
          v-if="view === 'records' && can('checkin')"
          type="primary"
          @click="open('checkin')"
          >办理入住</el-button
        >
        <template v-if="view === 'records' && can('checkin')">
          <el-button data-list-action="export" @click="downloadTemplate"
            >下载模板</el-button
          >
          <el-button data-list-action="import" @click="openImport"
            >导入入住记录</el-button
          >
        </template>
        <el-button
          data-action="primary"
          v-if="view === 'stays' && can('stay:manage')"
          type="primary"
          @click="open('stay')"
          >登记留宿</el-button
        >
        <el-button
          data-action="primary"
          v-if="view === 'checks' && can('check:manage')"
          type="primary"
          @click="open('check')"
          >登记查寝</el-button
        >
      </template>
      <template #default="{ size, dynamicColumns }">
        <el-form inline :model="query" class="search-form list-filters">
          <el-form-item v-if="view !== 'overview'" label="关键字"
            ><el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入学生 / 学号 / 班级"
              class="w-55!"
              @keyup.enter="refresh(true)"
          /></el-form-item>
          <el-form-item
            v-if="['overview', 'records', 'checks', 'absences'].includes(view)"
            label="楼栋"
            ><el-select v-model="query.building" clearable class="w-40!"
              ><el-option
                v-for="b in buildings"
                :key="b"
                :label="b"
                :value="b" /></el-select
          ></el-form-item>
          <el-form-item v-if="view === 'overview'" label="性别"
            ><el-select v-model="query.gender" clearable class="w-28!"
              ><el-option label="男" value="男" /><el-option
                label="女"
                value="女" /></el-select
          ></el-form-item>
          <el-form-item v-if="view === 'overview'" label="状态"
            ><el-select v-model="query.status" clearable class="w-28!"
              ><el-option label="启用" value="启用" /><el-option
                label="停用"
                value="停用" /></el-select
          ></el-form-item>
          <el-form-item v-if="view === 'overview'" label="空位"
            ><el-select v-model="query.full" clearable class="w-32!"
              ><el-option label="有空位" value="no" /><el-option
                label="已满"
                value="yes" /></el-select
          ></el-form-item>
          <el-form-item
            v-if="view === 'records' || view === 'absences'"
            label="状态"
            ><el-select v-model="query.status" clearable class="w-32!"
              ><el-option
                v-for="s in view === 'records'
                  ? ['在住', '已退宿']
                  : statuses.slice(1)"
                :key="s"
                :label="s"
                :value="s" /></el-select
          ></el-form-item>
          <el-form-item
            v-if="view === 'checks' || view === 'absences'"
            label="日期"
            ><el-date-picker
              v-model="query.date"
              type="date"
              value-format="YYYY-MM-DD"
              class="date-picker"
          /></el-form-item>
          <el-form-item v-if="view === 'stays'" label="周末"
            ><el-date-picker
              v-model="query.weekend_friday"
              type="date"
              value-format="YYYY-MM-DD"
              class="date-picker"
          /></el-form-item>
          <el-form-item
            ><el-button
              data-list-query="search"
              type="primary"
              @click="refresh(true)"
              >查询</el-button
            ><el-button data-list-query="reset" @click="reset"
              >重置</el-button
            ></el-form-item
          >
        </el-form>
        <el-alert
          v-if="query.check_id"
          title="当前仅显示指定查寝的缺勤记录，重置可恢复全部。"
          type="info"
          :closable="false"
          class="mb-2"
        />
        <ReListTable
          list-key="DormitoryPage-0"
          engine="pure"
          :list-refresh="refresh"
          stripe
          adaptive
          align-whole="center"
          showOverflowTooltip
          table-layout="auto"
          row-key="id"
          :loading="loading"
          :size="size"
          :data="rows"
          :columns="dynamicColumns"
          :pagination="pagination"
          :header-cell-style="headerStyle"
          :adaptiveConfig="{ offsetBottom: 108 }"
          @page-size-change="pageSize"
          @page-current-change="pageCurrent"
        >
          <template #occupancy="{ row }"
            >{{ row.occupied }} / {{ row.room.bed_count }}</template
          >
          <template #rate="{ row }">{{ row.rate }}%</template>
          <template #classes="{ row }">{{
            row.classes.join("、") || "—"
          }}</template>
          <template #teachers="{ row }">{{
            row.homeroom_teachers.join("、") || "—"
          }}</template>
          <template #operation="{ row }">
            <el-button
              data-action="view"
              v-if="view === 'overview' || view === 'checks'"
              link
              type="primary"
              @click="showDetail(row)"
              >详情</el-button
            >
            <el-button
              data-list-action="edit"
              v-if="view === 'overview' && can('room:manage')"
              link
              type="primary"
              @click="open('room', row)"
              >编辑</el-button
            >
            <el-button
              data-list-action="delete"
              v-if="view === 'overview' && can('room:manage')"
              link
              type="danger"
              @click="removeRoom(row)"
              >删除</el-button
            >
            <template v-if="view === 'records' && row.status === '在住'"
              ><el-button
                data-action="edit"
                v-if="can('transfer')"
                link
                type="primary"
                @click="open('transfer', row)"
                >调宿</el-button
              ><el-button
                data-action="warning"
                v-if="can('checkout')"
                link
                type="danger"
                @click="checkout(row)"
                >退宿</el-button
              ></template
            >
            <template v-if="view === 'stays' && canWrite"
              ><el-button
                data-list-action="edit"
                link
                type="primary"
                @click="open('stay', row)"
                >编辑</el-button
              ><el-button
                data-list-action="delete"
                link
                type="danger"
                @click="cancelStay(row)"
                >删除</el-button
              ></template
            >
            <el-button
              data-action="edit"
              v-if="view === 'checks'"
              link
              type="warning"
              @click="
                router.push({
                  path: '/students/dormitory/absences',
                  query: { check_id: row.id },
                })
              "
              >缺勤</el-button
            >
            <el-button
              data-action="view"
              v-if="view === 'absences'"
              link
              type="primary"
              @click="
                router.push({
                  path: '/students/dormitory/checks',
                  query: { id: row.check_id },
                })
              "
              >查看查寝</el-button
            >
          </template>
        </ReListTable>
      </template>
    </PureTableBar>
    <el-dialog
      v-model="importVisible"
      :title="importingCheckIn ? '导入入住' : '导入宿舍'"
      width="640px"
      :close-on-click-modal="!importing"
      :close-on-press-escape="!importing"
      :show-close="!importing"
    >
      <el-alert type="info" :closable="false" show-icon>
        {{
          importingCheckIn
            ? "一行一名学生入住一个已有床位。学号、楼栋、房间号、床位号、入住日期必填，姓名选填。按学号匹配学生，按楼栋、房间号和床位号匹配床位。已在住或床位已占用时整批不导入。最多 2000 行、5MB。"
            : "一行一间宿舍，楼栋、楼层、房间号、性别、床位数必填，宿管选填。自动生成床位，仅新增，不覆盖已有宿舍。整批校验通过才保存；最多 2000 行、5MB。"
        }}
      </el-alert>
      <div class="my-4">
        <el-button data-list-action="export" @click="downloadTemplate"
          >下载模板</el-button
        >
        <el-button
          data-action="import"
          type="primary"
          :loading="importing"
          @click="importInput?.click()"
          >选择文件并导入</el-button
        >
        <input
          ref="importInput"
          type="file"
          accept=".xlsx"
          hidden
          @change="uploadRooms"
        />
      </div>
      <template v-if="importResult">
        <el-alert
          :type="importResult.failed ? 'error' : 'success'"
          :closable="false"
          :title="
            importResult.failed
              ? `校验失败，整批未导入（${importResult.failed} 行存在问题）`
              : importingCheckIn
                ? `成功新增 ${importResult.created} 条入住记录`
                : `成功新增 ${importResult.created} 间宿舍`
          "
        />
        <ReListTable
          list-key="DormitoryPage-1"
          :list-controls="false"
          v-if="importResult.errors.length"
          :data="importResult.errors"
          max-height="300"
        >
          <el-table-column prop="row" label="Excel 行号" width="100" />
          <el-table-column prop="message" label="错误原因" />
        </ReListTable>
        <el-button
          data-action="export"
          v-if="importResult.errors.length"
          class="mt-4"
          @click="downloadImportErrors"
          >下载错误明细</el-button
        >
      </template>
    </el-dialog>
    <el-dialog
      :model-value="Boolean(modal)"
      :title="dialogTitle"
      width="680px"
      append-to-body
      @close="modal = ''"
    >
      <el-form label-width="95px">
        <template v-if="modal === 'room'">
          <el-form-item label="楼栋" required
            ><el-input v-model="form.building" maxlength="128"
          /></el-form-item>
          <el-form-item label="楼层" required
            ><el-input v-model="form.floor" maxlength="32"
          /></el-form-item>
          <el-form-item label="房间号" required
            ><el-input v-model="form.room_no" maxlength="64"
          /></el-form-item>
          <el-form-item label="性别" required
            ><el-radio-group v-model="form.gender"
              ><el-radio value="男">男</el-radio
              ><el-radio value="女">女</el-radio></el-radio-group
            ></el-form-item
          >
          <el-form-item label="床位数" required
            ><el-input-number v-model="form.bed_count" :min="1" :max="100"
          /></el-form-item>
          <el-form-item label="班级">
            <div
              v-for="(binding, index) in form.bindings"
              :key="index"
              class="class-binding"
            >
              <el-select
                v-model="binding.class_id"
                filterable
                placeholder="选择班级"
                @change="onBindingClass(binding)"
              >
                <el-option
                  v-for="item in options.classes"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
              <el-select
                v-model="binding.head_teacher_id"
                filterable
                clearable
                placeholder="班主任"
              >
                <el-option
                  v-for="item in options.teachers"
                  :key="item.value"
                  :label="item.label"
                  :value="item.value"
                />
              </el-select>
              <el-button
                data-list-action="delete"
                link
                type="danger"
                @click="form.bindings.splice(index, 1)"
                >移除</el-button
              >
            </div>
            <el-button
              data-list-action="create"
              link
              type="primary"
              @click="addBinding"
              >添加班级</el-button
            >
            <p class="binding-hint">
              一间宿舍可以绑定多个班级，办理入住不限班级。
            </p>
          </el-form-item>
          <el-form-item label="宿管"
            ><el-select
              v-model="form.manager"
              filterable
              allow-create
              default-first-option
              clearable
              class="w-full"
              placeholder="选择教师或直接填写宿管姓名"
              ><el-option
                v-for="name in managerOptions"
                :key="name"
                :label="name"
                :value="name" /></el-select
          ></el-form-item>
          <el-form-item label="状态" required
            ><el-radio-group v-model="form.status"
              ><el-radio value="启用">启用</el-radio
              ><el-radio value="停用">停用</el-radio></el-radio-group
            ></el-form-item
          >
        </template>
        <el-form-item v-if="modal === 'checkin'" label="学生" required
          ><el-select
            v-model="form.student_id"
            filterable
            remote
            :remote-method="(keyword: string) => searchStudents(keyword, true)"
            class="w-full"
            placeholder="搜索已启用、已入学且未分配宿舍的学生，不限班级"
            ><el-option
              v-for="s in students.filter((s) => s.lodging !== 'boarding')"
              :key="s.student_id"
              :label="studentOptionLabel(s)"
              :value="s.student_id"
          /></el-select>
          <p v-if="checkinHint" class="checkin-hint">{{ checkinHint }}</p>
        </el-form-item>
        <template v-if="['checkin', 'transfer', 'check'].includes(modal)">
          <el-form-item label="宿舍" required
            ><el-select
              v-model="form.room_id"
              filterable
              class="w-full"
              @change="
                form.bed_id = '';
                modal === 'check' && loadRoster();
              "
              ><el-option
                v-for="r in options.rooms.filter(
                  (r) => r.room.status === '启用',
                )"
                :key="r.room.id"
                :label="`${r.room.building} ${r.room.room_no}（${r.room.gender}）`"
                :value="r.room.id" /></el-select
          ></el-form-item>
          <el-form-item v-if="modal !== 'check'" label="床位" required
            ><el-select v-model="form.bed_id" class="w-full"
              ><el-option
                v-for="b in beds"
                :key="b.id"
                :label="`${b.bed_no}号床`"
                :value="b.id" /></el-select
          ></el-form-item>
        </template>
        <template v-if="modal === 'stay'">
          <el-form-item label="留宿学生" required
            ><el-select
              v-model="form.student_ids"
              multiple
              filterable
              remote
              :remote-method="searchStudents"
              :disabled="Boolean(form.id)"
              class="w-full"
              placeholder="可多选，搜索姓名或学号"
              ><el-option
                v-for="s in stayStudents"
                :key="s.student_id"
                :label="`${s.student_name}（${s.class_name}）`"
                :value="s.student_id" /></el-select
          ></el-form-item>
          <el-form-item label="周末周五" required
            ><el-date-picker
              v-model="form.weekend_friday"
              type="date"
              value-format="YYYY-MM-DD"
              :disabled-date="(d: Date) => d.getDay() !== 5"
          /></el-form-item>
        </template>
        <el-form-item
          v-if="modal === 'transfer' || modal === 'stay'"
          :label="modal === 'transfer' ? '调宿原因' : '备注'"
          :required="modal === 'transfer'"
          ><el-input v-model="form.reason" type="textarea" maxlength="500"
        /></el-form-item>
        <template v-if="modal === 'check'">
          <el-form-item label="查寝日期" required
            ><el-date-picker
              v-model="form.date"
              type="date"
              value-format="YYYY-MM-DD"
              :disabled-date="(d: Date) => d.getTime() > Date.now()"
              @change="loadRoster"
          /></el-form-item>
          <el-form-item label="备注"
            ><el-input v-model="form.remark" type="textarea" maxlength="500"
          /></el-form-item>
          <ReListTable
            list-key="DormitoryPage-2"
            :list-controls="false"
            v-loading="rosterLoading"
            :data="form.occupants"
            stripe
            ><el-table-column
              prop="student_name"
              label="学生" /><el-table-column
              prop="class_name"
              label="班级" /><el-table-column
              prop="bed_no"
              label="床位"
              width="70" /><el-table-column label="状态" width="140"
              ><template #default="{ row }"
                ><el-select v-model="row.status"
                  ><el-option
                    v-for="s in statuses"
                    :key="s"
                    :label="s"
                    :value="s" /></el-select></template></el-table-column
          ><el-table-column label="纳入学生画像" width="125"><template #default="{ row }"><el-checkbox v-model="row.can_use_in_portrait" /></template></el-table-column></ReListTable>
        </template>
      </el-form>
      <template #footer
        ><el-button data-action="neutral" @click="modal = ''">取消</el-button
        ><el-button
          data-action="primary"
          type="primary"
          :loading="saving"
          :disabled="rosterLoading"
          @click="submit"
          >保存</el-button
        ></template
      >
    </el-dialog>
    <el-dialog
      v-model="detailVisible"
      :title="detail?.title || '查寝详情'"
      width="920px"
      append-to-body
    >
      <ReListTable
        list-key="DormitoryPage-3"
        :list-controls="false"
        :data="detailRows"
        stripe
        ><el-table-column prop="student_name" label="学生" /><el-table-column
          prop="student_no"
          label="学号"
        /><el-table-column prop="class_name" label="班级" /><el-table-column
          prop="bed_no"
          label="床位"
          width="70"
        /><el-table-column
          v-if="view === 'overview'"
          prop="check_in_date"
          label="入住日期"
        /><el-table-column v-if="view === 'checks'" label="纳入学生画像" width="125"><template #default="{ row }"><el-checkbox v-model="row.can_use_in_portrait" :disabled="view !== 'checks' || !canWrite" /></template></el-table-column><el-table-column prop="status" label="状态" width="145"
          ><template #default="{ row }"
            ><el-select
              v-if="view === 'checks' && canWrite"
              v-model="row.status"
              ><el-option
                v-for="s in statuses"
                :key="s"
                :label="s"
                :value="s" /></el-select
            ><span v-else>{{ row.status }}</span></template
          ></el-table-column
        ></ReListTable
      >
      <template #footer
        ><el-button data-action="neutral" @click="detailVisible = false">关闭</el-button
        ><el-button
          data-action="primary"
          v-if="view === 'checks' && canWrite"
          type="primary"
          :loading="saving"
          @click="saveDetail"
          >保存点名</el-button
        ></template
      >
    </el-dialog>
  </div>
</template>
<style scoped>
.daily-page {
  padding: 18px;
}

.search-form {
  margin-bottom: 4px;
}

.date-picker {
  width: 180px !important;
}

.w-full {
  width: 100%;
}

.checkin-hint {
  margin: 6px 0 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--el-color-warning);
}

.class-binding {
  display: grid;
  grid-template-columns: 1fr 1fr auto;
  gap: 8px;
  width: 100%;
  margin-bottom: 8px;
}

.binding-hint {
  margin: 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}
</style>
