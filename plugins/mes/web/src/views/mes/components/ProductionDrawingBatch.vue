<script setup lang="ts">
import { computed, ref, watch } from "vue";
import ActionButton from "@/components/ActionButton/index.vue";
import ListPagination from "@/components/ListPagination/index.vue";
import type { MesOrderDefinition } from "@plugins/mes/web/src/api/mes";
import { drawingAccept } from "../drawingFormats";
import {
  mergeProductDrawingSelection,
  type ProductDrawing,
} from "../work-orders/productDrawings";

const props = defineProps<{
  products: MesOrderDefinition[];
  numbers: string[];
}>();
const visible = defineModel<boolean>();
const emit = defineEmits<{ apply: [index: number, files: ProductDrawing[]] }>();
type Entry = {
  name: string;
  file?: ProductDrawing;
  target?: number;
  method?: "精确匹配" | "模糊匹配" | "手动指定";
  reason: string;
};
const picker = ref<HTMLInputElement>();
const entries = ref<Entry[]>([]);
const page = ref(1);
const issuesOnly = ref(false);
const editing = ref<Entry>();
const normalize = (text: string) => text.trim().toLowerCase();
const targets = computed(() => {
  const result = new Map<string, Set<number>>();
  const names: string[] = [];
  props.products.forEach((product, index) => {
    const item = product.new_product || product.drawing_match;
    const label = product.product_label || "";
    const separator = label.indexOf(" · ");
    const code =
      item?.item_no || (separator < 0 ? "" : label.slice(0, separator));
    const name =
      item?.item_name ||
      (separator < 0 ? label : label.slice(separator + 3)).split(" / ")[0];
    names.push(normalize(name));
    for (const key of [code, name, props.numbers[index]]) {
      if (!key?.trim()) continue;
      const normalized = normalize(key);
      if (!result.has(normalized)) result.set(normalized, new Set());
      result.get(normalized)!.add(index);
    }
  });
  return { exact: result, names };
});

function matchDrawing(
  stem: string,
): Pick<Entry, "target" | "reason" | "method"> {
  const { exact, names } = targets.value;
  const hits = exact.get(stem);
  if (hits) {
    return hits.size === 1
      ? { target: [...hits][0], method: "精确匹配", reason: "" }
      : { reason: "匹配到多个货品" };
  }
  // 只匹配完整图号，避免把 A001 配到 A0012 或 A001-02。
  if (!stem) return { reason: "未匹配货品" };
  const escaped = stem.replace(/[.*+?^$()|[\]\\]/g, "\\$&");
  const pattern = new RegExp("(^|[^a-z0-9-])" + escaped + "(?![a-z0-9-])");
  let target: number | undefined;
  for (const [index, name] of names.entries()) {
    if (!pattern.test(name)) continue;
    if (target != null) return { reason: "匹配到多个货品" };
    target = index;
  }
  return target == null
    ? { reason: "未匹配货品" }
    : { target, method: "模糊匹配", reason: "" };
}

function addFiles(files: FileList | null) {
  if (!files?.length) return;
  const matches = new Map<string, ReturnType<typeof matchDrawing>>();
  for (const raw of Array.from(files)) {
    try {
      const [file] = mergeProductDrawingSelection([raw]);
      const stem = normalize(raw.name.replace(/\.[^.]+$/, ""));
      if (!matches.has(stem)) matches.set(stem, matchDrawing(stem));
      entries.value.push({
        name: raw.name,
        file,
        ...matches.get(stem)!,
      });
    } catch (error) {
      entries.value.push({ name: raw.name, reason: (error as Error).message });
    }
  }
  issuesOnly.value = false;
  page.value = 1;
}
function choose(event: Event) {
  const input = event.target as HTMLInputElement;
  addFiles(input.files);
  input.value = "";
}

// 同一位置的候选文件全部标记为冲突，避免按选择顺序误用某个版本。
const review = computed(() => {
  const slots = new Map<string, number>();
  for (const row of entries.value) {
    if (!row.file || row.target == null) continue;
    const key = `${row.target}:${row.file.kind}`;
    slots.set(key, (slots.get(key) || 0) + 1);
  }
  const ready = new Map<number, ProductDrawing[]>();
  const rows = entries.value.map((entry) => {
    const { target, file } = entry;
    let issue = entry.reason;
    if (target != null && file && props.products[target]) {
      if (
        props.products[target].drawing_files?.some((f) => f.kind === file.kind)
      )
        issue = "已有同类附件";
      else if (slots.get(`${target}:${file.kind}`)! > 1) issue = "同类文件重复";
      else {
        issue = "";
        if (!ready.has(target)) ready.set(target, []);
        ready.get(target)!.push(file);
      }
    }
    return { entry, issue };
  });
  return { rows, ready, issues: rows.filter((row) => row.issue) };
});
const filtered = computed(() =>
  issuesOnly.value ? review.value.issues : review.value.rows,
);
const pageRows = computed(() =>
  filtered.value.slice((page.value - 1) * 20, page.value * 20),
);
watch(issuesOnly, () => {
  page.value = 1;
});
watch(filtered, (rows) => {
  page.value = Math.min(page.value, Math.max(1, Math.ceil(rows.length / 20)));
  if (!rows.length) issuesOnly.value = false;
});
function removePending() {
  entries.value = review.value.rows
    .filter((row) => !row.issue)
    .map((row) => row.entry);
  editing.value = undefined;
  issuesOnly.value = false;
  page.value = 1;
}
function apply() {
  if (!review.value.ready.size || review.value.issues.length) return;
  for (const [index, files] of review.value.ready) {
    const combined = [...(props.products[index].drawing_files || []), ...files];
    emit(
      "apply",
      index,
      combined.sort(
        (a, b) => Number(a.kind === "model") - Number(b.kind === "model"),
      ),
    );
  }
  visible.value = false;
}
</script>

