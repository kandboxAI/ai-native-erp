import type { EducationPageCapabilities } from "@plugins/edu/web/src/api/education";

/** 状态仅决定页面展示；查询、保存与导入仍由后端逐次鉴权。 */
export function resolveEducationPage(
  requestedEntity: string,
  capabilities?: EducationPageCapabilities
) {
  const entity = capabilities?.aliases[requestedEntity] || requestedEntity;
  const capability = capabilities?.entities[entity];
  const status_code = !capabilities
    ? "loading"
    : capability?.status_code || "unavailable";
  const actions = capability?.actions || [];
  return {
    entity,
    status_code,
    is_preview: status_code === "unbound",
    can_list: status_code === "ready" && actions.includes("list"),
    actions,
    permission_prefix: capability?.permission_prefix || "",
    can_import: status_code === "ready" && capability?.can_import === true,
    message: capability?.message || "该页面尚未完成接口配置，请联系管理员。"
  };
}
