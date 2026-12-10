import re
from datetime import date, datetime, timedelta
from functools import cache
from io import BytesIO
from unicodedata import normalize

from anyio import CapacityLimiter, to_thread
from PIL import Image, ImageOps

from app.core.exceptions import AppException
from app.framework.datetime_local import local_date_start
from app.modules.file.service import DOCUMENT_MAX_BYTES

from .insurance_policy_schemas import PolicyParseResult

MAX_SIDE = 2000
MOMENT = re.compile(
    r"(?<!\d)(20\d{2})[年./-](\d{1,2})[月./-](\d{1,2})(?:日|T)?"
    r"(?:(\d{1,2})(?::(\d{2})|[时点](?:(\d{1,2})分)?))?(?!\d)"
)
PERIOD = re.compile(r"^(?:保险期[限间]|保障期[限间]|保险有效期|有效期(?:限|间)?):?")
START = re.compile(r"^(?:保单生效日期|生效日期|保险起始日期|起保日期):?")
END = re.compile(r"^(?:保障截止日期|保险终止日期|到期日期|截止日期|保险到期日):?")
INSURER = re.compile(r"^[\u4e00-\u9fff·()]{2,48}保险[\u4e00-\u9fff·()]{0,35}公司(?:[\u4e00-\u9fff]{2,18}分公司)?$")
NUMBER = re.compile(r"[A-Z0-9][A-Z0-9-]{5,99}", re.IGNORECASE)
_worker = CapacityLimiter(1)


def _moments(text: str) -> list[datetime | None]:
    moments = []
    for year, month, day, hour, colon_minute, chinese_minute in MOMENT.findall(text):
        hours, minutes = int(hour or "0"), int(colon_minute or chinese_minute or "0")
        moment = None
        if hour and ((hours < 24 and minutes < 60) or (hours == 24 and minutes == 0)):
            try:
                # 保单上的 24:00 统一换算为次日 00:00。
                moment = local_date_start(date(int(year), int(month), int(day))) + timedelta(hours=hours, minutes=minutes)
            except ValueError:
                pass
        # 保留缺失值的位置，避免把截止时间误当成生效时间。
        moments.append(moment)
    return moments


def extract_policy(lines: tuple[str, ...]) -> PolicyParseResult:
    lines = tuple(re.sub(r"\s+", "", normalize("NFKC", line)) for line in lines)
    insurer = next((line for line in lines[:12] if INSURER.fullmatch(line)
                    and not line.startswith(("投保人", "被保险人", "被保人", "学校名称"))), None)

    policy_no = None
    for label in (r"(?:电子)?保(?:险)?单(?:号(?:码)?|编号)", r"投保单(?:号(?:码)?|编号)"):
        pattern = re.compile(rf"^{label}:?(.*)$")
        for index, line in enumerate(lines):
            if match := pattern.match(line):
                number = match[1] or (lines[index + 1] if index + 1 < len(lines) else "")
                if NUMBER.fullmatch(number) and any(c.isdigit() for c in number):
                    policy_no = number
                    break
        if policy_no:
            break

    effective = expiry = None
    for index, line in enumerate(lines):
        label = next((match for pattern in (PERIOD, START, END) if (match := pattern.match(line))), None)
        if label is None:
            continue
        value = line[label.end():]
        dates = _moments(value)
        # 表格的字段名和日期经常被 OCR 拆成不同文本框。
        if index + 1 < len(lines) and (not value or (label.re is PERIOD and len(dates) == 1)):
            following = lines[index + 1]
            if re.match(r"^(?:自|从|至|到|起至)?20\d{2}[年./-]", following):
                dates.extend(_moments(following))
        if dates and label.re is END:
            expiry = expiry or dates[0]
        elif dates:
            effective = effective or dates[0]
            if label.re is PERIOD and len(dates) == 2:
                expiry = expiry or dates[1]
    if effective and expiry and expiry < effective:
        expiry = None
    return PolicyParseResult(insurer_name=insurer, policy_no=policy_no, effective_at=effective, expiry_at=expiry)


@cache
def _engine():
    from rapidocr import EngineType, RapidOCR

    return RapidOCR(
        params={
            "Det.engine_type": EngineType.OPENVINO,
            "Cls.engine_type": EngineType.OPENVINO,
            "Rec.engine_type": EngineType.OPENVINO,
        }
    )


def _first_page(content: bytes) -> Image.Image:
    import pypdfium2 as pdfium

    try:
        with pdfium.PdfDocument(content) as document:
            if not len(document):
                raise ValueError("PDF 没有页面")
            page = document[0]
            try:
                bitmap = page.render(scale=MAX_SIDE / max(page.get_size()))
                try:
                    return bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                page.close()
    except (pdfium.PdfiumError, ValueError, OverflowError, ZeroDivisionError) as exc:
        raise AppException("无法读取 PDF 首页，请确认文件未加密且可以打开", status_code=422) from exc


def _read_image(content: bytes) -> Image.Image:
    if b"%PDF-" in content[:1024]:
        return _first_page(content)
    try:
        with Image.open(BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > 25_000_000:
                raise AppException("图片尺寸过大，请缩小后重试", status_code=413)
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            return image
    except (Image.DecompressionBombError, OSError, ValueError) as exc:
        raise AppException("请提供可打开的 PDF、JPG、PNG 或 WebP 文件", status_code=422) from exc


def _recognize(content: bytes) -> PolicyParseResult:
    try:
        import numpy as np

        with _read_image(content) as image:
            # RapidOCR 的数组输入使用 BGR 顺序。
            pixels = np.asarray(image)[:, :, ::-1].copy()
        result = _engine()(pixels)
    except ImportError as exc:
        raise AppException("保单识别组件未安装，请联系管理员", status_code=503) from exc
    return extract_policy(result.txts or ())


async def parse(content: bytes) -> PolicyParseResult:
    if not content:
        raise AppException("请选择要解析的保单附件", status_code=422)
    if len(content) > DOCUMENT_MAX_BYTES:
        raise AppException("保单附件不能超过 20 MB", status_code=413)
    # 同一进程内串行使用 PDFium 和 OCR 模型，推理不占用异步事件循环。
    return await to_thread.run_sync(_recognize, content, limiter=_worker)

