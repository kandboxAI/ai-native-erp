import { computed, reactive, ref, watch } from "vue";
import { getCurrentAccount } from "@/api/auth";
import { saveMyAvatar } from "@/api/userAvatar";
import { discardFile, fileUrl, uploadPhoto } from "@/api/systemFile";
import { appStore } from "./app";

const state = reactive({ saving: false });
const failedUrl = ref("");
let retryUrl = "";
const displayUrl = computed(() => {
  const url = appStore.currentProfile.value.avatarUrl;
  return url === failedUrl.value ? "" : url;
});
let generation = 0;
watch([() => appStore.state.account, () => appStore.state.loggedIn], () => {
  generation++;
  state.saving = false;
  failedUrl.value = "";
  retryUrl = "";
}, { flush: "sync" });

async function onError() {
  const account = appStore.state.account;
  const url = displayUrl.value;
  if (!account || !url) return;
  failedUrl.value = url;
  // 每次加载失败最多换一次签名，新图仍不可用就显示姓名首字。
  if (url === retryUrl) return;

  const revision = appStore.state.avatarRevision;
  const user = await getCurrentAccount().catch(() => undefined);
  if (
    !user || appStore.state.account !== account ||
    revision !== appStore.state.avatarRevision || account.avatarUrl !== url
  ) return;

  retryUrl = user.avatar_url ? fileUrl(user.avatar_url) : "";
  appStore.updateAccountAvatar(retryUrl);
}

function onLoad() {
  if (displayUrl.value === retryUrl) retryUrl = "";
}

async function save(path: string) {
  const account = appStore.state.account;
  if (!account || !appStore.state.loggedIn || state.saving) return false;
  const version = generation;
  const current = () => version === generation && appStore.state.account === account;
  state.saving = true;
  let fileId: string | undefined;
  let committed = false;
  try {
    fileId = await uploadPhoto(path, "user_avatar");
    if (!current()) return false;
    const result = await saveMyAvatar(fileId);
    committed = true;
    if (!current()) return false;
    appStore.updateAccountAvatar(fileUrl(result.avatar_url));
    return true;
  } catch (error) {
    if (!current()) return false;
    if (fileId && !committed) await discardFile(fileId).catch(() => undefined);
    throw error;
  } finally {
    if (current()) state.saving = false;
  }
}

export const avatarStore = { state, displayUrl, onError, onLoad, save };
