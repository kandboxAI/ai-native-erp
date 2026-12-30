<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import {
  batchReadGrants,
  deleteGrant,
  listGrants,
  listBusinessKnowledgeMembers,
  listPositionKnowledgeMembers,
  type BusinessKnowledgeMember,
  type PositionKnowledgeMember,
  listSubjects,
  setDocumentInheritance,
  checkKnowledgeAccess,
  getBaseGovernance,
  addBaseOperationGrants,
  removeBaseOperationGrant,
  type BaseOperationGrant,
  type KnowledgeAccessCheck,
  type Base,
  type Document,
  type Grant,
  type Subject,
} from "@plugins/knowledge/web/src/api/knowledge";
import { getHttpErrorMessage } from "@/utils/http";

const emit = defineEmits<{ changed: [] }>();
const visible = ref(false);
const loading = ref(false);
const base = ref<Base>();
const documents = ref<Document[]>([]);
const grants = ref<Grant[]>([]);
const operationGrants = ref<BaseOperationGrant[]>([]);
const positionMembers = ref<PositionKnowledgeMember[]>([]);
const businessMembers = ref<BusinessKnowledgeMember[]>([]);
const isManagedByOwner = ref(false);
const isFinanceBase = ref(false);
const permission = ref<"read" | BaseOperationGrant["operation_key"]>("read");
const permissionLabel = computed(
  () =>
    ({ read: "读取", contribute: "编辑", manage: "管理" })[permission.value],
);
const displayedBusinessMembers = computed(() =>
  businessMembers.value.filter((row) =>
    row.permissions.includes(permission.value),
  ),
);
const permissionSummary = (permissions: BusinessKnowledgeMember["permissions"]) =>
  permissions
    .map((key) => ({ read: "读取", contribute: "编辑", manage: "管理" })[key])
    .join(" / ");
const displayedGrants = computed(() =>
  permission.value === "read"
    ? grants.value
    : operationGrants.value.filter(
        (row) => row.operation_key === permission.value,
      ),
);
const grantsLoaded = ref(false);
const subjects = ref<{
  users: Subject[];
  roles: Subject[];
  departments: Subject[];
}>({
  users: [],
  roles: [],
  departments: [],
});
const userIds = ref<string[]>([]);
const roleIds = ref<string[]>([]);
const departmentIds = ref<string[]>([]);
const operation = ref<"grant" | "revoke">("grant");
const batchMode = ref(false);
const checkUserId = ref("");
const accessCheck = ref<KnowledgeAccessCheck>();
async function checkAccess() {
  if (!singleDocument.value || !checkUserId.value) return;
  accessCheck.value = undefined;
  await run(async () => {
    accessCheck.value = (
      await checkKnowledgeAccess(singleDocument.value!.id, checkUserId.value)
    ).data;
  });
}
const singleDocument = computed(() =>
  !batchMode.value && documents.value.length === 1
    ? documents.value[0]
    : undefined,
);
const isBatch = computed(() => batchMode.value);
const title = computed(() =>
  base.value
    ? "知识库权限设置"
    : isBatch.value
      ? `批量读取授权 · 已选 ${documents.value.length} 份文档`
      : `读取授权：${singleDocument.value?.document_name || ""}`,
);
const target = computed(() =>
  base.value
    ? { knowledge_base_id: base.value.id }
    : { document_id: singleDocument.value?.id },
);
const subjectLabel = (row: Grant | BaseOperationGrant) =>
  (row.user_id
    ? subjects.value.users
    : row.department_id
      ? subjects.value.departments
      : subjects.value.roles
  ).find(
    (item) => item.id === (row.user_id || row.role_id || row.department_id),
  )?.label || "不可见或已停用的对象";

async function run(action: () => Promise<void>) {
  loading.value = true;
  try {
    await action();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "授权操作失败"));
  } finally {
    loading.value = false;
  }
}

