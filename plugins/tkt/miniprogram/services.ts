import type { RoleServiceOptions, RoleServiceItem } from "@/config/pluginServices";
export function getRoleServiceItems(options: RoleServiceOptions): RoleServiceItem[] {
  return options.permissions?.includes("tkt:access") ? [{ title: "通用工单", desc: "业务插件入口", icon: "用", tone: "blue", url: "/pages/tkt/index" }] : [];
}
