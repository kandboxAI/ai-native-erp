<script setup lang="ts">
import LocationSelect from "@plugins/inv/web/src/components/LocationSelect.vue";
import { computed, onMounted, reactive, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import {
  createPatrolPoint,
  deletePatrolPoint,
  getPatrolPoints,
  updatePatrolPoint,
  type PatrolPoint,
} from "@plugins/edu/web/src/api/eduPatrol";
import { getHttpErrorMessage } from "@/utils/http/index";

defineOptions({ name: "LogisticsPatrolPoints" });

const props = defineProps<{ student?: boolean; embedded?: boolean }>();
const emit = defineEmits<{ changed: [] }>();
const userStore = useUserStoreHook();
const canCreate = computed(() =>
  userStore.permissions.includes(
    props.student ? "student_patrol_point:create" : "patrol_point:create",
  ),
);
const canUpdate = computed(() =>
  userStore.permissions.includes(
    props.student ? "student_patrol_point:update" : "patrol_point:update",
  ),
);
const canDelete = computed(() =>
  userStore.permissions.includes(
    props.student ? "student_patrol_point:delete" : "patrol_point:delete",
  ),
);
const loading = ref(false);
const saving = ref(false);
const rows = ref<PatrolPoint[]>([]);
const total = ref(0);
const visible = ref(false);
const editingId = ref("");
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  is_active: undefined as boolean | undefined,
});
const form = reactive({
  location_id: null as string | null,
  org_id: null as string | null,
  location_name: "",
  latitude: 0,
  longitude: 0,
  radius_m: 200,
  sort_no: 0,
  is_active: true,
});

