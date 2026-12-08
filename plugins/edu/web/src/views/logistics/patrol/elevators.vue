<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import { useUserStoreHook } from "@/store/modules/user";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  deletePatrolElevator,
  listElevatorLocations,
  listElevatorManagers,
  listPatrolElevators,
  savePatrolElevator,
  type ElevatorDevice,
  type ElevatorLocationOption,
  type ElevatorManagerOption
} from "@plugins/edu/web/src/api/eduPatrol";

const user = useUserStoreHook();
const canCreate = computed(() => user.permissions.includes("patrol_point:create"));
const canEdit = computed(() => user.permissions.includes("patrol_point:update"));
const canDelete = computed(() => user.permissions.includes("patrol_point:delete"));
const deletingId = ref("");
const rows = ref<ElevatorDevice[]>([]);
const total = ref(0);
const loading = ref(false);
const saving = ref(false);
const editing = ref<ElevatorDevice>();
const visible = ref(false);
const locations = ref<ElevatorLocationOption[]>([]);
const locationsLoading = ref(false);
const locationsError = ref("");
let locationRequest = 0;
const managers = ref<ElevatorManagerOption[]>([]);
const selectedManager = ref<ElevatorManagerOption>();
const managersLoading = ref(false);
const moreManagers = ref(false);
let managerRequest = 0;
const page = reactive({ page: 1, page_size: 20 });
const form = reactive({
  location_id: null as string | null,
  elevator_name: "",
  equipment_no: "",
  ledger_no: "",
  manager_user_id: "",
  is_active: true,
});
const managerOptions = computed(() => {
  const selected = selectedManager.value;
  return selected && !managers.value.some(item => item.user_id === selected.user_id)
    ? [selected, ...managers.value]
    : managers.value;
});
const originalLocation = computed(() => {
  const row = editing.value;
  if (!row || form.location_id !== row.location_id ||
      locations.value.some(item => item.location_id === row.location_id)) return null;
  return { id: row.location_id, label: row.location_name ? `${row.location_name}（原绑定）` : "原打卡位置" };
});
const emptyLocationText = computed(() =>
  locationsError.value ? "巡查位置加载失败" :
    locations.value.length ? "未找到匹配的巡查位置" : "暂无已启用的巡查位置"
);

async function loadLocations() {
  if (!visible.value || locationsLoading.value) return;
  const request = ++locationRequest;
  locationsLoading.value = true;
  locationsError.value = "";
  try {
    const { data } = await listElevatorLocations(editing.value?.id);
    if (request === locationRequest) locations.value = data.items;
  } catch (error) {
    if (request !== locationRequest) return;
    locations.value = [];
    locationsError.value = getHttpErrorMessage(error, "巡查位置加载失败，请重新打开下拉重试");
    ElMessage.error(locationsError.value);
  } finally {
    if (request === locationRequest) locationsLoading.value = false;
  }
}

function resetManagerOptions() {
  managerRequest++;
  managers.value = [];
  managersLoading.value = false;
  moreManagers.value = false;
}

watch(visible, active => {
  if (!active) {
    locationRequest++;
    locationsLoading.value = false;
    resetManagerOptions();
  }
});

function locationChanged() {
  resetManagerOptions();
  if (!editing.value) {
    form.manager_user_id = "";
    selectedManager.value = undefined;
  }
}

async function loadManagers(keyword = "") {
  if (!form.location_id || !visible.value) return;
  const request = ++managerRequest;
  managersLoading.value = true;
  try {
    const { data } = await listElevatorManagers({
      location_id: form.location_id,
      elevator_id: editing.value?.id,
      keyword: keyword.trim(),
    });
    if (request !== managerRequest) return;
    managers.value = data.items;
    moreManagers.value = data.has_more;
  } catch (error) {
    if (request !== managerRequest) return;
    managers.value = [];
    moreManagers.value = false;
    ElMessage.error(getHttpErrorMessage(error, "负责人账号加载失败"));
  } finally {
    if (request === managerRequest) managersLoading.value = false;
  }
}

