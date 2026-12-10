<script setup lang="ts">
import { computed } from "vue";
import { money, type PayrollRow } from "../../../api/eduPayslip";
const props = defineProps<{ row: PayrollRow }>();
const groups = computed(() => {
 const result: Record<string, NonNullable<PayrollRow['fields']>> = {};
 for (const f of props.row.fields || []) {
  if (f.value == null || !String(f.value).trim() || Number(String(f.value).replaceAll(',', '')) === 0) continue;
  (result[f.group || '其他信息'] ||= []).push(f);
 }
 return Object.entries(result).map(([name, fields]) => ({name, fields}));
});
</script>
<template>
  <div class="slip-head">
    <div>
      <span>{{ row.month }} 工资条</span>
      <h2>{{ row.name }}</h2>
      <small>{{ row.type_name }} · {{ row.sheet }}</small>
    </div>
    <div v-if="Number(row.net) !== 0" class="amount">
      <small>实发工资（元）</small><strong>{{ money(row.net) }}</strong>
    </div>
  </div>
  <section v-for="g in groups" :key="g.name" class="slip-group">
    <h3>{{ g.name }}</h3>
    <el-descriptions :column="2" border class="slip-fields">
      <el-descriptions-item v-for="(field,i) in g.fields" :key="i" :label="field.label">{{field.value}}</el-descriptions-item>
    </el-descriptions>
  </section>
</template>
<style scoped>
.slip-group { margin-bottom:20px; }.slip-group h3 {font-size:15px;margin:0 0 12px;color:var(--el-text-color-primary);}
.slip-head {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  align-items: center;
  padding: 24px;
  background: var(--el-fill-color-light);
  border-radius: 12px;
  margin-bottom: 20px;
}
.slip-head h2 {
  margin: 8px 0;
}
.slip-head small {
  color: var(--el-text-color-secondary);
}
.amount {
  text-align: right;
  flex-shrink: 0;
}
.amount strong {
  display: block;
  font-size: 30px;
  color: var(--el-color-primary);
  margin-top: 8px;
  font-variant-numeric: tabular-nums;
}
.slip-fields {
  overflow-wrap: anywhere;
}
@media (max-width: 600px) {
  .slip-head {
    align-items: flex-start;
    flex-direction: column;
  }
  .amount {
    text-align: left;
  }
}
</style>
