<script setup lang="ts">
import { computed, ref } from "vue";
import type { QuoteLine } from "./api";
import { compareDrawing, requirementsOf, type ReviewValues } from "./drawingReview";
import QuotationFiles from "./QuotationFiles.vue";

const props = defineProps<{
  line: QuoteLine;
  quoteId: string;
  editable: boolean;
  confirmable: boolean;
  confirmed: boolean;
  busy: boolean;
}>();
const emit = defineEmits<{ close: []; confirm: [values: ReviewValues] }>();
const values = ref(requirementsOf(props.line));
const data = computed(() => props.line.recognition?.quick_data ?? {});
const rows = computed(() => compareDrawing(values.value, data.value));
const hasFacts = computed(() => rows.value.some(row => row.value));
const invalid = computed(() => !values.value.customer_material.trim() ||
  rows.value.some(row => values.value[row.key].trim().length > row.max));
const changed = computed(() => JSON.stringify(values.value) !== JSON.stringify(requirementsOf(props.line)));
</script>

<template>
  <el-dialog :model-value="true" :title="'AI 图纸审核 · ' + line.drawing_no + ' / ' + line.drawing_revision"
    width="min(960px, 96vw)" append-to-body :close-on-click-modal="false" :show-close="!busy"
    :close-on-press-escape="!busy" @close="emit('close')">
    <div class="sources">
      <QuotationFiles :line="line" :quote-id="quoteId" :editable="false" :busy="busy" />
    </div>
    <p>仅核对主图纸和主模型。优先比对图纸标注，缺少完整尺寸时参考模型包围盒。红色表示文本或数值有差异，请对照原图核实译名、单位和公差。</p>
    <p v-if="data.model_material">模型材料　{{ data.model_material }}</p>
    <p v-if="data.drawing_bounds">图纸尺寸　{{ data.drawing_bounds.map(n => n ?? '—').join(' × ') }} mm　　模型包围盒　{{ data.bounds?.join(' × ') }} mm</p>
    <p v-if="line.note" class="note">客户备注　{{ line.note }}</p>
    <el-alert v-for="message in data.warnings" :key="message" :title="message" type="warning" :closable="false" />
    <el-table :data="rows" border class="comparison">
      <el-table-column label="审核项" prop="label" width="124" />
      <el-table-column label="客户要求" min-width="200">
        <template #default="{ row }">
          <el-input v-if="editable" v-model="values[row.key as keyof ReviewValues]" type="textarea"
            :autosize="{ minRows: 1, maxRows: 5 }" :aria-label="row.label" :maxlength="row.max"
            :disabled="busy" :placeholder="row.key === 'customer_dimensions' ? '长 × 宽 × 高 或 Φ外径' : '未填写'" />
          <span v-else>{{ values[row.key as keyof ReviewValues] || '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="图纸 / 模型识别结果" min-width="200">
        <template #default="{ row }">
          <span :class="{ different: row.state === '有差异' }">{{ row.value || "—" }}</span>
          <el-button v-if="editable && row.value && !row.incomplete && row.state !== '一致'" link
            type="primary" :disabled="busy || row.value.length > row.max"
            @click="values[row.key as keyof ReviewValues] = row.value">
            {{ row.value.length > row.max ? "内容较长，请手动整理" : "采用识别值" }}
          </el-button>
        </template>
      </el-table-column>
      <el-table-column label="比对结果" width="112">
        <template #default="{ row }">
          <el-tag :type="row.state === '有差异' ? 'danger' : row.attention ? 'warning' : row.state === '一致' ? 'success' : 'info'">
            {{ row.state }}
          </el-tag>
        </template>
      </el-table-column>
    </el-table>
    <p v-if="data.hardness">图纸硬度要求　{{ data.hardness }}</p>
    <p v-if="!hasFacts">未提取到可比对的字段，请查看原图并人工核对。</p>
    <p v-else-if="confirmed && !changed && line.recognition?.reviewed_at">业务已确认 · {{ new Date(line.recognition.reviewed_at).toLocaleString() }}</p>
    <p v-else-if="editable">确认时会保存整张询价草稿。未采用的差异保留客户填写值，工程报价不受审核进度限制。</p>
    <p v-else>已提交的客户要求只读。如需修正，请按询价流程退回业务或新建修订。</p>
    <template #footer>
      <div class="erp-form-actions">
        <el-button :disabled="busy" @click="emit('close')">{{ changed ? "取消修改" : "关闭" }}</el-button>
        <el-button v-if="confirmable && hasFacts && (!confirmed || changed)" type="primary" :loading="busy"
          :disabled="invalid" @click="emit('confirm', values)">
          {{ editable ? (changed ? "保存修改并确认" : "保留客户要求并确认") : "确认已核对" }}
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.sources { max-height: 140px; overflow-y: auto; }
.comparison { margin: 14px 0; }
.different { color: var(--el-color-danger); font-weight: 600; }
p { margin: 10px 0; line-height: 1.6; }
.note { white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
