import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import * as vueRouter from "vue-router";

const nonce = "a01d0000-42aa-4412-8811-321079220105";
const dshOrigin = "http://127.0.0.1:31388";
const erpOrigin = "http://127.0.0.1:31389";

function loadModule(name, window, imports) {
  const source = readFileSync(
    new URL(`../src/utils/${name}.ts`, import.meta.url),
    "utf8",
  );
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  });
  const exports = {};
  runInNewContext(outputText, {
    exports,
    window,
    URL,
    require: (id) => imports[id],
  });
  return exports;
}

async function setup(configuredOrigin = dshOrigin, frameNonce = nonce) {
  const sent = [];
  const listeners = new Map();
  const parent = {
    postMessage: (data, targetOrigin) => sent.push({ ...data, targetOrigin }),
  };
  const window = {
    parent,
    location: new URL(`/?__dsh_erp_bridge=${frameNonce}`, erpOrigin),
    addEventListener: (type, fn) => listeners.set(type, fn),
    removeEventListener: (type) => listeners.delete(type),
  };
  const desktop = loadModule("desktopNavigation", window, {
    "vue-router": vueRouter,
  });
  const bridge = loadModule("dshErpBridge", window, {
    "./desktopNavigation": desktop,
  });
  const router = vueRouter.createRouter({
    history: vueRouter.createMemoryHistory(),
    routes: ["/login", "/workbench", "/restricted", "/access-denied"].map(
      (path) => ({ path, component: {} }),
    ),
  });
  router.beforeEach((to) =>
    to.path === "/restricted" ? "/access-denied" : undefined,
  );
  await router.push("/login");
  const dispose = bridge.installDshErpBridge(
    router,
    configuredOrigin,
    () => "access",
  );
  const receive = (data, options) =>
    listeners.get("message")?.({
      data: { token: nonce, ...data },
      origin: dshOrigin,
      source: parent,
      ...options,
    });
  return {
    sent,
    receive,
    router,
    dispose,
    publish: bridge.publishDshErpCredential,
  };
}

test("the DSH origin, parent window and iframe nonce must all match", async () => {
  const app = await setup();
  const init = { type: "erp:init" };
  await app.receive(init, { origin: "https://another.example" });
  await app.receive(init, { source: {} });
  await app.receive({ ...init, token: "wrong" });
  assert.deepEqual(
    app.sent.map((message) => message.type),
    ["erp:bootstrap"],
  );
  await app.receive(init);
  app.publish("rotated");
  app.publish(null);
  assert.deepEqual(
    app.sent
      .filter((message) => message.type === "erp:credential")
      .map((message) => [message.accessToken, message.targetOrigin]),
    [
      ["access", dshOrigin],
      ["rotated", dshOrigin],
      [null, dshOrigin],
    ],
  );
  app.dispose();
  app.publish("later");
  assert.equal(app.sent.at(-1).accessToken, null);
});

test("the DSH bridge stays off without a separate configured origin and nonce", async () => {
  for (const app of [
    await setup(""),
    await setup(erpOrigin),
    await setup("dsh-app://another-app"),
    await setup(dshOrigin, "invalid"),
  ]) {
    await app.receive({ type: "erp:init" });
    app.publish("access");
    assert.deepEqual(app.sent, []);
  }
});

test("only the verified desktop parent receives the ERP credential", async () => {
  const desktopOrigin = "dsh-app://app";
  const app = await setup(`${dshOrigin},${desktopOrigin}`);
  await app.receive({ type: "erp:init" }, { origin: "null" });
  assert.equal(app.sent.some(message => message.type === "erp:credential"), false);
  await app.receive({ type: "erp:init" }, { origin: desktopOrigin });
  await app.receive({ type: "erp:init" }, { origin: dshOrigin });
  app.publish("rotated");
  const credentials = app.sent.filter(message => message.type === "erp:credential");
  assert.deepEqual(
    credentials.map(message => [message.accessToken, message.targetOrigin]),
    [["access", desktopOrigin], ["rotated", desktopOrigin]],
  );
  app.dispose();
});

test("DSH opens internal pages through ERP router guards", async () => {
  const app = await setup();
  const open = (path) =>
    app.receive({ type: "erp:navigate", path, requestId: "1", query: {} });
  await open("/workbench");
  assert.equal(app.router.currentRoute.value.path, "/login");
  await app.receive({ type: "erp:init" });
  await open("/workbench");
  assert.equal(app.sent.at(-1).actualPath, "/workbench");
  assert.equal(app.sent.at(-1).ok, true);
  await open("/workbench");
  assert.equal(app.sent.at(-1).actualPath, "/workbench");
  assert.equal(app.sent.at(-1).ok, true);
  await open("/%2Fother.example");
  assert.equal(app.router.currentRoute.value.path, "/workbench");
  assert.equal(app.sent.at(-1).ok, false);
  await open("/restricted");
  assert.equal(app.sent.at(-1).actualPath, "/access-denied");
  assert.equal(app.sent.at(-1).ok, false);
  app.dispose();
});

test("a page missing from the authorized routes leaves the ERP page in place", async () => {
  const app = await setup();
  app.router.addRoute({
    path: "/:pathMatch(.*)*",
    name: "PageNotFound",
    component: {},
  });
  await app.router.push("/workbench");
  await app.receive({ type: "erp:init" });
  await app.receive({
    type: "erp:navigate",
    path: "/students/list",
    requestId: "missing-students",
    query: {},
  });
  assert.equal(app.sent.at(-1).ok, false);
  assert.equal(app.sent.at(-1).actualPath, "/workbench");
  assert.match(app.sent.at(-1).message, /授权菜单/);
  app.dispose();
});
