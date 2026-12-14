<script setup lang="ts">
withDefaults(
  defineProps<{ modelValue: boolean; title: string; width?: string }>(),
  {
    width: "1120px",
  },
);
const emit = defineEmits<{ "update:modelValue": [value: boolean] }>();
</script>

<template>
  <el-dialog
    :model-value="modelValue"
    :title="title"
    :width="width"
    class="patrol-detail-dialog"
    align-center
    append-to-body
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div class="patrol-detail-content"><slot /></div>
    <template #footer>
      <div class="erp-form-actions">
        <div class="erp-form-actions__primary">
          <slot name="footer">
            <el-button
              data-action="neutral"
              @click="emit('update:modelValue', false)"
              >关闭</el-button
            >
          </slot>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
:global(.patrol-detail-dialog) {
  display: flex;
  flex-direction: column;
  max-width: calc(100vw - 48px);
  max-height: calc(100vh - 48px);
  max-height: calc(100dvh - 48px);
  padding: 0;
  margin: 24px auto;
  overflow: hidden;
  border-radius: 10px;
}
:global(.patrol-detail-dialog .el-dialog__header) {
  flex-shrink: 0;
  padding: 20px 24px;
  margin: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
}
:global(.patrol-detail-dialog .el-dialog__headerbtn) {
  top: 12px;
  right: 12px;
}
:global(.patrol-detail-dialog .el-dialog__title) {
  font-size: 17px;
  font-weight: 600;
}
:global(.patrol-detail-dialog .el-dialog__body) {
  flex: 1;
  min-height: 0;
  padding: 20px 24px;
  overflow: auto;
  overscroll-behavior: contain;
}
:global(.patrol-detail-dialog .el-dialog__footer) {
  flex-shrink: 0;
  padding: 14px 24px;
  border-top: 1px solid var(--el-border-color-lighter);
}
:global(.patrol-detail-dialog .erp-form-actions) {
  margin-top: 0;
}
:global(.patrol-detail-dialog .patrol-detail-content) {
  display: grid;
  min-width: 0;
  gap: 20px;
}
:global(.patrol-detail-dialog .patrol-detail-section) {
  min-width: 0;
}
:global(.patrol-detail-dialog .patrol-section-heading) {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
:global(.patrol-detail-dialog .patrol-section-heading h3) {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}
:global(.patrol-detail-dialog .patrol-section-heading small) {
  font-weight: 400;
  color: var(--el-text-color-secondary);
}
:global(.patrol-detail-dialog .patrol-detail-meta) {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px 24px;
  padding: 18px;
  margin: 0;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}
:global(.patrol-detail-dialog .patrol-detail-meta > div) {
  min-width: 0;
}
:global(.patrol-detail-dialog .patrol-detail-meta dt) {
  margin-bottom: 6px;
  font-size: 12px;
  line-height: 18px;
  color: var(--el-text-color-secondary);
}
:global(.patrol-detail-dialog .patrol-detail-meta dd) {
  margin: 0;
  line-height: 22px;
  overflow-wrap: anywhere;
  color: var(--el-text-color-primary);
}
:global(.patrol-detail-dialog .patrol-meta-wide) {
  grid-column: 1 / -1;
}
:global(.patrol-detail-dialog .patrol-note) {
  padding: 14px 16px;
  margin: 0;
  line-height: 24px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  background: var(--el-fill-color-light);
  border-radius: 6px;
}
:global(.patrol-detail-dialog .patrol-note + .patrol-note) {
  margin-top: 10px;
}
:global(.patrol-detail-dialog .patrol-detail-table) {
  width: 100%;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}
:global(.patrol-detail-dialog .patrol-detail-table th.el-table__cell) {
  background: var(--el-fill-color-light);
}
:global(.patrol-detail-dialog .patrol-detail-table .cell) {
  line-height: 23px;
  overflow-wrap: anywhere;
}
:global(.patrol-detail-dialog .patrol-item-note) {
  margin: 0;
  line-height: 23px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
:global(.patrol-detail-dialog .patrol-item-note + .patrol-item-note) {
  margin-top: 6px;
}
:global(.patrol-detail-dialog .patrol-item-note span) {
  color: var(--el-text-color-secondary);
}
:global(.patrol-detail-dialog .patrol-evidence-card) {
  padding: 16px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}
:global(.patrol-detail-dialog .patrol-evidence-card + .patrol-evidence-card) {
  margin-top: 12px;
}
:global(.patrol-detail-dialog .patrol-evidence-heading) {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
:global(.patrol-detail-dialog .patrol-evidence-heading p) {
  margin: 0;
  line-height: 22px;
  overflow-wrap: anywhere;
}
:global(.patrol-detail-dialog .patrol-evidence-heading time) {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
:global(.patrol-detail-dialog .patrol-empty) {
  margin: 0;
  font-size: 13px;
  line-height: 22px;
  color: var(--el-text-color-secondary);
}
:global(.patrol-detail-dialog .patrol-timeline) {
  padding-left: 6px;
  margin: 0;
}
:global(.patrol-detail-dialog .patrol-timeline .el-timeline-item:last-child) {
  padding-bottom: 0;
}
:global(.patrol-detail-dialog .patrol-event-note) {
  margin: 4px 0 0;
  line-height: 23px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
:global(.patrol-detail-dialog .patrol-check-cards) {
  display: none;
}
@media (width <= 960px) {
  :global(.patrol-detail-dialog .patrol-detail-meta) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (width <= 767px) {
  :global(.patrol-detail-dialog) {
    max-width: calc(100vw - 24px);
    max-height: calc(100vh - 24px);
    max-height: calc(100dvh - 24px);
    margin: 12px auto;
  }
  :global(.patrol-detail-dialog .el-dialog__header) {
    padding: 16px;
    padding-right: 44px;
  }
  :global(.patrol-detail-dialog .el-dialog__headerbtn) {
    top: 8px;
    right: 4px;
  }
  :global(.patrol-detail-dialog .el-dialog__body) {
    padding: 16px;
  }
  :global(.patrol-detail-dialog .el-dialog__footer) {
    padding: 12px 16px;
  }
  :global(.patrol-detail-dialog .patrol-detail-meta) {
    gap: 14px;
    padding: 14px;
  }
  :global(.patrol-detail-dialog .patrol-check-table) {
    display: none;
  }
  :global(.patrol-detail-dialog .patrol-check-cards) {
    display: grid;
    gap: 12px;
  }
  :global(.patrol-detail-dialog .patrol-check-card) {
    padding: 14px;
    border: 1px solid var(--el-border-color-lighter);
    border-radius: 8px;
  }
  :global(.patrol-detail-dialog .patrol-check-card header) {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 8px;
    color: var(--el-text-color-primary);
  }
  :global(.patrol-detail-dialog .patrol-check-card .patrol-empty) {
    margin-bottom: 8px;
  }
  :global(.patrol-detail-dialog .patrol-check-content) {
    margin: 0 0 10px;
    line-height: 23px;
    overflow-wrap: anywhere;
  }
}
@media (width <= 480px) {
  :global(.patrol-detail-dialog .patrol-detail-meta) {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
