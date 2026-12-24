import { reactive } from "vue";
import channels from "virtual:browser-notices";
import { notifyTodosChanged } from "@/utils/todoRefresh";
import { ElNotification } from "element-plus";
import type { Router } from "vue-router";
import { http } from "@/utils/http";
import { getToken, hasPerms } from "@/utils/auth";

const POLL_MS = 8000;
const SEEN_KEY = "erp.browserNotify.seen";
const BASE = "/api/notification_center/mine";

type BrowserAlert = {
  id: string;
  title: string;
  body: string;
  path: string;
  status: "read" | "unread";
  occurred_at: string;
};

let timer: number | null = null;
let activeRouter: Router | undefined;
let generation = 0;
let todosDirty = false;
let owner = "";
let seen = new Set<string>();
let requestId = 0;
let syncedIds: string[] = [];
const popups = new Map<string, { close(): void }>();

function closeInactivePopups(active: string[] = []) {
  for (const [id, popup] of popups) {
    if (!active.includes(id)) {
      popups.delete(id);
      popup.close();
    }
  }
}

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
  total: 0,
  unread: 0,
  page: 1,
  filter: "all" as "all" | "unread" | "read",
  updating: false,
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

function readIds(): Set<string> {
  try {
    const raw = sessionStorage.getItem(SEEN_KEY + "." + owner);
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

async function updateInbox(action: string, bulk = false) {
  if (!owner || owner !== account() || (bulk && noticeState.updating)) return;
  const current = generation;
  if (bulk) noticeState.updating = true;
  try {
    const result = await http.request<{ code: number }>("post", BASE + action);
    if (result.code !== 0) throw Error("消息更新失败");
    if (current !== generation || owner !== account()) return;
    noticeState.feedback = "";
    if (bulk) {
      syncedIds = [];
      closeInactivePopups();
      noticeState.page = 1;
    }
    await refreshNotices();
  } catch {
    if (current === generation)
      noticeState.feedback = "更新提醒失败，请稍后重试。";
  } finally {
    if (current === generation && bulk) noticeState.updating = false;
  }
}

export const clearNotices = () => updateInbox("/desktop/clear", true);
export const readAllNotices = () => updateInbox("/desktop/read-all", true);

export function showNotices(filter: typeof noticeState.filter, page = 1) {
  noticeState.filter = filter;
  noticeState.page = page;
  return refreshNotices();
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
  if (row.status === "unread") void updateInbox("/read/" + row.id);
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
    current === generation && owner === account() && syncedIds.includes(row.id);
  const open = () => {
    if (valid()) openNotice(row, router);
  };
  const fallback = () => {
    if (!valid()) return;
    const popup = ElNotification({
      title,
      message: row.body,
      duration: 0,
      onClick: open,
      onClose: () => popups.delete(row.id),
    });
    popups.set(row.id, popup);
  };
  if (noticeState.permission !== "granted") return fallback();
  const failed = () => {
    if (!valid()) return;
    noticeState.feedback = "桌面通知发送失败，已改为页面提醒。";
    fallback();
  };
  try {
    const notice = new Notification(title, { body: row.body, tag: row.id });
    popups.set(row.id, notice);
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
  closeInactivePopups();
  owner = "";
  seen.clear();
  requestId++;
  syncedIds = [];
  Object.assign(noticeState, {
    loading: false,
    failed: false,
    items: [],
    unread: 0,
    total: 0,
    page: 1,
    filter: "all",
    updating: false,
    checked: "",
    feedback: "",
  });
}

export async function refreshNotices() {
  noticeState.permission = permission();
  const router = activeRouter;
  const id = account();
  if (owner !== id) resetInbox();
  if (!router || !id) return;
  const sources = channels.filter(({ permission }) => hasPerms(permission));
  if (!sources.length) return;
  if (!owner) {
    owner = id;
    if (getToken()?.userId) seen = readIds();
  }
  const current = generation;
  const request = ++requestId;
  noticeState.loading = true;
  try {
    const result = await http.request<{
      code: number;
      data: {
        items: BrowserAlert[];
        latest: BrowserAlert[];
        total: number;
        unread_count: number;
      };
    }>("get", BASE + "/desktop", {
      params: {
        status_code: noticeState.filter,
        page: noticeState.page,
        page_size: 10,
      },
    });
    if (request !== requestId || current !== generation || id !== account())
      return;
    if (result.code !== 0) throw Error("读取提醒失败");
    const { items, total, latest, unread_count } = result.data;
    if (!items.length && noticeState.page > 1) {
      await showNotices(noticeState.filter, 1);
      return;
    }
    const ids = latest.map((row) => row.id);
    if (ids.some((id) => !syncedIds.includes(id))) todosDirty = true;
    syncedIds = ids;
    closeInactivePopups(ids);
    noticeState.failed = false;
    noticeState.total = total;
    noticeState.unread = unread_count;
    noticeState.checked = new Date().toLocaleTimeString();
    noticeState.items = items;
    if (todosDirty && !document.hidden) {
      todosDirty = false;
      notifyTodosChanged();
    }
    const fresh = latest.filter((row) => !seen.has(row.id));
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
    if (request === requestId && current === generation)
      noticeState.failed = true;
  } finally {
    if (request === requestId && current === generation)
      noticeState.loading = false;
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
  timer = window.setInterval(() => {
    if (!noticeState.loading) void refreshNotices();
  }, POLL_MS);
}

export function stopBrowserNotificationWatch() {
  window.removeEventListener("focus", resume);
  document.removeEventListener("visibilitychange", resume);
  if (timer != null) window.clearInterval(timer);
  timer = null;
  activeRouter = undefined;
  resetInbox();
}
