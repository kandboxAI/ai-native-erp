"""仅在隔离的解析进程内，将图纸转换成 OCR 与预览共用的 PDF。"""
from pathlib import Path


def render_image(source: Path, target: Path) -> None:
    from PIL import Image, ImageOps

    with Image.open(source, formats=["PNG", "JPEG"]) as original:
        if original.width * original.height > 40_000_000 or getattr(original, "n_frames", 1) != 1:
            raise ValueError("仅支持 4000 万像素以内的单帧图纸")
        if (original.format == "PNG") != (source.suffix == ".png"):
            raise ValueError("图片格式与扩展名不符")
        image = ImageOps.exif_transpose(original)
        image.thumbnail((4000, 4000), Image.Resampling.LANCZOS)
        rgba = image.convert("RGBA")
        page = Image.new("RGB", rgba.size, "white")
        page.paste(rgba, mask=rgba.getchannel("A"))
        page.save(target, "PDF", resolution=200, quality=96)


def render_dxf(source: Path, target: Path) -> None:
    import ezdxf
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration, ImagePolicy
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_pdf import PdfPages

    doc = ezdxf.readfile(source)
    if len(doc.entitydb) > 300_000:
        raise ValueError("图纸实体过多，请按图幅拆分")
    layouts = [layout for layout in doc.layouts if not layout.is_modelspace
               and any(e.dxftype() != "VIEWPORT" or e.dxf.id != 1 for e in layout)]
    if not layouts:
        layouts = [doc.modelspace()]
    if len(layouts) > 20:
        raise ValueError("图纸超过 20 个布局，请拆分后上传")
    # 禁止读取图纸引入的本地或网络图片。保持矢量轮廓交给 PDF 渲染器。
    config = Configuration(image_policy=ImagePolicy.IGNORE, background_policy=BackgroundPolicy.WHITE,
                           color_policy=ColorPolicy.BLACK)
    with PdfPages(target) as pdf:
        for layout in layouts:
            figure = Figure(figsize=(16, 12))
            axes = figure.add_axes([0, 0, 1, 1])
            backend = MatplotlibBackend(axes, adjust_figure=False)
            Frontend(RenderContext(doc), backend, config=config).draw_layout(layout, finalize=True)
            if not axes.has_data():
                raise ValueError("图纸没有可见图元，请导出 PDF")
            pdf.savefig(figure, bbox_inches="tight", pad_inches=0.1)
            figure.clear()
