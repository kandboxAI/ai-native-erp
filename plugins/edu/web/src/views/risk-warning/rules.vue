<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { saveStudentWarningRule } from "@plugins/edu/web/src/api/eduStudentWarning";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getUnifiedRules,
  type UnifiedRule,
  type WarningDomain,
} from "@plugins/edu/web/src/api/eduRiskWarning";
import { useUserStoreHook } from "@/store/modules/user";
import { message } from "@/utils/message";

defineOptions({ name: "RiskWarningRules" });

type DomainFilter = "all" | WarningDomain;

const route = useRoute();
const router = useRouter();
const userStore = useUserStoreHook();
const loading = ref(false);
const saving = ref(false);
const errorMessage = ref("");
const rows = ref<UnifiedRule[]>([]);
const activeDomain = ref<DomainFilter>("all");
const category = ref("");
const keyword = ref("");
const drawerVisible = ref(false);
const form = reactive<Record<string, any>>({});

const canManageEducationRules = computed(
  () =>
    userStore.permissions.includes("student_warning:rule") ||
    userStore.permissions.includes("*:*:*"),
);
const domainRows = computed(() =>
  activeDomain.value === "all"
    ? rows.value
    : rows.value.filter((row) => row.domain === activeDomain.value),
);
const categories = computed(() => [
  ...new Set(domainRows.value.map((row) => row.category).filter(Boolean)),
]);
const filteredRows = computed(() => {
  const search = keyword.value.trim().toLowerCase();
  return domainRows.value.filter(
    (row) =>
      (!category.value || row.category === category.value) &&
      (!search ||
        [row.name, row.title, row.description, row.category]
          .join(" ")
          .toLowerCase()
          .includes(search)),
  );
});
function severityType(value: string) {
  if (["高", "重大"].includes(value)) return "danger";
  if (value === "中") return "warning";
  return "info";
}

async function load() {
  loading.value = true;
  try {
    rows.value = await getUnifiedRules();
  } catch (error) {
    message(getHttpErrorMessage(error, "预警规则加载失败"), {
      type: "error",
    });
  } finally {
    loading.value = false;
  }
}

function switchDomain(value: DomainFilter) {
  activeDomain.value = value;
  category.value = "";
  router.replace({
    path: "/risk-warning/rules",
    query: value === "all" ? {} : { domain: value },
  });
}

function openEducationForm(row?: UnifiedRule | Record<string, any>) {
  errorMessage.value = "";
  Object.keys(form).forEach((key) => delete form[key]);
  Object.assign(
    form,
    row
      ? { ...(row as UnifiedRule).raw }
      : {
          category: "出勤",
          level: "中",
          enabled: true,
          title: "",
          description: "",
        },
  );
  drawerVisible.value = true;
}

async function toggleEducationRule(
  row: UnifiedRule | Record<string, any>,
  enabled: boolean,
) {
  if (!canManageEducationRules.value) return;
  try {
    await saveStudentWarningRule({ ...(row as UnifiedRule).raw, enabled });
    message(enabled ? "规则已启用" : "规则已停用", { type: "success" });
    await load();
  } catch (error) {
    message(getHttpErrorMessage(error, "规则启停失败"), { type: "error" });
  }
}

async function save() {
  if (!form.title?.trim()) {
    message("请填写规则名称", { type: "warning" });
    return;
  }
  saving.value = true;
  errorMessage.value = "";
  try {
    await saveStudentWarningRule({ ...form });
    message("学业预警规则已保存", { type: "success" });
    drawerVisible.value = false;
    await load();
  } catch (error) {
    errorMessage.value = getHttpErrorMessage(error, "规则保存失败");
    message(errorMessage.value, { type: "error", duration: 5000, showClose: true });
  } finally {
    saving.value = false;
  }
}

watch(
  () => route.query.domain,
  (value) => {
    const domain = String(value || "all") as DomainFilter;
    activeDomain.value = ["education", "logistics"].includes(domain)
      ? domain
      : "all";
    category.value = "";
  },
  { immediate: true },
);
onMounted(load);
function searchList() {
  return load();
}

function resetList() {
  keyword.value = "";
  category.value = "";
  return searchList();
}
</script>

