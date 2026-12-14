import { requestApi } from "@/api/client";
import type {
  PublishedTimetable,
  TimetableView,
  TimetableEntry,
  ScheduleChangeItem,
  ScheduleChangeEntry,
  ScheduleChangeAudit,
  ScheduleChangeOptions,
  SatisfactionSurveyListItem,
  SatisfactionSurveyDetail,
  SatisfactionRating,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";

export * from "@/api/index";

type RawTimetablePlan = {
  id: string;
  term_name?: string | null;
  plan_name: string;
  version_no: number;
  published_at?: string | null;
};

type RawTimetableSlot = {
  id: string;
  slot_name: string;
  sort_no: number;
  start_time?: string | null;
  end_time?: string | null;
  is_schedulable: boolean;
  fixed_activity: boolean;
  fixed_activity_name?: string | null;
};

type RawTimetableEntry = {
  id: string;
  occurrence_key?: string;
  class_id: string;
  class_name?: string | null;
  course_name?: string | null;
  weekday: number;
  start_slot_id: string;
  occupied_slot_ids?: string[] | null;
  consecutive_periods: number;
  room_name?: string | null;
  lead_teacher_name?: string | null;
  assistant_teacher_name?: string | null;
  delivery_mode_code?: string | null;
  joint_group_no?: string | null;
  remark?: string | null;
};

type RawPublishedTimetable = {
  available: boolean;
  plan: RawTimetablePlan | null;
  view: TimetableView;
  resource: { value: string; label: string; code?: string | null } | null;
  time_slots?: RawTimetableSlot[] | null;
  entries?: RawTimetableEntry[] | null;
};

function toPublishedTimetable(data: RawPublishedTimetable): PublishedTimetable {
  return {
    available: Boolean(data.available),
    plan: data.plan
      ? {
          id: data.plan.id,
          termName: data.plan.term_name || undefined,
          planName: data.plan.plan_name,
          versionNo: data.plan.version_no,
          publishedAt: data.plan.published_at || undefined,
        }
      : null,
    view: data.view,
    resource: data.resource
      ? {
          value: data.resource.value,
          label: data.resource.label,
          code: data.resource.code || undefined,
        }
      : null,
    timeSlots: (data.time_slots || []).map((row) => ({
      id: row.id,
      name: row.slot_name,
      sortNo: row.sort_no,
      startTime: row.start_time || undefined,
      endTime: row.end_time || undefined,
      schedulable: Boolean(row.is_schedulable),
      fixedActivity: Boolean(row.fixed_activity),
      fixedActivityName: row.fixed_activity_name || undefined,
    })),
    entries: (data.entries || []).map((row) => ({
      id: row.id,
      occurrenceKey: row.occurrence_key,
      classId: row.class_id,
      className: row.class_name || "",
      courseName: row.course_name || "",
      weekday: row.weekday,
      startSlotId: row.start_slot_id,
      occupiedSlotIds: row.occupied_slot_ids || [],
      consecutivePeriods: row.consecutive_periods,
      roomName: row.room_name || "",
      leadInstructorName: row.lead_teacher_name || "",
      assistantInstructorName: row.assistant_teacher_name || undefined,
      deliveryMode: (row.delivery_mode_code ||
        "offline") as TimetableEntry["deliveryMode"],
      jointGroupCode: row.joint_group_no || undefined,
      remark: row.remark || undefined,
    })),
    dataSource: "server",
  };
}

type RawScheduleChangeEntry = {
  id: string;
  class_id?: string | null;
  class_no?: string | null;
  class_name?: string | null;
  course_id?: string | null;
  course_name?: string | null;
  weekday: number;
  slot_id: string;
  slot_name?: string | null;
  consecutive_periods?: number | null;
  room_name?: string | null;
  lead_teacher_id?: string | null;
  lead_teacher_name?: string | null;
  assistant_teacher_id?: string | null;
  assistant_teacher_name?: string | null;
  delivery_mode_code?: string | null;
  joint_group_no?: string | null;
};

type RawScheduleChangeAudit = {
  id: string;
  event: string;
  event_label?: string | null;
  actor_teacher_id?: string | null;
  from_status?: string | null;
  to_status?: string | null;
  to_status_label?: string | null;
  note?: string | null;
  created_at?: string | null;
};

type RawScheduleChangeItem = {
  is_applicant?: boolean;
  can_confirm?: boolean;
  can_withdraw?: boolean;
  id: string;
  change_no: string;
  change_type_code: string;
  change_type_label: string;
  status_code: string;
  status_label: string;
  applicant_teacher_id: string;
  applicant_teacher_name?: string | null;
  applicant_teacher_no?: string | null;
  applicant_role?: string | null;
  counterpart_teacher_id?: string | null;
  counterpart_teacher_name?: string | null;
  counterpart_teacher_no?: string | null;
  original_date: string;
  target_date?: string | null;
  original_entry?: RawScheduleChangeEntry | null;
  target_entry?: RawScheduleChangeEntry | null;
  affected_classes?: Array<{
    id: string;
    class_no?: string | null;
    class_name?: string | null;
  }> | null;
  reason?: string | null;
  counterpart_note?: string | null;
  review_note?: string | null;
  submitted_at?: string | null;
  audits?: RawScheduleChangeAudit[] | null;
};

function toScheduleChangeEntry(
  row: RawScheduleChangeEntry | null | undefined,
): ScheduleChangeEntry {
  if (!row) {
    return {
      id: "",
      classId: "",
      className: "",
      courseId: "",
      courseName: "",
      weekday: 0,
      slotId: "",
      slotName: "",
      consecutivePeriods: 1,
      roomName: "",
      leadInstructorId: "",
      leadInstructorName: "",
      deliveryMode: "offline",
    };
  }
  return {
    id: row.id,
    classId: row.class_id || "",
    classCode: row.class_no || undefined,
    className: row.class_name || "",
    courseId: row.course_id || "",
    courseName: row.course_name || "",
    weekday: row.weekday,
    slotId: row.slot_id,
    slotName: row.slot_name || "",
    consecutivePeriods: row.consecutive_periods || 1,
    roomName: row.room_name || "",
    leadInstructorId: row.lead_teacher_id || "",
    leadInstructorName: row.lead_teacher_name || "",
    assistantInstructorId: row.assistant_teacher_id || undefined,
    assistantInstructorName: row.assistant_teacher_name || undefined,
    deliveryMode: row.delivery_mode_code || "offline",
    jointGroupCode: row.joint_group_no || undefined,
  };
}

function toScheduleChangeAudit(
  row: RawScheduleChangeAudit,
): ScheduleChangeAudit {
  return {
    id: row.id,
    action: row.event,
    actionLabel: row.event_label || row.event,
    actorType: row.actor_teacher_id ? "teacher" : "system",
    fromStatus: row.from_status || undefined,
    toStatus: row.to_status || "",
    toStatusLabel: row.to_status_label || row.to_status || "",
    note: row.note || undefined,
    createdAt: row.created_at || undefined,
  };
}

function toScheduleChangeItem(row: RawScheduleChangeItem): ScheduleChangeItem {
  return {
    id: row.id,
    requestNo: row.change_no,
    isApplicant: row.is_applicant === true,
    canConfirm: row.can_confirm === true,
    canWithdraw: row.can_withdraw === true,
    changeType: row.change_type_code as ScheduleChangeItem["changeType"],
    changeTypeLabel: row.change_type_label,
    status: row.status_code as ScheduleChangeItem["status"],
    statusLabel: row.status_label,
    applicantInstructorId: row.applicant_teacher_id,
    applicantInstructorName: row.applicant_teacher_name || "",
    applicantInstructorCode: row.applicant_teacher_no || "",
    applicantRole: row.applicant_role === "assistant" ? "assistant" : "lead",
    counterpartInstructorId: row.counterpart_teacher_id || undefined,
    counterpartInstructorName: row.counterpart_teacher_name || undefined,
    counterpartInstructorCode: row.counterpart_teacher_no || undefined,
    originalDate: row.original_date,
    targetDate: row.target_date || undefined,
    originalEntry: toScheduleChangeEntry(row.original_entry),
    targetEntry: row.target_entry
      ? toScheduleChangeEntry(row.target_entry)
      : undefined,
    affectedClasses: (row.affected_classes || []).map((item) => ({
      id: item.id,
      code: item.class_no || undefined,
      name: item.class_name || "",
    })),
    reason: row.reason || "",
    counterpartNote: row.counterpart_note || undefined,
    reviewNote: row.review_note || undefined,
    submittedAt: row.submitted_at || undefined,
    audits: (row.audits || []).map(toScheduleChangeAudit),
  };
}

export const getPublishedTimetableForMobile = async (query: {
  view: TimetableView;
  resourceCode: string;
  organizationCode?: string;
}) => {
  const data = await requestApi<RawPublishedTimetable>({
    path: "/api/education/timetable/published/mobile",
    data: {
      view: query.view,
      resource_no: query.resourceCode || undefined,
      org_no: query.organizationCode || undefined,
    },
  });
  return toPublishedTimetable(data);
};
/** 按真实日期读取正式版本及已批准变更，不在客户端叠加周模板。 */
export const getDailyTimetableForMobile = async (query: {
  view: TimetableView;
  resourceCode: string;
  date: string;
}): Promise<PublishedTimetable> => {
  const data = await requestApi<
    RawPublishedTimetable & {
      date: string;
      calendar_note?: string;
      teacher?: { teacher_id: string };
      lessons?: Array<
        RawTimetableEntry & {
          occurrence_code?: string;
          is_fixed_duty?: boolean;
          lead_teacher_id?: string;
          assistant_teacher_id?: string;
          change?: { reason?: string; target_date?: string };
        }
      >;
    }
  >({
    path: "/api/education/timetable/published/mobile/daily",
    data: {
      view: query.view,
      resource_no: query.resourceCode || undefined,
      date: query.date,
    },
  });
  const lessons = data.lessons || [];
  const result = toPublishedTimetable({
    ...data,
    view: query.view,
    entries: lessons,
  });
  result.date = data.date;
  result.calendarNote = data.calendar_note || undefined;
  result.entries = result.entries.map((entry, index) => {
    const row = lessons[index]!;
    const code = row.occurrence_code || "regular";
    const teacherId = data.teacher?.teacher_id;
    const isTeaching =
      !["cancelled", "moved_out", "self_study"].includes(code) &&
      (!teacherId ||
        [row.lead_teacher_id, row.assistant_teacher_id].includes(teacherId));
    let label =
      (
        {
          substituted: "代课",
          moved_in: "调入",
          moved_out: "已调出",
          self_study: "已改为自习",
          cancelled: "已停课",
          extra: "补课",
        } as Record<string, string>
      )[code] || "";
    if (teacherId && code === "substituted" && !isTeaching)
      label = "已由其他教师代课";
    if (teacherId && !isTeaching) label += "，无需本人授课";
    if (row.is_fixed_duty) label = "班主任早读值班（不计授课课时）";
    return {
      ...entry,
      occurrenceCode: code,
      isTeaching,
      changeLabel: label,
      remark: [
        row.change?.reason,
        row.change?.target_date ? `目标日期：${row.change.target_date}` : "",
        entry.remark,
      ]
        .filter(Boolean)
        .join("；"),
    };
  });
  return result;
};

export const getMobileScheduleChangeOptions = (
  _teacherCode: string,
  on_date?: string,
) =>
  requestApi<{
    term: { id: string; term_name: string; start_date: string; end_date: string };
    plan: { id: string; plan_name: string };
    current_teacher_id: string;
    entries: RawScheduleChangeEntry[];
    applicant_entries: RawScheduleChangeEntry[];
    cover_teachers_by_course: Record<string, string[]>;
    teachers: ScheduleChangeOptions["teachers"];
  }>({
    path: "/api/education/schedule-changes/mobile/options",
    data: on_date ? { on_date } : undefined,
  }).then((raw): ScheduleChangeOptions => ({
    term: { id: raw.term.id, name: raw.term.term_name, startDate: raw.term.start_date, endDate: raw.term.end_date },
    plan: { id: raw.plan.id, name: raw.plan.plan_name },
    currentTeacherId: raw.current_teacher_id,
    entries: (raw.entries || []).map(toScheduleChangeEntry),
    applicantEntries: (raw.applicant_entries || []).map(toScheduleChangeEntry),
    coverTeachersByCourse: raw.cover_teachers_by_course || {},
    teachers: raw.teachers || [],
  }));
export const getMobileScheduleChanges = async () => {
  const data = await requestApi<{ list: RawScheduleChangeItem[]; pending_confirmations: number }>({
    path: "/api/education/schedule-changes/mobile/mine",
  });
  return {
    list: data.list.map(toScheduleChangeItem),
    pendingConfirmations: data.pending_confirmations,
    dataSource: "server" as const,
  };
};
const scheduleOrgQuery = (orgId?: string) => orgId ? `?org_id=${encodeURIComponent(orgId)}` : "";

export const getMobileScheduleChangeDetail = async (id: string, orgId?: string) =>
  toScheduleChangeItem(await requestApi<RawScheduleChangeItem>({
    path: `/api/education/schedule-changes/${encodeURIComponent(id)}${scheduleOrgQuery(orgId)}`,
  }));
export const listMobileScheduleChangeReviews = async (page: number, pendingOnly: boolean) => {
  const data = await requestApi<{ list: RawScheduleChangeItem[]; total: number }>({
    path: "/api/education/schedule-changes/list", method: "POST",
    data: { page, page_size: 20, status_code: pendingOnly ? "pending_approval" : undefined },
  });
  return { list: data.list.map(toScheduleChangeItem), total: data.total };
};

export const reviewMobileScheduleChange = (id: string, approved: boolean, note: string, orgId?: string, counterpart_teacher_id?: string) =>
  requestApi({
    path: `/api/education/schedule-changes/${encodeURIComponent(id)}/review${scheduleOrgQuery(orgId)}`, method: "POST",
    timeout: 30000, data: { approved, note, counterpart_teacher_id },
  });

export const getMobileSubstitutes = (params: { entry_id: string; on_date: string; change_id?: string; org_id?: string }) =>
  requestApi<import("./teacherLeave").SubstituteRecommendation>({ path: "/api/education/schedule-changes/substitutes/recommend", data: params, timeout: 30000 });
export type MobileScheduleChangeCreate = {
  change_type_code: ScheduleChangeItem["changeType"];
  original_entry_id: string;
  original_date: string;
  target_entry_id?: string;
  target_date?: string;
  counterpart_teacher_id?: string;
  reason: string;
};
export const submitMobileScheduleChange = (
  _teacherCode: string,
  payload: MobileScheduleChangeCreate,
) =>
  requestApi<ScheduleChangeItem>({
    path: "/api/education/schedule-changes/mobile/apply",
    method: "POST",
    data: payload,
  });
export const decideMobileScheduleChange = async (
  id: string,
  approved: boolean,
  note?: string,
  orgId?: string,
) =>
  toScheduleChangeItem(await requestApi<RawScheduleChangeItem>({
    path: `/api/education/schedule-changes/mobile/${encodeURIComponent(id)}/confirm${scheduleOrgQuery(orgId)}`,
    method: "POST",
    data: { approved, note },
  }));
export const withdrawMobileScheduleChange = (
  _teacherCode: string,
  id: string,
  note?: string,
) =>
  requestApi<ScheduleChangeItem>({
    path: `/api/education/schedule-changes/mobile/${encodeURIComponent(id)}/withdraw`,
    method: "POST",
    data: { note },
  });
export const getEffectiveScheduleChanges = async (
  view: TimetableView,
  resourceCode: string,
) => {
  const data = await requestApi<{ list: RawScheduleChangeItem[] }>({
    path: "/api/education/schedule-changes/mobile/effective",
    data: { view, resource_no: resourceCode },
  });
  return { list: (data.list || []).map(toScheduleChangeItem) };
};

/** 后端移动端返回的满意度问卷字段（snake_case，与学生填写接口一致）。 */
type RawSatisfactionSurveyListItem = {
  id: string;
  title: string;
  month: string;
  class_name: string | null;
  deadline_at: string | null;
  status_code: "published" | "closed";
  item_count: number;
  submitted: boolean;
};

type RawSatisfactionSurveyDetail = {
  id: string;
  title: string;
  month: string;
  class_name: string | null;
  deadline_at: string | null;
  status_code: "published" | "closed";
  submitted: boolean;
  items: Array<{
    id: string;
    course_name: string | null;
    teacher_name: string | null;
  }>;
};

export type SatisfactionSubmissionPayload = {
  identity_mode: "real_name" | "anonymous";
  answers: Array<{
    item_id: string;
    rating: SatisfactionRating;
    explanation?: string;
  }>;
};

export const getMobileSatisfactionSurveys = async (
  classCode: string,
): Promise<{ list: SatisfactionSurveyListItem[] }> => {
  const data = await requestApi<{ list: RawSatisfactionSurveyListItem[] }>({
    path: "/api/education/satisfaction/mobile/list",
    data: { class_no: classCode || undefined },
  });
  return {
    list: data.list.map((row) => ({
      id: row.id,
      title: row.title,
      month: row.month,
      className: row.class_name || "",
      deadline: row.deadline_at || "",
      status: row.status_code,
      itemCount: row.item_count,
      submitted: row.submitted,
    })),
  };
};

export const getMobileSatisfactionSurvey = async (
  surveyId: string,
  classCode: string,
): Promise<SatisfactionSurveyDetail> => {
  const data = await requestApi<RawSatisfactionSurveyDetail>({
    path: `/api/education/satisfaction/mobile/${encodeURIComponent(surveyId)}`,
    data: { class_no: classCode || undefined },
  });
  return {
    id: data.id,
    title: data.title,
    month: data.month,
    className: data.class_name || "",
    deadline: data.deadline_at || "",
    status: data.status_code,
    submitted: data.submitted,
    items: data.items.map((row) => ({
      id: row.id,
      courseName: row.course_name || "",
      instructorName: row.teacher_name || "",
    })),
  };
};

export const submitMobileSatisfactionSurvey = async (
  surveyId: string,
  classCode: string,
  payload: SatisfactionSubmissionPayload,
): Promise<{ submitted: true; submittedAt: string }> => {
  const data = await requestApi<{ submitted: true; submitted_at: string }>({
    path: `/api/education/satisfaction/mobile/${encodeURIComponent(surveyId)}/submit${classCode ? "?class_no=" + encodeURIComponent(classCode) : ""}`,
    method: "POST",
    data: {
      identity_mode_code: payload.identity_mode,
      answers: payload.answers.map((answer) => ({
        item_id: answer.item_id,
        rating_code: answer.rating,
        explanation: answer.explanation,
      })),
    },
  });
  return { submitted: data.submitted, submittedAt: data.submitted_at };
};
