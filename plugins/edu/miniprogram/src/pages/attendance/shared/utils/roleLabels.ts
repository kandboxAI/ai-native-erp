/** 后台 roles.code → 展示名，与 seed_roles_permissions 一致。 */
export const backendRoleLabels: Record<string, string> = {
  admin: "管理员",
  teacher: "任课老师",
  homeroom_teacher: "班主任",
  parent: "家长",
  family_member: "家长",
  student: "学生",
  principal: "校长",
  academic_office: "教务处",
  student_affairs: "学生科",
  group_admin: "集团管理",
  logistics: "后勤",
  finance: "财务",
  youth_league: "团委",
  office: "办公室",
  admissions_teacher: "招生老师"
};

const DISPLAY_PRIORITY = [
  "homeroom_teacher",
  "principal",
  "student_affairs",
  "academic_office",
  "logistics",
  "finance",
  "office",
  "youth_league",
  "group_admin",
  "admissions_teacher",
  "admin",
  "teacher",
  "parent",
  "family_member",
  "student"
];

export function displayRoleName(
  roles: string[] | undefined,
  fallback = "校园用户"
) {
  if (!roles?.length) return fallback;
  for (const code of DISPLAY_PRIORITY) {
    if (roles.includes(code) && backendRoleLabels[code]) {
      return backendRoleLabels[code] || fallback;
    }
  }
  const first = roles.find(code => backendRoleLabels[code]);
  return (first && backendRoleLabels[first]) || fallback;
}

export function hasBackendRole(roles: string[] | undefined, code: string) {
  return (roles || []).includes(code);
}
