<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import {
  statementProfiles,
  type BuyerProfile,
  type Parties,
} from "@plugins/pur/web/src/api/pur";
import ActionButton from "@/components/ActionButton/index.vue";
import { fields, emptyParty, readTemplate } from "./party";
const props = defineProps<{
  org: string;
  supplier: string;
  summary: string;
  busy: boolean;
}>();
const emit = defineEmits<{ close: []; confirm: [parties: Parties] }>();
const seller = ref(emptyParty("")),
  sellerId = ref<string | null>(null),
  buyerId = ref(""),
  buyers = ref<BuyerProfile[]>([]),
  master = ref(emptyParty(""));
const loading = ref(true);
const buyer = computed(
  () => buyers.value.find((p) => p.id === buyerId.value)?.party,
);
onMounted(async () => {
  try {
    const data = await statementProfiles({
      org_id: props.org,
      supplier_id: props.supplier,
    });
    master.value = data.master;
    seller.value = { ...data.seller };
    sellerId.value = data.seller_profile_id;
    buyers.value = data.buyers;
    buyerId.value =
      data.buyers.find((p) => p.is_default)?.id ??
      (data.buyers.length === 1 ? data.buyers[0].id : "");
  } catch (e) {
    ElMessage.error(getHttpErrorMessage(e, "读取对账抬头失败"));
    emit("close");
  } finally {
    loading.value = false;
  }
});
const file = ref<HTMLInputElement>();
async function importSeller() {
  const source = file.value?.files?.[0];
  if (!source) return;
  file.value!.value = "";
  loading.value = true;
  try {
    const party = await readTemplate(await source.arrayBuffer(), "D");
    if (party.name !== seller.value.name)
      return ElMessage.warning("模板供货商与当前供应商不一致，未导入");
    for (const [key] of fields) if (party[key]) seller.value[key] = party[key];
    ElMessage.success("已填入供货商资料，请核对");
  } catch {
    ElMessage.error("请核对模板供货商资料，长账号需保存为文本");
  } finally {
    loading.value = false;
  }
}
</script>
<template>
  <el-dialog
    model-value
    title="生成对账单"
    width="min(960px,96vw)"
    :close-on-click-modal="false"
    :show-close="!busy"
    :close-on-press-escape="!busy"
    @close="emit('close')"
  >
    <div v-loading="loading">
      <div class="intro">
        <strong>{{ summary }}</strong>
        <input
          type="file"
          accept=".xls,.xlsx"
          hidden
          ref="file"
          @change="importSeller"
        />
        <ActionButton
          intent="import"
          :disabled="busy || loading"
          @click="file?.click()"
          >导入供货商资料</ActionButton
        >
      </div>
      <p>
        供货商跟随所选明细。修改已维护的供货商资料仅对本单生效，长期变更请到「对账抬头管理」。
      </p>
      <el-alert
        v-if="!loading && !buyers.length"
        type="warning"
        :closable="false"
        title="当前组织暂无可用购货商，请先在采购管理 → 对账抬头管理中导入或新增抬头。"
      />
      <el-form label-width="78px" :disabled="busy" @submit.prevent>
        <div class="pair">
          <div>
            <el-form-item label="供货商"
              ><el-input :model-value="seller.name" readonly
                ><template #append
                  ><el-button @click="seller = { ...master }"
                    >从档案重填</el-button
                  ></template
                ></el-input
              ></el-form-item
            >
            <el-form-item
              v-for="[key, label] in fields.slice(1)"
              :key="key"
              :label="label"
              ><el-input v-model="seller[key]" maxlength="256" clearable
            /></el-form-item>
          </div>
          <div>
            <el-form-item label="购货商" required
              ><el-select
                v-model="buyerId"
                filterable
                placeholder="请选择购货商"
                ><el-option
                  v-for="p in buyers"
                  :key="p.id"
                  :label="p.party.name + (p.is_default ? '（默认）' : '')"
                  :value="p.id" /></el-select
            ></el-form-item>
            <el-form-item
              v-for="[key, label] in fields.slice(1)"
              :key="key"
              :label="label"
              ><el-input :model-value="buyer?.[key]" readonly
            /></el-form-item>
          </div>
        </div>
      </el-form>
    </div>
    <div class="erp-form-actions">
      <el-button :disabled="busy" @click="emit('close')">取消</el-button>
      <el-button
        type="primary"
        :loading="busy"
        :disabled="loading || !buyer || !seller.name"
        @click="
          emit('confirm', {
            seller,
            seller_profile_id: sellerId,
            buyer_profile_id: buyerId,
          })
        "
        >确认生成</el-button
      >
    </div>
  </el-dialog>
</template>
<style scoped>
.intro {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(350px, 100%), 1fr));
  column-gap: 20px;
}
p {
  margin: 16px 0;
  color: var(--el-text-color-secondary);
}
</style>
