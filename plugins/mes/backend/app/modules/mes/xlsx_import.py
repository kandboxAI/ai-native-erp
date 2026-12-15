"""按导入文件大小及解压大小限制打开工作簿。"""

from io import BytesIO
from zipfile import ZipFile

from openpyxl import load_workbook

from app.core.exceptions import AppException

MAX_BYTES = 5 * 1024 * 1024


def open_import_workbook(content: bytes):
    if not content or len(content) > MAX_BYTES:
        raise AppException("Excel 文件不能为空且不能超过 5MB", 422)
    try:
        with ZipFile(BytesIO(content)) as archive:
            if len(archive.infolist()) > 200 or sum(item.file_size for item in archive.infolist()) > 20*1024*1024:
                raise AppException("Excel 解压内容过大，请使用下载的模板", 422)
            if any(item.filename.lower().endswith("vbaproject.bin") for item in archive.infolist()):
                raise AppException("不支持含宏的 Excel 文件", 422)
        book = load_workbook(BytesIO(content), read_only=True, data_only=False, keep_links=False)
    except AppException:
        raise
    except Exception as error:
        raise AppException("无法读取 Excel，请使用系统提供的 .xlsx 模板", 422) from error
    return book