async function refreshGrants() {
  grantsLoaded.value = false;
  const targetBaseId = base.value?.id || singleDocument.value?.knowledge_base_id;
  if (targetBaseId) {
    const businessReply = await listBusinessKnowledgeMembers(targetBaseId);
    isManagedByOwner.value = businessReply.data.is_managed_by_owner;
    isFinanceBase.value = businessReply.data.owner_key === "mini.finance";
    businessMembers.value = businessReply.data.members;
  } else {
    isManagedByOwner.value = false;
    isFinanceBase.value = false;
    businessMembers.value = [];
  }
  if (isManagedByOwner.value) {
    grants.value = [];
    operationGrants.value = [];
    positionMembers.value = [];
    grantsLoaded.value = !isBatch.value;
    return;
  }
  if (permission.value !== "read" && base.value) {
    operationGrants.value = (
      await getBaseGovernance(base.value.id)
    ).data.grants;
  } else {
    grants.value = isBatch.value ? [] : (await listGrants(target.value)).data;
  }
  positionMembers.value =
    base.value && permission.value !== "manage"
      ? (await listPositionKnowledgeMembers(base.value.id)).data
      : [];
  grantsLoaded.value = !isBatch.value;
}

function clearSubjects() {
  userIds.value = [];
  roleIds.value = [];
  departmentIds.value = [];
}

async function changePermission() {
  clearSubjects();
  await run(refreshGrants);
}

async function open(
  selection: { base: Base } | { documents: Document[]; batch?: boolean },
) {
  base.value = "base" in selection ? { ...selection.base } : undefined;
  // 冻结本次操作对象，翻页或切换知识库不会改变弹窗内的授权目标。
  documents.value =
    "documents" in selection
      ? selection.documents.map((row) => ({ ...row }))
      : [];
  batchMode.value =
    "documents" in selection && (selection.batch ?? documents.value.length > 1);
  clearSubjects();
  permission.value = "read";
  checkUserId.value = "";
  accessCheck.value = undefined;
  operation.value = "grant";
  grants.value = [];
  operationGrants.value = [];
  positionMembers.value = [];
  businessMembers.value = [];
  isManagedByOwner.value = false;
  isFinanceBase.value = false;
  visible.value = true;
  await run(async () => {
    const [subjectReply] = await Promise.all([listSubjects(), refreshGrants()]);
    subjects.value = subjectReply.data;
  });
}

async function submit() {
  if (
    !userIds.value.length &&
    !roleIds.value.length &&
    !departmentIds.value.length
  )
    return ElMessage.warning("请选择用户、角色或部门");
  const operationKey = permission.value;
  if (base.value && operationKey !== "read") {
    const selections = [
      ...userIds.value.map((user_id) => ({
        user_id,
        role_id: null,
        department_id: null,
      })),
      ...roleIds.value.map((role_id) => ({
        user_id: null,
        role_id,
        department_id: null,
      })),
      ...departmentIds.value.map((department_id) => ({
        user_id: null,
        role_id: null,
        department_id,
      })),
    ];
    await run(async () => {
      const reply = await addBaseOperationGrants(
        base.value!.id,
        selections.map((subject) => ({
          ...subject,
          operation_key: operationKey,
        })),
      );
      operationGrants.value = reply.data.grants;
      clearSubjects();
      ElMessage.success("权限已保存");
      emit("changed");
    });
    return;
  }
  const action = isBatch.value ? operation.value : "grant";
  const scope = base.value
    ? "整库授权将覆盖开启继承的现有及后续新增文档。"
    : action === "revoke"
      ? "只撤销所选文档的直接授权，知识库继承授权仍然有效。"
      : "只添加所选文档的直接授权，保留其他已有授权。";
  try {
    await ElMessageBox.confirm(
      scope,
      action === "grant" ? "确认读取授权" : "确认批量撤销",
      {
        confirmButtonClass: action === "grant" ? "" : "app-button-warning",
        type: "warning",
      },
    );
  } catch {
    return;
  }
  await run(async () => {
    const reply = await batchReadGrants({
      ...(base.value
        ? { knowledge_base_id: base.value.id }
        : { document_ids: documents.value.map((row) => row.id) }),
      user_ids: userIds.value,
      role_ids: roleIds.value,
      department_ids: departmentIds.value,
      action,
    });
    ElMessage.success(
      `已${action === "grant" ? "添加" : "撤销"} ${reply.data.changed_count} 项授权，重复项自动跳过`,
    );
    clearSubjects();
    await refreshGrants();
    if (isBatch.value) visible.value = false;
    emit("changed");
  });
}

