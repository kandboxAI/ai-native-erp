import { requestApi } from "@/api/client";
import { recordingDurationMs } from "@plugins/edu/miniprogram/src/api/interviewAudio";

export type TranscriptSegment = {
  id: string;
  begin_ms: number;
  end_ms: number;
  speaker_key: string;
  speaker_label: string;
  text: string;
  speaker_role_key: string;
};
export type InterviewRecording = {
  id: string;
  duration_ms: number;
  status_code: "ready" | "processing" | "succeeded" | "failed";
  error_message: string;
  version_no: number;
  is_reviewed: boolean;
  audio: { id: string; url: string; file_name: string } | null;
  segments: TranscriptSegment[];
};
const base = (logId: string) => `/api/class_log/${logId}/recordings`;
export const listRecordings = (logId: string) =>
  requestApi<{
    configured: boolean;
    can_summarize: boolean;
    summary_hint: string;
    items: InterviewRecording[];
  }>({ path: base(logId) });
export const transcribeRecording = (
  logId: string,
  recordingId: string,
  refresh = false,
) =>
  requestApi<InterviewRecording>({
    method: "POST",
    path: `${base(logId)}/${recordingId}/${refresh ? "refresh" : "transcribe"}`,
    timeout: 60000,
  });
export const reviewTranscript = (
  logId: string,
  recording: InterviewRecording,
) =>
  requestApi<InterviewRecording>({
    method: "PUT",
    path: `${base(logId)}/${recording.id}/transcript`,
    data: {
      expected_version: recording.version_no,
      segments: recording.segments.map(
        ({ id, text, speaker_key, speaker_label, speaker_role_key }) => ({
          id,
          text,
          speaker_key,
          speaker_label,
          speaker_role_key,
        }),
      ),
    },
    timeout: 30000,
  });
export const recordingTime = (ms: number) => {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};

export const SPEAKER_ROLES = [
  { value: "", label: "请选择身份" },
  { value: "homeroom_teacher", label: "班主任" },
  { value: "student", label: "学生" },
  { value: "teacher", label: "任课教师" },
  { value: "guardian", label: "监护人" },
  { value: "counselor", label: "心理辅导人员" },
  { value: "school_staff", label: "学校工作人员" },
];

export const appendRecording = (
  logId: string,
  file_id: string,
  duration_ms: number,
) =>
  requestApi({
    method: "POST",
    path: base(logId),
    data: { file_id, duration_ms: recordingDurationMs(duration_ms) },
  });

export const deleteRecording = (logId: string, row: InterviewRecording) =>
  requestApi({
    method: "DELETE",
    path: `${base(logId)}/${row.id}?expected_version=${row.version_no}`,
  });

export const saveSpeakerIdentities = (
  logId: string,
  recording: InterviewRecording,
  speakers: {
    speaker_key: string;
    speaker_label: string;
    speaker_role_key: string;
  }[],
) =>
  requestApi<InterviewRecording>({
    method: "PUT",
    path: `${base(logId)}/${recording.id}/speakers`,
    data: { expected_version: recording.version_no, speakers },
  });
