import { http } from "@/utils/http";
import { getToken } from "@/utils/auth";

// 大华 ICC 取流协议（hls 7086 / hlss 7096 / flv、ws_flv 7886 / flvs、wss_flv 7896 / rtmp 1975）
export type StreamProtocol =
  | "hls"
  | "hlss"
  | "flv"
  | "flvs"
  | "ws_flv"
  | "wss_flv"
  | "rtmp"
  | "rtsp"
  | "webrtc"
  | "mp4";
export type CameraConnectionStatus =
  "online" | "offline" | "connecting" | "unconfigured";

export interface SupervisionCamera {
  id: string;
  deviceCode: string | null;
  checkpointName: string;
  location: string;
  checkpointTime: string;
  streamProtocol: StreamProtocol | null;
  liveUrl: string | null;
  status: CameraConnectionStatus;
  lastHeartbeat: string | null;
}

export interface PlaybackSegment {
  id: string;
  cameraId: string;
  title: string;
  startTime: string;
  endTime: string;
  durationSeconds: number;
  playbackUrl: string;
  streamProtocol: StreamProtocol;
}

export interface SnapshotResult {
  fileName: string;
  contentType: string;
  imageBase64: string | null;
  downloadUrl: string | null;
}

interface CameraDto {
  id: string;
  device_code: string | null;
  checkpoint_name: string;
  location: string;
  checkpoint_time: string;
  stream_protocol: StreamProtocol | null;
  live_url: string | null;
  status: CameraConnectionStatus;
  last_heartbeat: string | null;
}

interface PlaybackSegmentDto {
  id: string;
  camera_id: string;
  title: string;
  start_time: string;
  end_time: string;
  duration_seconds: number;
  playback_url: string;
  stream_protocol: StreamProtocol;
}

interface SnapshotResultDto {
  file_name: string;
  content_type: string;
  image_base64: string | null;
  download_url: string | null;
}

export interface ApiResult<T> {
  code: number;
  message: string;
  data: T;
}

export interface PlaybackQuery {
  cameraId: string;
  startTime: string;
  endTime: string;
}

const mapCamera = (row: CameraDto): SupervisionCamera => ({
  id: row.id,
  deviceCode: row.device_code,
  checkpointName: row.checkpoint_name,
  location: row.location,
  checkpointTime: row.checkpoint_time,
  streamProtocol: row.stream_protocol,
  liveUrl: row.live_url,
  status: row.status,
  lastHeartbeat: row.last_heartbeat,
});

const mapSegment = (row: PlaybackSegmentDto): PlaybackSegment => ({
  id: row.id,
  cameraId: row.camera_id,
  title: row.title,
  startTime: row.start_time,
  endTime: row.end_time,
  durationSeconds: row.duration_seconds,
  playbackUrl: row.playback_url,
  streamProtocol: row.stream_protocol,
});

/** 获取由后端配置和设备接口提供的班主任监督点位。 */
export async function getSupervisionCameras() {
  const result = await http.request<ApiResult<CameraDto[]>>(
    "get",
    "/api/head-teacher-supervision/cameras",
  );
  return { ...result, data: (result.data || []).map(mapCamera) };
}

/** 查询单个摄像头的真实历史录像片段。 */
export async function getSupervisionRecordings(params: PlaybackQuery) {
  const result = await http.request<ApiResult<PlaybackSegmentDto[]>>(
    "get",
    "/api/head-teacher-supervision/recordings",
    {
      params: {
        camera_id: params.cameraId,
        start_time: params.startTime,
        end_time: params.endTime,
      },
    },
  );
  return { ...result, data: (result.data || []).map(mapSegment) };
}

/**
 * 生成 H.265 录像回放的**渐进式 TS 代理地址**（供 WASM 软解边下边播）。
 *
 * 为什么不直接用 `playbackUrl`（m3u8）：软解播放器播 HLS-VOD 会把整段录像
 * 下载完才开始解码（45 分钟录像要空等 5 分钟+）；后端代理把 m3u8 的分片
 * 顺序转发成一条 TS 流，首帧约 2 秒。
 *
 * `offsetSeconds` 用于「拖进度条」：从录像的该时刻起流（略提前 2 秒落关键帧
 * 由调用方控制），代理会以新的起点向 ICC 重新要流。
 *
 * SDK 拉流不带 Authorization 头，token 走 query（与 m3u8 地址内嵌 token
 * 同一做法）；路径以 .ts 结尾是播放器识别流格式的依据。
 */
export function buildPlaybackTsUrl(
  segment: PlaybackSegment,
  offsetSeconds = 0,
): string {
  const token = getToken()?.accessToken || "";
  // 起播时间 = 片段开始 + 偏移；边界钳到片段末尾之前，避免越过录像结束。
  const start = new Date(segment.startTime.replace(/-/g, "/"));
  const offset = Math.min(
    Math.max(0, Math.floor(offsetSeconds)),
    Math.max(0, segment.durationSeconds - 5),
  );
  start.setSeconds(start.getSeconds() + offset);
  const pad = (value: number) => String(value).padStart(2, "0");
  const fmt = `${start.getFullYear()}-${pad(start.getMonth() + 1)}-${pad(
    start.getDate(),
  )} ${pad(start.getHours())}:${pad(start.getMinutes())}:${pad(
    start.getSeconds(),
  )}`;
  const params = new URLSearchParams({
    start_time: fmt,
    end_time: segment.endTime,
    access_token: token,
  });
  return `/api/head-teacher-supervision/playback-ts/${encodeURIComponent(
    segment.cameraId,
  )}.ts?${params.toString()}`;
}

/** 请求设备端实时截图。 */
export async function captureSupervisionSnapshot(cameraId: string) {
  const result = await http.request<ApiResult<SnapshotResultDto>>(
    "post",
    `/api/head-teacher-supervision/cameras/${encodeURIComponent(cameraId)}/snapshot`,
  );
  return {
    ...result,
    data: {
      fileName: result.data.file_name,
      contentType: result.data.content_type,
      imageBase64: result.data.image_base64,
      downloadUrl: result.data.download_url,
    },
  };
}
