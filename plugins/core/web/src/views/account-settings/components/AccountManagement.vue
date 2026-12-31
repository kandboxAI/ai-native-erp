<script setup lang="ts">
import { reactive, ref } from "vue";
import { changePassword } from "@/api/user";
import { message } from "@/utils/message";
import { deviceDetection } from "@pureadmin/utils";
import { REGEXP_PWD } from "@/views/login/utils/rule";

defineOptions({
  name: "AccountManagement"
});

defineProps<{ mobile: string; email: string }>();

const showPasswordDialog = ref(false);
const saving = ref(false);
const passwordForm = reactive({ current: "", next: "", confirm: "" });

function clearPasswords() {
  Object.assign(passwordForm, { current: "", next: "", confirm: "" });
}

async function submitPassword() {
  if (saving.value) return;
  if (!passwordForm.current) {
    message("请输入当前密码", { type: "warning" });
    return;
  }
  if (
    passwordForm.next !== passwordForm.current &&
    (!/^[!-~]{8,18}$/.test(passwordForm.next) ||
      !REGEXP_PWD.test(passwordForm.next))
  ) {
    message("新密码须为 8 到 18 位，包含大小写字母、数字、符号中的至少两种", {
      type: "warning"
    });
    return;
  }
  if (passwordForm.next !== passwordForm.confirm) {
    message("两次输入的新密码不一致", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const result = await changePassword(
      passwordForm.current,
      passwordForm.next
    );
    if (result.code !== 0) {
      message(result.message || "密码修改失败", { type: "error" });
      return;
    }
    clearPasswords();
    showPasswordDialog.value = false;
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
</script>

<template>
  <div :class="['min-w-45', deviceDetection() ? 'max-w-full' : 'max-w-[70%]']">
    <h3 class="my-8!">账户管理</h3>
    <div class="flex items-center">
      <div class="flex-1">
        <p>账户密码</p>
      </div>
      <el-button
        data-action="primary"
        type="primary"
        text
        @click="showPasswordDialog = true"
      >
        修改密码
      </el-button>
    </div>
    <el-divider />
    <div
      v-for="item in [
        { label: '手机号', value: mobile },
        { label: '邮箱', value: email }
      ]"
      :key="item.label"
    >
      <p>{{ item.label }}</p>
      <el-text class="mx-1" type="info">{{ item.value || "未设置" }}</el-text>
      <el-divider />
    </div>
    <el-dialog
      v-model="showPasswordDialog"
      title="修改密码"
      width="min(480px, calc(100% - 32px))"
      :close-on-click-modal="false"
      :close-on-press-escape="!saving"
      :show-close="!saving"
      @close="clearPasswords"
    >
      <el-form
        :model="passwordForm"
        :disabled="saving"
        label-width="100px"
        @submit.prevent="submitPassword"
      >
        <el-form-item label="当前密码" required>
          <el-input
            v-model="passwordForm.current"
            type="password"
            autocomplete="current-password"
            show-password
          />
        </el-form-item>
        <el-form-item label="新密码" required>
          <el-input
            v-model="passwordForm.next"
            type="password"
            autocomplete="new-password"
            placeholder="8 到 18 位，至少包含两种字符"
            show-password
          />
        </el-form-item>
        <el-form-item label="确认新密码" required>
          <el-input
            v-model="passwordForm.confirm"
            type="password"
            autocomplete="new-password"
            show-password
          />
        </el-form-item>
        <footer class="erp-form-actions">
          <div class="erp-form-actions__primary">
            <el-button @click="showPasswordDialog = false">取消</el-button>
            <el-button type="primary" native-type="submit" :loading="saving">
              保存
            </el-button>
          </div>
        </footer>
      </el-form>
    </el-dialog>
  </div>
</template>

<style lang="scss" scoped>
.el-divider--horizontal {
  border-top: 0.1px var(--el-border-color) var(--el-border-style);
}
</style>
