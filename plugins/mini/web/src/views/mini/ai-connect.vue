<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { message } from "@/utils/message";
import { selfEmployeeApi, type SelfConnectionInfo } from "@plugins/mini/web/src/api/mini";

const route = useRoute();
const loading = ref(false);
const connection = ref<SelfConnectionInfo | null>(null);
const credential = ref("");
const expiresText = ref("");
const browserCode = ref(String(route.query.browser_code || ""));
const pairDone = ref(false);

const authHeader = computed(() => {
  const name = connection.value?.header_name || "Authorization";
  const scheme = connection.value?.auth_type || "Bearer";
  return `${name}: ${scheme} <短期凭证>`;
});
const configExample = computed(() =>
  connection.value
    ? JSON.stringify(
        {
          mcpServers: {
            kuaihe_employee: {
              type: "http",
              url: connection.value.mcp_url,
              headers: {
                [connection.value.header_name]: `${connection.value.auth_type} <短期凭证>`,
              },
            },
          },
        },
        null,
        2,
      )
    : "",
);

async function loadConnection() {
  loading.value = true;
  try {
    connection.value = await selfEmployeeApi.connection();
  } catch (error) {
    message((error as Error).message || "加载失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function copy(text: string, ok: string) {
  if (!navigator.clipboard) {
    message("浏览器不支持自动复制，请手动选择文本。", { type: "warning" });
    return;
  }
  await navigator.clipboard.writeText(text);
  message(ok, { type: "success" });
}

async function issue() {
  loading.value = true;
  try {
    const result = await selfEmployeeApi.issueToken();
    credential.value = result.access_token;
    expiresText.value = `凭证到期时间：${new Date(Date.now() + result.expires_in * 1000).toLocaleString()}（${Math.floor(result.expires_in / 86400)} 天）`;
  } catch (error) {
    message(
      (error as Error).message || "签发失败。请管理员在内部员工页维护唯一的员工账号绑定。",
      { type: "error" },
    );
  } finally {
    loading.value = false;
  }
}

async function pair() {
  if (!browserCode.value) return;
  loading.value = true;
  try {
    await selfEmployeeApi.pair(browserCode.value);
    pairDone.value = true;
    message("已授权，请回到 AI 客户端继续。", { type: "success" });
  } catch (error) {
    message(
      (error as Error).message || "授权失败。请管理员在内部员工页维护唯一的员工账号绑定。",
      { type: "error" },
    );
  } finally {
    loading.value = false;
  }
}

onMounted(loadConnection);
</script>

<template>
  <section class="ai-connect" v-loading="loading">
    <header class="ai-head">
      <div>
        <p class="eyebrow">经营</p>
        <h1>连接 AI</h1>
        <p class="intro">
          把 MCP 地址和短期凭证配置到支持的 AI 客户端。凭证只代表当前登录人，未绑定员工时请管理员在内部员工页维护。
        </p>
      </div>
    </header>

    <el-card v-if="browserCode" shadow="never" class="ai-card">
      <h2>设备配对</h2>
      <p>检测到配对请求，确认后向 AI 客户端签发员工 MCP 凭证。</p>
      <el-button v-if="!pairDone" type="primary" @click="pair">授权此设备</el-button>
      <el-alert
        v-else
        type="success"
        show-icon
        :closable="false"
        title="已授权，可关闭本页并回到 AI。"
      />
    </el-card>

    <el-card shadow="never" class="ai-card">
      <h2>手动配置连接</h2>
      <p>
        使用本地上传桥接时，按 AI 提示在浏览器登录授权即可。普通 HTTP 连接不会自动读取聊天附件，客户端需要支持文件传输，或使用本地上传桥接。
      </p>
      <el-descriptions :column="2" border class="ai-meta">
        <el-descriptions-item label="服务名称">{{ connection?.name || "—" }}</el-descriptions-item>
        <el-descriptions-item label="连接方式">{{ connection?.transport || "Streamable HTTP" }}</el-descriptions-item>
        <el-descriptions-item label="认证方式">
          {{ connection?.auth_type === "Bearer" ? "Bearer Token" : connection?.auth_type || "Bearer Token" }}
        </el-descriptions-item>
        <el-descriptions-item label="请求头名称">{{ connection?.header_name || "Authorization" }}</el-descriptions-item>
      </el-descriptions>
      <p class="field-label">MCP 服务地址</p>
      <el-input :model-value="connection?.mcp_url || ''" readonly>
        <template #append>
          <el-button
            :disabled="!connection"
            @click="copy(connection!.mcp_url, '服务地址已复制。')"
          >复制</el-button>
        </template>
      </el-input>
      <p class="field-label">认证请求头</p>
      <pre class="auth-header">{{ authHeader }}</pre>
      <p>
        Token 输入框只填凭证。自定义请求头名称填 {{ connection?.header_name || "Authorization" }}，值填
        {{ connection?.auth_type || "Bearer" }} 加空格及凭证。本服务暂不支持 OAuth。
      </p>
      <div class="ai-actions">
        <el-button
          :disabled="!connection"
          @click="copy(configExample, '已复制通用配置示例，请按客户端要求调整并替换凭证占位符。')"
        >复制配置示例</el-button>
        <el-button :disabled="!connection" @click="copy(authHeader, '认证请求头已复制。')">复制认证请求头</el-button>
      </div>
      <el-alert
        class="ai-note"
        type="info"
        show-icon
        :closable="false"
        title="凭证只用于连接设置，不要发给 AI 或其他人。配置示例使用占位符，不含真实凭证。到期后重新获取并更新客户端。"
      />
    </el-card>

    <el-card shadow="never" class="ai-card">
      <h2>短期凭证</h2>
      <el-button type="primary" @click="issue">签发凭证</el-button>
      <p v-if="expiresText" class="expires">{{ expiresText }}</p>
      <el-input
        v-if="credential"
        class="credential"
        type="textarea"
        :rows="4"
        :model-value="credential"
        readonly
      />
      <div v-if="credential" class="ai-actions">
        <el-button @click="copy(credential, '凭证已复制。')">复制凭证</el-button>
      </div>
    </el-card>
  </section>
</template>

<style scoped>
.ai-connect {
  margin: 16px;
  padding: 8px 8px 24px;
}
.ai-head {
  margin-bottom: 18px;
}
.eyebrow {
  margin: 0 0 6px;
  color: var(--el-color-primary);
  font-size: 13px;
  font-weight: 600;
}
h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 650;
}
.intro,
.expires,
.ai-card p {
  margin: 8px 0 0;
  color: var(--el-text-color-secondary);
  font-size: 14px;
  line-height: 1.7;
}
.ai-card {
  margin-bottom: 16px;
  border-radius: 12px;
}
.ai-card h2 {
  margin: 0 0 12px;
  font-size: 16px;
  font-weight: 600;
}
.ai-actions,
.credential,
.ai-meta,
.ai-note {
  margin-top: 12px;
}
.field-label {
  margin: 14px 0 8px;
  font-size: 13px;
  font-weight: 600;
}
.auth-header {
  margin: 0;
  padding: 10px 12px;
  overflow: auto;
  border-radius: 8px;
  background: var(--el-fill-color-light);
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
}
</style>
