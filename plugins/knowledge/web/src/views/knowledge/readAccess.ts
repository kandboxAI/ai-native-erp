import type { DocumentReadAccess } from "@plugins/knowledge/web/src/api/knowledge";

const grantSourceLabel = { base: "继承知识库", document: "直接授权", creator: "创建人默认权限" };

/** 展示许可对象及来源，不将其等同于用户最终的数据访问范围。 */
export function describeReadAccess(access?: DocumentReadAccess | null): string {
  if (!access) return "读取范围尚未加载";
  if (!access.has_read_grants) return "未配置有效读取对象";
  return access.subjects
    .map(
      (subject) =>
        `${subject.subject_type === "user" ? "用户" : subject.subject_type === "department" ? "部门" : subject.subject_type === "position" ? "岗位" : "角色"}：${subject.subject_name}（${grantSourceLabel[subject.grant_source]}）`,
    )
    .join("；");
}
