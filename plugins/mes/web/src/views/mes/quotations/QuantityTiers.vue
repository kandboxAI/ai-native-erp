<script setup lang="ts">
import type { QuoteLine } from "./api";
import { engineeringPrice, engineeringTierPrice } from "./approval";
const props = defineProps<{
  line: QuoteLine;
  business: boolean;
  price: boolean;
  review?: boolean;
  original?: QuoteLine;
  currency: string;
}>();
const emit = defineEmits<{
  primary: [value: Partial<Pick<QuoteLine, "quantity" | "unit_price" | "engineering_unit_price">>];
  update: [tiers: NonNullable<QuoteLine["quantity_tiers"]>];
}>();
function add() {
  const tiers = props.line.quantity_tiers || [];
  const used = new Set([
    props.line.quantity,
    ...tiers.map((tier) => tier.quantity),
  ]);
  let quantity =
    props.line.quantity < 1000000
      ? Number(Math.min(1000000, props.line.quantity + 1).toFixed(3))
      : 1;
  while (used.has(quantity))
    quantity =
      quantity < 1000000
        ? Number(Math.min(1000000, quantity + 1).toFixed(3))
        : 1;
  if (tiers.length < 4)
    emit("update", [
      ...tiers,
      {
        quantity,
        unit_price: null,
        engineering_unit_price: null,
        calculation_note: "",
      },
    ]);
}
function remove(index: number) {
  if (index === 0) return;
  emit(
    "update",
    (props.line.quantity_tiers || []).filter((_, i) => i !== index - 1),
  );
}
function change(
  index: number,
  value: Partial<NonNullable<QuoteLine["quantity_tiers"]>[number]>,
) {
  if (index === 0) {
    emit("primary", value);
    return;
  }
  emit(
    "update",
    (props.line.quantity_tiers || []).map((tier, i) =>
      i === index - 1 ? { ...tier, ...value } : tier,
    ),
  );
}
</script>
<template>
  <el-popover placement="bottom" :width="690" trigger="click">
    <template #reference
      ><el-button link type="primary"
        >{{ business ? '增加 / 编辑数量档' : '数量报价' }}（{{ 1 + (line.quantity_tiers?.length || 0) }} 档）</el-button
      ></template
    >
    <p>数量单位 · {{ line.unit_name }}　币种 · {{ currency }}　主数量及其单价与主表同步。</p>
    <el-table :data="[line, ...(line.quantity_tiers || [])]" max-height="320" border>
      <el-table-column label="档位" width="100">
        <template #default="{ $index }">
          <el-tag v-if="$index === 0" size="small">1 · 主数量</el-tag>
          <span v-else>第 {{ $index + 1 }} 档</span>
        </template>
      </el-table-column>
      <el-table-column label="数量" width="160"
        ><template #default="{ row, $index }"
          ><el-input-number
            :model-value="row.quantity"
            :disabled="!business"
            :min="0.001"
            :max="1000000"
            :precision="3"
            controls-position="right"
            @update:model-value="
              (value) => change($index, { quantity: value })
            " /></template
      ></el-table-column>
      <el-table-column :label="price ? '本档工程原价' : '本档对客单价'" width="175"
        ><template #default="{ row, $index }"
          ><el-input-number
            v-if="price"
            :model-value="row.unit_price"
            :disabled="!!line.manual_cost && ($index === 0 || 'mode' in line.manual_cost)"
            :min="0"
            :max="100000000"
            :precision="2"
            controls-position="right"
            @update:model-value="
              (value) =>
                change($index, {
                  unit_price: value,
                  engineering_unit_price: value,
                })
            "
          />
          <span v-else>{{ row.unit_price ?? "未报价" }}</span>
          <small v-if="!price"
            >工程原价：{{
              ($index === 0 ? engineeringPrice(original || line) : engineeringTierPrice(
                original?.quantity_tiers?.find((tier) => tier.id === row.id) || row,
              )) ?? "未报价"
            }}
            {{ currency }}</small
          ></template
        ></el-table-column
      >
      <el-table-column label="核算依据" min-width="150"
        ><template #default="{ row, $index }"
          ><span v-if="$index === 0">—</span>
          <el-input v-else
            :model-value="row.calculation_note"
            :disabled="!price"
            maxlength="1000"
            placeholder="本数量档人工核算说明"
            @update:model-value="
              (value) => change($index, { calculation_note: value })
            " /></template
      ></el-table-column>
      <el-table-column v-if="business" label="操作" width="65"
        ><template #default="{ $index }"
          ><el-button v-if="$index > 0" link type="danger" @click="remove($index)"
            >移除</el-button
          ></template
        ></el-table-column
      >
    </el-table>
    <el-button
      v-if="business"
      :disabled="(line.quantity_tiers?.length || 0) >= 4"
      @click="add"
      >添加数量档（最多五档）</el-button
    >
    <p v-if="price">AI 采用仅回填主数量单价；其他数量档需独立人工核算。</p>
    <p v-else-if="review">数量档对客单价按本货品有效系数由工程原价计算。</p>
  </el-popover>
  <div v-for="(tier, index) in [line, ...(line.quantity_tiers || [])]" :key="index">
    <span v-if="index === 0">主 · </span>{{ tier.quantity }} {{ line.unit_name }} <span v-if="!business">× {{ tier.unit_price ?? "待报价" }}</span>
  </div>
</template>
