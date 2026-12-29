<script setup lang="ts">
import { onMounted, ref } from "vue";
import { ElMessage } from "element-plus";
import BusinessTable from "../components/BusinessTable.vue";
import {
  useSampleApi,
  type SocialBill,
  type SocialDetail,
} from "@plugins/mini/web/src/api/mini";
const { listSocialBills, getSocialBill } = useSampleApi();
const rows = ref<SocialBill[]>([]);
const detail = ref<SocialDetail>();
const show = ref(false);
const columns: TableColumnList = [
  { prop: "org_name", label: "组织" },
  { prop: "period_month", label: "所属月" },
  { prop: "employer_amount", label: "单位承担" },
  { prop: "employee_amount", label: "个人承担" },
  { prop: "total_amount", label: "合计" },
  { prop: "paid_amount", label: "历史付款" },
  { label: "操作", slot: "detail" },
];
async function load() {
  const res = await listSocialBills();
  if (res.code) return ElMessage.error(res.message);
  rows.value = res.data;
}
async function open(id: string) {
  const res = await getSocialBill(id);
  if (res.code) return ElMessage.error(res.message);
  detail.value = res.data;
  show.value = true;
}
onMounted(load);
</script>
<template>
  <BusinessTable
    title="历史缴费单（只读）"
    :data="rows"
    :columns="columns"
    :organization-filter-visible="false"
    @refresh="load"
  >
    <template #buttons
      ><router-link to="/mini/payroll"
        >前往工资核算与对账</router-link
      ></template
    >
    <template #detail="{ row }"
      ><el-button link type="primary" @click="open(row.id)"
        >明细</el-button
      ></template
    >
  </BusinessTable>
  <el-dialog v-model="show" title="历史缴费明细" width="80%">
    <el-table :data="detail?.lines">
      <el-table-column prop="full_name" label="员工" fixed />
      <el-table-column
        v-for="(label, key) in {
          pension: '养老',
          medical: '医疗',
          unemployment: '失业',
          housing: '公积金',
        }"
        :key="key"
        :label="label"
      >
        <el-table-column :prop="key + '_employee_amount'" label="个人" />
        <el-table-column :prop="key + '_employer_amount'" label="单位" />
      </el-table-column>
      <el-table-column prop="injury_employer_amount" label="单位工伤" />
    </el-table>
  </el-dialog>
</template>
