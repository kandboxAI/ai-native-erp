<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { changePassword } from "@/api/user";
import { message } from "@/utils/message";
import {
  clearDefaultPasswordPrompt,
  hasDefaultPasswordPrompt
} from "@/utils/defaultPasswordPrompt";
import { REGEXP_PWD } from "@/views/login/utils/rule";

const visible = ref(false);
const prompted = ref(false);
const saving = ref(false);
const form = reactive({ current: "", next: "", confirm: "" });

function reset() {
  Object.assign(form, { current: "", next: "", confirm: "" });
}

function skip() {
  if (saving.value) return;
  visible.value = false;
}

function onDialogClose() {
  if (!prompted.value || saving.value) return;
  clearDefaultPasswordPrompt();
  reset();
}

async function submit() {
  if (saving.value) return;
  if (!form.current) {
    message("请输入当前密码", { type: "warning" });
    return;
  }
  if (
    form.next === form.current ||
    !/^[!-~]{8,18}$/.test(form.next) ||
    !REGEXP_PWD.test(form.next)
  ) {
    message("新密码须为 8 到 18 位，包含大小写字母、数字、符号中的至少两种，且不能与当前密码相同", {
      type: "warning"
    });
    return;
  }
  if (form.next !== form.confirm) {
    message("两次输入的新密码不一致", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const result = await changePassword(form.current, form.next);
    if (result.code !== 0) {
      message(result.message || "密码修改失败", { type: "error" });
      return;
    }
    clearDefaultPasswordPrompt();
    visible.value = false;
    reset();
    message("密码修改成功", { type: "success" });
  } catch (error) {
    const response = (error as { response?: { data?: { message?: string } } })
      ?.response;
    message(response?.data?.message || "密码修改失败，请稍后重试", {
      type: "error"
    });
  } finally {
    saving.value = false;
  }
}

onMounted(() => {
  visible.value = hasDefaultPasswordPrompt();
  prompted.value = visible.value;
});
</script>

<template>
  <el-dialog
    v-model="visible"
    title="请修改初始密码"
    width="min(480px, calc(100% - 32px))"
    :close-on-click-modal="false"
    :close-on-press-escape="!saving"
    :show-close="!saving"
    @close="onDialogClose"
  >
    <p class="prompt">当前仍在使用初始密码。建议立即修改。</p>
    <el-form :model="form" :disabled="saving" label-width="100px" @submit.prevent="submit">
      <el-form-item label="当前密码" required>
        <el-input
          v-model="form.current"
          type="password"
          autocomplete="current-password"
          show-password
        />
      </el-form-item>
      <el-form-item label="新密码" required>
        <el-input
          v-model="form.next"
          type="password"
          autocomplete="new-password"
          placeholder="8 到 18 位，至少包含两种字符"
          show-password
        />
      </el-form-item>
      <el-form-item label="确认新密码" required>
        <el-input
          v-model="form.confirm"
          type="password"
          autocomplete="new-password"
          show-password
        />
      </el-form-item>
      <footer class="erp-form-actions">
        <div class="erp-form-actions__primary">
          <el-button :disabled="saving" @click="skip">稍后再说</el-button>
          <el-button type="primary" native-type="submit" :loading="saving">保存</el-button>
        </div>
      </footer>
    </el-form>
  </el-dialog>
</template>

<style scoped>
.prompt {
  margin: 0 0 16px;
  color: var(--el-text-color-regular);
  line-height: 1.6;
}
</style>
