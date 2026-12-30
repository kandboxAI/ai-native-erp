<script setup lang="ts">
import type { MesCuttingMaterial } from "@plugins/mes/web/src/api/mes";

defineProps<{ materials: MesCuttingMaterial[]; quantity: number }>();
</script>

<template>
  <el-collapse v-if="materials.length" :model-value="['materials']">
    <el-collapse-item name="materials" :title="'报价用料参考（' + materials.length + '）'">
      <el-table :data="materials" size="small" max-height="260" border>
        <el-table-column label="来源" width="95">
          <template #default="{ row }">
            {{ row.source_key === 'main' ? '主材料' : row.source_key.startsWith('component:') ? '组件' : '附加材料' }}
          </template>
        </el-table-column>
        <el-table-column label="名称 / 图号" min-width="145">
          <template #default="{ row }">{{ [row.name, row.drawing_no].filter(Boolean).join(' · ') }}</template>
        </el-table-column>
        <el-table-column prop="material" label="材料" min-width="122" />
        <el-table-column prop="specification" label="毛坯规格" min-width="155" />
        <el-table-column label="单件用量" width="105">
          <template #default="{ row }">{{ Number(row.usage) }} {{ row.unit_name }}</template>
        </el-table-column>
        <el-table-column label="计划总用量" min-width="120">
          <template #default="{ row }">{{ Number((quantity * Number(row.usage)).toFixed(6)) }} {{ row.unit_name }}</template>
        </el-table-column>
      </el-table>
      仅供参考。需要采购时，在工序中选择「按图采购下料」，同一货品的全部材料会带入一道下料工序，可逐行修改。
    </el-collapse-item>
  </el-collapse>
</template>
