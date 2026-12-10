import type { RoleServiceItem } from "@/config/pluginServices";

// 知识库首版只提供管理端页面；小程序沿统一插件协议返回空入口。
export function getRoleServiceItems(): RoleServiceItem[] {
  return [];
}
