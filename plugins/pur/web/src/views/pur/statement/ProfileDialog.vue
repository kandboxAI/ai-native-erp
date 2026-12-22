<script setup lang="ts">
import { ref, computed, onMounted } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http";
import {
  saveBuyer,
  saveProfiles,
  sellerMaster,
  type StatementOptions,
  type Party,
  type BuyerProfile,
  type SellerProfile,
} from "@plugins/pur/web/src/api/pur";
import { fields, emptyParty, overlayParty } from "./party";

const props = defineProps<{
  org: string;
  suppliers: StatementOptions["suppliers"];
  sellers: SellerProfile[];
  buyers: BuyerProfile[];
  existing?: SellerProfile;
  imported?: { seller?: Party; buyer?: Party };
  manage: boolean;
}>();
const emit = defineEmits<{ close: []; saved: [seller: boolean] }>();
const importing = !!props.imported;
const saveLeft = ref(!importing || !!props.imported?.seller);
const saveRight = ref(!!props.imported?.buyer);
const supplierId = ref(props.existing?.supplier_id ?? "");
const matchedBuyer = props.buyers.find(
  (p) => p.party.name === props.imported?.buyer?.name,
);
const buyer = ref<BuyerProfile>({
  id: matchedBuyer?.id || "",
  party: overlayParty(
    matchedBuyer?.party ?? emptyParty(""),
    props.imported?.buyer,
  ),
  is_default: matchedBuyer?.is_default ?? !props.buyers.length,
  is_active: matchedBuyer?.is_active ?? true,
});
const seller = ref<SellerProfile>({
  id: "",
  supplier_id: "",
  party: emptyParty(""),
  is_default: false,
  is_active: true,
});
const loading = ref(false),
  busy = ref(false);
const supplier = computed(() =>
  props.suppliers.find((s) => s.id === supplierId.value),
);
const mismatch = computed(
  () =>
    !!props.imported?.seller &&
    !!supplier.value &&
    props.imported.seller.name !== supplier.value.supplier_name,
);
const title = importing
  ? "核对导入的对账抬头"
  : !props.manage
    ? "查看供货商抬头"
    : props.existing
      ? "编辑供货商抬头"
      : "新增供货商抬头";
