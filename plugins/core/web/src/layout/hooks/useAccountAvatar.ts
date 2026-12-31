import { computed, ref } from "vue";
import { getCurrentUser } from "@/api/user";
import { useUserStoreHook } from "@/store/modules/user";
import { getToken } from "@/utils/auth";

const failedUrl = ref("");
let retryUrl = "";

export function useAccountAvatar() {
  const userStore = useUserStoreHook();
  const avatarUrl = computed(() =>
    userStore.avatar === failedUrl.value ? "" : userStore.avatar || ""
  );

  async function onAvatarError(event: Event) {
    const url = avatarUrl.value;
    if (!url || (event.target as HTMLImageElement).getAttribute("src") !== url)
      return;
    failedUrl.value = url;
    // 新签名也加载失败时保留默认头像，避免循环刷新。
    if (url === retryUrl) return;

    const session = getToken();
    if (!session) return;
    const response = await getCurrentUser().catch(() => undefined);
    const current = getToken();
    if (
      response?.code !== 0 ||
      !current ||
      current.userId !== session.userId ||
      current.sessionExpires !== session.sessionExpires ||
      (current.userId && response.data?.user_id !== current.userId) ||
      userStore.avatar !== url
    ) {
      return;
    }

    const freshUrl = response.data?.avatar_url ?? response.data?.profile?.avatar_url ?? "";
    retryUrl = freshUrl;
    userStore.updateAvatarUrl(freshUrl);
  }

  function onAvatarLoad(event: Event) {
    if (
      retryUrl &&
      (event.target as HTMLImageElement).getAttribute("src") === retryUrl
    ) {
      retryUrl = "";
    }
  }

  return { avatarUrl, onAvatarError, onAvatarLoad };
}
