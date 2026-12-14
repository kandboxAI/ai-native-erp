/** 学生基础档案页面与真实后端字段之间的适配。name 仅作为记录 ID 使用。 */
export const studentFoundationEntities = new Set([
  "student",
  "guardian",
  "studentGuardian",
  "physicalExam",
  "studentInsurance",
  "studentCertificate",
  "studentHonor",
  "studentPost",
  "studentSkill",
  "studentEmployment",
  "studentEmploymentFollowup",
  "studentFollowup"
]);
const statuses: Record<string, string> = {
  enrolled: "在籍",
  suspended: "休学",
  transferred_out: "转学",
  withdrawn: "退学",
  graduated: "已毕业"
};
const relations: Record<string, string> = {
  father: "父亲",
  mother: "母亲",
  grandfather: "祖父",
  grandmother: "祖母",
  other: "其他"
};
const codeOf = (mapping: Record<string, string>, value: string) =>
  Object.entries(mapping).find(([, label]) => label === value)?.[0] || value;

export function foundationRow(entity: string, row: Record<string, any>) {
  const result: Record<string, any> = { ...row, name: row.id };
  if (entity === "student")
    Object.assign(result, {
      student_name: row.full_name,
      gender:
        row.gender_code === "male"
          ? "男"
          : row.gender_code === "female"
            ? "女"
            : "",
      date_of_birth: row.birth_date,
      joining_date: row.admission_date,
      student_mobile_number: row.mobile,
      address_line_1: row.address,
      student_group: row.class_id,
      student_group_name: row.class_name,
      enrollment_status:
        statuses[row.registration_status_code || row.status_code] ||
        row.status_code,
      admissions_teacher: row.admissions_teacher_id,
      is_work_study: row.is_work_study ? "是" : "否",
      enabled: row.is_active ? "是" : "否",
      has_portrait: false,
      insurance_student: row.insurance_student ? "是" : "否",
      insurance_family: row.insurance_family ? "是" : "否",
      insurance_campus: row.insurance_campus ? "是" : "否"
    });
  if (entity === "guardian" || entity === "studentGuardian")
    Object.assign(result, {
      guardian_name: row.full_name,
      guardian: row.guardian_id || row.id,
      relation: relations[row.relation_code] || row.relation_code
    });
  if (studentFoundationEntities.has(entity) && row.student_id)
    result.student = row.student_id;
  return result;
}

export function foundationPayload(
  payload: Record<string, any>,
  action: "list" | "save" | "delete"
) {
  const entity = payload.entity;
  const result = { ...payload };
  if (action !== "list") result.id = payload.id || payload.name || undefined;
  if (entity === "student") {
    const aliases: Record<string, string> = {
      student_name: "full_name",
      date_of_birth: "birth_date",
      joining_date: "admission_date",
      student_mobile_number: "mobile",
      address_line_1: "address",
      student_group: "class_id",
      admissions_teacher: "admissions_teacher_id"
    };
    for (const [from, to] of Object.entries(aliases))
      if (from in payload) result[to] = payload[from] || null;
    if ("major_id" in payload) result.major_id = payload.major_id || null;
    if ("gender" in payload)
      result.gender_code =
        payload.gender === "男"
          ? "male"
          : payload.gender === "女"
            ? "female"
            : null;
    if ("enrollment_status" in payload) {
      const status = codeOf(statuses, payload.enrollment_status);
      result.registration_status_code = status;
      result.status_code = ["transferred_out", "withdrawn"].includes(status)
        ? "left"
        : status;
    }
    if ("enabled" in payload) result.is_active = payload.enabled === "是";
    if (
      "is_work_study" in payload &&
      payload.is_work_study !== "" &&
      payload.is_work_study != null
    )
      result.is_work_study =
        payload.is_work_study === "是" || payload.is_work_study === true;
    for (const key of [
      "insurance_student",
      "insurance_family",
      "insurance_campus"
    ])
      if (key in payload) result[key] = payload[key] === "是";
    if (action === "list") {
      if (payload.student_name) result.keyword = payload.student_name;
      result.registration_status_code = codeOf(
        statuses,
        payload.enrollment_status || ""
      );
      delete result.status_code;
    }
  }
  if (entity === "guardian" && "guardian_name" in payload) {
    result.full_name = payload.guardian_name;
    if (action === "list") result.keyword = payload.guardian_name;
  }
  if (entity === "studentGuardian") {
    if ("guardian" in payload) result.guardian_id = payload.guardian;
    if ("relation" in payload)
      result.relation_code = codeOf(relations, payload.relation);
    result.valid_from =
      payload.valid_from ||
      [
        new Date().getFullYear(),
        String(new Date().getMonth() + 1).padStart(2, "0"),
        String(new Date().getDate()).padStart(2, "0")
      ].join("-");
  }
  if (
    [
      "physicalExam",
      "studentInsurance",
      "studentCertificate",
      "studentHonor",
      "studentPost",
      "studentSkill",
      "studentEmployment",
      "studentEmploymentFollowup",
      "studentFollowup"
    ].includes(entity)
  )
    result.student_id = payload.student_id || payload.student;
  return result;
}

export function foundationOptions(options: Record<string, any[]>) {
  return {
    ...options,
    studentGroup: options.class || [],
    admissionsTeacher: options.admissionsTeacher || []
  };
}
