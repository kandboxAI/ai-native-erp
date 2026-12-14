<script setup lang="ts">
import { ref } from "vue";
import { ElMessage } from "element-plus";
import {
  getBaseGovernance,
  saveBaseGovernance,
  type Base,
  type BaseGovernance,
} from "@plugins/knowledge/web/src/api/knowledge";
import { getHttpErrorMessage } from "@/utils/http";

const visible = ref(false);
const loading = ref(false);
const base = ref<Base>();
const governance = ref<BaseGovernance>();
const reviewId = ref("");

async function action(work: () => Promise<void>) {
  loading.value = true;
  try {
    await work();
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "审核流程配置失败"));
  } finally {
    loading.value = false;
  }
}

async function open(row: Base) {
  base.value = { ...row };
  governance.value = undefined;
  reviewId.value = "";
  visible.value = true;
  await action(async () => {
    governance.value = (await getBaseGovernance(row.id)).data;
    reviewId.value = governance.value.review_definition_id || "";
  });
}

async function saveReview() {
  if (!base.value || !governance.value) return;
  const baseId = base.value.id;
  await action(async () => {
    await saveBaseGovernance(baseId, reviewId.value || null);
    ElMessage.success("审核流程已保存");
    visible.value = false;
  });
}

defineExpose({ open });
</script>

<template>
  <el-dialog
    v-model="visible"
    title="知识库审核流程设置"
    width="560px"
    append-to-body
    :close-on-click-modal="false"
    :close-on-press-escape="!loading"
    :show-close="!loading"
  >
    <p>
      当前知识库：<strong>{{ base?.knowledge_base_name }}</strong>
    </p>
    <el-form
      v-loading="loading"
      label-position="top"
      :disabled="loading || !governance"
    >
      <el-form-item label="审核流程">
        <el-select
          v-model="reviewId"
          clearable
          filterable
          placeholder="使用组织默认知识审核流程"
        >
          <el-option
            v-for="row in governance?.review_definitions"
            :key="row.id"
            :label="row.name"
            :value="row.id"
          />
        </el-select>
      </el-form-item>
      <p>可选择系统中已启用并发布的知识审核流程。留空时使用组织默认流程。已绑定启用岗位的知识库，其普通文档免审核，本设置不影响免审发布。</p>
    </el-form>
    <template #footer>
      <el-button :disabled="loading" @click="visible = false">关闭</el-button>
      <el-button
        type="primary"
        :loading="loading"
        :disabled="!governance"
        @click="saveReview"
      >
        保存流程
      </el-button>
    </template>
  </el-dialog>
</template>
