export type RelatedConfiguration = {
  entity: string;
  label: string;
  parentField: string;
  rowField: string;
  permission: string;
};

export const relatedConfigurations: Record<string, RelatedConfiguration[]> = {
  academicYear: [
    {
      entity: "term",
      label: "学期配置",
      parentField: "academic_year_id",
      rowField: "id",
      permission: "education:list",
    },
  ],
  teacher: [
    {
      entity: "teacherCourse",
      label: "课程能力",
      parentField: "teacher_id",
      rowField: "id",
      permission: "education:list",
    },
  ],
  class: [
    {
      entity: "classMajor",
      label: "班级专业",
      parentField: "class_id",
      rowField: "id",
      permission: "education:list",
    },
    {
      entity: "studentMajor",
      label: "班内学生专业",
      parentField: "class_id",
      rowField: "id",
      permission: "student:list",
    },
  ],
  teacherScheduleProfile: [
    {
      entity: "teacherUnavailable",
      label: "不可排时间",
      parentField: "teacher_id",
      rowField: "teacher_id",
      permission: "education:list",
    },
  ],
};
