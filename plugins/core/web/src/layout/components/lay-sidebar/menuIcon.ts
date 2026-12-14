import { toRaw } from "vue";
import { menuIcons, sidebarIcons } from "virtual:sidebar-layouts";
import type { menuType } from "@/layout/types";

export function sidebarMenuIcon(
  item: menuType,
  level = item.pathList?.length ?? 1
) {
  const key = item.meta?.menuKey ?? item.name;
  const fallback = key && Object.hasOwn(menuIcons, key) ? menuIcons[key] : undefined;
  if (level > 2 && !fallback) return undefined;

  const icon = toRaw(item.meta?.sidebarIcon || item.meta?.icon || fallback);
  return typeof icon === "string" ? sidebarIcons[icon] ?? icon : icon;
}
