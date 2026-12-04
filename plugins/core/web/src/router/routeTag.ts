import type {
  RouteLocationNormalized,
  RouteRecordNormalized,
} from "vue-router";
import { isEqual } from "@pureadmin/utils";

export type TagAddress = {
  path?: string;
  query?: object;
  params?: object;
  meta?: Pick<RouteLocationNormalized["meta"], "dynamicLevel" | "fixedTag">;
};

export function usesSingleRouteTag(meta: TagAddress["meta"]) {
  return meta?.dynamicLevel === 1 || meta?.fixedTag === true;
}

/** 用当前路由的声明判断新地址是否继续使用已有标签。 */
export function matchesRouteTag(existing: TagAddress, target: TagAddress) {
  return (
    existing.path === target.path &&
    (usesSingleRouteTag(target.meta) ||
      (isEqual(existing.query ?? {}, target.query ?? {}) &&
        isEqual(existing.params ?? {}, target.params ?? {})))
  );
}

export function restoreRouteTags<T extends TagAddress>(
  fixed: T[],
  cached: T[],
  resolve: (tag: T) => T | undefined,
) {
  const restored = fixed.filter(
    (tag, index) => fixed.findIndex((item) => item.path === tag.path) === index,
  );
  const fixedPaths = new Set(restored.map((tag) => tag.path));
  for (const saved of cached) {
    const tag = saved?.path && resolve(saved);
    if (!tag || fixedPaths.has(tag.path)) continue;
    const index = restored.findIndex((existing) =>
      matchesRouteTag(existing, tag),
    );
    if (index === -1) restored.push(tag);
    else restored[index] = tag;
  }
  return restored;
}

/** 标签对应已授权的可见菜单；合并入口的内部页面共用入口标签。 */
export function resolveRouteTag(
  route: RouteLocationNormalized,
  routes: RouteRecordNormalized[],
) {
  if (!route.name || route.meta.hiddenTag) return;
  // 已拆为独立可见菜单的页面使用自己的名称；历史归属元数据仅用于隐藏详情页。
  const owner = routes.find(
    (item) =>
      route.meta.showLink === false &&
      item.meta.showLink !== false &&
      !item.meta.hiddenTag &&
      ((typeof route.meta.embeddedIn === "string" &&
        item.name === route.meta.embeddedIn) ||
        (typeof route.meta.activePath === "string" &&
          item.path === route.meta.activePath)),
  );
  const target = owner ?? route;
  if (
    target.meta.showLink === false ||
    target.meta.menuDirectory ||
    !target.meta.title
  )
    return;
  // 待办填写参数只用于打开表单，共用业务菜单标签。
  const todoEntry =
    typeof route.query.todo_id === "string" && route.query.open_create === "1";
  const matched = route.matched.at(-1);
  const canonical = matched?.aliasOf ?? matched;
  const path =
    !owner &&
    usesSingleRouteTag(target.meta) &&
    canonical &&
    !canonical.path.includes(":")
      ? canonical.path
      : target.path;
  return {
    path,
    name: target.name,
    meta: target.meta,
    // 合并入口、页内查询视图不携带内部参数，避免生成重复的菜单标签。
    ...(owner
      ? {}
      : {
          query: todoEntry || (target.meta.reuseOnQueryChange && target.meta.dynamicLevel !== 1)
            ? {}
            : route.query,
          params: route.params,
        }),
  };
}
