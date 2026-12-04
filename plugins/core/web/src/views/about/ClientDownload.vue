<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import {
  parseAssistantReleases,
  type AssistantRelease,
  type DownloadTarget,
} from "./clientDownloads";

defineOptions({ name: "DesktopClientDownload" });

const productName = __PRODUCT_BRANDING__.assistant_name;
const releases = ref<AssistantRelease[]>([]);
const isLoading = ref(true);
const selectedVersion = ref("");
const lastDownload = ref<{ label: string; url: string } | null>(null);
const selectedRelease = computed(() =>
  releases.value.find((item) => item.version === selectedVersion.value),
);
const downloadGroups: {
  title: string;
  icon: string;
  items: { label: string; target: DownloadTarget }[];
}[] = [
  {
    title: "macOS",
    icon: "ri:apple-fill",
    items: [
      { label: "Apple Silicon (ARM64)", target: "mac_arm64" },
      { label: "Intel chip (x64)", target: "mac_x64" },
    ],
  },
  {
    title: "Windows",
    icon: "ri:windows-fill",
    items: [{ label: "Windows 10、11 (x64)", target: "win_x64" }],
  },
];

onMounted(async () => {
  try {
    const response = await fetch(
      `${import.meta.env.BASE_URL}assistant-releases.json`,
      {
        cache: "no-store",
      },
    );
    if (!response.ok) return;
    releases.value = parseAssistantReleases(
      await response.json(),
      import.meta.env.BASE_URL,
    );
    selectedVersion.value = releases.value[0]?.version ?? "";
  } catch {
    // 发布清单不可用时保留未发布状态。
  } finally {
    isLoading.value = false;
  }
});

function selectVersion(version: string) {
  if (selectedVersion.value === version) return;
  selectedVersion.value = version;
  lastDownload.value = null;
}

function rememberDownload(label: string, url: string) {
  lastDownload.value = { label, url };
}

function isSameOriginDownload(url: string) {
  try {
    return new URL(url, window.location.href).origin === window.location.origin;
  } catch {
    return false;
  }
}
</script>

<template>
  <main class="download-page">
    <header class="page-heading">
      <span class="eyebrow">{{ productName }} · 桌面版</span>
      <h1>下载{{ productName }}</h1>
      <p>选择适合你设备的安装包。</p>
    </header>

    <section class="version-bar" aria-label="选择版本">
      <span class="version-label">选择版本</span>
      <div v-if="releases.length" class="version-options">
        <button
          v-for="(release, index) in releases"
          :key="release.version"
          type="button"
          :class="[
            'version-option',
            { selected: selectedVersion === release.version },
          ]"
          :aria-pressed="selectedVersion === release.version"
          @click="selectVersion(release.version)"
        >
          {{ release.version }}
          <span v-if="index === 0" class="latest-badge">最新</span>
        </button>
      </div>
      <span v-else class="unreleased" role="status">
        {{ isLoading ? "正在读取版本" : "尚未发布可下载版本" }}
      </span>
    </section>

    <section v-if="!isLoading" class="release-card">
      <div class="release-heading">
        <div class="release-title">
          <h2>{{ selectedRelease?.version || `${productName}桌面版` }}</h2>
          <span v-if="selectedRelease?.released_at" class="release-date">
            {{ selectedRelease.released_at }}
          </span>
          <span
            v-if="selectedRelease && selectedVersion === releases[0]?.version"
            class="latest-badge"
            >最新</span
          >
        </div>
        <a
          v-if="lastDownload"
          :href="lastDownload.url"
          :target="
            isSameOriginDownload(lastDownload.url) ? undefined : '_blank'
          "
          :download="isSameOriginDownload(lastDownload.url) ? '' : undefined"
          rel="noopener noreferrer"
          class="retry-link"
        >
          下载未开始？重试 {{ lastDownload.label }}
        </a>
      </div>

      <div class="platform-grid">
        <section
          v-for="group in downloadGroups"
          :key="group.title"
          class="platform-card"
        >
          <h3><IconifyIconOnline :icon="group.icon" />{{ group.title }}</h3>
          <div class="download-options">
            <template v-for="item in group.items" :key="item.target">
              <a
                v-if="selectedRelease?.downloads[item.target]"
                class="download-option available"
                :href="selectedRelease.downloads[item.target]"
                :target="
                  isSameOriginDownload(selectedRelease.downloads[item.target]!)
                    ? undefined
                    : '_blank'
                "
                :download="
                  isSameOriginDownload(selectedRelease.downloads[item.target]!)
                    ? ''
                    : undefined
                "
                rel="noopener noreferrer"
                :aria-label="`下载 ${group.title} ${item.label} 安装包`"
                @click="
                  rememberDownload(
                    item.label,
                    selectedRelease.downloads[item.target]!,
                  )
                "
              >
                <span>{{ item.label }}</span>
                <IconifyIconOnline icon="ri:download-line" aria-hidden="true" />
              </a>
              <div v-else class="download-option unavailable">
                <span>{{ item.label }}</span>
                <span class="coming-soon">暂未提供</span>
              </div>
            </template>
          </div>
        </section>
      </div>

      <div class="release-notes">
        <h3>更新日志</h3>
        <ul v-if="selectedRelease?.notes.length">
          <li v-for="(note, index) in selectedRelease.notes" :key="index">
            {{ note }}
          </li>
        </ul>
        <p v-else>版本发布后将在这里展示更新内容。</p>
      </div>
    </section>
  </main>