function managerChanged(id?: string) {
  selectedManager.value = managerOptions.value.find(item => item.user_id === id);
}

async function load() {
  loading.value = true;
  try {
    const { data } = await listPatrolElevators(page);
    rows.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "电梯档案加载失败"));
  } finally {
    loading.value = false;
  }
}

async function remove(row: ElevatorDevice) {
  if (deletingId.value) return;
  deletingId.value = row.id;
  try {
    await ElMessageBox.confirm(
      `确认删除“${row.elevator_name}”？删除后将从电梯档案和打卡候选中移除，历史巡查记录仍可查阅和导出。`,
      "删除电梯档案",
      {
        type: "warning",
        confirmButtonText: "删除",
        cancelButtonText: "取消",
        confirmButtonClass: "app-button-danger",
      },
    );
    await deletePatrolElevator(row.id);
    ElMessage.success("电梯档案已删除");
    if (rows.value.length === 1 && page.page > 1) page.page--;
    await load();
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error, "删除电梯档案失败"));
  } finally {
    deletingId.value = "";
  }
}

function open(row?: ElevatorDevice) {
  locations.value = [];
  locationsError.value = "";
  resetManagerOptions();
  editing.value = row;
  form.location_id = row?.location_id ?? null;
  form.elevator_name = row?.elevator_name ?? "";
  form.equipment_no = row?.equipment_no ?? "";
  form.ledger_no = row?.ledger_no ?? "";
  form.manager_user_id = row?.manager_user_id ?? "";
  selectedManager.value = row?.manager_user_id
    ? { user_id: row.manager_user_id, display_name: row.manager_name }
    : undefined;
  form.is_active = row?.is_active ?? true;
  visible.value = true;
  void loadLocations();
}

async function save() {
  if (saving.value) return;
  const payload = {
    location_id: form.location_id,
    elevator_name: form.elevator_name.trim(),
    equipment_no: form.equipment_no.trim() || undefined,
    ledger_no: form.ledger_no.trim() || undefined,
    manager_user_id: form.manager_user_id && form.manager_user_id !== editing.value?.manager_user_id
      ? form.manager_user_id
      : undefined,
    is_active: form.is_active,
  };
  if (!payload.location_id || !payload.elevator_name || (!editing.value && !payload.manager_user_id)) {
    ElMessage.warning("请填写电梯档案的必填项");
    return;
  }
  if (payload.location_id !== editing.value?.location_id &&
      !locations.value.some(item => item.location_id === payload.location_id)) {
    ElMessage.warning("请选择已启用的巡查位置");
    return;
  }
  saving.value = true;
  try {
    await savePatrolElevator(editing.value?.id || "", { ...payload, location_id: payload.location_id });
    visible.value = false;
    ElMessage.success("电梯档案已保存");
    await load();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "电梯档案保存失败"));
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>

