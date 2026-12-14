/** 学生档案表单的必填项；一次列出所有缺失字段。 */
export function missingRequiredFields(
  values: Record<string, any>,
  fields: Record<string, string>
): string[] {
  return Object.entries(fields)
    .filter(
      ([key]) =>
        values[key] == null ||
        (typeof values[key] === "string" && !values[key].trim())
    )
    .map(([, label]) => label);
}

export const exitRequiredFields = {
  date_of_leaving: "离校日期",
  leaving_type: "离校类型",
  reason_for_leaving: "离校原因"
};
export const archiveRequiredFields: Record<string, Record<string, string>> = {
  insurance: { insurance_year: "保险年度" },
  certificate: {
    title: "名称",
    category: "类别",
    issue_date: "获证日期",
    status: "状态"
  },
  honor: { title: "名称", awarded_date: "颁发日期" },
  post: {
    title: "职务名称",
    post_kind: "职位范围",
    org_name: "所属",
    valid_from: "开始日期"
  },
  skill: { title: "技能名称", level: "评定等级", assessment_date: "评定日期" },
  employment: {
    type: "类型",
    company: "单位",
    start_date: "开始日期",
    status: "状态"
  },
  employmentFollowup: {
    employment_id: "关联去向",
    follow_date: "回访日期",
    method: "回访方式",
    content: "回访内容"
  },
  followup: {
    follow_date: "回访日期",
    method: "回访方式",
    content: "回访内容"
  },
  physicalExam: { exam_date: "体检日期", conclusion: "体检结论" }
};