</template>

<style scoped>
.download-page {
  max-width: 1160px;
  padding: 38px 28px 72px;
  margin: 0 auto;
  color: var(--el-text-color-primary);
}

.page-heading {
  margin-bottom: 28px;
}

.eyebrow {
  display: inline-block;
  margin-bottom: 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-color-primary);
  letter-spacing: 0.08em;
}

.page-heading h1 {
  margin: 0 0 10px;
  font-size: 30px;
  font-weight: 650;
  letter-spacing: -0.025em;
}

.page-heading p {
  margin: 0;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}

.version-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  min-height: 78px;
  padding: 14px 20px;
  margin-bottom: 20px;
  background: var(--el-fill-color-light);
  border-radius: 12px;
}

.version-label {
  font-size: 14px;
  font-weight: 600;
}

.version-options {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.version-option {
  display: inline-flex;
  gap: 7px;
  align-items: center;
  min-height: 42px;
  padding: 0 15px;
  color: var(--el-text-color-primary);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 7px;
}

.version-option:hover,
.version-option.selected {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

.version-option.selected {
  background: var(--el-color-primary-light-9);
}

.latest-badge {
  padding: 3px 6px;
  font-size: 11px;
  font-weight: 600;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 4px;
}

.unreleased {
  font-size: 13px;
  color: var(--el-text-color-secondary);
}

.release-card {
  padding: 30px 38px 38px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 14px;
  box-shadow: 0 10px 36px rgb(32 68 112 / 5%);
}

.release-heading {
  display: flex;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
  min-height: 50px;
  padding-bottom: 22px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.release-title {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.release-title h2 {
  margin: 0;
  font-size: 20px;
}

.release-date {
  font-size: 13px;
  color: var(--el-text-color-placeholder);
}

.retry-link {
  font-size: 13px;
  color: var(--el-color-primary);
  text-decoration: none;
}

.retry-link:hover {
  text-decoration: underline;
}

.platform-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 22px;
  padding: 30px 0 38px;
}

.platform-card {
  min-height: 228px;
  padding: 24px;
  background: var(--el-fill-color-light);
  border-radius: 12px;
}

.platform-card h3 {
  display: flex;
  gap: 10px;
  align-items: center;
  margin: 0 0 20px;
  font-size: 18px;
}

.platform-card h3 :deep(svg) {
  font-size: 20px;
}

.download-options {
  display: grid;
  gap: 12px;
}

.download-option {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  min-height: 58px;
  padding: 0 18px;
  font-size: 14px;
  color: var(--el-text-color-primary);
  text-decoration: none;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.download-option.available:hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

.download-option :deep(svg) {
  font-size: 18px;
  color: var(--el-text-color-placeholder);
}

.download-option.available:hover :deep(svg) {
  color: var(--el-color-primary);
}

.unavailable {
  color: var(--el-text-color-secondary);
}

.coming-soon {
  font-size: 12px;
  color: var(--el-text-color-placeholder);
  white-space: nowrap;
}

.release-notes {
  padding-top: 28px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.release-notes h3 {
  margin: 0 0 18px;
  font-size: 16px;
}

.release-notes ul {
  display: grid;
  gap: 12px;
  padding-left: 18px;
  margin: 0;
  font-size: 14px;
  color: var(--el-text-color-secondary);
}

.release-notes li::marker {
  color: var(--el-color-primary);
}

.release-notes p {
  margin: 0;
  font-size: 14px;
  color: var(--el-text-color-placeholder);
}

@media (width <= 760px) {
  .download-page {
    padding: 24px 16px 44px;
  }

  .page-heading h1 {
    font-size: 25px;
  }

  .release-card {
    padding: 22px 18px;
  }

  .platform-grid {
    grid-template-columns: 1fr;
    gap: 14px;
    padding: 22px 0 28px;
  }

  .platform-card {
    min-height: auto;
  }

  .release-heading {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
