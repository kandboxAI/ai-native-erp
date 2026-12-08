import { requestApi } from "@/api/client";
import { fileUrl, type FileItem } from "@/api/systemFile";

/**
 * 作业收集与抽查（小程序端：学生本人 / 家长代提交）。
 *
 * 接口与 PC 端同源：`/api/education/homework-collection/*`。
 * 数据范围由后端按 `EduHomeworkRecipient.student_user_id` 或「同一 `md_party` 的学生」
 * 收窄（见 `homework_repository._student_condition`），学生只能看到自己的任务，
 * 家长只能看到关联学生的任务，前端不需要再按账号过滤。
 */

/** 附件上传场景码，与后端 `homework_service.SCENE_HOMEWORK` 一致。 */
export const HOMEWORK_SCENE = "homework_submission";

export type HomeworkTaskStatus = "published" | "closed";
export type HomeworkRecipientStatus = "pending" | "submitted" | "reviewed";

export type HomeworkTask = {
  lesson_date?: string | null;
  lesson_starts_at?: string | null;
  lesson_ends_at?: string | null;
  id: string;
  title: string;
  correction_enabled: boolean;
  correction_hours?: number;
  late_first_allowed: boolean;
  course_name: string;
  class_name: string;
  teacher_name: string;
  deadline_at: string;
  status_code: HomeworkTaskStatus;
  status_label: string;
  student_count: number;
  submitted_count: number;
  reviewed_count: number;
  pending_count: number;
  /** 当前学生/家长对应的任务实例 ID，提交作业用它；没有则 `null`。 */
  my_recipient_id: string | null;
  my_status_code: HomeworkRecipientStatus | null;
  my_status_label: string | null;
  description?: string;
};

export type HomeworkSubmissionView = {
  id: string;
  version_no: number;
  note: string;
  submitted_at: string;
  reviewed_at: string | null;
  comment: string;
  score_level_code: string;
  attachments: FileItem[];
};

export type HomeworkCorrection = {
  id: string; round_no: number; submission_id: string; reason: string; returned_at: string;
  deadline_at: string; resubmission_id: string | null; state: string; is_overdue: boolean; notice_pending: boolean;
};
export type HomeworkRecipient = {
  id: string;
  student_id: string;
  student_no: string;
  student_name: string;
  status_code: HomeworkRecipientStatus;
  status_label: string;
  is_sampled: boolean;
  correction?: HomeworkCorrection | null;
  can_submit: boolean;
  submit_block_reason: string;
  is_late_first: boolean;
  submission: HomeworkSubmissionView | null;
};

export type Paged<T> = {
  list: T[];
  total: number;
  page: number;
  page_size: number;
};

/** 后端 `page_size` 上限 100，别写 200 / 500。 */
const PAGE_SIZE = 20;
const base = "/api/education/homework-collection";

/** 我的作业列表；`status_code` 传 `published` 只看收集中、`closed` 只看已截止。 */
export const listHomeworkTasks = (params: {
  status_code?: string;
  keyword?: string;
  page?: number;
  page_size?: number;
}) =>
  requestApi<Paged<HomeworkTask>>({
    path: `${base}/tasks`,
    data: { page: 1, page_size: PAGE_SIZE, ...params },
  });

/** 作业详情（含作业要求 description 与「我的」提交状态）。 */
export const homeworkDetail = (taskId: string) =>
  requestApi<HomeworkTask>({
    path: `${base}/tasks/${encodeURIComponent(taskId)}`,
  });

/**
 * 我在该作业下的任务实例（后端已按学生/家长收窄）。
 * 家长若在同一个班关联了多个学生，这里会有多条，页面需要让学生选择。
 */
export const myHomeworkRecipients = async (taskId: string) => {
  const rows: HomeworkRecipient[] = [];
  for (let page = 1; ; page++) {
    const data = await requestApi<Paged<HomeworkRecipient>>({
      path: `${base}/tasks/${encodeURIComponent(taskId)}/recipients`,
      data: { page, page_size: 100 },
    });
    rows.push(...data.list);
    if (rows.length >= data.total || data.list.length < 100) break;
  }
  return rows.map((row) => ({
    ...row,
    submission: row.submission
      ? {
          ...row.submission,
          attachments: (row.submission.attachments || []).map((item) => ({
            ...item,
            url: fileUrl(item.url),
          })),
        }
      : null,
  }));
};

/** 提交 / 再次提交作业（重复提交会生成新版本，批阅以最新版本为准）。 */
export const submitHomework = (
  recipientId: string,
  data: { attachment_ids: string[]; note?: string; upload_to_knowledge?: boolean },
) =>
  requestApi<{
    submitted: boolean;
    knowledge_sync?: { archived: number; drafts: number; failed: number } | null;
  }>({
    path: `${base}/recipients/${encodeURIComponent(recipientId)}/submissions`,
    method: "POST",
    data,
    timeout: data.upload_to_knowledge ? 120000 : 30000,
  });

/** 能力开关：判断当前账号能否提交（家长账号若未关联学生，`can_submit` 仍可能为 true 但列表为空）。 */
export const homeworkOptions = () =>
  requestApi<{
    offerings: { id: string; label: string }[];
    can_manage: boolean;
    can_submit: boolean;
    can_review: boolean;
  }>({
    path: `${base}/options`,
  });

export const reviewHomework = (id: string, comment: string) =>
  requestApi({
    path: `${base}/submissions/${encodeURIComponent(id)}/review`,
    method: "POST",
    data: { comment },
  });
export const sampleHomework = (id: string, sampled: boolean) =>
  requestApi({
    path: `${base}/recipients/${encodeURIComponent(id)}/sampled`,
    method: "PUT",
    data: { is_sampled: sampled },
  });
export const createHomework = (data: {
  lesson_date?:string;
  lesson_key?:string;
  offering_id: string;
  title: string;
  description: string;
  deadline_at: string;
  correction_enabled?: boolean;
  correction_hours?: number;
}) => requestApi({ path: `${base}/tasks`, method: "POST", data });
export type HomeworkLesson={lesson_key:string;offering_id:string;lesson_date:string;label:string};
export const homeworkLessons=(day:string)=>requestApi<{list:HomeworkLesson[]}>({path:`${base}/lesson-options`,data:{day},timeout:120000});

export const returnHomework = (submissionId: string, reason: string) =>
  requestApi<HomeworkCorrection>({ path: `${base}/submissions/${encodeURIComponent(submissionId)}/return`, method: "POST", data: { reason } });
export const enableHomeworkCorrections = (taskId: string) =>
  requestApi<{ correction_enabled: boolean }>({ path: `${base}/tasks/${encodeURIComponent(taskId)}/correction-policy`, method: "POST", data: { correction_hours: 48 } });
export const homeworkHistory = async (recipientId: string, page = 1) => {
  const data = await requestApi<Paged<HomeworkSubmissionView> & { corrections: HomeworkCorrection[] }>({
    path: `${base}/recipients/${encodeURIComponent(recipientId)}/history`, data: { page, page_size: 10 }
  });
  return { ...data, list: data.list.map(row => ({ ...row, attachments: row.attachments.map(file => ({ ...file, url: fileUrl(file.url) })) })) };
};
