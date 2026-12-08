<script setup lang="ts">
import {ref,onMounted} from 'vue';
import {http} from '@/utils/http';
import {ElMessage} from 'element-plus';
import {getHttpErrorMessage} from '@/utils/http';
import ListPagination from '@/components/ListPagination/index.vue';
const now=new Date();
const month=ref(`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}`),keyword=ref(''),dispatch=ref<boolean>(),page=ref(1),size=ref(20),total=ref(0),loading=ref(false);
type Row={teacher_id:string;teacher_no:string;name:string;is_labor_dispatch:boolean;base:number|null;added:number|null;reduced:number|null;actual:number|null;substitute:number|null;status:string};
const rows=ref<Row[]>([]);
let sequence=0;
async function load(){const token=++sequence;loading.value=true;try{const r=await http.request<{data:{rows:Row[];total:number}}>('get','/api/education/payroll/teacher-workload',{params:{month:month.value,keyword:keyword.value,is_labor_dispatch:dispatch.value,page:page.value,page_size:size.value},timeout:120000});if(token===sequence){rows.value=r.data.rows;total.value=r.data.total;}}catch(e){if(token===sequence){rows.value=[];total.value=0;ElMessage.error(getHttpErrorMessage(e,'课时读取失败'));}}finally{if(token===sequence)loading.value=false;}}
function search(){page.value=1;load();}
onMounted(load);
</script>
<template>
 <div class="workload-page"><h2>教师月度课时</h2><section class="erp-list-panel">
 <el-form inline class="erp-query-form" @submit.prevent="search">
  <el-form-item label="月份"><el-date-picker v-model="month" type="month" value-format="YYYY-MM" :clearable="false" style="width:170px"/></el-form-item>
  <el-form-item label="教师"><el-input v-model="keyword" clearable placeholder="姓名或编号" style="width:200px"/></el-form-item>
  <el-form-item label="是否劳务派遣"><el-select v-model="dispatch" clearable placeholder="全部" style="width:160px"><el-option label="是" :value="true"/><el-option label="否" :value="false"/></el-select></el-form-item>
  <el-form-item><el-button type="primary" native-type="submit" :loading="loading">查询</el-button></el-form-item>
 </el-form>
 <el-table v-loading="loading" :data="rows" row-key="teacher_id">
  <el-table-column prop="name" label="教师姓名" min-width="120"/><el-table-column prop="teacher_no" label="教师编号" min-width="130"/>
  <el-table-column label="是否劳务派遣" width="140"><template #default="{row}"><el-tag :type="row.is_labor_dispatch?'warning':'info'">{{row.is_labor_dispatch?'是':'否'}}</el-tag></template></el-table-column>
  <el-table-column v-for="c in [{key:'base',name:'原排课时'},{key:'added',name:'增加课时'},{key:'reduced',name:'减少课时'},{key:'substitute',name:'其中帮人代课'},{key:'actual',name:'最终课时'}]" :key="c.key" :label="c.name" min-width="120"><template #default="{row}">{{row[c.key]??'—'}}</template></el-table-column>
  <el-table-column label="数据状态" width="130"><template #default="{row}">{{row.status==='available'?'已读取':row.status==='partial'?'部分日期未完整':'无正式课表'}}</template></el-table-column>
 </el-table>
 <ListPagination v-model:current-page="page" v-model:page-size="size" :total="total" @current-change="load" @size-change="search"/>
 <p class="scope-note">按所选月份已生效课表统计，原排＋增加－减少＝最终课时；代课包含在最终课时中，早读、自习巡视等班主任值班不计入。此处为课表核对数据，不是考勤或工资核算结果。</p>
 </section></div>
</template>
<style scoped>.workload-page{padding:20px}.workload-page h2{margin:0 0 20px}.erp-list-panel{background:var(--el-bg-color);padding:24px;border-radius:12px}.scope-note{font-size:13px;color:var(--el-text-color-secondary);margin:20px 0 0}</style>
