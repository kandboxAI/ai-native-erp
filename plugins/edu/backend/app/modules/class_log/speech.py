"""百炼 Fun-ASR 适配；不接收客户端 URL、不记录音频或认证信息。"""
import json
import logging
import re
from functools import lru_cache
from urllib.parse import urlsplit, quote

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.config import BASE_DIR
from app.core.exceptions import AppException

logger = logging.getLogger(__name__)
NO_SPEECH = "录音中未识别到有效语音，可检查录音或重新录制；原录音已保存"

TASK_FAILURE_MESSAGES = {
    "SUCCESS_WITH_NO_VALID_FRAGMENT": NO_SPEECH,
    "ASR_RESPONSE_HAVE_NO_WORDS": NO_SPEECH,
    "FILE_TRANS_TASK_EXPIRED": "转写任务已过期，请重新转写；录音已保存",
    "FILE_DOWNLOAD_FAILED": "语音服务无法下载录音，请检查录音存储的访问权限后重试",
    "FILE_403_FORBIDDEN": "语音服务无权下载录音，请检查录音存储的访问权限后重试",
    "FILE_404_NOT_FOUND": "语音服务找不到录音文件，请检查录音存储后重试",
    "FILE_PARSE_FAILED": "语音服务无法解析录音，请检查文件格式或重新录制",
    "FILE_CHECK_FAILED": "语音服务无法识别此录音格式，请检查文件或重新录制",
    "NO_VALID_AUDIO_ERROR": "录音无效，请检查文件格式或重新录制",
}


def task_failure(state, code):
    # 不输出服务商原始响应、签名 URL 或音频。
    safe_state = state if isinstance(state, str) and re.fullmatch(r"[A-Z_]{1,32}", state) else "unrecognized"
    safe_code = code if isinstance(code, str) and re.fullmatch(r"[A-Z_0-9]{1,64}", code) else "unrecognized"
    logger.warning("Fun-ASR transcription ended: status=%s code=%s", safe_state, safe_code)
    return AppException(TASK_FAILURE_MESSAGES.get(safe_code, "语音服务未能完成转写，请重新转写；录音已保存"), 422)


class SpeechSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BASE_DIR / ".env"), extra="ignore", env_prefix="CLASS_LOG_ASR_")
    api_key: SecretStr | None = None
    workspace_id: str = ""

    @property
    def configured(self):
        return bool(self.api_key and self.api_key.get_secret_value().strip())

    @property
    def base_url(self):
        if self.workspace_id:
            if not re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", self.workspace_id):
                raise AppException("语音服务业务空间配置无效", 503)
            return f"https://{self.workspace_id}.cn-beijing.maas.aliyuncs.com/api/v1"
        return "https://dashscope.aliyuncs.com/api/v1"


@lru_cache
def speech_settings():
    return SpeechSettings()


def validate_audio_url(url):
    # 仅由文件模块生成；本地 /api/files 链接不能交给云服务访问。
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise AppException("云转写需要可访问的 HTTPS 对象存储，请先配置 OSS；录音已保存", 503)
    return url


def parse_segments(payload):
    result = []
    for transcript in payload.get("transcripts", []):
        for sentence in transcript.get("sentences", []):
            text = sentence.get("text", "").strip()
            if not text:
                continue
            begin, end = sentence.get("begin_time"), sentence.get("end_time")
            if not isinstance(begin, int) or not isinstance(end, int) or begin < 0 or end < begin:
                raise AppException("转写结果的时间信息无效，请稍后重试", 502)
            speaker = sentence.get("speaker_id")
            key = f"speaker_{speaker}" if speaker is not None else "unknown"
            if len(key) > 64 or len(text) > 10000 or len(result) >= 10000:
                raise AppException("转写结果超出处理上限", 502)
            result.append(dict(begin_ms=begin, end_ms=end, speaker_key=key,
                               speaker_label=f"说话人 {speaker}" if speaker is not None else "未区分说话人", text=text))
    if not result:
        raise AppException(NO_SPEECH, 422)
    return result


class FunAsrClient:
    def __init__(self, settings=None, transport=None):
        self.settings = settings or speech_settings()
        self.transport = transport

    def headers(self):
        if not self.settings.configured:
            raise AppException("语音转写服务尚未配置，录音可以正常保存", 503)
        return {"Authorization": f"Bearer {self.settings.api_key.get_secret_value()}"}

    async def _request(self, method, path, **kwargs):
        headers = self.headers()
        if method == "POST":
            headers["X-DashScope-Async"] = "enable"
        try:
            async with httpx.AsyncClient(timeout=25, transport=self.transport, follow_redirects=False, trust_env=False) as client:
                response = await client.request(method, self.settings.base_url + path, headers=headers, **kwargs)
                response.raise_for_status()
                data = response.json()
                if "output" not in data:
                    raise ValueError()
                return data["output"]
        except (httpx.HTTPError, ValueError, KeyError):
            raise AppException("语音服务暂时不可用，请稍后重试；录音已保存", 502) from None

    async def submit(self, audio_url):
        validate_audio_url(audio_url)
        output = await self._request("POST", "/services/audio/asr/transcription", json={
            "model": "fun-asr", "input": {"file_urls": [audio_url]},
            "parameters": {"diarization_enabled": True, "channel_id": [0]},
        })
        task = output.get("task_id")
        if not isinstance(task, str) or not 1 <= len(task) <= 128:
            raise AppException("语音服务未返回任务编号，请稍后重试", 502)
        return task

    async def fetch(self, task_no):
        output = await self._request("GET", f"/tasks/{quote(task_no, safe='')}")
        state = output.get("task_status")
        if state in ("PENDING", "RUNNING"):
            return None
        results = output.get("results", [])
        if state != "SUCCEEDED":
            code = output.get("code")
            if not code and len(results) == 1:
                code = results[0].get("code")
            raise task_failure(state, code)
        if len(results) != 1 or results[0].get("subtask_status") != "SUCCEEDED":
            raise task_failure(state, results[0].get("code") if len(results) == 1 else None)
        url = results[0].get("transcription_url", "")
        try:
            parsed = urlsplit(url)
            port = parsed.port
        except (ValueError, TypeError):
            raise AppException("语音服务返回了无效的结果地址", 502) from None
        # 只访问服务商的 HTTPS 结果地址；不向结果下载站点发送 API Key。
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or port not in (None, 443) or not parsed.hostname.endswith(".aliyuncs.com")):
            raise AppException("语音服务返回了无效的结果地址", 502)
        try:
            async with httpx.AsyncClient(timeout=25, transport=self.transport, follow_redirects=False, trust_env=False) as client:
                async with client.stream("GET", url) as response:
                    response.raise_for_status()
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > 10 * 1024 * 1024:
                            raise ValueError()
                return parse_segments(json.loads(content))
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise AppException("转写结果暂时无法读取，请刷新重试", 502) from None
