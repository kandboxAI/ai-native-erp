<script setup lang="ts">
import { getCurrentInstance, nextTick, onMounted, watch } from "vue";
import QRCode from "qrcode/lib/core/qrcode.js";

const props = defineProps<{ text: string }>();
const instance = getCurrentInstance();
const canvasId = `phone-qr-${instance?.uid || 0}`;
async function draw() {
  await nextTick();
  if (!props.text) return;
  // 手机批次码仅含 ASCII，用字节输入兼容无 TextEncoder 的微信运行环境。
  const data = Uint8Array.from(props.text, (char) => char.charCodeAt(0));
  const { modules } = QRCode.create([{ data, mode: "byte" }], {
    errorCorrectionLevel: "M",
  });
  const context = uni.createCanvasContext(canvasId, instance?.proxy);
  const edge = 220;
  const unit = edge / (modules.size + 8);
  context.setFillStyle("#ffffff");
  context.fillRect(0, 0, edge, edge);
  context.setFillStyle("#000000");
  for (let row = 0; row < modules.size; row++) {
    for (let col = 0; col < modules.size; col++) {
      if (modules.get(row, col))
        context.fillRect((col + 4) * unit, (row + 4) * unit, unit, unit);
    }
  }
  context.draw();
}
onMounted(draw);
watch(() => props.text, draw);
</script>

<template>
  <canvas
    :id="canvasId"
    :canvas-id="canvasId"
    style="width: 220px; height: 220px"
  />
</template>
