<script setup lang="ts">
import { selectedStock } from "./stockPrice";
import { ref } from "vue";
import { ElMessage } from "element-plus";
import { request, type ManualCost } from "./api";
import { materialDefaults, type MaterialOption } from "./manualCost";
const props = defineProps<{
  quoteId: string;
  currency: string;
  exchangeRate?: number | null;
  form: Partial<ManualCost>;
  library: MaterialOption[];
  loading: boolean;
  disabled?: boolean;
  nameOnly?: boolean;
}>();
const material = defineModel<string>({ required: true });
const adding = ref(false),
  saving = ref(false);
const name = ref(""),
  density = ref<number>(),
  price = ref<number>();
function search(query: string, done: (items: MaterialOption[]) => void) {
  const key = query.trim().toLowerCase();
  done(
    props.library.filter((item) =>
      [item.name, ...item.aliases, item.condition].some((s) =>
        s.toLowerCase().includes(key),
      ),
    ),
  );
}
function select(option: MaterialOption) {
  option = selectedStock(option, props.form, props.library);
  material.value = option.name;
  const defaults = materialDefaults(option, props.currency, props.exchangeRate);
  Object.assign(props.form, defaults);
  if (props.nameOnly || (option.price_per_kg == null && option.price_unit === "kg")) return;
  if (
    defaults.cny_price_per_kg &&
    !props.exchangeRate &&
    props.currency !== "CNY" &&
    defaults.price_per_kg == null
  )
    ElMessage.info("请在工作台顶部填写汇率并批量换算，或手动填写材料单价");
  else if (defaults.price_per_kg == null)
    ElMessage.info(
      "材料库无适用的公斤价，请填写 " + props.currency + "/kg 单价",
    );
  else if (option.rate)
    ElMessage.info(
      option.rate_date +
        " 参考汇率，1 " +
        props.currency +
        " = " +
        option.rate +
        " CNY，已换算材料单价",
    );
}
function open() {
  name.value = material.value;
  density.value = props.form.density;
  price.value = props.currency === "CNY" ? props.form.price_per_kg : undefined;
  adding.value = true;
}
async function save() {
  if (saving.value || !name.value.trim())
    return;
  saving.value = true;
  try {
    const item = await request<MaterialOption>(
      "/" + props.quoteId + "/manual-materials?convert=false",
      "post",
      {
        name: name.value.trim(),
        density: density.value,
        price_per_kg: price.value,
      },
    );
    props.library.unshift(item);
    select(item);
    adding.value = false;
    ElMessage.success("已加入本组织材料库");
  } catch (e) {
    ElMessage.error(e instanceof Error ? e.message : "新增材料失败");
  } finally {
    saving.value = false;
  }
}
</script>
<template>
  <div class="material-input">
    <el-autocomplete
      v-model="material"
      :title="material || undefined"
      aria-label="材料名称或牌号"
      @input="
        form.density = undefined;
        form.cny_price_per_kg = undefined;
        form.price_per_kg = undefined;
      "
      :disabled="disabled"
      :fetch-suggestions="search"
      value-key="name"
      :maxlength="128"
      clearable
      :placeholder="loading ? '材料加载中，可手动输入' : '搜索或输入材料'"
      :debounce="100"
      :popper-style="{ width: 'min(440px, calc(100vw - 32px))' }"
      placement="bottom-start"
      @select="(item) => select(item as MaterialOption)"
    >
      <template #default="{ item }">
        <div class="material-option">
          <div class="material-title">
            <strong>{{ item.name }}</strong>
            <span v-if="item.condition">{{ item.condition }}</span>
          </div>
          <div v-if="!nameOnly" class="material-cost">
            <span>密度 {{ item.density ?? "—" }} g/cm³</span>
            <span class="material-price">
              <span>{{ item.price_unit === "mm" ? "按毫米计价" : (item.price_per_kg ?? "—") + " 元/kg" }}</span>
              <strong v-if="item.converted_price != null">
                ≈ {{ item.converted_price }} {{ item.currency }}/kg
              </strong>
            </span>
          </div>
        </div>
      </template>
    </el-autocomplete>
    <el-button v-if="!disabled && !loading && !nameOnly" type="primary" link @click="open"
      >新增</el-button
    >
  </div>
  <el-dialog
    v-if="adding"
    v-model="adding"
    append-to-body
    width="min(460px,94vw)"
    title="新增材料"
    :close-on-click-modal="false"
    :show-close="!saving"
    :close-on-press-escape="!saving"
  >
    <el-form label-position="top" :disabled="saving">
      <el-form-item label="材料名称 / 牌号" required
        ><el-input v-model="name" maxlength="120"
      /></el-form-item>
      <el-form-item label="密度 (g/cm³)"
        ><el-input-number v-model="density" placeholder="选填" :precision="6" :min="0" :max="100"
      /></el-form-item>
      <el-form-item label="材料库参考单价 (人民币元/kg)"
        ><el-input-number
          v-model="price"
          placeholder="选填"
          :precision="2"
          :min="0"
          :max="100000000"
      /></el-form-item>
      采购件可只填材料名称。保存后加入组织共享材料库，取消核价也会保留。
    </el-form>
    <template #footer
      ><div class="erp-form-actions">
        <el-button :disabled="saving" @click="adding = false">取消</el-button
        ><el-button
          type="primary"
          :disabled="!name.trim()"
          :loading="saving"
          @click="save"
          >保存并选用</el-button
        >
      </div></template
    >
  </el-dialog>
</template>
<style scoped>
.material-input {
  width: 100%;
  display: flex;
  gap: 6px;
  align-items: center;
}
.material-input :deep(.el-autocomplete) {
  flex: 1;
  min-width: 0;
}
.material-input :deep(.el-input__wrapper) {
  padding-inline: 7px;
}
.material-option {
  padding: 8px 0;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
}
.material-title,
.material-cost,
.material-price {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 10px;
}
.material-title strong {
  color: var(--el-text-color-primary);
}
.material-cost {
  margin-top: 3px;
  justify-content: space-between;
  font-size: 12px;
  color: var(--el-text-color-regular);
}
.material-cost > span:first-child,
.material-price > * {
  white-space: nowrap;
}
.material-price strong {
  color: var(--el-color-primary);
}
</style>