const ready = computed(
  () =>
    (saveLeft.value || saveRight.value) &&
    (!saveLeft.value ||
      (!!seller.value.supplier_id && !!seller.value.party.name)) &&
    (!saveRight.value || !!buyer.value.party.name.trim()),
);
let request = 0;
async function selectSupplier(id: string) {
  const current = ++request;
  const previous = props.sellers.find((s) => s.supplier_id === id);
  seller.value = {
    id: "",
    supplier_id: "",
    party: emptyParty(""),
    is_default: false,
    is_active: true,
  };
  loading.value = true;
  try {
    const base = previous?.party ?? (await sellerMaster(props.org, id));
    if (current !== request) return;
    const party = overlayParty(base, props.imported?.seller);
    party.name = supplier.value?.supplier_name ?? base.name;
    seller.value = {
      id: previous?.id || "",
      supplier_id: id,
      party,
      is_default: false,
      is_active: previous?.is_active ?? true,
    };
  } catch (e) {
    if (current === request) {
      supplierId.value = "";
      ElMessage.error(getHttpErrorMessage(e, "供应商资料读取失败"));
    }
  } finally {
    if (current === request) loading.value = false;
  }
}
onMounted(async () => {
  if (props.existing) {
    await selectSupplier(props.existing.supplier_id);
    return;
  }
  if (!props.imported?.seller) return;
  const matches = props.suppliers.filter(
    (s) => s.supplier_name.trim() === props.imported!.seller!.name,
  );
  if (matches.length === 1) {
    supplierId.value = matches[0].id;
    await selectSupplier(supplierId.value);
  } else seller.value.party = { ...props.imported.seller };
});
async function save() {
  if (!ready.value || busy.value || loading.value) return;
  busy.value = true;
  try {
    const notes: string[] = [];
    if (saveLeft.value && mismatch.value)
      notes.push(
        "模板供货商「" +
          props.imported?.seller?.name +
          "」与所选档案不同。将按「" +
          seller.value.party.name +
          "」保存，请核对税号和银行账号。",
      );
    if (
      importing &&
      ((saveLeft.value && seller.value.id) ||
        (saveRight.value && buyer.value.id))
    )
      notes.push("将更新已匹配的抬头，历史对账单保持不变。");
    if (
      saveRight.value &&
      buyer.value.is_default &&
      props.buyers.some((p) => p.is_default && p.id !== buyer.value.id)
    )
      notes.push("将替换本组织的默认购货商。");
    if (notes.length)
      await ElMessageBox.confirm(notes.join(" "), "确认保存对账抬头", {
        type: "warning",
        confirmButtonText: "确认保存",
      });
    if (saveLeft.value)
      await saveProfiles(
        props.org,
        seller.value,
        saveRight.value ? buyer.value : undefined,
      );
    else
      await saveBuyer({
        ...buyer.value,
        org_id: props.org,
        id: buyer.value.id || undefined,
      });
    ElMessage.success(
      saveLeft.value && saveRight.value
        ? "双方对账抬头已保存"
        : "对账抬头已保存",
    );
    emit("saved", saveLeft.value);
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(getHttpErrorMessage(e, "保存对账抬头失败"));
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <el-dialog
    model-value
    :title="title"
    :width="
      imported?.buyer && imported?.seller
        ? 'min(1010px,96vw)'
        : 'min(575px,96vw)'
    "
    :close-on-click-modal="false"
    :show-close="!busy"
    :close-on-press-escape="!busy"
    @close="emit('close')"
  >
    <p v-if="importing" class="tip">
      勾选需要保存的抬头。模板中的空白项保留已有资料，保存不会修改供应商档案。
    </p>
    <div class="pair">
      <section v-if="!importing || imported?.seller">
        <el-checkbox v-if="importing" v-model="saveLeft" :disabled="busy"
          >保存供货商抬头</el-checkbox
        >
        <el-form
          label-width="92px"
          :disabled="!manage || !saveLeft || busy"
          @submit.prevent
        >
          <el-form-item label="关联供应商" required>
            <el-select
              v-model="supplierId"
              filterable
              :disabled="!!existing"
              placeholder="搜索并选择供应商档案"
              @change="selectSupplier"
            >
              <el-option
                v-for="s in suppliers"
                :key="s.id"
                :value="s.id"
                :label="s.supplier_name + '（' + s.supplier_no + '）'"
              /> </el-select
          ></el-form-item>
          <el-alert
            v-if="imported?.seller && (!supplierId || mismatch)"
            :closable="false"
            type="warning"
            :title="
              '模板供货商为「' + imported.seller.name + '」，请核对关联档案。'
            "
          />
          <p v-else-if="seller.id && !existing" class="tip">
            已匹配现有抬头，保存后将更新资料。
          </p>
          <div v-loading="loading">
            <el-form-item
              v-for="[key, label] in fields"
              :key="key"
              :label="key === 'name' ? '供货商名称' : label"
              ><el-input
                v-model="seller.party[key]"
                :readonly="key === 'name' || !seller.supplier_id"
                maxlength="256"
            /></el-form-item>
            <el-form-item label="启用"
              ><el-switch v-model="seller.is_active"
            /></el-form-item>
          </div>
        </el-form>
      </section>
      <section v-if="imported?.buyer">
        <el-checkbox v-model="saveRight" :disabled="busy"
          >保存购货商抬头</el-checkbox
        >
        <el-form
          label-width="92px"
          :disabled="!saveRight || busy"
          @submit.prevent
        >
          <el-form-item label="匹配结果">{{
            matchedBuyer ? "更新同名购货商" : "新增购货商"
          }}</el-form-item>
          <el-form-item
            v-for="[key, label] in fields"
            :key="key"
            :label="key === 'name' ? '购货商名称' : label"
            :required="key === 'name'"
            ><el-input
              v-model="buyer.party[key]"
              :readonly="key === 'name' && !!matchedBuyer"
              maxlength="256"
          /></el-form-item>
          <el-form-item label="启用"
            ><el-switch
              v-model="buyer.is_active"
              @change="
                (value) => {
                  if (!value) buyer.is_default = false;
                }
              "
          /></el-form-item>
          <el-form-item label="默认购货商"
            ><el-switch v-model="buyer.is_default" :disabled="!buyer.is_active"
          /></el-form-item>
        </el-form>
      </section>
    </div>
    <div class="erp-form-actions">
      <el-button :disabled="busy" @click="emit('close')">{{
        manage ? "取消" : "关闭"
      }}</el-button>
      <el-button
        v-if="manage"
        type="primary"
        :disabled="loading || !ready"
        :loading="busy"
        @click="save"
        >{{ importing ? "确认导入" : "保存" }}</el-button
      >
    </div></el-dialog
  >
</template>
<style scoped>
.pair {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(360px, 100%), 1fr));
  gap: 24px;
}
section {
  min-width: 0;
}
.tip,
.el-alert,
.el-checkbox {
  margin: 0 0 14px;
}
.tip {
  color: var(--el-text-color-secondary);
}
</style>
