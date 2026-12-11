import {
  isNavigationFailure,
  NavigationFailureType,
  type Router,
} from "vue-router";

/** Run an internal navigation through the ERP router and its guards. */
export async function navigateErpPage(
  router: Router,
  command: Record<string, unknown>,
): Promise<{ ok: boolean; actualPath: string; error?: string }> {
  const result = (error?: string) => ({
    ok: error === undefined,
    actualPath: router.currentRoute.value.fullPath,
    ...(error ? { error } : {}),
  });
  const isInternalPath = (path: string) =>
    path.startsWith("/") &&
    !path.startsWith("//") &&
    !/[\\?#\u0000-\u001f\u007f]/u.test(path);
  const { path } = command;
  try {
    if (
      typeof path !== "string" ||
      path.length > 2048 ||
      !isInternalPath(path) ||
      !isInternalPath(decodeURIComponent(path)) ||
      command.query === null ||
      typeof command.query !== "object" ||
      Array.isArray(command.query)
    ) {
      return result("ERP 页面路径无效");
    }
    const query: Record<string, string | number | null> = Object.create(null);
    for (const [key, value] of Object.entries(command.query)) {
      if (
        key.length > 64 ||
        key === "__proto__" ||
        (value !== null &&
          typeof value !== "string" &&
          typeof value !== "number" &&
          typeof value !== "boolean")
      ) {
        return result("ERP 页面查询参数无效");
      }
      query[key] = typeof value === "boolean" ? String(value) : value;
    }
    const location = { path, query };
    const target = router.resolve(location);
    if (!target.matched.length || target.name === "PageNotFound") {
      return result("页面不存在或当前账号无权访问，请核对 ERP 授权菜单");
    }
    const failure = await (command.replace === true
      ? router.replace(location)
      : router.push(location));
    const { name, path: actual } = router.currentRoute.value;
    if (
      (isNavigationFailure(failure) &&
        !isNavigationFailure(failure, NavigationFailureType.duplicated)) ||
      name === "PageNotFound" ||
      actual === "/login" ||
      actual === "/access-denied" ||
      actual === "/server-error" ||
      actual.startsWith("/error/")
    ) {
      return result(`ERP 路由守卫阻止了跳转：${actual}`);
    }
    return result();
  } catch (error) {
    return result(error instanceof Error ? error.message : String(error));
  }
}

/** Handle only Electron main's validated ERP route commands. */
export function installDesktopNavigation(router: Router): () => void {
  if (!window.erpDesktop) return () => undefined;
  return window.erpDesktop.onNavigate((command) => {
    if (command === null || typeof command !== "object") return;
    const row = command as Record<string, unknown>;
    const { requestId } = row;
    if (typeof requestId !== "string" || typeof row.path !== "string") return;
    void navigateErpPage(router, row)
      .then((result) =>
        window.erpDesktop?.acknowledgeNavigation({ requestId, ...result }),
      )
      .catch(() => undefined);
  });
}