async function changeInheritance(value: boolean) {
  const document = singleDocument.value;
  if (!document) return;
  try {
    await ElMessageBox.confirm(
      value
        ? "此文档将同时接受整库授权和文档直接授权。"
        : "此文档将不再接受整库授权，仅保留文档直接授权；未被直接授权的用户将失去访问权限。",
      value ? "开启继承" : "关闭继承",
      {
        confirmButtonClass: value ? "app-button-success" : "app-button-warning",
        type: "warning",
      },
    );
  } catch {
    return;
  }
  await run(async () => {
    await setDocumentInheritance([document.id], value);
    document.is_base_permissions_inherited = value;
    await refreshGrants();
    emit("changed");
  });
}

async function revoke(row: Grant | BaseOperationGrant) {
  if ("is_inherited" in row && row.is_inherited) return;
  const baseId = base.value?.id;
  const isOperation = "operation_key" in row;
  try {
    await ElMessageBox.confirm(
      isOperation
        ? `确认撤销此对象的${permissionLabel.value}权限？`
        : base.value
          ? "撤销后，所有继承此知识库授权的文档都会失去这项读取许可。"
          : "只撤销此项文档直接授权，通过其他用户、角色或知识库授权取得的访问权限仍然有效。",
      `撤销${permissionLabel.value}权限`,
      {
        confirmButtonClass: "app-button-warning",
        type: "warning",
      },
    );
  } catch {
    return;
  }
  await run(async () => {
    if (isOperation && baseId) {
      operationGrants.value = (
        await removeBaseOperationGrant(baseId, row.id)
      ).data.grants;
    } else {
      await deleteGrant(row.id);
    }
    await refreshGrants();
    emit("changed");
  });
}

defineExpose({ open });
</script>

