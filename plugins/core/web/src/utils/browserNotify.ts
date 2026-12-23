import { reactive } from "vue";
import channels from "virtual:browser-notices";
import { notifyTodosChanged } from "@/utils/todoRefresh";
import { ElNotification } from "element-plus";
import type { Router } from "vue-router";
import { http } from "@/utils/http";
import { getToken, hasPerms } from "@/utils/auth";

const POLL_MS = 8000;
const SEEN_KEY = "erp.browserNotify.seen";
const CLEARED_KEY = "erp.browserNotify.cleared.";

type BrowserAlert = {
  id: string;
  title: string;
  body: string;
  path: string;
};

let timer: number | null = null;
let activeRouter: Router | undefined;
let generation = 0;
let todosDirty = false;
let owner = "";
let seen = new Set<string>();
let cleared = new Set<string>();
let syncedIds: string[] = [];
const popups = new Set<ReturnType<typeof ElNotification>>();

function permission() {
  if (!window.isSecureContext) return "insecure";
  if (!window.Notification) return "unsupported";
  return Notification.permission;
}

export const noticeState = reactive({
  permission: permission(),
  loading: false,
  failed: false,
  checked: "",
  items: [] as BrowserAlert[],
  feedback: "",
});

export async function enableNotices() {
  try {
    if (permission() === "default") await Notification.requestPermission();
    noticeState.feedback = "";
  } catch {
    noticeState.feedback = "授权请求失败，请检查站点通知权限。";
  }
  noticeState.permission = permission();
}

export function testNotice() {
  noticeState.permission = permission();
  if (noticeState.permission !== "granted") return;
  const current = generation;
  const failed = () => {
    if (current === generation)
      noticeState.feedback = "测试通知创建失败，请检查站点及系统通知设置。";
  };
  try {
    const test = new Notification("桌面通知测试", {
      body: "这是当前浏览器的本地测试提醒。",
    });
    test.onerror = failed;
    noticeState.feedback =
      "已请求浏览器显示测试通知。如果没看到，请检查 Windows 通知设置中的 Edge 和勿扰模式。";
  } catch {
    failed();
  }
}

function readIds(persistent = false): Set<string> {
  try {
    const raw = persistent
      ? window.localStorage.getItem(CLEARED_KEY + owner)
      : sessionStorage.getItem(SEEN_KEY + "." + owner);
    const values = raw ? (JSON.parse(raw) as unknown) : [];
    return new Set(
      Array.isArray(values)
        ? values.filter((item) => typeof item === "string")
        : [],
    );
  } catch {
    return new Set();
  }
}

export function clearNotices() {
  if (!owner || owner !== account() || !noticeState.items.length) return;
  const persist = !!getToken()?.userId;
  if (persist) {
    for (const id of readIds(true)) cleared.add(id);
  }
  for (const item of noticeState.items) cleared.add(item.id);
  noticeState.items = [];
  noticeState.feedback = "";
  for (const popup of popups) popup.close();
  popups.clear();
  if (persist) {
    try {
      window.localStorage.setItem(
        CLEARED_KEY + owner,
        JSON.stringify([...cleared]),
      );
    } catch {
      noticeState.feedback = "浏览器未能保存清空记录，刷新后可能再次显示。";
    }
  }
}

const QUOTE_MODES = new Set([
  "sales",
  "sales_adjustment",
  "engineering",
  "review",
  "final_review",
  "view",
]);

let noticeSequence = 0;

function actionPath(path: string) {
  if (!path?.startsWith("/") || path.startsWith("//")) return "";
  const [pathname, query = ""] = path.split("?");
  const params = new URLSearchParams(query);
  if (params.has("quote_id") && !QUOTE_MODES.has(params.get("mode") || "")) {
    params.set("mode", "view");
  }
  // 同一单据的同一办理地址也要重新取数，包含重复点击同一条提醒。
  params.set("notice_open", Date.now() + "-" + ++noticeSequence);
  const search = params.toString();
  return search ? `${pathname}?${search}` : pathname;
}

function openNotice(row: BrowserAlert, router: Router) {
  window.focus();
  const path = actionPath(row.path);
  if (path) void router.push(path);
}

function account() {
  const token = getToken();
  return token?.accessToken ? token.userId || token.accessToken : "";
}

export function openRecentNotice(row: BrowserAlert) {
  if (
    activeRouter &&
    owner &&
    owner === account() &&
    noticeState.items.includes(row)
  ) {
    openNotice(row, activeRouter);
  }
}

