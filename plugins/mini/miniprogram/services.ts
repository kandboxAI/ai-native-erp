import type { RoleServiceOptions, RoleServiceItem } from "@/config/pluginServices";
export function getRoleServiceItems(options: RoleServiceOptions): RoleServiceItem[] {
  return options.permissions?.includes("mini:access") ? [{ title: "经营", desc: "业务插件入口", icon: "用", tone: "blue", url: "/pages/mini/index" }] : [];
}
