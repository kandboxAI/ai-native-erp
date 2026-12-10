"""教育插件的存储配置；复用底座环境读取，不使底座声明教育字段。"""
from functools import lru_cache
from pydantic import Field, field_validator
from urllib.parse import urlsplit
from app.core.config import Settings

class EducationSettings(Settings):
    # 课件云盘：相对路径基于 backend/，生产环境应挂载持久化磁盘。
    courseware_storage_dir: str = "storage/courseware"
    courseware_max_file_size_mb: int = Field(default=500, ge=1, le=2048)
    lesson_plan_storage_dir: str = "storage/lesson-plans"
    lesson_plan_max_file_size_mb: int = Field(default=50, ge=1, le=500)
    homework_storage_dir: str = "storage/homework"
    homework_max_file_size_mb: int = Field(default=50, ge=1, le=500)
    student_work_storage_dir: str = "storage/student-works"
    student_work_max_file_size_mb: int = Field(default=50, ge=1, le=500)
    student_work_max_cover_size_mb: int = Field(default=5, ge=1, le=20)
    student_digital_resume_video_storage_dir: str = "storage/student-digital-resume-videos"
    student_digital_resume_video_ffmpeg_binary: str = "ffmpeg"
    student_digital_resume_video_tts_voice: str = "zh-CN-XiaoxiaoNeural"
    student_digital_resume_video_font_path: str | None = None
    inspection_storage_dir: str = "storage/inspection"
    inspection_max_file_size_mb: int = Field(default=100, ge=1, le=1024)
    employment_storage_dir: str = "storage/employment"
    employment_max_file_size_mb: int = Field(default=50, ge=1, le=500)

    oss_bucket_assessment_agreements: str | None = None

    oss_assessment_agreements_prefix: str = "assessment-agreements"

    assessment_agreement_chinese_font_path: str | None = None

    libreoffice_binary: str = "libreoffice"

    aliyun_ocr_enabled: bool = False

    aliyun_ocr_access_key_id: str | None = None

    aliyun_ocr_access_key_secret: str | None = None

    aliyun_ocr_endpoint: str = "ocr-api.cn-hangzhou.aliyuncs.com"

    aliyun_ocr_region_id: str = "cn-hangzhou"

    aliyun_ocr_request_timeout_seconds: int = Field(default=15, ge=3, le=60)

    aliyun_ocr_rate_limit_per_minute: int = Field(default=10, ge=1, le=60)

    student_portrait_llm_api_key: str | None = None

    student_portrait_llm_base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"

    student_portrait_llm_model: str = "qwen3.8-flash"

    student_portrait_llm_timeout_seconds: int = Field(default=60, ge=10, le=120)

    canteen_nutrition_llm_api_key: str | None = None
    canteen_nutrition_llm_base_url: str | None = None
    canteen_nutrition_llm_model: str | None = None
    canteen_nutrition_search_api_key: str | None = None
    canteen_fooddata_api_key: str | None = None

    family_login_max_users: int = Field(default=2, ge=1, le=20)

    family_login_email_domain: str = "family.internal"

    @field_validator("student_portrait_llm_base_url")
    @classmethod
    def _student_portrait_llm_base_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password \
                or parsed.query or parsed.fragment:
            raise ValueError("学生画像模型地址必须是不含账号和查询参数的 HTTPS 地址")
        return value.rstrip("/")

    @field_validator("canteen_nutrition_llm_base_url")
    @classmethod
    def _canteen_nutrition_llm_base_url(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("食材营养模型地址必须是不含账号和查询参数的 HTTPS 地址")
        return value.rstrip("/")

    def assessment_agreement_storage_path(self, *parts: object) -> str:
        prefix = self.oss_assessment_agreements_prefix.strip().strip("/")
        suffix = "/".join(str(part).strip().strip("/") for part in parts if str(part).strip().strip("/"))
        return f"{prefix}/{suffix}" if prefix else suffix

@lru_cache
def get_settings() -> EducationSettings:
    return EducationSettings()
