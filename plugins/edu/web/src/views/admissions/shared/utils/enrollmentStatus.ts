/** 学籍状态。在校人数只统计「在籍」。 */
export const ENROLLMENT_STATUSES = [
  "在籍",
  "休学",
  "转学",
  "退学",
  "已毕业"
] as const;

export type EnrollmentStatus = (typeof ENROLLMENT_STATUSES)[number];

export const ENROLLED_STATUS: EnrollmentStatus = "在籍";

export const enrollmentStatusOptions = ENROLLMENT_STATUSES.map(value => ({
  label: value,
  value
}));

/** 审批状态仅展示当前值；休学后的复学不能通过基础编辑完成。 */
export function editableEnrollmentStatusOptions(current?: string) {
  const needsApproval = ["休学", "转学", "退学"].includes(current || "");
  return enrollmentStatusOptions
    .filter(option => ["在籍", "已毕业", current].includes(option.value))
    .map(option => ({
      ...option,
      disabled:
        !["在籍", "已毕业"].includes(option.value) ||
        (needsApproval && option.value === "在籍")
    }));
}

export function isEnrolledStudent(status?: string | null) {
  return (status || ENROLLED_STATUS) === ENROLLED_STATUS;
}

export function enrollmentStatusTagType(status?: string) {
  if (status === "在籍") return "success";
  if (status === "休学") return "warning";
  if (status === "转学" || status === "退学") return "danger";
  return "info";
}

export function enrollmentStatusFromLeavingType(
  leavingType?: string
): EnrollmentStatus {
  if (leavingType === "退学") return "退学";
  if (leavingType === "转学") return "转学";
  if (leavingType === "毕业" || leavingType === "结业") return "已毕业";
  return "已毕业";
}

export function enrollmentStatusFromChangeType(
  changeType?: string
): EnrollmentStatus | null {
  if (changeType === "休学" || changeType === "转学" || changeType === "退学") {
    return changeType;
  }
  return null;
}
