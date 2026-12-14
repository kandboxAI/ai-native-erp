"""班主任监督接口协议。"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


CameraStatus = Literal["online", "offline", "connecting", "unconfigured"]
# 大华 ICC 取流协议（hls 7086 / hlss 7096 / flv、ws_flv 7886 / flvs、wss_flv 7896 / rtmp 1975）
StreamProtocol = Literal[
    "hls", "hlss", "flv", "flvs", "ws_flv", "wss_flv", "rtmp", "rtsp", "webrtc", "mp4"
]


class CameraConfiguration(BaseModel):
    """服务端点位配置；channel_code 为空时表示尚未绑定真实设备。"""

    id: str = Field(min_length=1, max_length=64)
    checkpoint_name: str = Field(min_length=1, max_length=50)
    location: str = Field(min_length=1, max_length=100)
    checkpoint_time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    channel_code: str | None = Field(default=None, max_length=200)
    device_code: str | None = Field(default=None, max_length=200)

    @field_validator("channel_code", "device_code", mode="before")
    @classmethod
    def empty_identifier_as_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value


class SupervisionCamera(BaseModel):
    id: str
    device_code: str | None
    checkpoint_name: str
    location: str
    checkpoint_time: str
    stream_protocol: StreamProtocol | None = None
    live_url: str | None = None
    status: CameraStatus
    last_heartbeat: str | None = None
    # 取流失败时的原因，便于现场校准（前端暂不展示，仅用于接口排查）。
    note: str | None = None


class RecordingQuery(BaseModel):
    camera_id: str = Field(min_length=1, max_length=64)
    start_time: str = Field(min_length=19, max_length=19)
    end_time: str = Field(min_length=19, max_length=19)

    @model_validator(mode="after")
    def validate_time_range(self) -> "RecordingQuery":
        try:
            start = datetime.strptime(self.start_time, "%Y-%m-%d %H:%M:%S")
            end = datetime.strptime(self.end_time, "%Y-%m-%d %H:%M:%S")
        except ValueError as exc:
            raise ValueError("录像查询时间格式必须为 YYYY-MM-DD HH:mm:ss") from exc
        duration_seconds = (end - start).total_seconds()
        if duration_seconds <= 0:
            raise ValueError("录像结束时间必须晚于开始时间")
        if duration_seconds > 24 * 60 * 60:
            raise ValueError("单次录像查询时间范围不能超过 24 小时")
        return self


class PlaybackSegment(BaseModel):
    id: str
    camera_id: str
    title: str
    start_time: str
    end_time: str
    duration_seconds: int = Field(ge=1)
    playback_url: str
    stream_protocol: StreamProtocol


class SnapshotResult(BaseModel):
    file_name: str
    content_type: str = "image/jpeg"
    image_base64: str | None = None
    download_url: str | None = None
