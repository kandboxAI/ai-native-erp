<script setup lang="ts">
import type {
  ResourceRequirement,
  ResourceDevice,
} from "@plugins/edu/web/src/api/eduLessonResources";
const rows = defineModel<ResourceRequirement[]>({ required: true });
const props = defineProps<{
  devices: ResourceDevice[];
  types: { value: string; label: string }[];
  roomName?: string;
}>();
function add(named: boolean) {
  rows.value = [
    ...rows.value,
    {
      device_type_code: props.types[0]?.value || "",
      quantity: 1,
      ...(named ? { device_id: "" } : {}),
    },
  ];
}
function selectDevice(row: ResourceRequirement, id: string) {
  row.device_type_code =
    props.devices.find((item) => item.id === id)?.device_type_code || "";
  row.quantity = 1;
}
</script>
<template>
  <section class="requirement-editor">
    <p>
      两种方式均使用当前场地的设备台账。按类型预留时不固定机器编号，指定机器时必须使用所选设备；两种方式的需求数量合计，不能重复计数。
    </p>
    <div v-for="(row, index) in rows" :key="index" class="requirement-row">
      <template v-if="row.device_id !== undefined && row.device_id !== null">
        <el-tag>指定机器预留</el-tag>
        <el-select
          v-model="row.device_id"
          filterable
          placeholder="选择场地内的具体机器"
          @change="selectDevice(row, $event)"
        >
          <el-option
            v-for="device in devices"
            :key="device.id"
            :value="device.id"
            :label="`${device.label || device.machine_no || device.asset_no} ${device.status_code === 'available' ? '' : '（当前不可用）'}`"
            :disabled="device.status_code !== 'available'"
          />
        </el-select>
      </template>
      <template v-else>
        <el-tag type="info">按类型和数量预留</el-tag>
        <el-select v-model="row.device_type_code" placeholder="设备类型">
          <el-option
            v-for="type in types"
            :key="type.value"
            :value="type.value"
            :label="type.label"
          />
        </el-select>
        <el-input-number
          v-model="row.quantity"
          :min="1"
          :max="10000"
          controls-position="right"
        />
      </template>
      <div class="requirement-source">
        来源：{{ roomName || "当前场地" }}的{{
          types.find((type) => type.value === row.device_type_code)?.label ||
          "设备"
        }}台账
        <span v-if="row.device_id === undefined || row.device_id === null">
          · 不固定机器编号，数量不包含另行指定的机器</span
        >
        <span v-else> · 固定使用所选机器，每项 1 台</span>
      </div>
      <el-button
        link
        type="danger"
        @click="rows = rows.filter((_, i) => i !== index)"
        >移除</el-button
      >
    </div>
    <div class="requirement-actions">
      <el-button @click="add(false)">按类型和数量预留</el-button>
      <el-button @click="add(true)">指定机器预留</el-button>
    </div>
  </section>
</template>
<style scoped>
.requirement-editor p {
  margin: 0 0 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
.requirement-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
}
.requirement-source {
  order: 1;
  flex-basis: 100%;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.requirement-row .el-select {
  flex: 1;
  min-width: 100px;
}
.requirement-row .el-input-number {
  width: 110px;
  flex-shrink: 0;
}
.requirement-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.requirement-actions .el-button {
  margin: 0;
}
@media (width <= 540px) {
  .requirement-row {
    flex-wrap: wrap;
  }
}
</style>
