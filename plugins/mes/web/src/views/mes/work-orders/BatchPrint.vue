<script setup lang="ts">
import { computed, ref, onBeforeUnmount } from "vue";
import { getMesDrawings, type MesWorkOrder } from "@plugins/mes/web/src/api/mes";
import { message } from "@/utils/message";
import { mesProcessingTypeLabel, mesWorkOrderStatusLabel } from "../shared";
import { drawingKind } from "../drawingFormats";
import { printProjectCards } from "./printCard";
import { printDrawings } from "./printDrawings";

type Drawing = { name: string; url: string };
const visible = ref(false);
const drawings = ref(false);
const title = ref("");
const orders = ref<MesWorkOrder[]>([]);
const filter = ref("");
const selected = ref(new Set<string>());
const files = ref(new Map<string, Drawing | null>());
const preparing = ref(false);
const progress = ref(0);
let generation = 0;
const rows = computed(() => orders.value.filter(order =>
  !filter.value || order.processing_type_code === filter.value
));
const available = computed(() => rows.value.filter(order =>
  !drawings.value || files.value.get(order.id)?.url
));
const checked = computed(() => available.value.filter(order => selected.value.has(order.id)));
const loading = computed(() => drawings.value && files.value.size < orders.value.length);

function toggleAll(value: boolean) {
  for (const order of available.value) {
    if (value) selected.value.add(order.id);
    else selected.value.delete(order.id);
  }
}

function open(label: string, items: MesWorkOrder[], pdf: boolean, explicit = false) {
  const token = ++generation;
  title.value = label;
  orders.value = items;
  drawings.value = pdf;
  filter.value = "";
  selected.value = new Set(items.filter(item => explicit || item.status_code !== "cancelled").map(item => item.id));
  files.value.clear();
  visible.value = true;
  if (!pdf) return;

  let next = 0;
  async function loadFiles() {
    while (token === generation && next < items.length) {
      const { id } = items[next++];
      try {
        const { data } = await getMesDrawings(id);
        if (token !== generation) return;
        const file = data.items.find(item => drawingKind(item.file_name) === "pdf");
        files.value.set(id, file ? { name: file.file_name, url: file.url } : null);
      } catch {
        if (token === generation) files.value.set(id, { name: "读取失败", url: "" });
      }
    }
  }
  for (let i = 0; i < 4; i++) void loadFiles();
}
function stopLoading() {
  generation++;
}
onBeforeUnmount(stopLoading);
defineExpose({ open });

async function printSelected() {
  if (preparing.value || loading.value || !checked.value.length) return;
  preparing.value = true;
  progress.value = 0;
  const update = (count: number) => { progress.value = count; };
  try {
    if (drawings.value) {
      await printDrawings(checked.value.map(order => ({
        number: order.work_order_no,
        url: files.value.get(order.id)!.url,
      })), update);
    } else {
      await printProjectCards(title.value, checked.value, update);
    }
    visible.value = false;
  } catch (error) {
    message(error instanceof Error ? error.message : "打印失败", { type: "error" });
  } finally {
    preparing.value = false;
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="drawings ? '批量打印图纸' : '批量打印工单卡'"
    width="min(940px, 95vw)" :show-close="!preparing" :close-on-press-escape="!preparing"
    :close-on-click-modal="false" @close="stopLoading">
    <div class="print-toolbar">
      <strong>{{ title }}</strong>
      <el-radio-group v-model="filter" aria-label="货品类型" :disabled="preparing">
        <el-radio-button value="">全部</el-radio-button>
        <el-radio-button v-for="code in ['in_house', 'outsourced', 'purchased']" :key="code" :value="code">
          {{ mesProcessingTypeLabel(code) }}
        </el-radio-button>
      </el-radio-group>
    </div>
    <el-table :data="rows" row-key="id" max-height="440" empty-text="没有该类型的货品">
      <el-table-column width="48" align="center">
        <template #header>
          <el-checkbox aria-label="全选筛选结果" :disabled="preparing || loading || !available.length"
            :model-value="!!available.length && checked.length === available.length"
            :indeterminate="checked.length > 0 && checked.length < available.length"
            @change="toggleAll(!!$event)" />
        </template>
        <template #default="{ row }">
          <el-checkbox :aria-label="row.work_order_no" :disabled="preparing || (drawings && !files.get(row.id)?.url)"
            :model-value="selected.has(row.id) && (!drawings || !!files.get(row.id)?.url)"
            @change="$event ? selected.add(row.id) : selected.delete(row.id)" />
        </template>
      </el-table-column>
      <el-table-column prop="work_order_no" label="产品工单号" min-width="165" />
      <el-table-column label="货品类型" width="100">
        <template #default="{ row }">{{ mesProcessingTypeLabel(row.processing_type_code) }}</template>
      </el-table-column>
      <el-table-column prop="product_item_name" label="货品名称" min-width="145" />
      <el-table-column v-if="drawings" label="二维图纸" min-width="170" show-overflow-tooltip>
        <template #default="{ row }">
          <span v-if="!files.has(row.id)">读取中…</span>
          <span v-else-if="files.get(row.id)?.url">{{ files.get(row.id)?.name }}</span>
          <el-text v-else :type="files.get(row.id) ? 'danger' : 'info'">{{ files.get(row.id)?.name || '无 PDF 图纸' }}</el-text>
        </template>
      </el-table-column>
      <el-table-column prop="planned_quantity" label="计划数量" width="95" />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">{{ mesWorkOrderStatusLabel(row) }}</template>
      </el-table-column>
    </el-table>
    <template #footer>
      <span v-if="loading">读取图纸 {{ files.size }} / {{ orders.length }}</span>
      <el-button :disabled="preparing" @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="loading || !checked.length" :loading="preparing" @click="printSelected">
        {{ preparing ? `正在生成 ${progress} / ${checked.length}` : `打印所选（${checked.length}）` }}
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.print-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}
</style>
