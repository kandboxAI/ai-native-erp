<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import { useSampleApi, type CashEntry, type ProjectCashOptions } from "@plugins/mini/web/src/api/mini";

const props = defineProps<{ entry: CashEntry }>();
const emit = defineEmits<{ close: []; saved: [] }>();
const { projectCash } = useSampleApi();
const income = props.entry.direction_code === "income";
const label = income ? "合同回款" : "项目直接成本";
const options = ref<ProjectCashOptions>();
const targetId = ref("");
const selection = ref("");
const costName = ref(props.entry.purpose || "");
const busy = ref(false);
const error = ref("");
const target = computed(() => options.value?.targets.find(item => item.id === targetId.value));
const valid = computed(() => !!target.value && (selection.value === "new"
  ? target.value.can_create && (income || !!costName.value.trim())
  : target.value.candidates.some(c => c.id === selection.value)));

function choose() {
  const item = target.value;
  selection.value = item && !item.candidates.length && item.can_create ? "new" : "";
}

async function load() {
  busy.value = true;
  try {
    const res = await projectCash.options(props.entry.id);
    if (res.code) throw new Error(res.message);
    options.value = res.data;
  } catch (e) {
    error.value = getHttpErrorMessage(e, "无法读取项目，请刷新后重试");
  } finally {
    busy.value = false;
  }
}
onMounted(load);

async function save() {
  const link = options.value?.link_id;
  if (busy.value || (!link && !valid.value)) return;
  busy.value = true;
  try {
    if (link) {
      await ElMessageBox.confirm(options.value?.is_generated
        ? "本次关联新增的项目记录将同步撤回，银行流水保留。"
        : "已有的项目记录和银行流水都会保留。", "解除项目关联", { type: "warning" });
    }
    const res = link
      ? await projectCash.undo(props.entry.id, link)
      : await projectCash.match(props.entry.id, {
          target_id: targetId.value, confirmed: true,
          ...(selection.value !== "new" ? { existing_id: selection.value }
            : income ? {} : { cost_name: costName.value.trim() })
        });
    if (res.code) throw new Error(res.message);
    ElMessage.success(link ? "已解除项目关联" : "已关联" + label);
    emit("saved");
    emit("close");
  } catch (e) {
    if (e !== "cancel" && e !== "close") ElMessage.error(getHttpErrorMessage(e, "核对失败，请刷新后重试"));
  } finally {
    busy.value = false;
  }
}
</script>

<template>
  <el-dialog :model-value="true" :title="label" width="min(540px, 94vw)" :close-on-click-modal="false"
    :show-close="!busy" :close-on-press-escape="!busy" @close="emit('close')">
    <p class="mb-2">{{ entry.account_name }} · {{ entry.occurred_on }} · {{ income ? "收入" : "支出" }}
      <strong>{{ Number(entry.amount).toFixed(2) }} 元</strong></p>
    <p class="mb-4">{{ entry.bank?.bank_summary || entry.summary }} {{ entry.bank?.bank_purpose }}</p>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <template v-else-if="options?.link_id">
      <p>已关联项目「{{ entry.linked_project_name }}」</p>
      <p>{{ income ? "合同编号" : "成本名称" }} {{ options.record_name }}</p>
      <p>{{ options.is_generated ? "解除时会撤回由该流水新增的项目记录。" : "解除后保留原项目记录。" }}</p>
    </template>
    <el-form v-else-if="options?.targets.length" label-position="top" :disabled="busy">
      <el-form-item :label="income ? '所属项目与人民币合同' : '所属项目'">
        <el-select v-model="targetId" filterable placeholder="请选择" @change="choose">
          <el-option v-for="t in options.targets" :key="t.id" :value="t.id"
            :label="income ? t.project_name + ' · ' + t.contract_no + ' · 应收 ' + t.remaining + ' 元' : t.project_name" />
        </el-select>
      </el-form-item>
      <template v-if="target">
        <el-form-item label="登记方式">
          <el-select v-model="selection" placeholder="请选择已有记录或新增">
            <el-option v-for="r in target.candidates" :key="r.id" :value="r.id"
              :label="(r.same_day ? '同日同额' : '同额') + ' · ' + r.date + ' · ' + (r.name || label) + ' · ' + r.id.slice(-6)" />
            <el-option v-if="target.can_create" value="new" :label="'新增一笔' + label" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="!income && selection === 'new'" label="成本名称">
          <el-input v-model="costName" maxlength="128" placeholder="例如外包开发费" />
        </el-form-item>
        <p v-if="!target.can_create && target.candidates.some(r => r.same_day)">已找到同日同额记录，请选择已有记录，避免重复登记。</p>
        <p v-else-if="!target.can_create">流水金额超过合同剩余应收，无法新增整笔回款。</p>
        <p v-else>核对已有记录只建立关联。新增将按银行交易日期和金额计入项目，不会新增资金流水。</p>
      </template>
    </el-form>
    <p v-else-if="options">{{ income ? "暂无可选人民币合同，请先在项目中心登记合同。" : "暂无可关联的项目。" }}</p>
    <p v-else>正在核对项目记录…</p>
    <template #footer>
      <div class="erp-form-actions">
        <el-button :disabled="busy" @click="emit('close')">关闭</el-button>
        <el-button v-if="options?.link_id" type="danger" :loading="busy" @click="save">解除关联</el-button>
        <el-button v-else type="primary" :disabled="!valid" :loading="busy" @click="save">确认关联</el-button>
      </div>
    </template>
  </el-dialog>
</template>