<template>
  <ReListPresentation>
    <ReListTable v-loading="loading" :data="rows" :list-heading="false" list-key="patrol-elevators" :list-refresh="load">
      <el-table-column prop="elevator_name" label="电梯名称" min-width="140" />
      <el-table-column prop="equipment_no" label="设备编号" min-width="120" show-overflow-tooltip />
      <el-table-column prop="ledger_no" label="台账编号" min-width="120" show-overflow-tooltip />
      <el-table-column prop="location_name" label="打卡位置" min-width="130" />
      <el-table-column prop="manager_name" label="负责人" min-width="100" />
      <el-table-column label="状态" width="86">
        <template #default="{ row }">{{ row.is_active ? "启用" : "停用" }}</template>
      </el-table-column>
      <el-table-column v-if="canEdit || canDelete" fixed="right" label="操作" :width="canEdit && canDelete ? 130 : 80">
        <template #default="{ row }">
          <el-button v-if="canEdit" type="primary" link @click="open(row as ElevatorDevice)">编辑</el-button>
          <el-button
            v-if="canDelete" type="danger" link data-list-action="delete"
            :loading="deletingId === row.id" :disabled="!!deletingId"
            @click="remove(row as ElevatorDevice)"
          >删除</el-button>
        </template>
      </el-table-column>
      <template #list-actions>
        <ActionButton v-if="canCreate" intent="create" @click="open()">新增电梯</ActionButton>
      </template>
      <template #list-pagination>
        <ListPagination v-model:current-page="page.page" v-model:page-size="page.page_size" :total="total" @change="load" />
      </template>
    </ReListTable>

    <el-dialog v-model="visible" :title="editing ? '编辑电梯' : '新增电梯'" width="min(520px, 96vw)" append-to-body>
      <el-form label-width="90px" @submit.prevent="save">
        <el-form-item label="电梯名称" required><el-input v-model="form.elevator_name" maxlength="128" /></el-form-item>
        <el-form-item label="设备编号">
          <el-input v-model="form.equipment_no" maxlength="64" :placeholder="editing ? '留空保留原编号' : '填写已有设备编号，留空自动生成'" />
        </el-form-item>
        <el-form-item label="台账编号">
          <el-input v-model="form.ledger_no" maxlength="64" :placeholder="editing ? '留空保留原编号' : '填写已有台账编号，留空自动生成'" />
        </el-form-item>
        <el-form-item label="打卡位置" required>
          <el-select
            v-model="form.location_id"
            filterable
            :loading="locationsLoading"
            :disabled="saving"
            placeholder="搜索并选择巡查位置"
            :no-data-text="emptyLocationText"
            @change="locationChanged"
            @visible-change="active => active && loadLocations()"
          >
            <el-option v-if="originalLocation" :label="originalLocation.label" :value="originalLocation.id" disabled />
            <el-option
              v-for="item in locations"
              :key="item.location_id"
              :label="`${item.location_name} · ${item.radius_m} 米`"
              :value="item.location_id"
            />
          </el-select>
          <el-text v-if="!locationsLoading && (locationsError || !locations.length)" type="info" size="small">
            {{
              locationsError ||
              (originalLocation ? "可保留原位置。更换前请先到巡查位置设置规则。" : "请先到巡查位置设置巡查规则")
            }}
          </el-text>
        </el-form-item>
        <el-form-item label="负责人" :required="!editing">
          <el-select
            v-model="form.manager_user_id"
            filterable
            remote
            :clearable="!!editing"
            :loading="managersLoading"
            :disabled="!form.location_id || saving"
            :remote-method="loadManagers"
            :placeholder="!form.location_id ? '请先选择打卡位置' : '搜索并选择后勤科账号'"
            no-data-text="暂无符合条件的后勤科账号"
            @change="managerChanged"
            @visible-change="active => active && loadManagers()"
          >
            <el-option
              v-for="item in managerOptions"
              :key="item.user_id"
              :value="item.user_id"
              :label="item.department_name ? `${item.display_name}（${item.department_name}）` : item.display_name"
            />
            <template v-if="moreManagers" #footer>输入姓名搜索更多账号</template>
          </el-select>
          <el-text v-if="editing && !editing.manager_user_id" type="info" size="small">
            已登记负责人 {{ editing.manager_name }}（历史手填）。可选择后勤科账号关联。
          </el-text>
          <el-text v-else-if="editing" type="info" size="small">清空选择后保存，保留原负责人。</el-text>
        </el-form-item>
        <el-form-item label="启用"><el-switch v-model="form.is_active" /></el-form-item>
        <div class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button :disabled="saving" @click="visible = false">取消</el-button>
            <el-button type="primary" native-type="submit" :loading="saving">保存</el-button>
          </div>
        </div>
      </el-form>
    </el-dialog>
  </ReListPresentation>
</template>

