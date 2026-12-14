import type { RouteRecordRaw } from "vue-router";

type SidebarItem = string | {
  title: string;
  menu?: string;
  icon?: string;
  showParent?: boolean;
  children: SidebarItem[];
  trailing?: string[];
};

export type SidebarLayout = { anchors: string[]; items: SidebarItem[] };

export const defaultSidebarItems: SidebarItem[] = [
  {
    title: "我的事务",
    icon: "ri:dashboard-line",
    showParent: true,
    children: ["WorkflowApprovals", "WorkflowCopies", "KnowledgeAuthorization"]
  },
  {
    title: "系统管理",
    menu: "SystemManagement",
    icon: "ri:settings-3-line",
    showParent: true,
    children: [
      {
        title: "用户与授权",
        icon: "ri:user-settings-line",
        showParent: true,
        children: [
          "SystemUser", "SystemDept", "SystemPosition", "SystemRole",
          "PermissionManagement"
        ]
      },
      {
        title: "平台配置",
        icon: "ri:apps-2-line",
        showParent: true,
        children: [
          "SystemMenu", "MiniappMenuManagement", "PluginManagement",
          "DictionaryTypes", "DictionaryItems", "KnowledgeConnections"
        ]
      },
      {
        title: "流程与通知",
        icon: "ri:flow-chart",
        children: [
          "WorkflowDefinition", "NoticeAnnouncement", "NotificationScenes",
          "NotificationHistory", "NotificationReceipts"
        ]
      },
      {
        title: "监控与审计",
        icon: "ri:file-search-line",
        children: [
          "OnlineUser", "LoginLog", "OperationLog", "SystemLog",
          "SensitiveDataAudit", "NotificationDeliveryLogs", "NotificationEventLogs"
        ]
      }
    ]
  }
];

/** 仅重排已授权且可见的导航树，页面注册和访问权限由原路由处理。 */
export function applySidebarLayout(
  routes: RouteRecordRaw[],
  layouts: SidebarLayout[]
): RouteRecordRaw[] {
  const byName = new Map<string, RouteRecordRaw>();
  function index(nodes: RouteRecordRaw[]) {
    for (const node of nodes) {
      if (typeof node.name === "string") byName.set(node.name, node);
      if (node.children) index(node.children);
    }
  }
  index(routes);
  function hasAuthorizedEntry(items: SidebarItem[]): boolean {
    return items.some(item => typeof item === "string"
      ? byName.has(item)
      : hasAuthorizedEntry(item.children) || hasAuthorizedEntry(item.trailing ?? []));
  }
  // 受限账号可能没有顶层锚点，仍按已授权的具体入口应用分组。
  const layout = layouts.find(item => item.anchors.some(key => byName.has(key)))
    ?? layouts.find(item => hasAuthorizedEntry(item.items));
  const items = layout?.items ?? defaultSidebarItems;
  if (!layout && !hasAuthorizedEntry(items)) return routes;

  const placed = new Set<RouteRecordRaw>();
  function plan(items: SidebarItem[]) {
    for (const item of items) {
      const key = typeof item === "string" ? item : item.menu;
      const original = key ? byName.get(key) : undefined;
      if (original && (typeof item === "string" || original.children?.length))
        placed.add(original);
      if (typeof item !== "string") {
        plan(item.children);
        plan(item.trailing ?? []);
      }
    }
  }
  plan(items);
  const movedPagePaths = new Set(
    [...placed].filter(node => !node.children?.length && !node.meta?.menuDirectory)
      .map(node => node.path)
  );

  function remaining(nodes: RouteRecordRaw[]): RouteRecordRaw[] {
    return nodes.flatMap(node => placed.has(node) ? [] : copy(node));
  }

  function copy(node: RouteRecordRaw): RouteRecordRaw[] {
    const children = node.children ? remaining(node.children) : [];
    if (children.length) return [{ ...node, children }];
    // 旧租户可能仍把已拆分的目录登记为普通页面，且保留默认跳转。
    const duplicatesMovedPage = !placed.has(node) &&
      typeof node.redirect === "string" && node.redirect !== node.path &&
      movedPagePaths.has(node.redirect);
    if (node.meta?.menuDirectory || duplicatesMovedPage) return [];
    if (!node.children) return [{ ...node }];
    if (!node.component && !node.meta?.frameSrc)
      return [];
    const { children: _children, ...leaf } = node;
    return [leaf as RouteRecordRaw];
  }

  function render(items: SidebarItem[], prefix: string): RouteRecordRaw[] {
    return items.flatMap((item, position) => {
      if (typeof item === "string") {
        const node = byName.get(item);
        return node ? copy(node) : [];
      }
      const slot = `${prefix}/${position}`;
      const original = item.menu ? byName.get(item.menu) : undefined;
      const children = render(item.children, slot);
      if (original?.children) children.push(...remaining(original.children));
      children.push(...render(item.trailing ?? [], slot));
      if (!children.length) return [];
      const sidebarIcon = original?.meta?.sidebarIcon;
      return [{
        path: original?.children ? original.path : slot,
        meta: {
          title: original?.meta?.title ?? item.title,
          menuKey: original && placed.has(original) ? original.meta?.menuKey : undefined,
          icon: typeof sidebarIcon === "string" ? sidebarIcon : original?.meta?.icon ?? item.icon,
          showParent: item.showParent
        },
        children
      }];
    });
  }

  return [...render(items, "/_sidebar"), ...remaining(routes)];
}

export function firstSidebarPath(route: RouteRecordRaw): string {
  const firstChild = route.children?.[0];
  return firstChild ? firstSidebarPath(firstChild) : route.path;
}
