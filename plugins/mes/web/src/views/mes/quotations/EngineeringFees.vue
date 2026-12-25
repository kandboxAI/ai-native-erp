<script setup lang="ts">
import { computed, ref } from "vue";
import { ElMessage } from "element-plus";
import type { QuoteLine } from "./api";
import { engineeringFeeChanges, requestedFeeGroups } from "./validation";

const props = defineProps<{
  lines: QuoteLine[];
  currency: string;
  busy: boolean;
}>();
const visible = ref(false);
const overwrite = ref(false);
const amounts = ref(new Map<string, number | null>());
const groups = computed(() => requestedFeeGroups(props.lines));
const changes = computed(() =>
  engineeringFeeChanges(groups.value, amounts.value, overwrite.value),
);
const replaced = computed(
  () =>
    changes.value.filter(({ item }) => item.engineering_amount != null).length,
);

function open() {
  amounts.value.clear();
  overwrite.value = false;
  visible.value = true;
}
function apply() {
  if (props.busy || !changes.value.length) return;
  const updates = changes.value;
  for (const { item, amount } of updates) item.engineering_amount = amount;
  visible.value = false;
  ElMessage.success(
    "已填写 " + updates.length + " 笔附加费用，请保存报价进度或提交初审",
  );
}
</script>

<template>
  <el-tooltip
    content="请勾选含附加项目的待报价货品"
    :disabled="!!groups.length"
  >
    <span>
      <el-button
        type="primary"
        plain
        size="small"
        :disabled="busy || !groups.length"
        @click="open"
      >
        批量填写附加项目
      </el-button>
    </span>
  </el-tooltip>
  <el-dialog
    v-model="visible"
    title="批量填写附加项目"
    width="min(600px, 94vw)"
    append-to-body
    destroy-on-close
    :close-on-click-modal="false"
  >
    <p>
      仅填写所选货品已有的附加项目，每项按每条货品收取一次。留空不修改，不收费请填
      0。
    </p>
    <el-table :data="groups" row-key="code" border max-height="45vh">
      <el-table-column prop="name" label="附加项目" min-width="132" />
      <el-table-column label="待填 / 总数" width="110" align="center">
        <template #default="{ row }"
          >{{ row.empty.length }} / {{ row.items.length }}</template
        >
      </el-table-column>
      <el-table-column :label="'工程金额（' + currency + '）'" min-width="210">
        <template #default="{ row }">
          <el-input-number
            style="width: 100%"
            :model-value="amounts.get(row.code)"
            :min="0"
            :max="100000000"
            :precision="2"
            :disabled="!overwrite && !row.empty.length"
            placeholder="留空不修改"
            @update:model-value="
              (value) => amounts.set(row.code, value ?? null)
            "
          />
        </template>
      </el-table-column>
    </el-table>
    <el-checkbox v-model="overwrite">覆盖已填写的工程金额</el-checkbox>
    <span v-if="replaced">（将覆盖 {{ replaced }} 笔）</span>
    <template #footer>
      <div class="erp-form-actions">
        <el-button @click="visible = false">取消</el-button>
        <el-button
          type="primary"
          :disabled="busy || !changes.length"
          @click="apply"
          >应用（{{ changes.length }} 笔）</el-button
        >
      </div>
    </template>
  </el-dialog>
</template>
