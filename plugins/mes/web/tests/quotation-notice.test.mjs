import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const require = createRequire(
  new URL("../../../core/web/package.json", import.meta.url),
);
const { transformSync } = require("esbuild");
const source = readFileSync(
  new URL("../../../core/web/src/utils/browserNotify.ts", import.meta.url),
  "utf8",
);
const { code } = transformSync(source, { loader: "ts", format: "cjs" });

function target(path) {
  const url = new URL(path, "https://example.invalid");
  assert.ok(url.searchParams.get("notice_open"));
  url.searchParams.delete("notice_open");
  return url.pathname + url.search;
}

const registered = {};
new Function("module", transformSync(
  readFileSync(new URL("../src/browserNotices.ts", import.meta.url), "utf8"),
  {loader:"ts", format:"cjs"}
).code)(registered);

async function setup(permission, allowed = "mes:quotation:list") {
  const desktop = [],
    page = [],
    links = [],
    storage = new Map();
  const read = new Set(), archived = new Set();
  const env = { userId: "engineer", id: "1", fail: false };
  class Notification {
    static permission = permission;
    static async requestPermission() {
      Notification.permission = "granted";
    }
    constructor(title) {
      if (env.block) throw new Error("blocked");
      this.title = title;
      desktop.push(this);
    }
    close() {}
  }
  const win = {
    localStorage: {
      getItem: key => storage.get(key),
      setItem: (key, value) => storage.set(key, value),
    },
    isSecureContext: true,
    Notification,
    addEventListener() {},
    removeEventListener() {},
    setInterval() {},
    focus() {},
  };
  const modules = {
    "virtual:browser-notices": registered.exports.default,
    "@/utils/todoRefresh": { notifyTodosChanged: () => { env.refreshes = (env.refreshes || 0) + 1; } },
    vue: { reactive: (x) => x },
    "element-plus": {
      ElNotification: (options) => {
        page.push(options);
        return { close() { options.closed = true; } };
      },
    },
    "@/utils/auth": {
      getToken: () => ({ accessToken: "local", userId: env.userId }),
      hasPerms: key => key === allowed,
    },
    "@/utils/http": {
      http: {
        request: async (method, url, options) => {
          env.url = url;
          if (env.fail) throw Error("offline");
          const rows = env.items ?? [{
            id: env.id, title: "待工程报价", body: "测试单",
            path: "/mes/quotations?quote_id=1&mode=engineering",
          }];
          const key = row => env.userId + ":" + row.id;
          if (method === "post") {
            for (const row of rows) {
              if (url.endsWith("/desktop/clear")) archived.add(key(row));
              if (url.endsWith("/desktop/read-all") || url.endsWith("/read/" + row.id)) read.add(key(row));
            }
            return {code:0};
          }
          const visible = rows.filter(row => !archived.has(key(row))).map(row => ({
            ...row, status: read.has(key(row)) ? "read" : "unread",
          }));
          const latest = visible.filter(row => row.status === "unread");
          const filter = options.params.status_code;
          const items = visible.filter(row => filter === "all" || row.status === filter);
          return {code:0, data:{items, total:items.length, latest, unread_count:latest.length}};
        },
      },
    },
  };
  const mod = {};
  new Function(
    "module",
    "require",
    "window",
    "document",
    "Notification",
    "sessionStorage",
    code,
  )(mod, (k) => modules[k], win, win, Notification, {
    getItem: (k) => storage.get(k),
    setItem: (k, v) => storage.set(k, v),
  });
  const api = mod.exports;
  api.startBrowserNotificationWatch({ push: (p) => links.push(p) });
  await new Promise(resolve => setImmediate(resolve));
  return { desktop, page, links, env, api };
}

test("清空只影响本账号的提醒，轮询、切换账号和新版本互不干扰", async () => {
  const { api, env, page } = await setup("denied");
  const refreshed = env.refreshes;
  const syncing = api.refreshNotices();
  await api.clearNotices();
  assert.equal(api.noticeState.items.length, 0);
  assert.equal(page[0].closed, true);
  await syncing;
  await api.refreshNotices();
  assert.equal(api.noticeState.items.length, 0);
  assert.equal(env.refreshes, refreshed);
  env.userId = "another";
  await api.refreshNotices();
  assert.equal(api.noticeState.items.length, 1);
  env.userId = "engineer";
  await api.refreshNotices();
  assert.equal(api.noticeState.items.length, 0);
  env.id = "2";
  await api.refreshNotices();
  assert.equal(api.noticeState.items[0].id, "2");
  assert.equal(page.length, 3);
});

test("清空后延迟的桌面通知失败回调不再弹出旧提醒", async () => {
  const { api, desktop, page } = await setup("granted");
  await api.clearNotices();
  desktop[0].onerror();
  assert.equal(page.length, 0);
});

