<script setup lang="ts">
import { reactive, ref } from "vue";
import { getHttpErrorMessage } from "@/utils/http";
import { message } from "@/utils/message";
import {
  bindAdmissionAccount, registerAdmissionPerson, searchAdmissionPeople, type AdmissionPersonOption,
} from "@plugins/edu/web/src/api/admissionTeacherAccounts";

type OrganizationOption = AdmissionPersonOption & { children?: OrganizationOption[] };
type Teacher = { id: string; org_id: string; full_name: string; mobile?: string | null };
const props = defineProps<{ organizations: OrganizationOption[] }>();
const emit = defineEmits<{ saved: [] }>();
const visible = ref(false);
const saving = ref(false);
const loading = ref(false);
const error = ref("");
const options = ref<AdmissionPersonOption[]>([]);
const teacher = ref<Teacher>();
const mode = ref<"existing" | "mobile">("existing");
const form = reactive({ org: "", party: "", employment: "part_time" as "regular" | "part_time", area: "", mobile: "" });
let searchRequest = 0;

function open(row?: Teacher) {
  teacher.value = row;
  mode.value = row ? "mobile" : "existing";
  const org = props.organizations.length === 1 && !props.organizations[0].children?.length
    ? props.organizations[0].value : "";
  Object.assign(form, { org: row?.org_id ?? org, party: "", employment: "part_time", area: "", mobile: row?.mobile ?? "" });
  resetOptions();
  visible.value = true;
}

function resetOptions() {
  searchRequest++;
  options.value = [];
  form.party = "";
  error.value = "";
  loading.value = false;
}

async function search(keyword = "") {
  if (!form.org || mode.value !== "existing") return;
  const request = ++searchRequest;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await searchAdmissionPeople(form.org, keyword.trim());
    if (request === searchRequest) options.value = data;
  } catch (e) {
    if (request === searchRequest) error.value = getHttpErrorMessage(e, "人员列表加载失败");
  } finally {
    if (request === searchRequest) loading.value = false;
  }
}

async function save() {
  if (saving.value) return;
  error.value = "";
  if (!form.org || (mode.value === "existing" && !form.party)) {
    error.value = !form.org ? "请选择所属学校" : "请选择已有人员";
    return;
  }
  const mobile = form.mobile.trim();
  if (mode.value === "mobile" && !/^1[0-9]{10}$/.test(mobile)) {
    error.value = "请填写有效的 11 位登录手机号";
    return;
  }
  saving.value = true;
  try {
    if (teacher.value) {
      await bindAdmissionAccount(teacher.value.id, mode.value === "existing" ? { existing_party_id: form.party } : { mobile });
    } else {
      await registerAdmissionPerson({ org_id: form.org, existing_party_id: form.party,
        employment_type_code: form.employment, responsible_area: form.area.trim() || undefined });
    }
    message(mode.value === "mobile" ? "账号已开通，首次登录须修改密码" : "已登记，使用原账号登录", { type: "success" });
    visible.value = false;
    emit("saved");
  } catch (e) {
    error.value = getHttpErrorMessage(e, "保存失败");
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>

<template>
  <el-dialog v-model="visible" :title="teacher ? `关联登录账号 · ${teacher.full_name}` : '登记已有人员'"
    width="min(94vw, 550px)" append-to-body :close-on-click-modal="false" :show-close="!saving">
    <el-form label-width="110px" :disabled="saving">
      <el-form-item v-if="teacher" label="关联方式" required>
        <el-radio-group v-model="mode" @change="resetOptions">
          <el-radio value="mobile">开通手机号账号</el-radio>
          <el-radio value="existing">关联已有人员</el-radio>
        </el-radio-group>
      </el-form-item>
      <el-form-item v-else label="所属学校" required>
        <el-tree-select v-model="form.org" :data="organizations" check-strictly filterable class="w-full" @change="resetOptions" />
      </el-form-item>
      <el-form-item v-if="mode === 'existing'" label="已有人员" required>
        <el-select v-model="form.party" filterable remote :remote-method="search" :loading="loading"
          :disabled="!form.org" class="w-full" placeholder="输入姓名查找已有账号的人员" @visible-change="open => open && search()">
          <el-option v-for="option in options" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
        <el-text v-if="teacher" type="info" size="small">原招生档案将关联到所选人员，工作记录和核算沿用原档案。</el-text>
      </el-form-item>
      <el-form-item v-else label="登录手机号" required>
        <el-input v-model="form.mobile" maxlength="11" />
      </el-form-item>
      <template v-if="!teacher">
        <el-form-item label="任职类型" required>
          <el-radio-group v-model="form.employment"><el-radio value="regular">全职</el-radio><el-radio value="part_time">兼职</el-radio></el-radio-group>
        </el-form-item>
        <el-form-item label="负责区域"><el-input v-model="form.area" maxlength="255" /></el-form-item>
      </template>
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
    </el-form>
    <template #footer>
      <el-button :disabled="saving" @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-dialog>
</template>
