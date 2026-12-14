/** 教育插件状态；身份与关联来自后端，认证和通知复用底座。 */
import { computed, reactive, ref } from "vue";
import { appStore as coreStore, bootstrapStore as bootstrapCore } from "@/store/app";
import { workbenchStore } from "@/store/workbench";
import { requestApi } from "@/api/client";
import type { RoleKey, RoleProfile, Student } from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";
type Context = {
 students: Array<{ student_id: string; student_no: string; full_name: string; class_no: string | null; class_name: string | null; is_self: boolean }>;
 teacher: { teacher_id: string; teacher_no: string } | null;
 homeroom_classes: Array<{ class_id: string; class_no: string; class_name: string }>;
};
const empty = (): Context => ({ students: [], teacher: null, homeroom_classes: [] });
const context = ref<Context>(empty());
let pending: Promise<void> | undefined;
let listening = false;
let readyAccount: object | null = null;
export async function refreshEducationContext() {
 const account = coreStore.state.account;
 if (!account) { context.value = empty(); readyAccount = null; return; }
 if (readyAccount === account) return;
 if (pending) return pending;
 const task = requestApi<Context>({ path: "/api/education/mobile/context" }).then(data => {
   if (account === coreStore.state.account) { context.value = data; readyAccount = account; }
 });
 pending = task;
 try { await task; } catch (error) { if (account === coreStore.state.account) context.value = empty(); throw error; }
 finally { if (pending === task) pending = undefined; }
}
const first = computed(() => context.value.students.find(row => row.is_self) ?? context.value.students[0]);
const role = computed<RoleKey>(() => context.value.teacher ? "teacher" : first.value?.is_self ? "student" : context.value.students.length ? "parent" : "staff");
const currentStudent = computed<Student>(() => ({ id: first.value?.student_no ?? "", name: first.value?.full_name ?? "", className: first.value?.class_name ?? "", dorm: "", avatarColor: "#2563eb" }));
const currentProfile = computed<RoleProfile>(() => ({ ...coreStore.currentProfile.value, role: role.value,
 classCode: first.value?.class_no ?? "", className: first.value?.class_name ?? "",
 teacherCode: context.value.teacher?.teacher_no ?? "", headTeacherClassCode: context.value.homeroom_classes[0]?.class_no ?? "" }));
const state = reactive({ loggedIn: computed(() => coreStore.state.loggedIn),
 account: computed(() => coreStore.state.account ? { ...coreStore.state.account, classCode: first.value?.class_no ?? "", studentId: first.value?.student_no ?? "" } : null),
 currentRole: role, currentDepartment: computed(() => coreStore.state.currentDepartment) });
export function bootstrapStore() {
 bootstrapCore();
 if (!listening) { listening = true; uni.$on("miniapp-session-changed", () => { context.value = empty(); readyAccount = null; pending = undefined; }); }
 refreshEducationContext().catch(() => undefined);
}
export const appStore = { state, currentProfile, currentStudent,
 profiles: reactive({ student: currentProfile }),

 unreadCount: workbenchStore.unreadCount,
 syncUnreadBadge: () => workbenchStore.syncUnreadBadge()
};