<template>
  <el-dialog
    v-model="visible"
    append-to-body
    title="批量上传图纸与模型"
    width="min(960px, 96vw)"
    top="5vh"
    :close-on-click-modal="false"
  >
    <div
      class="drop-zone"
      @dragover.prevent
      @drop.prevent="addFiles($event.dataTransfer?.files ?? null)"
    >
      <input
        ref="picker"
        hidden
        type="file"
        multiple
        :accept="drawingAccept"
        @change="choose"
      />
      <ActionButton intent="upload" @click="picker?.click()"
        >选择文件</ActionButton
      >
      <span
        >或拖入多份文件，每款可选一份 PDF 和一份模型或其他原件，单文件不超过 20
        MB。</span
      >
      <p>
        优先按货品编码、名称或产品工单号精确匹配，再从货品名称中查找完整图号。
      </p>
    </div>
    <template v-if="entries.length">
      <div class="summary">
        <strong
          >已匹配 {{ entries.length - review.issues.length }} /
          {{ entries.length }} 份文件，涉及
          {{ review.ready.size }} 款货品</strong
        >
        <el-checkbox v-model="issuesOnly" :disabled="!review.issues.length">
          只看待处理（{{ review.issues.length }}）
        </el-checkbox>
        <el-popconfirm
          v-if="review.issues.length"
          width="280"
          :title="`从本次上传列表移除所有分页中的 ${review.issues.length} 份待处理文件？已匹配文件将保留。`"
          confirm-button-text="移除"
          cancel-button-text="取消"
          confirm-button-type="danger"
          @confirm="removePending"
        >
          <template #reference>
            <el-button link type="danger">移除全部待处理</el-button>
          </template>
        </el-popconfirm>
      </div>
      <el-table :data="pageRows" max-height="42vh">
        <el-table-column
          prop="entry.name"
          label="文件名"
          min-width="195"
          show-overflow-tooltip
        />
        <el-table-column label="产品工单号 / 货品" min-width="310">
          <template #default="{ row: { entry } }">
            <el-select
              v-if="editing === entry"
              v-model="entry.target"
              filterable
              placeholder="搜索工单号或货品"
              @change="
                entry.method = '手动指定';
                editing = undefined;
              "
            >
              <el-option
                v-for="(product, index) in products"
                :key="index"
                :label="numbers[index] + ' / ' + product.product_label"
                :value="index"
              />
            </el-select>
            <template v-else-if="entry.file">
              <span v-if="entry.target != null"
                >{{ numbers[entry.target] }} /
                {{ products[entry.target]?.product_label }}</span
              >
              <el-button link type="primary" @click="editing = entry">
                {{ entry.target == null ? "指定货品" : "更改" }}
              </el-button>
            </template>
          </template>
        </el-table-column>
        <el-table-column label="匹配结果" width="170">
          <template #default="{ row }">
            <el-text
              :type="
                row.issue
                  ? 'warning'
                  : row.entry.method === '模糊匹配'
                    ? 'primary'
                    : 'success'
              "
              >{{ row.issue || row.entry.method }}</el-text
            >
          </template>
        </el-table-column>
        <el-table-column label="操作" width="70">
          <template #default="{ row }">
            <el-button
              link
              type="danger"
              @click="entries.splice(entries.indexOf(row.entry), 1)"
              >移除</el-button
            >
          </template>
        </el-table-column>
      </el-table>
      <ListPagination
        v-if="filtered.length > 20"
        v-model:current-page="page"
        :page-size="20"
        :total="filtered.length"
        layout="total, prev, pager, next"
      />
    </template>
    <template #footer>
      <div class="erp-form-actions">
        <span>{{
          review.issues.length
            ? "请重新指定货品或移除待处理文件"
            : "文件将在保存项目时上传"
        }}</span>
        <el-button @click="visible = false">取消</el-button>
        <el-button
          type="primary"
          :disabled="!review.ready.size || !!review.issues.length"
          @click="apply"
        >
          确认匹配
        </el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.drop-zone {
  padding: 16px;
  text-align: center;
  background: var(--el-fill-color-lighter);
  border: 1px dashed var(--el-border-color);
  border-radius: 6px;
}
.drop-zone span {
  margin-left: 10px;
}
.drop-zone p {
  margin: 8px 0 0;
  color: var(--el-text-color-secondary);
}
.summary {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: center;
  margin: 12px 0;
}
.summary strong {
  margin-right: auto;
}
</style>
