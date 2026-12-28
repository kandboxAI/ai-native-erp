/** 可随纯底座发行的路由契约测试，不读取任何业务插件。 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { test } from "node:test";
import { isDeepStrictEqual } from "node:util";
import ts from "typescript";
import * as vue from "vue";
import { parse } from "vue/compiler-sfc";
import { createMemoryHistory, createRouter } from "vue-router";
import { isEqual } from "@pureadmin/utils";

const exports = {};
test("侧栏按插件声明补齐图标，保留自定义图标和未配置的三级菜单样式", () => {
  const icons = {};
  const registry = {
    menuIcons: { Example: "ri:box-3-line" },
    sidebarIcons: { "ri:box-3-line": "<svg/>" }
  };
  runInNewContext(ts.transpileModule(
    readFileSync(new URL("../src/layout/components/lay-sidebar/menuIcon.ts", import.meta.url), "utf8"),
    { compilerOptions: { module: ts.ModuleKind.CommonJS } }
  ).outputText, {
    exports: icons,
    require: id => id === "vue" ? vue : registry
  });
  const icon = icons.sidebarMenuIcon;
  assert.equal(icon({ meta: { menuKey: "Example" } }, 2), "<svg/>");
  assert.equal(icon({ name: "Example", pathList: [1, 2, 3] }), "<svg/>");
  assert.equal(icon({ meta: { menuKey: "Example", sidebarIcon: "ri:custom" } }, 3), "ri:custom");
  assert.equal(icon({ meta: { menuKey: "Other", sidebarIcon: "ri:custom" } }, 3), undefined);
});

runInNewContext(ts.transpileModule(
  readFileSync(new URL("../src/router/authMenuRoutes.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS } },
).outputText, { exports });
const menu = (key, extra = {}) => ({ id: key, menu_key: key, menu_name: key,
  menu_type_code: "menu", path: `/${key}`, component: "system/users/index", ...extra });
const routeTags = {};
runInNewContext(ts.transpileModule(
  readFileSync(new URL("../src/router/routeTag.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS } },
).outputText, { exports: routeTags, require: () => ({ isEqual }) });
const routeViewKey = {};
runInNewContext(ts.transpileModule(
  readFileSync(new URL("../src/router/routeViewKey.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS } },
).outputText, { exports: routeViewKey });
const sidebarLayout = {};
runInNewContext(ts.transpileModule(
  readFileSync(new URL("../src/router/sidebarLayout.ts", import.meta.url), "utf8"),
  { compilerOptions: { module: ts.ModuleKind.CommonJS } },
).outputText, { exports: sidebarLayout });

test("默认侧栏将已授权的知识库、审批和平台配置入口分组", () => {
  const directory = (key, title, children) => menu(key, {
    menu_name: title, menu_type_code: "directory", children
  });
  const authorizedMenus = [
    directory("KnowledgeManagement", "知识管理", [
      menu("KnowledgeAuthorization", { menu_name: "知识库文档", path: "/knowledge/authorization" }),
      menu("KnowledgeConnections", { menu_name: "知识库引擎", path: "/knowledge/connections" })
    ]),
    directory("SystemManagement", "系统管理", [
      menu("SystemUser"),
      menu("SystemMenu"),
      menu("MiniappMenuManagement"),
      menu("PluginManagement", { path: "/system/plugins/index" }),
      directory("DictionaryManagement", "字典管理", [
        menu("DictionaryTypes"), menu("DictionaryItems")
      ]),
      directory("WorkflowTask", "审批任务", [
        menu("WorkflowApprovals"), menu("WorkflowCopies")
      ]),
      menu("WorkflowDefinition"),
      menu("SensitiveDataAudit"),
      menu("CustomSystemPage")
    ]),
    directory("Business", "业务", [menu("BusinessPage")])
  ];
  const routes = exports.buildAsyncRoutes(authorizedMenus);
  const projected = sidebarLayout.applySidebarLayout(routes, []);
  const mine = projected.find(route => route.meta.title === "我的事务");
  assert.equal(mine.meta.showParent, true);
  assert.deepEqual(Array.from(mine.children, route => route.name), [
    "WorkflowApprovals", "WorkflowCopies", "KnowledgeAuthorization"
  ]);
  const system = projected.find(route => route.path === "/SystemManagement");
  assert.equal(system.meta.menuKey, "SystemManagement");
  const platform = system.children.find(route => route.meta.title === "平台配置");
  assert.equal(platform.meta.showParent, true);
  assert.deepEqual(Array.from(platform.children, route => route.name), [
    "SystemMenu", "MiniappMenuManagement", "PluginManagement", "DictionaryTypes",
    "DictionaryItems", "KnowledgeConnections"
  ]);
  assert.equal(platform.children[2].path, "/system/plugins/index");
  assert.equal(platform.children[5].path, "/knowledge/connections");
  assert.equal(system.children.at(-1).name, "CustomSystemPage");
  assert.equal(projected.some(route => route.name === "KnowledgeManagement"), false);
  const pages = nodes => nodes.flatMap(node => node.children?.length ? pages(node.children) : [node.path]);
  assert.deepEqual([...pages(projected)].sort(), [...pages(routes)].sort());
  assert.equal(routes[0].children[0].path, "/knowledge/authorization");
});

test("默认侧栏保留单个授权子项的分组，空组隐藏，插件可提供自己的布局", () => {
  const knowledge = menu("KnowledgeAuthorization", {
    menu_name: "知识库文档", path: "/knowledge/authorization"
  });
  const system = menu("SystemManagement", {
    menu_name: "系统管理", menu_type_code: "directory", children: [menu("PluginManagement")]
  });
  const onlyKnowledge = exports.buildAsyncRoutes([knowledge]);
  const [mine] = sidebarLayout.applySidebarLayout(onlyKnowledge, []);
  assert.equal(mine.meta.title, "我的事务");
  assert.equal(mine.meta.showParent, true);
  assert.equal(sidebarLayout.firstSidebarPath(mine), knowledge.path);
  const onlyPlatform = sidebarLayout.applySidebarLayout(exports.buildAsyncRoutes([system]), []);
  assert.equal(onlyPlatform.length, 1);
  assert.equal(onlyPlatform[0].children.length, 1);
  assert.equal(onlyPlatform[0].children[0].meta.title, "平台配置");
  assert.equal(onlyPlatform[0].children[0].meta.showParent, true);
  const [engineSystem] = sidebarLayout.applySidebarLayout(exports.buildAsyncRoutes([
    menu("KnowledgeConnections", { path: "/knowledge/connections" })
  ]), []);
  assert.equal(engineSystem.meta.title, "系统管理");
  assert.equal(engineSystem.meta.menuKey, undefined);
  assert.equal(sidebarLayout.firstSidebarPath(engineSystem), "/knowledge/connections");
  const configured = sidebarLayout.applySidebarLayout(onlyKnowledge, [{
    anchors: ["BusinessRoot"],
    items: [{ title: "资料入口", children: ["KnowledgeAuthorization"] }]
  }]);
  assert.equal(configured[0].meta.title, "资料入口");
});

test("桌面版发布清单保留历史版本及更新日志，并过滤无效链接", () => {
  const downloads = {};
  runInNewContext(ts.transpileModule(
    readFileSync(new URL("../src/views/about/clientDownloads.ts", import.meta.url), "utf8"),
    { compilerOptions: { module: ts.ModuleKind.CommonJS } },
  ).outputText, { exports: downloads, URL });
  const items = downloads.parseAssistantReleases({ releases: [
    { version: "2.0.0", released_at: "2026-12-01", notes: ["修复下载显示"], downloads: {
      win_x64: "downloads/mes-erp-2.exe",
      mac_arm64: "https://example.test/desktop.dmg",
      mac_x64: "//example.test/unsafe.dmg"
    } },
    { version: "1.0.0", downloads: {
      win_x64: "/old-releases/mes-erp-1.exe",
      mac_arm64: "https://user@example.test/desktop.dmg",
      mac_x64: "/\\example.test/unsafe.dmg"
    } },
    { version: " 2.0.0 ", downloads: { win_x64: "/duplicate.exe" } }
  ] }, "/mes/");
  assert.deepEqual(Array.from(items, item => item.version), ["2.0.0", "1.0.0"]);
  assert.equal(items[0].released_at, "2026-12-01");
  assert.deepEqual(Array.from(items[0].notes), ["修复下载显示"]);
  assert.deepEqual(Object.entries(items[0].downloads), [
    ["mac_arm64", "https://example.test/desktop.dmg"],
    ["win_x64", "/mes/downloads/mes-erp-2.exe"]
  ]);
  assert.deepEqual(Object.entries(items[1].downloads), [
    ["win_x64", "/old-releases/mes-erp-1.exe"]
  ]);
  assert.equal(downloads.parseAssistantReleases(undefined, "/").length, 0);
});

test("工作台提问和继续会话进入智能体，返回管理时恢复原地址", async () => {
  const navigation = {};
  const session = { userId: "planner" };
  runInNewContext(ts.transpileModule(
    readFileSync(new URL("../src/utils/desktopAssistant.ts", import.meta.url), "utf8"),
    { compilerOptions: { module: ts.ModuleKind.CommonJS } }
  ).outputText, {
    exports: navigation,
    require: () => ({ getToken: () => session }),
    window: { erpDesktop: {} }
  });
  const component = {};
  const sourcePath = "/workbench?tab=favorites#tools";
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: "/workbench", component },
    { path: navigation.desktopAssistantPath, component }
  ] });
  await router.push(sourcePath);

  const { descriptor } = parse(readFileSync(
    new URL("../src/views/workbench/index.vue", import.meta.url), "utf8"
  ));
  const actions = ts.createSourceFile("workbench.ts", descriptor.scriptSetup.content,
    ts.ScriptTarget.Latest, true).statements.filter(node => ts.isFunctionDeclaration(node) &&
      ["submitDesktopPrompt", "resumeDesktopConversation"].includes(node.name?.text)
    ).map(node => node.getText()).join("\n");
  const assistantPrompt = vue.ref("排程进度如何？");
  const assistantContext = vue.ref({ title: "生产排程", subject_title: "工单" });
  const actionsScope = {
    router, assistantPrompt, assistantContext, isAgentRoute: vue.ref(false),
    askDesktopAssistant: navigation.askDesktopAssistant,
    continueDesktopAssistant: navigation.continueDesktopAssistant,
    ElMessage: { error: message => assert.fail(message) }
  };
  runInNewContext(ts.transpileModule(actions, {}).outputText, actionsScope);

  await actionsScope.submitDesktopPrompt(assistantPrompt.value);
  assert.equal(router.currentRoute.value.path, navigation.desktopAssistantPath);
  const requests = [];
  let closes = 0;
  const unregister = navigation.registerDesktopAssistant(
    request => requests.push(request), async () => { closes++; }
  );
  assert.equal(requests.length, 1);
  assert.equal(requests[0].prompt, "排程进度如何？");
  assert.equal(requests[0].context.subject_title, "工单");
  assert.equal(assistantPrompt.value, "");
  await navigation.returnToDesktopManagement(router);
  assert.equal(closes, 1);
  assert.equal(router.currentRoute.value.fullPath, sourcePath);
  unregister();

  await actionsScope.resumeDesktopConversation();
  assert.equal(router.currentRoute.value.path, navigation.desktopAssistantPath);
  const stop = navigation.registerDesktopAssistant(request => requests.push(request), async () => {});
  assert.deepEqual(requests.map(request => request.kind), ["question", "recent"]);
  stop();
});

test("同一加工工作台切换零件时复用页面，页签保留零件链接", async () => {
  const [route] = exports.buildAsyncRoutes([menu("workbench", {
    path: "/quoting",
    flex_form: { route: { meta: { dynamicLevel: 1, reuseOnQueryChange: true } } },
  })]);
  const router = createRouter({ history: createMemoryHistory(), routes: [{ ...route, component: {} }] });
  await router.push("/quoting");
  const initial = routeViewKey.resolveRouteViewKey(router.currentRoute.value);
  await router.replace("/quoting?part_id=part-1");
  const updated = router.currentRoute.value;
  assert.equal(routeViewKey.resolveRouteViewKey(updated), initial);
  assert.equal(routeTags.resolveRouteTag(updated, router.getRoutes()).query.part_id, "part-1");
});

test("路由配置缺省时使用 hash，显式配置保留模式和基路径", () => {
  const source = readFileSync(new URL("../src/router/utils.ts", import.meta.url), "utf8");
  const tree = ts.createSourceFile("utils.ts", source, ts.ScriptTarget.Latest, true);
  const declaration = tree.statements.find(node => ts.isFunctionDeclaration(node) &&
    node.name?.text === "getHistoryMode");
  assert.ok(declaration);
  const context = {
    createWebHistory: base => ({ mode: "h5", base }),
    createWebHashHistory: base => ({ mode: "hash", base })
  };
  runInNewContext(ts.transpileModule(declaration.getText(tree), {}).outputText, context);
  for (const value of [undefined, ""]) {
    assert.deepEqual(context.getHistoryMode(value), { mode: "hash", base: "" });
  }
  assert.deepEqual(context.getHistoryMode("hash,/erp/"), { mode: "hash", base: "/erp/" });
  assert.deepEqual(context.getHistoryMode("h5"), { mode: "h5", base: "" });
  assert.deepEqual(context.getHistoryMode("h5,/erp/"), { mode: "h5", base: "/erp/" });
});

test("仅为后端授权树注册活动页面，隐藏页面保留直接访问入口", () => {
  const rows = exports.buildAsyncRoutes([menu("users"), menu("hidden", { is_visible: false }),
    menu("disabled", { is_active: false })]);
  assert.equal(rows.length, 2);
  assert.equal(rows[0].path, "/users");
  assert.equal(rows[1].meta.showLink, false);
  assert.equal(rows[0].meta.roles, undefined);
});

test("目录跳转只使用当前授权的可导航子页面", () => {
  const [row] = exports.buildAsyncRoutes([menu("system", { menu_type_code: "directory",
    flex_form: { route: { redirect: "/missing" } }, children: [
      menu("hidden", { is_visible: false }), menu("users"), menu("disabled", { is_active: false }),
    ] })]);
  assert.equal(row.redirect, "/users");
  assert.equal(row.children.length, 2);
});

test("单页签菜单在列表、详情、别名和返回时保留一个标签", async () => {
  const module = {};
  const dependencies = {
    pinia: { defineStore: (_, config) => config },
    "../../router/routeTag": routeTags,
    "../utils": {
      isUrl: () => false,
      isBoolean: value => typeof value === "boolean",
      isEqual: isDeepStrictEqual,
      getConfig: () => ({})
    }
  };
  runInNewContext(ts.transpileModule(
    readFileSync(new URL("../src/store/modules/multiTags.ts", import.meta.url), "utf8"),
    { compilerOptions: { module: ts.ModuleKind.CommonJS } }
  ).outputText, { exports: module, require: key => dependencies[key] || {} });
  const [route] = exports.buildAsyncRoutes([menu("single", {
    flex_form: { route: { meta: { dynamicLevel: 1 } } }
  })]);
  const home = { path: "/welcome" };
  const other = { path: "/other" };
  const state = { multiTags: [home, route, other, { ...route, query: { id: "old" } }], tagsCache() {} };
  const push = tag => module.useMultiTagsStore.actions.handleTags.call(state, "push", tag);
  const detail = { ...route, query: { id: "active", mode: "engineering" } };
  push(detail);
  assert.equal(state.multiTags.length, 3);
  assert.equal(state.multiTags[0], home);
  assert.equal(state.multiTags[1], detail);
  assert.equal(state.multiTags[2], other);
  push(route);
  assert.equal(state.multiTags.length, 3);
  assert.equal(state.multiTags[1], route);

  const router = createRouter({ history: createMemoryHistory(), routes: [
    { ...route, component: {}, alias: "/old-single" },
    { path: "/other", name: "other", component: {}, meta: { title: "其他业务" } },
  ] });
  router.afterEach((to, _, failure) => {
    const tag = !failure && routeTags.resolveRouteTag(to, router.getRoutes());
    if (tag) push(tag);
  });
  await router.push("/single");
  await router.push("/single?quote_id=234&mode=engineering");
  await router.push("/single/?quote_id=235");
  await router.push("/old-single?quote_id=236");
  assert.equal(state.multiTags.length, 3);
  assert.equal(state.multiTags[1].path, "/single");
  assert.equal(state.multiTags[1].query.quote_id, "236");
  await router.push("/other");
  assert.equal(state.multiTags.length, 3);
  const saved = state.multiTags[1];
  await router.push({ name: saved.name, query: saved.query });
  assert.equal(router.currentRoute.value.path, "/single");
  assert.equal(router.currentRoute.value.query.quote_id, "236");
  await router.push("/single");
  await new Promise(resolve => {
    const stop = router.afterEach(() => { stop(); resolve(); });
    router.back();
  });
  assert.equal(state.multiTags.length, 3);
  assert.equal(state.multiTags[1].query.quote_id, "236");
});

test("恢复缓存时合并同菜单列表和详情，保留独立标签并刷新授权路由", async () => {
  const component = {};
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: "/quotes", name: "quotes", component, meta: { title: "询价", dynamicLevel: 1 } },
    { path: "/reports", name: "reports", component, meta: { title: "报表" } },
    { path: "/hidden", name: "hidden", component, meta: { title: "内部页面", showLink: false } },
    { path: "/home", name: "home", component, meta: { title: "首页", fixedTag: true } },
  ] });
  const fixed = { path: "/home", name: "home", meta: { title: "首页", fixedTag: true } };
  const resolve = ({ path, query }) =>
    routeTags.resolveRouteTag(router.resolve({ path, query }), router.getRoutes());
  const tags = routeTags.restoreRouteTags([fixed, fixed], [
    { path: "/quotes", name: "old", query: {} },
    { path: "/reports", query: { report: "1" } },
    { path: "/quotes", query: { quote_id: "234", mode: "engineering" } },
    { path: "/reports", query: { report: "2" } },
    { path: "/reports", query: { report: "1" } },
    { path: "/hidden" },
    { path: "/home", query: { view: "old" } },
  ], resolve);
  assert.equal(tags.length, 4);
  assert.equal(tags[0], fixed);
  assert.equal(tags[1].name, "quotes");
  assert.equal(tags[1].query.quote_id, "234");
  assert.equal(tags[1].query.mode, "engineering");
  await router.push("/reports?report=2");
  const activeReport = routeTags.resolveRouteTag(router.currentRoute.value, router.getRoutes());
  assert.equal(tags.filter(tag => routeTags.matchesRouteTag(tag, activeReport)).length, 1);
  await router.push("/quotes");
  const quoteList = routeTags.resolveRouteTag(router.currentRoute.value, router.getRoutes());
  assert.equal(tags.filter(tag => routeTags.matchesRouteTag(tag, quoteList)).length, 1);
});

test("首项为顶级页面、单层或多层目录时均可初始化顶部导航", () => {
  const source = readFileSync(new URL("../src/router/utils.ts", import.meta.url), "utf8");
  const tree = ts.createSourceFile("utils.ts", source, ts.ScriptTarget.Latest, true);
  const functions = tree.statements.filter(node => ts.isFunctionDeclaration(node) &&
    ["handleTopMenu", "getTopMenu"].includes(node.name?.text)).map(node => node.getText(tree)).join("\n");
  const state = { wholeMenus: [] };
  const pushes = [];
  const context = {
    usePermissionStoreHook: () => state,
    useMultiTagsStoreHook: () => ({ handleTags: (...args) => pushes.push(args) })
  };
  runInNewContext(ts.transpileModule(functions, {}).outputText + "; this.topMenu = getTopMenu;", context);
  const dashboard = { path: "/dashboard", name: "Dashboard" };
  const first = { path: "/first" }, redirected = { path: "/chosen" };
  for (const [menus, expected] of [
    [[dashboard], dashboard],
    [[{ path: "/group", children: [dashboard] }], dashboard],
    [[{ path: "/group", children: [{ path: "/nested", children: [dashboard] }] }], dashboard],
    [[{ path: "/group", redirect: "/chosen", children: [first, redirected] }], redirected],
    [[{ path: "/group", redirect: "/removed", children: [first] }], first]
  ]) {
    state.wholeMenus = menus;
    assert.equal(context.topMenu(), expected);
    assert.equal(context.topMenu(true), expected);
  }
  state.wholeMenus = [];
  const count = pushes.length;
  assert.equal(context.topMenu(true), undefined);
  assert.equal(pushes.length, count);
});

test("首次访问没有界面缓存时标签栏默认显示，并尊重已有隐藏设置", () => {
  const source = readFileSync(new URL("../src/layout/hooks/useTag.ts", import.meta.url), "utf8");
  for (const saved of [null, undefined, {}, { hideTabs: false }, { hideTabs: true }]) {
    const module = {};
    const dependencies = {
      vue: { ...vue, getCurrentInstance: () => ({ refs: {} }), onMounted() {} },
      "vue-router": { useRoute: () => ({ meta: {}, query: {}, params: {} }), useRouter: () => ({}) },
      "@/config": { responsiveStorageNameSpace: () => "test-" },
      "@pureadmin/utils": { storageLocal: () => ({ getItem: () => saved }) },
      "@/plugins/i18n": { $t: value => value },
      "@/store/modules/settings": { useSettingStoreHook: () => ({}) },
      "@/store/modules/multiTags": { useMultiTagsStoreHook: () => ({ multiTags: [{ path: "/welcome" }, { path: "/workbench" }] }) }
    };
    runInNewContext(ts.transpileModule(source, {
      compilerOptions: { module: ts.ModuleKind.CommonJS }
    }).outputText, { exports: module, require: key => dependencies[key] || {} });
    const tags = module.useTags();
    assert.equal(tags.showTags.value, saved?.hideTabs ?? false);
    assert.equal(tags.tagsViews.length, 7);
    assert.equal(tags.multiTags.value.length, 2);
  }
});

// 用内存路由运行真实注册逻辑和导航守卫，只替换 Vite 的视图发现与外部接口。
function sessionRouter(fetchMenus) {
  const index = {}, utils = {};
  const component = { name: "TestPage" };
  const home = {
    name: "Home", path: "/", component, meta: { rank: 0 },
    children: [{ name: "PlatformWorkbench", path: "/workbench", component, meta: {} }]
  };
  let session = { userId: "first", sessionExpires: 1000 };
  const permissions = { flatteningRoutes: [], handleWholeMenus() {}, clearAllCachePage() {} };
  const user = {
    refreshCurrentUser: async () => {},
    clearSession: () => index.resetRouter()
  };
  const modules = {
    "./index": index, "./utils": utils, "./routeTag": routeTags,
    "./modules/remaining": { default: ["login", "access-denied", "server-error"].map(name =>
      ({ path: "/" + name, name, component, meta: {} })) },
    "./businessRoutePaths": { isBusinessRoutePath: path => path.startsWith("/system/") },
    "virtual:deployed-views": { default: { "/src/views/system/users/index.vue": () => Promise.resolve(component) } },
    "vue-router": { createRouter, createWebHashHistory: createMemoryHistory },
    "@/utils/tree": { buildHierarchyTree: value => value },
    "@/config": { getConfig: () => ({}) },
    "@/utils/progress": { default: { start() {}, done() {} } },
    "@/plugins/i18n": { transformI18n: text => text },
    "@/layout/types": { routerArrays: [] },
    "@/store/modules/permission": { usePermissionStoreHook: () => permissions },
    "@/store/modules/user": { useUserStoreHook: () => user },
    "@/store/modules/multiTags": { useMultiTagsStoreHook: () => ({ handleTags() {} }) },
    "@/utils/auth": { isLoginSessionActive: () => !!session, getToken: () => session },
    "@/api/routes": { getAsyncRoutes: fetchMenus },
    "@pureadmin/utils": { isUrl: () => false, isAllEmpty: v => v == null,
      cloneDeep: structuredClone, storageLocal: () => ({ getItem: () => ({ permissions: [] }) }) }
  };
  for (const [file, target] of [["utils", utils], ["index", index]]) {
    const source = readFileSync(new URL("../src/router/" + file + ".ts", import.meta.url), "utf8")
      .replaceAll("import.meta", "vite");
    const js = ts.transpileModule(source, {
      compilerOptions: { module: ts.ModuleKind.CommonJS, esModuleInterop: false, target: ts.ScriptTarget.ES2022 }
    }).outputText;
    runInNewContext(js, {
      exports: target, require: id => modules[id] ?? {}, document: {},
      vite: { env: {}, glob: () => ({ home: { default: home } }) }
    });
  }
  return { ...index, ...utils, login: value => { session = value; } };
}

const authorizedMenu = () => ({
  code: 0, data: exports.buildAsyncRoutes([menu("People", { path: "/system/people" })])
});

test("工作台等待授权菜单，首次导航命中布局下的业务页并保留待办参数", async () => {
  let release, calls = 0;
  const pending = new Promise(resolve => { release = resolve; });
  const { router, initRouter } = sessionRouter(() => { calls++; return pending; });
  const opening = router.push("/workbench");
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(calls, 1);
  assert.notEqual(router.currentRoute.value.path, "/workbench");
  const concurrent = initRouter();
  release(authorizedMenu());
  await Promise.all([opening, concurrent]);
  const home = router.currentRoute.value.matched[0];
  await router.push("/system/people?todo_id=17#edit");
  assert.equal(router.currentRoute.value.matched[0], home);
  assert.equal(router.currentRoute.value.name, "People");
  assert.equal(router.currentRoute.value.fullPath, "/system/people?todo_id=17#edit");
  assert.equal(calls, 1);
});

test("过期重新登录不会沿用上个账号的动态页面，未授权地址仍被拦截", async () => {
  let response = authorizedMenu();
  const { router, login } = sessionRouter(async () => response);
  await router.push("/system/people?tab=profile");
  assert.equal(router.currentRoute.value.name, "People");
  login(null);
  await router.push("/workbench");
  assert.equal(router.currentRoute.value.path, "/login");
  assert.equal(router.hasRoute("People"), false);
  response = { code: 0, data: [] };
  login({ userId: "second", sessionExpires: 2000 });
  await router.push("/workbench");
  await router.push("/system/people");
  assert.equal(router.currentRoute.value.path, "/access-denied");
});

test("过期前发出的菜单请求晚到不会恢复旧账号授权", async () => {
  let release;
  const pending = new Promise(resolve => { release = resolve; });
  const app = sessionRouter(() => pending);
  const loading = app.initRouter();
  await new Promise(resolve => setImmediate(resolve));
  app.resetRouter();
  app.login({ userId: "second", sessionExpires: 2000 });
  release(authorizedMenu());
  assert.equal(await loading, false);
  assert.equal(app.router.hasRoute("People"), false);
});

test("菜单暂时不可用时仍能进入工作台，首次打开业务页重新获取菜单", async () => {
  let calls = 0;
  const { router } = sessionRouter(async () => {
    if (++calls === 1) throw new Error("临时网络错误");
    return authorizedMenu();
  });
  await router.push("/workbench");
  assert.equal(router.currentRoute.value.name, "PlatformWorkbench");
  await router.push("/system/people?from=favorites");
  assert.equal(router.currentRoute.value.name, "People");
  assert.equal(router.currentRoute.value.query.from, "favorites");
  assert.equal(calls, 2);
});