async function load() {
  loading.value = true;
  try {
    const { data } = await getPatrolPoints(
      Object.fromEntries(
        Object.entries(query).filter(
          ([, value]) => value !== "" && value !== undefined,
        ),
      ),
      props.student,
    );
    rows.value = data.list;
    total.value = data.total;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editingId.value = "";
  Object.assign(form, {
    location_id: null,
    org_id: null,
    location_name: "",
    latitude: 0,
    longitude: 0,
    radius_m: 200,
    sort_no: 0,
    is_active: true,
  });
  visible.value = true;
}

function openEdit(row: any) {
  editingId.value = row.id;
  Object.assign(form, {
    location_id: row.location_id,
    org_id: row.org_id,
    location_name: row.location_name || row.point_name,
    latitude: row.latitude,
    longitude: row.longitude,
    radius_m: row.radius_m,
    sort_no: row.sort_no,
    is_active: row.is_active,
  });
  visible.value = true;
}

async function save() {
  if (!form.location_id)
    return ElMessage.warning("请选择统一位置（坐标系须为 GCJ-02）");
  saving.value = true;
  try {
    const payload = {
      org_id: form.org_id,
      location_id: form.location_id,
      radius_m: form.radius_m,
      sort_no: form.sort_no,
      is_active: form.is_active,
    };
    if (editingId.value)
      await updatePatrolPoint(editingId.value, payload, props.student);
    else await createPatrolPoint(payload, props.student);
    ElMessage.success("保存成功");
    visible.value = false;
    await load();
    emit("changed");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  } finally {
    saving.value = false;
  }
}

async function remove(row: any) {
  try {
    await ElMessageBox.confirm(
      `删除后手机端将不再显示“${row.point_name}”，历史记录仍会保留。确认删除？`,
      "移除巡查配置",
      {
        confirmButtonClass: "app-button-danger",
        type: "warning",
      },
    );
    await deletePatrolPoint(row.id, props.student);
    ElMessage.success("巡查配置已移除");
    await load();
    emit("changed");
  } catch (error: any) {
    if (error !== "cancel") ElMessage.error(getHttpErrorMessage(error));
  }
}

function resetQuery() {
  Object.assign(query, { page: 1, keyword: "", is_active: undefined });
  load();
}

onMounted(load);
</script>

<template>
  <ReListPresentation>
    <div class="patrol-page list-page list-presentation-container">
      <section class="list-section">
        <ReListHeading v-if="!props.embedded" data-list-key="points-0">
          <template #title>巡查配置</template>
        </ReListHeading>
        <section class="list-query-panel">
          <el-alert
            :title="props.student
              ? '启用且使用高德坐标的统一位置可直接巡查，默认半径为 200 米。此处仅调整专属半径或停用巡查位置。'
              : '普通巡查可直接使用启用的高德坐标位置，默认半径为 200 米。新增电梯或更换打卡位置时，请从此处已启用的巡查位置中选择。'"
            type="info"
            :closable="false"
          />
          <el-form inline class="filters list-filters" @submit.prevent="load">
            <el-form-item label="位置名称">
              <el-input
                v-model="query.keyword"
                clearable
                placeholder="请输入位置名称"
                @keyup.enter="load"
              />
            </el-form-item>
            <el-form-item label="状态">
              <el-select
                v-model="query.is_active"
                clearable
                style="width: 120px"
              >
                <el-option label="启用" :value="true" />
                <el-option label="停用" :value="false" />
              </el-select>
            </el-form-item>
            <el-form-item class="list-query-actions">
              <el-button data-list-query="search" type="primary" @click="load"
                >查询</el-button
              >
              <el-button data-list-query="reset" @click="resetQuery"
                >重置</el-button
              >
            </el-form-item>
          </el-form>

          <ReListTable
            :list-heading="false"
            list-key="points-0"
            :list-refresh="load"
            v-loading="loading"
            :data="rows"
            stripe
          >
            <el-table-column prop="point_name" label="位置名称" min-width="180">
              <template #default="{ row }">
                {{ row.location_name || row.point_name }}
                <el-tag v-if="!row.location_id" type="warning" size="small"
                  >待关联统一位置</el-tag
                >
              </template>
            </el-table-column>
            <el-table-column prop="latitude" label="经纬度" min-width="210">
              <template #default="{ row }"
                >{{ row.latitude }}, {{ row.longitude }}</template
              >
            </el-table-column>
            <el-table-column prop="radius_m" label="有效半径" width="110">
              <template #default="{ row }">{{ row.radius_m }} 米</template>
            </el-table-column>
            <el-table-column prop="is_active" label="状态" width="90">
              <template #default="{ row }">
                <el-tag :type="row.is_active ? 'success' : 'info'">{{
                  row.is_active ? "启用" : "停用"
                }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="操作" width="150" fixed="right">
              <template #default="{ row }">
                <el-button
                  data-list-action="edit"
                  v-if="canUpdate"
                  link
                  type="primary"
                  @click="openEdit(row)"
                  >编辑</el-button
                >
                <el-button
                  data-list-action="delete"
                  v-if="canDelete"
                  link
                  type="danger"
                  @click="remove(row)"
                  >移除配置</el-button
                >
              </template>
            </el-table-column>

            <template #list-actions
              ><el-button
                data-list-action="create"
                v-if="canCreate"
                type="primary"
                @click="openCreate"
                >设置巡查规则</el-button
              ></template
            >

            <template #list-pagination
              ><ReListPagination
                v-model:current-page="query.page"
                v-model:page-size="query.page_size"
                class="pagination"
                :total="total"
                @change="load"
            /></template>
          </ReListTable>
        </section>
      </section>

      <el-dialog
        v-model="visible"
        :title="editingId ? '编辑巡查规则' : '设置巡查规则'"
        width="min(640px, calc(100vw - 32px))"
        align-center
        destroy-on-close
      >
        <el-form label-width="100px">
          <el-form-item label="统一位置" required>
            <LocationSelect
              v-model="form.location_id"
              :org-id="editingId ? form.org_id : null"
              :selected-label="form.location_name"
              :permission-key="
                (props.student ? 'student_patrol_point' : 'patrol_point') +
                (editingId ? ':update' : ':create')
              "
              @select="
                (row) => {
                  if (row) {
                    form.latitude = Number(row.latitude);
                    form.longitude = Number(row.longitude);
                    form.org_id = row.org_id;
                    form.location_name = row.location_name;
                  }
                }
              "
            />
          </el-form-item>
          <el-form-item v-if="form.location_id" label="经纬度"
            ><span
              >{{ form.longitude }}, {{ form.latitude }}</span
            ></el-form-item
          >
          <el-alert
            title="名称、说明和坐标统一在「系统管理 → 位置信息」维护。"
            type="info"
            :closable="false"
            style="margin-bottom: 16px"
          />
          <el-form-item label="有效半径" required
            ><el-input-number
              v-model="form.radius_m"
              :min="20"
              :max="2000"
              :step="10"
            /><span class="unit">米</span></el-form-item
          >
          <el-form-item label="排序"
            ><el-input-number v-model="form.sort_no" :min="0" :max="9999"
          /></el-form-item>
          <el-form-item label="启用"
            ><el-switch v-model="form.is_active"
          /></el-form-item>
        </el-form>
        <template #footer>
          <el-button data-action="neutral" @click="visible = false"
            >取消</el-button
          >
          <el-button
            data-action="primary"
            type="primary"
            :loading="saving"
            @click="save"
            >保存</el-button
          >
        </template>
      </el-dialog>
    </div>
  </ReListPresentation>
</template>

<style scoped>
.unit {
  margin-left: 10px;
  color: var(--el-text-color-secondary);
}
</style>