function deliver(row: BrowserAlert, router: Router, current: number) {
  const title = row.title;
  const valid = () =>
    current === generation && owner === account() && !cleared.has(row.id);
  const open = () => {
    if (valid()) openNotice(row, router);
  };
  const fallback = () => {
    if (!valid()) return;
    if (popups.size >= 3) {
      const oldest = popups.values().next().value;
      if (oldest) {
        popups.delete(oldest);
        oldest.close();
      }
    }
    const popup = ElNotification({
      title,
      message: row.body,
      duration: 0,
      onClick: open,
      onClose: () => popups.delete(popup),
    });
    popups.add(popup);
  };
  if (noticeState.permission !== "granted") return fallback();
  const failed = () => {
    if (!valid()) return;
    noticeState.feedback = "桌面通知发送失败，已改为页面提醒。";
    fallback();
  };
  try {
    const notice = new Notification(title, { body: row.body, tag: row.id });
    notice.onerror = failed;
    notice.onclick = () => {
      notice.close();
      open();
    };
  } catch {
    failed();
  }
}

function resetInbox() {
  generation++;
  todosDirty = false;
  for (const popup of popups) popup.close();
  popups.clear();
  owner = "";
  seen.clear();
  cleared.clear();
  syncedIds = [];
  Object.assign(noticeState, {
    loading: false,
    failed: false,
    items: [],
    checked: "",
    feedback: "",
  });
}

export async function refreshNotices() {
  noticeState.permission = permission();
  const router = activeRouter;
  const id = account();
  if (owner !== id) resetInbox();
  if (!router || !id || noticeState.loading) return;
  const sources = channels.filter(({ permission }) => hasPerms(permission));
  if (!sources.length) return;
  if (!owner) {
    owner = id;
    if (getToken()?.userId) seen = readIds();
  }
  const current = generation;
  noticeState.loading = true;
  try {
    const results = await Promise.allSettled(
      sources.map(async ({ url }) => {
        const result = await http.request<{
          code: number;
          data: { items: BrowserAlert[] };
        }>("get", url);
        if (result?.code !== 0 || !Array.isArray(result.data?.items))
          throw Error("读取提醒失败");
        return result.data.items;
      }),
    );
    if (current !== generation || id !== account()) return;
    noticeState.failed = results.some((result) => result.status === "rejected");
    if (results.every((result) => result.status === "rejected")) return;
    const received = results.flatMap((result) =>
      result.status === "fulfilled" ? result.value : [],
    );
    // 待办刷新依据服务端原始列表，清空面板不会改变业务待办。
    const changed =
      syncedIds.length !== received.length ||
      syncedIds.some((id, i) => id !== received[i].id);
    syncedIds = received.map((row) => row.id);
    if (getToken()?.userId) {
      for (const id of readIds(true)) cleared.add(id);
    }
    const items = received.filter((row) => !cleared.has(row.id));
    noticeState.checked = new Date().toLocaleTimeString();
    noticeState.items = items;
    if (changed) todosDirty = true;
    if (todosDirty && !document.hidden) {
      todosDirty = false;
      notifyTodosChanged();
    }
    const fresh = items.filter((row) => !seen.has(row.id));
    if (!fresh.length) return;
    // 限制首次登录的历史弹窗数量，所有提醒均可从面板单独打开。
    for (const row of fresh.slice(0, 3).reverse())
      deliver(row, router, current);
    for (const row of fresh.reverse()) seen.add(row.id);
    seen = new Set([...seen].slice(-200));
    if (getToken()?.userId) {
      try {
        sessionStorage.setItem(
          SEEN_KEY + "." + owner,
          JSON.stringify([...seen]),
        );
      } catch {
        // 存储不可用时仍在本页去重。
      }
    }
  } catch {
    if (current === generation) noticeState.failed = true;
  } finally {
    if (current === generation) noticeState.loading = false;
  }
}

function resume() {
  if (!document.hidden) void refreshNotices();
}

export function startBrowserNotificationWatch(router: Router) {
  stopBrowserNotificationWatch();
  activeRouter = router;
  window.addEventListener("focus", resume);
  document.addEventListener("visibilitychange", resume);
  void refreshNotices();
  timer = window.setInterval(refreshNotices, POLL_MS);
}

export function stopBrowserNotificationWatch() {
  window.removeEventListener("focus", resume);
  document.removeEventListener("visibilitychange", resume);
  if (timer != null) window.clearInterval(timer);
  timer = null;
  activeRouter = undefined;
  resetInbox();
}
