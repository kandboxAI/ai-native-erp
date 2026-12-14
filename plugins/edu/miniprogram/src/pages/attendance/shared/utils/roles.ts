import { appStore } from "@plugins/edu/miniprogram/src/pages/attendance/shared/context";
const has = (...keys: string[]) => keys.some(key => appStore.state.account?.permissions.includes(key));
export const isEmployeeRole = (_role = appStore.state.currentRole) => has("attendance:create", "repair_order:create", "education:list");
export const isHomeroomRole = (_role = appStore.state.currentRole) => Boolean(appStore.currentProfile.value.headTeacherClassCode);
export const isHomeroomTeacher = isHomeroomRole;
export const isYouthLeague = () => has("student:update");
export const isAdmissionsTeacher = () => has("admission:list");
export const isStudentAffairs = () => has("student:list", "student_leave:list");
export function compactQuery(data: Record<string, unknown> = {}) { return Object.fromEntries(Object.entries(data).filter(([,value]) => value !== undefined && value !== null && value !== "")); }