test("授权前页面提示，显式授权后测试与新单提醒，轮询去重", async () => {
  const { api, desktop, page, links, env } = await setup("default");
  await api.refreshNotices();
  assert.equal(page.length, 1);
  assert.equal(desktop.length, 0);
  await api.enableNotices();
  api.testNotice();
  assert.equal(desktop[0].title, "桌面通知测试");
  env.id = "2";
  await api.refreshNotices();
  await api.refreshNotices();
  assert.equal(desktop.length, 2);
  desktop[1].onclick();
  assert.equal(target(links[0]), "/mes/quotations?quote_id=1&mode=engineering");
});

test("异步发送失败、构造失败均转页面提醒，切换账号隔离旧消息", async () => {
  const { api, desktop, page, links, env } = await setup("granted");
  await api.refreshNotices();
  desktop[0].onerror();
  assert.equal(page.length, 1);
  env.userId = "another";
  env.block = true;
  await api.refreshNotices();
  assert.equal(page.length, 2);
  desktop[0].onclick();
  assert.equal(links.length, 0);
});

test("拒绝授权仍提醒，服务故障与恢复可见", async () => {
  const { api, page, env } = await setup("denied");
  await api.refreshNotices();
  assert.equal(page.length, 1);
  env.fail = true;
  await api.refreshNotices();
  assert.equal(api.noticeState.failed, true);
  env.fail = false;
  await api.refreshNotices();
  assert.equal(api.noticeState.failed, false);
  assert.equal(page.length, 1);
});

test("同批提醒保留业务补充入口，重复同步不重发", async () => {
  const { api, desktop, links, env } = await setup("granted");
  await api.refreshNotices();
  const path = "/mes/quotations?quote_id=2&mode=sales_adjustment";
  env.items = [
    { id: "3", title: "待工程报价", path: "/mes/quotations" },
    { id: "2", title: "初审通过", path },
  ];
  await api.refreshNotices();
  await api.refreshNotices();
  assert.equal(desktop.length, 3);
  desktop.find((row) => row.title === "初审通过").onclick();
  api.openRecentNotice(api.noticeState.items[1]);
  assert.deepEqual(links.map(target), [path, path]);
  assert.notEqual(links[0], links[1]);
});

test("同一询价重新提交复审后，桌面和页内提醒均打开复审模式", async () => {
  const path = "/mes/quotations?quote_id=quote&mode=final_review";
  for (const permission of ["granted", "denied"]) {
    const { api, desktop, page, links, env } = await setup(permission);
    await api.refreshNotices();
    for (const version of [5, 7]) {
      env.items = [{ id: "quote:" + version + ":final_review", title: "待报价复审", path }];
      await api.refreshNotices();
      if (permission === "granted") desktop.at(-1).onclick();
      else page.at(-1).onClick();
    }
    assert.deepEqual(links.map(target), [path, path]);
    assert.notEqual(links[0], links[1]);
    assert.equal(permission === "granted" ? desktop.length : page.length, 3);
  }
});


test("每种办理模式重复点击同一通知时都重新加载，保留目标询价和模式", async () => {
  const { api, links, env } = await setup("granted");
  await api.refreshNotices();
  for (const mode of ["sales", "engineering", "review", "sales_adjustment", "final_review", "view"]) {
    const path = "/mes/quotations?quote_id=quote&mode=" + mode;
    env.items = [{ id: mode, title: mode, path }];
    await api.refreshNotices();
    api.openRecentNotice(api.noticeState.items[0]);
    api.openRecentNotice(api.noticeState.items[0]);
    assert.deepEqual(links.slice(-2).map(target), [path, path]);
    assert.notEqual(links.at(-1), links.at(-2));
  }
});


test("仅有客户订单查看权限也能接收终审通知并按版本去重", async () => {
  const { api, env, links, desktop } = await setup("granted", "mes:sales_order:list");
  assert.equal(env.url, "/api/notification_center/mine/desktop");
  const path = "/mes/sales-orders?order_id=order&mode=approve";
  for (const version of [1, 2]) {
    env.items = [{ id: "order:order:" + version + ":approve", title: "待客户订单终审", path }];
    await api.refreshNotices();
    await api.refreshNotices();
    desktop.at(-1).onclick();
  }
  assert.equal(desktop.length, 3);
  assert.deepEqual(links.map(target), [path, path]);
  assert.notEqual(links[0], links[1]);
});

test("点击后已读、全部已读和状态筛选与服务端一致", async () => {
  const {api, env, desktop} = await setup("granted");
  assert.equal(api.noticeState.unread, 1);
  desktop[0].onclick();
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(api.noticeState.unread, 0);
  assert.equal(api.noticeState.items[0].status, "read");
  env.items = [{id:"2"}, {id:"1"}];
  await api.showNotices("unread");
  assert.deepEqual(api.noticeState.items.map(row=>row.id), ["2"]);
  await api.readAllNotices();
  assert.equal(api.noticeState.unread, 0);
  await api.showNotices("read");
  assert.equal(api.noticeState.total, 2);
  env.fail = true;
  await api.clearNotices();
  assert.equal(api.noticeState.total, 2);
  assert.match(api.noticeState.feedback, /失败/);
});
