<script setup lang="ts">
import { nextTick, ref } from "vue";
import ActionButton from "@/components/ActionButton/index.vue";
import type { ManualField } from "../../quotations/api";

const props = defineProps<{ fields: ManualField[] }>();
const emit = defineEmits<{ change: [] }>();
const dragged = ref<number>();
const over = ref<number>();
const table = ref<HTMLTableElement>();
const created = new Set<string>();
function add() {
  const id = ("fee_" + Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, "0")).join("")) as ManualField["id"];
  props.fields.push({
    id, name: "", color: "#00b050", pricing: "unit", category: "process",
    default_visible: true, is_active: true
  });
  created.add(id);
  emit("change");
  nextTick(() => table.value?.querySelector<HTMLInputElement>("tbody tr:last-child input")?.focus());
}
function move(from: number | undefined, to: number) {
  if (from == null || from === to || to < 0 || to >= props.fields.length) return;
  const [field] = props.fields.splice(from, 1);
  props.fields.splice(to, 0, field);
  emit("change");
}
function dragStart(event: DragEvent, i: number) {
  dragged.value = i;
  event.dataTransfer?.setData("text/plain", String(i));
}
</script>

<template>
  <div class="heading">
    <div>
      <strong>费用列 · {{ fields.filter(f => f.is_active).length }} 项启用</strong>
      <p>费用列排在材料费用之后、工序费用之前。零件净重、原料重量和总价为固定字段。拖动左侧手柄调整顺序。两种报价模式共用此配置，已保存核价的询价沿用原配置。</p>
    </div>
    <ActionButton intent="create" :disabled="fields.length >= 100" @click="add">新增费用列</ActionButton>
  </div>
  <div class="field-list">
    <table ref="table" aria-label="人工核价字段配置">
      <thead>
        <tr>
          <th>排序</th><th>字段名称</th><th>计价方式</th><th>费用归类</th>
          <th>交期估算（元/小时）</th><th>表头色</th><th>默认显示</th><th>启用</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(field, i) in fields" :key="field.id"
          :class="{ inactive: !field.is_active, target: over === i && dragged != null }"
          @dragover.prevent="over = i" @drop.prevent="move(dragged, i); over = undefined">
          <td>
            <span draggable="true" class="handle" title="拖动排序"
              @dragstart="dragStart($event, i)" @dragend="dragged = over = undefined">⠿ {{ i + 1 }}</span>
          </td>
          <td><el-input v-model="field.name" maxlength="30" placeholder="如激光切割" aria-label="字段名称" /></td>
          <td>
            <el-select v-model="field.pricing" aria-label="计价方式" :disabled="field.id === 'tooling'" @change="emit('change')">
              <el-option value="unit" label="单件费用" />
              <el-option value="spread" label="按数量分摊" />
              <el-option value="reference" label="仅作参考" />
            </el-select>
          </td>
          <td>
            <span v-if="field.pricing === 'reference'">不计入单价</span>
            <el-select v-else v-model="field.category" aria-label="费用归类" :disabled="field.id === 'tooling'" @change="emit('change')">
              <el-option value="process" label="计入工序费用" />
              <el-option value="separate" label="单独计入单价" />
            </el-select>
          </td>
          <td>
            <span v-if="['surface','heat'].includes(field.id)">按固定工期</span>
            <span v-else-if="['casting','third_inspection','tooling'].includes(field.id) || field.pricing === 'reference'">不计交期</span>
            <el-input-number v-else v-model="field.hourly_rate" :controls="false" :min="0.01" :max="1e8"
              :precision="2" :aria-label="field.name + '小时费率'" placeholder="同名工艺费率" @change="emit('change')" />
          </td>
          <td><input v-model="field.color" type="color" :aria-label="field.name + '表头颜色'" /></td>
          <td><el-switch v-model="field.default_visible" size="small" :disabled="!field.is_active" @change="emit('change')" /></td>
          <td><el-switch v-model="field.is_active" size="small" :disabled="field.id === 'tooling'" @change="emit('change')" /></td>
          <td>
            <el-button link :disabled="!i" title="上移" @click="move(i, i - 1)">↑</el-button>
            <el-button link :disabled="i === fields.length - 1" title="下移" @click="move(i, i + 1)">↓</el-button>
            <el-button v-if="created.has(field.id)" link type="danger" @click="fields.splice(i, 1); emit('change')">移除</el-button>
          </td>
        </tr>
      </tbody>
    </table>
  </div>
  <p>工序费率留空时取唯一同名工艺的小时费率。总工时按每天 10 小时串行估算，费率只用于交期。</p>
  <p>按数量分摊时填写该档总额。开模费固定按档分摊。默认隐藏的费用仍参与计算，停用后新核价不再使用该列。</p>
</template>

<style scoped>
.heading { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
p { font-size: 13px; color: var(--el-text-color-regular); margin: 6px 0 0; }
.field-list { max-height: 43vh; overflow: auto; border: 1px solid var(--el-border-color-light); }
table { width: 100%; min-width: 858px; border-spacing: 0; border-collapse: separate; }
th, td { text-align: center; padding: 6px; border-bottom: 1px solid var(--el-border-color-lighter); white-space: nowrap; }
th { position: sticky; top: 0; background: var(--el-fill-color-light); z-index: 2; }
td:nth-child(2) { min-width: 155px; }
td:nth-child(3), td:nth-child(4) { min-width: 148px; }
.handle { cursor: grab; color: var(--el-text-color-secondary); padding: 5px; }
input[type=color] { cursor: pointer; width: 30px; height: 26px; border: none; background: transparent; }
.inactive { background: var(--el-fill-color-lighter); }
.target { background: var(--el-color-primary-light-9); }
</style>