<template>
  <ReListPresentation>
  <main v-loading="loading" class="rule-center-page list-page list-presentation-container">
    <el-alert
      v-if="activeDomain !== 'education'"
      title="校园安全预警尚未接入；当前仅展示已接入的学业预警数据。"
      type="info"
      :closable="false"
      show-icon
      class="mb-4"
    />

    <section class="list-section">


      <ReListHeading data-list-key="rules-0">
        <template #title>预警规则</template>
      </ReListHeading>
      <section class="list-query-panel">
        <div class="toolbar list-filters">
          <el-select :model-value="activeDomain" aria-label="规则范围" @change="value => switchDomain(value as DomainFilter)">
            <el-option label="全部规则" value="all" />
            <el-option label="学业预警" value="education" />
            <el-option label="校园安全预警" value="logistics" />
          </el-select>
          <el-input
            v-model="keyword"
            clearable
            placeholder="请输入规则名称或说明"
            class="search-input"
          />
          <el-select v-model="category" clearable placeholder="请选择规则类型">
            <el-option
              v-for="item in categories"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
          <div class="list-query-actions">
            <el-button data-list-query="search" type="primary" @click="searchList"
              >查询</el-button
            >
            <el-button data-list-query="reset" @click="resetList">重置</el-button>
          </div>
          <div class="toolbar-spacer" />
          <el-tag type="info" effect="plain">规则按业务域隔离维护</el-tag>
        </div>

        <ReListTable
          :list-heading="false"
          list-key="rules-0"
          list-local
          :list-refresh="load"
          :data="filteredRows"
          stripe
          class="rule-table"
        >
          <el-table-column prop="domainLabel" label="业务域" width="125">
            <template #default="{ row }">
              <el-tag
                :type="row.domain === 'education' ? 'primary' : 'success'"
                effect="plain"
              >
                {{ row.domainLabel }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="category" label="类型" width="90" />
          <el-table-column prop="title" label="规则名称" min-width="190" />
          <el-table-column prop="severity" label="统一等级" width="95">
            <template #default="{ row }">
              <el-tag :type="severityType(row.severity)" effect="plain">{{
                row.severity
              }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="sourceLevel" label="来源等级" width="95" />
          <el-table-column
            prop="description"
            label="触发说明"
            min-width="300"
            show-overflow-tooltip
          />
          <el-table-column label="启用" width="85">
            <template #default="{ row }">
              <el-switch
                :model-value="row.enabled"
                :disabled="row.readonly || !canManageEducationRules"
                @change="(value) => toggleEducationRule(row, Boolean(value))"
              />
            </template>
          </el-table-column>
          <el-table-column label="配置权" width="105">
            <template #default="{ row }">
              <el-tag v-if="row.readonly" type="info" effect="plain"
                >来源系统</el-tag
              >
              <el-button
                data-list-action="edit"
                v-else-if="canManageEducationRules"
                link
                type="primary"
                @click="openEducationForm(row)"
              >
                编辑
              </el-button>
              <span v-else>只读</span>
            </template>
          </el-table-column>

          <template #list-actions
            ><div class="header-actions">
              <el-button data-action="neutral" @click="router.push('/risk-warning/center')"
                >预警总览</el-button
              >
            </div></template
          >
        </ReListTable>
      </section>
    </section>

    <el-drawer v-model="drawerVisible" title="编辑学业预警规则" size="500px">
      <el-alert
        v-if="errorMessage"
        :title="errorMessage"
        type="error"
        :closable="false"
        show-icon
        class="mb-3"
      />
      <el-form label-position="top">
        <el-form-item label="类型" required>
          <el-select v-model="form.category" class="full-width" disabled>
            <el-option
              v-for="item in ['出勤', '学业', '作业']"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input
            v-model="form.title"
            disabled
            placeholder="请输入规则名称"
          />
        </el-form-item>
        <el-form-item label="来源等级" required>
          <el-select v-model="form.level" class="full-width" disabled>
            <el-option
              v-for="item in ['高', '中', '低']"
              :key="item"
              :label="item"
              :value="item"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="触发条件说明">
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="5"
            disabled
            placeholder="例如：近7天缺勤次数达到3次"
          />
        </el-form-item>
        <el-form-item
          :label="
            form.name === 'failing_score'
              ? '及格线（满分百分比）'
              : '触发阈值（天）'
          "
        >
          <el-input-number
            v-model="form.threshold_value"
            :min="1"
            :max="100"
            :precision="form.name === 'failing_score' ? 2 : 0"
          />
        </el-form-item>
        <el-form-item
          v-if="form.name === 'absence_streak'"
          label="连续正常教学日数（解除要求）"
          ><el-input-number v-model="form.recovery_days" :min="1" :max="60"
        /></el-form-item>
        <el-form-item label="首次响应期限（小时）"
          ><el-input-number v-model="form.response_hours" :min="1" :max="720"
        /></el-form-item>
        <el-form-item label="默认复查周期（天）"
          ><el-input-number v-model="form.review_days" :min="1" :max="180"
        /></el-form-item>
        <el-form-item label="启用">
          <el-switch v-model="form.enabled" />
          <div class="text-xs text-(--el-text-color-secondary) mt-1">
            新参数用于后续预警；既有帮扶继续按首次规则快照复查。
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="drawerVisible = false">取消</el-button>
        <el-button data-action="primary" type="primary" :loading="saving" @click="save"
          >保存</el-button
        >
      </template>
    </el-drawer>
  </main>

  </ReListPresentation>
</template>

<style scoped>
.rule-center-page {
  display: grid;
  gap: 16px;
  padding: 18px;
}

.header-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 120px;
  padding: 24px 30px;
  color: #fff;
  background: linear-gradient(120deg, #33436c, #496d87 58%, #48877d);
  border-radius: 16px;
}

.header-card p,
.header-card h1,
.header-card span {
  margin: 0;
}

.header-card p {
  margin-bottom: 6px;
  font-size: 12px;
  letter-spacing: 0.12em;
  opacity: 0.82;
}

.header-card h1 {
  margin-bottom: 8px;
  font-size: 26px;
}

.header-actions,
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.toolbar :deep(.el-select) {
  width: 150px;
}

.search-input {
  width: 260px;
}

.toolbar-spacer {
  flex: 1;
}

.rule-table {
  margin-top: 16px;
}

.full-width {
  width: 100%;
}

@media (width <= 700px) {
  .header-card {
    flex-direction: column;
    gap: 18px;
    align-items: flex-start;
  }
}
</style>
