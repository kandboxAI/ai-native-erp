import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const compiled = ts.transpileModule(
  readFileSync(new URL("../src/utils/http/index.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS, esModuleInterop: true } }
).outputText;

function setup(options = {}) {
  const opts = typeof options === "function" ? { refresh: options } : options;
  let requestInterceptor;
  let responseSuccess;
  let responseError;
  let logouts = 0;
  let refreshCalls = 0;
  let adapterCalls = 0;
  const notices = [];
  let username = opts.username ?? "tester";
  let session =
    "initialSession" in opts
      ? opts.initialSession
      : { accessToken: "expired", refreshToken: "refresh", expires: 0 };
  const exports = {};
  const instance = {
    interceptors: {
      request: {
        use(callback) {
          requestInterceptor = callback;
        }
      },
      response: {
        use(onFulfilled, onRejected) {
          responseSuccess = onFulfilled;
          responseError = onRejected;
        }
      }
    },
    async request(config) {
      const prepared = await requestInterceptor({
        ...config,
        headers: config.headers ?? {}
      });
      adapterCalls++;
      try {
        const response = await opts.adapter(prepared);
        return responseSuccess(response);
      } catch (error) {
        return responseError({ ...error, config: error.config ?? prepared });
      }
    }
  };
  runInNewContext(compiled, {
    exports,
    require(id) {
      if (id === "axios")
        return {
          create: () => instance,
          isCancel: error => Boolean(error?.__cancelled)
        };
      if (id === "qs") return { stringify: () => "" };
      if (id === "@/utils/message")
        return {
          message: (text, meta) => notices.push({ text, type: meta?.type })
        };
      if (id === "@/utils/listState")
        return { prepareListRequest() {}, recordListResponse() {} };
      if (id === "@/plugins/i18n")
        return { $t: text => text, transformI18n: text => text };
      if (id === "@/utils/auth")
        return {
          getToken: () => session,
          formatToken: token => `Bearer ${token}`
        };
      if (id === "@/store/modules/user")
        return {
          useUserStoreHook: () => ({
            get username() {
              return username;
            },
            handRefreshToken: async payload => {
              refreshCalls++;
              return opts.refresh(payload);
            },
            logOut() {
              logouts++;
              username = "";
              session = null;
            }
          })
        };
      throw new Error(id);
    }
  });
  return {
    request: (config = { url: "/api/auth/menus", headers: {} }) =>
      requestInterceptor({ ...config, headers: config.headers ?? {} }),
    send: (config = { url: "/api/auth/menus", headers: {} }) =>
      instance.request(config),
    logouts: () => logouts,
    refreshCalls: () => refreshCalls,
    adapterCalls: () => adapterCalls,
    notices: () => notices,
    getSession: () => session,
    setSession: next => {
      session = next;
    }
  };
}

const make401Error = (detail = "invalid access token") => ({
  response: { status: 401, data: { detail } }
});

test("expired HTTP login waits for refresh and uses the new access token", async () => {
  const app = setup(async () => ({ data: { accessToken: "renewed" } }));
  assert.equal((await app.request()).headers.Authorization, "Bearer renewed");
  assert.equal(app.logouts(), 0);
});

test("a failed refresh rejects waiting HTTP requests without logging out during an outage", async () => {
  const app = setup(async () => {
    throw new Error("offline");
  });
  await assert.rejects(app.request(), /offline/);
  assert.equal(app.logouts(), 0);
});

test("a rejected refresh logs out and rejects all waiting HTTP requests", async () => {
  const app = setup(async () => {
    throw { response: { status: 401 } };
  });
  const result = await Promise.allSettled([app.request(), app.request()]);
  assert.ok(result.every(item => item.status === "rejected"));
  assert.equal(app.logouts(), 1);
});

test("business 401 with non-expired local token refreshes once and replays request", async () => {
  const sentHeaders = [];
  let app;
  app = setup({
    initialSession: {
      userId: "u1",
      accessToken: "stale-access",
      refreshToken: "refresh-1",
      expires: Date.now() + 60_000
    },
    refresh: async ({ refreshToken }) => {
      assert.equal(refreshToken, "refresh-1");
      app.setSession({
        userId: "u1",
        accessToken: "renewed-access",
        refreshToken: "refresh-2",
        expires: Date.now() + 60_000
      });
      return { data: { accessToken: "renewed-access" } };
    },
    adapter: async config => {
      sentHeaders.push(config.headers.Authorization);
      if (sentHeaders.length === 1) throw make401Error();
      return { config, data: { code: 0, data: { ok: true } } };
    }
  });
  const result = await app.send({ url: "/api/business/orders", headers: {} });
  assert.deepEqual(result, { code: 0, data: { ok: true } });
  assert.deepEqual(sentHeaders, [
    "Bearer stale-access",
    "Bearer renewed-access"
  ]);
  assert.equal(app.refreshCalls(), 1);
  assert.equal(app.logouts(), 0);
  assert.equal(app.notices().length, 0);
});

test("concurrent business 401s with rejected refresh log out and warn only once", async () => {
  const app = setup({
    initialSession: {
      userId: "u1",
      accessToken: "stale-access",
      refreshToken: "refresh-1",
      expires: Date.now() + 60_000
    },
    refresh: async () => {
      throw { response: { status: 401 } };
    },
    adapter: async () => {
      throw make401Error();
    }
  });
  const results = await Promise.allSettled([
    app.send({ url: "/api/business/a", headers: {} }),
    app.send({ url: "/api/business/b", headers: {} })
  ]);
  assert.ok(results.every(item => item.status === "rejected"));
  assert.equal(app.adapterCalls(), 2);
  assert.equal(app.logouts(), 1);
  assert.deepEqual(app.notices(), [
    { text: "login.pureLoginExpired", type: "warning" }
  ]);
});

test("business 401 that remains 401 after refresh logs out once without refreshing again", async () => {
  let app;
  app = setup({
    initialSession: {
      userId: "u1",
      accessToken: "stale-access",
      refreshToken: "refresh-1",
      expires: Date.now() + 60_000
    },
    refresh: async () => {
      app.setSession({
        userId: "u1",
        accessToken: "renewed-access",
        refreshToken: "refresh-2",
        expires: Date.now() + 60_000
      });
      return { data: { accessToken: "renewed-access" } };
    },
    adapter: async () => {
      throw make401Error();
    }
  });
  await assert.rejects(
    app.send({ url: "/api/business/orders", headers: {} }),
    err => err?.response?.status === 401
  );
  assert.equal(app.refreshCalls(), 1);
  assert.equal(app.adapterCalls(), 2);
  assert.equal(app.logouts(), 1);
  assert.deepEqual(app.notices(), [
    { text: "login.pureLoginExpired", type: "warning" }
  ]);
});

test("business 401 where refresh fails with 503 does not log out or warn", async () => {
  const app = setup({
    initialSession: {
      userId: "u1",
      accessToken: "stale-access",
      refreshToken: "refresh-1",
      expires: Date.now() + 60_000
    },
    refresh: async () => {
      throw { response: { status: 503 } };
    },
    adapter: async () => {
      throw make401Error();
    }
  });
  await assert.rejects(
    app.send({ url: "/api/business/orders", headers: {} }),
    err => err?.response?.status === 401
  );
  assert.equal(app.refreshCalls(), 1);
  assert.equal(app.adapterCalls(), 1);
  assert.equal(app.logouts(), 0);
  assert.equal(app.notices().length, 0);
});

test("whitelist auth endpoints returning 401 never refresh, retry, or log out", async () => {
  for (const url of [
    "/api/auth/login",
    "/api/auth/refresh",
    "/api/auth/employee-qr-login/sessions/abc/exchange"
  ]) {
    const app = setup({
      initialSession: {
        userId: "u1",
        accessToken: "access-1",
        refreshToken: "refresh-1",
        expires: Date.now() + 60_000
      },
      refresh: async () => {
        throw new Error("should not refresh");
      },
      adapter: async () => {
        throw make401Error();
      }
    });
    await assert.rejects(
      app.send({ url, headers: {} }),
      err => err?.response?.status === 401
    );
    assert.equal(app.refreshCalls(), 0);
    assert.equal(app.adapterCalls(), 1);
    assert.equal(app.logouts(), 0);
  }
});

test("late 401 after same-user token rotation replays with latest token without refreshing", async () => {
  const sentHeaders = [];
  let app;
  app = setup({
    initialSession: {
      userId: "u1",
      accessToken: "old-access",
      refreshToken: "refresh-1",
      expires: Date.now() + 60_000
    },
    refresh: async () => {
      throw new Error("should not refresh");
    },
    adapter: async config => {
      sentHeaders.push(config.headers.Authorization);
      if (sentHeaders.length === 1) {
        app.setSession({
          userId: "u1",
          accessToken: "rotated-access",
          refreshToken: "refresh-2",
          expires: Date.now() + 60_000
        });
        throw make401Error();
      }
      return { config, data: { code: 0, data: "ok" } };
    }
  });
  const result = await app.send({ url: "/api/business/orders", headers: {} });
  assert.deepEqual(result, { code: 0, data: "ok" });
  assert.deepEqual(sentHeaders, [
    "Bearer old-access",
    "Bearer rotated-access"
  ]);
  assert.equal(app.refreshCalls(), 0);
  assert.equal(app.logouts(), 0);
});

test("stale 401 after account switch never retries or logs out the new account", async () => {
  // Case A: account switched before the 401 response arrived.
  let appA;
  appA = setup({
    initialSession: {
      userId: "u1",
      accessToken: "u1-access",
      refreshToken: "u1-refresh",
      expires: Date.now() + 60_000
    },
    refresh: async () => {
      throw new Error("should not refresh");
    },
    adapter: async () => {
      appA.setSession({
        userId: "u2",
        accessToken: "u2-access",
        refreshToken: "u2-refresh",
        expires: Date.now() + 60_000
      });
      throw make401Error();
    }
  });
  await assert.rejects(
    appA.send({ url: "/api/business/orders", headers: {} }),
    err => err?.response?.status === 401
  );
  assert.equal(appA.refreshCalls(), 0);
  assert.equal(appA.adapterCalls(), 1);
  assert.equal(appA.logouts(), 0);
  assert.equal(appA.getSession().userId, "u2");

  // Case B: account switched while refresh was in flight (resolved & rejected).
  for (const mode of ["resolve", "reject"]) {
    let appB;
    appB = setup({
      initialSession: {
        userId: "u1",
        accessToken: "u1-access",
        refreshToken: "u1-refresh",
        expires: Date.now() + 60_000
      },
      refresh: async () => {
        appB.setSession({
          userId: "u2",
          accessToken: "u2-access",
          refreshToken: "u2-refresh",
          expires: Date.now() + 60_000
        });
        if (mode === "reject") throw { response: { status: 401 } };
        return { data: { accessToken: "u1-renewed" } };
      },
      adapter: async () => {
        throw make401Error();
      }
    });
    await assert.rejects(
      appB.send({ url: "/api/business/orders", headers: {} }),
      err => err?.response?.status === 401
    );
    assert.equal(appB.refreshCalls(), 1);
    assert.equal(appB.adapterCalls(), 1);
    assert.equal(appB.logouts(), 0);
    assert.equal(appB.getSession().userId, "u2");
  }
});

test("business 401 without refreshToken logs out immediately", async () => {
  const app = setup({
    initialSession: {
      userId: "u1",
      accessToken: "stale-access",
      refreshToken: "",
      expires: Date.now() + 60_000
    },
    refresh: async () => {
      throw new Error("should not refresh");
    },
    adapter: async () => {
      throw make401Error();
    }
  });
  await assert.rejects(
    app.send({ url: "/api/business/orders", headers: {} }),
    err => err?.response?.status === 401
  );
  assert.equal(app.refreshCalls(), 0);
  assert.equal(app.adapterCalls(), 1);
  assert.equal(app.logouts(), 1);
  assert.deepEqual(app.notices(), [
    { text: "login.pureLoginExpired", type: "warning" }
  ]);
});

test("business 401 with externally removed token logs out only when store still has username", async () => {
  const loggedIn = setup({
    initialSession: null,
    username: "tester",
    adapter: async () => {
      throw make401Error();
    }
  });
  await assert.rejects(
    loggedIn.send({ url: "/api/business/orders", headers: {} }),
    err => err?.response?.status === 401
  );
  assert.equal(loggedIn.logouts(), 1);
  assert.deepEqual(loggedIn.notices(), [
    { text: "login.pureLoginExpired", type: "warning" }
  ]);

  const anonymous = setup({
    initialSession: null,
    username: "",
    adapter: async () => {
      throw make401Error();
    }
  });
  await assert.rejects(
    anonymous.send({ url: "/api/business/orders", headers: {} }),
    err => err?.response?.status === 401
  );
  assert.equal(anonymous.logouts(), 0);
  assert.equal(anonymous.notices().length, 0);
});
