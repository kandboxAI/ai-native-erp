"""在陪餐记录行内嵌入现场照片。"""

from io import BytesIO

from PIL import Image, ImageOps
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.drawing.image import Image as ExcelImage
from openpyxl.drawing.spreadsheet_drawing import AnchorMarker, OneCellAnchor
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.units import pixels_to_EMU, pixels_to_points

from .schemas import MAX_PHOTOS_PER_RECORD


EXPORT_COLUMNS = (
    ("service_date", "供餐日期"),
    ("meal_type_label", "餐次"),
    ("leader_names", "陪餐人员"),
    ("food_names_snapshot", "陪餐食品名称"),
    ("dining_summary", "陪餐情况"),
    ("issues", "发现问题"),
    ("reporter_name", "填报人"),
    ("submitted_at", "提交时间"),
)
PHOTO_WIDTH = 192
PHOTO_HEIGHT = 144
PHOTO_PADDING = 6


def photo_thumbnail(content: bytes) -> bytes | None:
    """按拍摄方向缩放并重新编码，去掉原片的 EXIF 等元数据。"""
    try:
        with Image.open(BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as source:
            source.draft("RGB", (PHOTO_WIDTH * 2, PHOTO_HEIGHT * 2))
            if source.width * source.height > 24_000_000:
                return None
            with ImageOps.exif_transpose(source) as photo:
                photo.thumbnail((PHOTO_WIDTH, PHOTO_HEIGHT), Image.Resampling.LANCZOS)
                with photo.convert("RGBA") as rgba, Image.new("RGB", photo.size, "white") as rgb:
                    rgb.paste(rgba, mask=rgba.getchannel("A"))
                    with BytesIO() as output:
                        rgb.save(output, "JPEG", quality=85)
                        return output.getvalue()
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        return None


def build_records_workbook(
    rows: list[dict],
    photos_by_record: dict[str, list[bytes | None]] | None = None,
) -> bytes:
    photos_by_record = photos_by_record or {}
    photo_columns = max(MAX_PHOTOS_PER_RECORD, max(map(len, photos_by_record.values()), default=0))
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("领导陪餐记录")
    sheet.freeze_panes = "A2"
    widths = (14, 10, 28, 40, 60, 60, 18, 24) + (30,) * photo_columns
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    headers = []
    labels = [label for _, label in EXPORT_COLUMNS]
    labels.extend(f"现场照片 {number}" for number in range(1, photo_columns + 1))
    for label in labels:
        cell = WriteOnlyCell(sheet, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="52647C")
        headers.append(cell)
    sheet.append(headers)
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(labels))}{len(rows) + 1}"
    for row_number, row in enumerate(rows, start=2):
        cells = []
        for key, _ in EXPORT_COLUMNS:
            cell = WriteOnlyCell(sheet, value=str(row.get(key) or ""))
            # 用户填写的 =、+ 等开头内容始终作为文本，避免成为 Excel 公式。
            cell.data_type = "s"
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cells.append(cell)
        image_height = 0
        photos = photos_by_record.get(row.get("id"), [])
        for column_index, content in enumerate(photos, start=len(EXPORT_COLUMNS)):
            if content is None:
                cells.append("照片无法读取")
                continue
            cells.append(None)
            image = ExcelImage(BytesIO(content))
            image.anchor = OneCellAnchor(
                _from=AnchorMarker(
                    col=column_index,
                    row=row_number - 1,
                    colOff=pixels_to_EMU(PHOTO_PADDING),
                    rowOff=pixels_to_EMU(PHOTO_PADDING),
                ),
                ext=XDRPositiveSize2D(cx=pixels_to_EMU(image.width), cy=pixels_to_EMU(image.height)),
            )
            sheet.add_image(image)
            image_height = max(image_height, image.height)
        if image_height:
            sheet.row_dimensions[row_number].height = pixels_to_points(image_height + 2 * PHOTO_PADDING)
        sheet.append(cells)
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
