import type { Router } from "vue-router";
import { http } from "@/utils/http";
import { getToken } from "@/utils/auth";

const POLL_MS = 8000;
const SEEN_KEY = "erp.browserNotify.seen";

type BrowserAlert = {
  id: string;
  title: string;
  body: string;
  path: string;
};

let timer: number | null = null;
let running = false;
let permissionBound = false;

function readSeen(): Set<string> {
  try {
    const raw = sessionStorage.getItem(SEEN_KEY);
    const values = raw ? (JSON.parse(raw) as unknown) : [];
    return new Set(
      Array.isArray(values)
        ? values.filter(item => typeof item === "string")
        : []
    );
  } catch {
    return new Set();
  }
}

function writeSeen(seen: Set<string>) {
  sessionStorage.setItem(SEEN_KEY, JSON.stringify([...seen].slice(-200)));
}

async function ensurePermission() {
  if (!("Notification" in window) || Notification.permission !== "default") {
    return;
  }
  try {
    await Notification.requestPermission();
  } catch {
    /* 浏览器拒绝授权时不再发送系统通知 */
  }
}

function bindPermissionGesture() {
  if (permissionBound || typeof window === "undefined") return;
  permissionBound = true;
  const ask = () => {
    void ensurePermission().finally(() => {
      if ("Notification" in window && Notification.permission === "default") {
        window.addEventListener("click", ask, { once: true });
      }
    });
  };
  window.addEventListener("click", ask, { once: true });
}

const QUOTE_MODES = new Set([
  "sales",
  "engineering",
  "review",
  "final_review",
  "view"
]);

function actionPath(path: string) {
  if (!path?.startsWith("/") || path.startsWith("//")) return "";
  const [pathname, query = ""] = path.split("?");
  const params = new URLSearchParams(query);
  if (params.has("quote_id") && !QUOTE_MODES.has(params.get("mode") || "")) {
    params.set("mode", "view");
  }
  const search = params.toString();
  return search ? `${pathname}?${search}` : pathname;
}

function openNotice(row: BrowserAlert, router: Router) {
  window.focus();
  const path = actionPath(row.path);
  if (path) void router.push(path);
}

function showSystemNotice(row: BrowserAlert, router: Router) {
  if (!("Notification" in window) || Notification.permission !== "granted") {
    return false;
  }
  const systemNotice = new Notification(row.title || "询价提醒", {
    body: row.body || "有新的询价待处理",
    tag: row.id
  });
  systemNotice.onclick = () => {
    systemNotice.close();
    window.focus();
    openNotice(row, router);
  };
  return true;
}

async function poll(router: Router) {
  if (running || !getToken()?.accessToken) return;
  running = true;
  try {
    const result = await http.request<{
      code: number;
      data: { items: BrowserAlert[] };
    }>("get", "/api/mes/quotations/browser-alerts");
    if (result?.code !== 0) return;
    const items = result.data?.items ?? [];
    const seen = readSeen();
    const fresh = items.filter(row => !seen.has(row.id));
    let shown = false;
    for (const row of fresh) {
      if (!showSystemNotice(row, router)) continue;
      seen.add(row.id);
      shown = true;
    }
    if (shown) writeSeen(seen);
  } catch {
    /* 轮询失败不影响当前页面 */
  } finally {
    running = false;
  }
}

export function startBrowserNotificationWatch(router: Router) {
  stopBrowserNotificationWatch();
  bindPermissionGesture();
  void ensurePermission();
  void poll(router);
  timer = window.setInterval(() => {
    void poll(router);
  }, POLL_MS);
}

export function stopBrowserNotificationWatch() {
  if (timer != null) {
    window.clearInterval(timer);
    timer = null;
  }
}