<template>
  <el-dialog
    v-model="visible"
    :title="title"
    width="760px"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!loading"
    :show-close="!loading"
  >
    <template v-if="base">
      <p>
        当前知识库：<strong>{{ base.knowledge_base_name }}</strong>
      </p>
      <el-radio-group
        v-model="permission"
        :disabled="loading"
        @change="changePermission"
      >
        <el-radio-button value="read">读取</el-radio-button>
        <el-radio-button value="contribute">编辑</el-radio-button>
        <el-radio-button value="manage">管理</el-radio-button>
      </el-radio-group>
      <p class="hint">
        {{
          permission === "read"
            ? "读取许可适用于开启继承的文档。"
            : permission === "contribute"
              ? "允许具备贡献功能权限的对象向此库提交草稿。正文读取另行授权。"
              : "允许管理此库及其授权，并自动包含该库的编辑与读取权限（适用于开启继承的文档）。"
        }}
      </p>
    </template>
    <div v-if="singleDocument" class="access-check">
      <el-divider content-position="left">检查指定用户能否读取</el-divider>
      <el-select
        v-model="checkUserId"
        filterable
        clearable
        placeholder="选择用户"
        @change="accessCheck = undefined"
      >
        <el-option
          v-for="item in subjects.users"
          :key="item.id"
          :value="item.id"
          :label="item.label"
        />
      </el-select>
      <el-button
        :disabled="!checkUserId"
        :loading="loading"
        @click="checkAccess"
        >检查权限</el-button
      >
      <template v-if="accessCheck">
        <p>
          {{
            accessCheck.can_request_retrieval
              ? "ERP 条件已满足"
              : "当前存在未满足的读取条件"
          }}
        </p>
        <p v-for="item in accessCheck.checks" :key="item.label">
          {{ item.passed ? "✓" : "×" }} {{ item.label }}
        </p>
        <p class="hint">{{ accessCheck.message }}</p>
      </template>
    </div>
    <el-alert
      v-if="isManagedByOwner"
      :title="isFinanceBase ? '财务知识库仅向本组织具备经营、银行原件和相应知识库权限的人员开放。请在系统管理中维护权限。' : '此知识库已关联项目。请前往「项目中心 → 进入项目 → 项目设置」维护成员的管理、贡献和只读权限。'"
      type="info"
      :closable="false"
      class="mb-3"
    />
    <p v-if="!isManagedByOwner && base && permission === 'read'" class="hint">
      整库授权覆盖开启继承的现有及后续新增文档。敏感文档可关闭继承并单独授权；读取仍受组织数据范围及文档生效状态限制。
    </p>
    <p v-else-if="!isManagedByOwner && base && permission === 'manage'" class="hint">
      文件夹沿用所属知识库的管理许可。建库人的管理许可由系统保留。
    </p>
    <div v-if="singleDocument && !isManagedByOwner" class="inheritance">
      <span>继承知识库授权</span>
      <el-switch
        :model-value="singleDocument.is_base_permissions_inherited"
        :disabled="loading"
        @change="changeInheritance(Boolean($event))"
      />
      <span class="hint">{{
        singleDocument.is_base_permissions_inherited
          ? "继承已开启，需有整库读取许可"
          : "仅文档直接授权"
      }}</span>
    </div>
    <p v-if="isBatch" class="hint">
      仅操作本次勾选的 {{ documents.length }}
      份文档。批量撤销只处理文档直接授权，继承授权需关闭继承或在整库授权中调整。
    </p>
    <el-form v-if="!isManagedByOwner" label-width="80px" :disabled="loading">
      <el-form-item v-if="isBatch" label="操作">
        <el-radio-group v-model="operation"
          ><el-radio-button value="grant">批量授权</el-radio-button
          ><el-radio-button value="revoke"
            >批量撤销</el-radio-button
          ></el-radio-group
        >
      </el-form-item>
      <el-form-item label="角色"
        ><el-select
          v-model="roleIds"
          multiple
          :multiple-limit="50"
          filterable
          clearable
          class="w-full"
          placeholder="选择一个或多个角色"
          ><el-option
            v-for="item in subjects.roles"
            :key="item.id"
            :label="item.label"
            :value="item.id" /></el-select
      ></el-form-item>
      <el-form-item label="用户"
        ><el-select
          v-model="userIds"
          multiple
          :multiple-limit="50"
          filterable
          clearable
          class="w-full"
          placeholder="选择一个或多个用户，可与角色一起授权"
          ><el-option
            v-for="item in subjects.users"
            :key="item.id"
            :label="item.label"
            :value="item.id" /></el-select
      ></el-form-item>
      <el-form-item label="部门"
        ><el-select
          v-model="departmentIds"
          multiple
          :multiple-limit="50"
          filterable
          clearable
          class="w-full"
          placeholder="按当前有效部门成员授权"
          ><el-option
            v-for="item in subjects.departments"
            :key="item.id"
            :label="item.label"
            :value="item.id" /></el-select
      ></el-form-item>
    </el-form>
    <template v-if="!isBatch">
      <template v-if="!isFinanceBase && (isManagedByOwner || displayedBusinessMembers.length)">
        <p>项目团队同步的{{ permissionLabel }}账号</p>
        <ReListTable
          list-key="ReadAuthorization-business-members"
          :list-controls="false"
          :list-refresh="() => run(refreshGrants)"
          v-loading="loading"
          :data="displayedBusinessMembers"
          row-key="user_id"
          max-height="320"
          :empty-text="`暂无项目${permissionLabel}成员`"
        >
          <el-table-column prop="display_name" label="账号" min-width="110" />
          <el-table-column prop="role_label" label="项目角色" width="100" />
          <el-table-column label="同步权限" width="150"
            ><template #default="{ row }">{{
              permissionSummary((row as BusinessKnowledgeMember).permissions)
            }}</template></el-table-column
          >
          <el-table-column prop="source_label" label="授权来源" min-width="150" show-overflow-tooltip />
          <el-table-column prop="maintain_hint" label="维护方式" width="140" />
        </ReListTable>
      </template>
      <template v-if="!isManagedByOwner">
        <el-alert
          v-if="
            permission === 'read' &&
            grantsLoaded &&
            !loading &&
            !grants.length &&
            !positionMembers.length &&
            !displayedBusinessMembers.length
          "
          :title="
            base
              ? '尚未单独配置整库读取许可（库管理员与建库人默认具备读取权限）。如需开放给其他人，请选择用户、角色或部门授权。'
              : '暂无可用的读取许可。请添加文档直接授权，或在知识库权限设置中配置读取权限。'
          "
          type="warning"
          :closable="false"
        />
        <template
          v-if="base && permission !== 'manage' && positionMembers.length"
        >
          <p>岗位继承的{{ permissionLabel }}账号</p>
          <ReListTable
            list-key="ReadAuthorization-position-members"
            :list-controls="false"
            :data="positionMembers"
            row-key="user_id"
            max-height="240"
          >
            <el-table-column prop="display_name" label="账号" />
            <el-table-column prop="position_name" label="岗位" />
            <el-table-column label="授权来源"
              ><template #default>岗位继承</template></el-table-column
            >
            <el-table-column label="维护方式"
              ><template #default
                >在用户岗位或任职中维护</template
              ></el-table-column
            >
          </ReListTable>
        </template>
        <p>{{ base ? "手动配置" : "已配置" }}{{ permissionLabel }}权限</p>
        <ReListTable
          list-key="ReadAuthorization-0"
          :list-controls="false"
          :list-refresh="() => run(refreshGrants)"
          v-loading="loading"
          :data="displayedGrants"
          max-height="320"
          :empty-text="`暂无${permissionLabel}授权`"
        >
          <el-table-column prop="user_id" label="类型" width="70"
            ><template #default="{ row }">{{
              row.user_id ? "用户" : row.department_id ? "部门" : "角色"
            }}</template></el-table-column
          >
          <el-table-column label="授权对象"
            ><template #default="{ row }">{{
              subjectLabel(row as Grant | BaseOperationGrant)
            }}</template></el-table-column
          >
          <el-table-column
            v-if="permission === 'read'"
            prop="is_inherited"
            label="授权来源"
            width="130"
            ><template #default="{ row }">{{
              row.is_inherited
                ? "继承知识库"
                : base
                  ? "知识库授权"
                  : "文档直接授权"
            }}</template></el-table-column
          >
          <el-table-column label="操作" width="145"
            ><template #default="{ row }"
              ><span v-if="row.is_creator_grant" class="hint">建库人 · 系统保留</span
              ><span v-else-if="row.is_inherited" class="hint">在整库授权中管理</span
              ><el-button
                data-action="warning"
                v-else
                link
                type="danger"
                :disabled="loading"
                @click="revoke(row as Grant | BaseOperationGrant)"
                >撤销</el-button
              ></template
            ></el-table-column
          >
        </ReListTable>
      </template>
    </template>
    <template #footer
      ><el-button
        data-action="neutral"
        :disabled="loading"
        @click="visible = false"
        >关闭</el-button
      ><el-button
        v-if="!isManagedByOwner"
        :data-action="isBatch && operation === 'revoke' ? 'warning' : 'primary'"
        type="primary"
        :loading="loading"
        @click="submit"
        >{{
          isBatch && operation === "revoke"
            ? "撤销所选对象授权"
            : `添加${permissionLabel}授权`
        }}</el-button
      ></template
    >
  </el-dialog>
</template>

<style scoped>
.hint {
  color: var(--el-text-color-secondary);
  font-size: 13px;
  line-height: 1.6;
}
.inheritance {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 20px;
}
.access-check .el-select {
  width: 240px;
  margin-right: 12px;
}
</style>
