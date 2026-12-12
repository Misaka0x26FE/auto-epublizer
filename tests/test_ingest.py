"""ingest 测试：TXT/MD 解析、PDF 按页切片、OCR 占位、分发。"""

from __future__ import annotations

from pathlib import Path

import pytest

from auto_common.workspace import init_workspace
from auto_epublizer.ingest import (
    KIND_HEADING,
    KIND_TEXT,
    IngestError,
    SourceDocument,
    load_document,
)
from auto_epublizer.ingest.ocr import FakeOcrBackend, create_ocr_backend
from auto_epublizer.ingest.pandoc_reader import parse_markdown_units
from auto_epublizer.ingest.text_reader import read_text


def test_normalize_media_refs_flattens_relativizes_and_strips_attrs(tmp_path: Path) -> None:
    """回归 #8：pandoc 抽出的媒体引用要相对化、拍平多余 media 层、剔除属性块。

    现场：docx 经 `--extract-media=structured/raw/media` 后得到
    `structured/raw/media/media/image1.png`，Markdown 里写的是**绝对路径**，图片后还带
    `{width=… height=…}` —— 绝对路径写进持久化产物，属性块则字面漏进成品。
    """
    from auto_epublizer.ingest.pandoc_reader import normalize_media_refs

    media_root = tmp_path / "structured" / "raw" / "media"
    nested = media_root / "media"
    nested.mkdir(parents=True)
    (nested / "image1.png").write_bytes(b"\x89PNG")
    (nested / "image2.png").write_bytes(b"\x89PNG")
    md = (
        f'![作者像]({nested}/image1.png){{width="1.527in" height="1.524in"}}\n\n'
        f'<img src="{nested}/image2.png" width="10" />\n\n'
        "![外链](https://example.com/x.png)\n"
    )
    out = normalize_media_refs(md, media_root)
    assert "raw/media/image1.png" in out
    assert "raw/media/image2.png" in out
    assert "{width=" not in out and "height=" not in out
    # 非本地资源（URL）不动
    assert "https://example.com/x.png" in out
    # 磁盘与引用一致：已拍平到 raw/media 下，嵌套目录消失
    assert (media_root / "image1.png").is_file()
    assert (media_root / "image2.png").is_file()
    assert not nested.exists()
    # 无媒体目录（如 EPUB 直读）→ 原样返回
    assert normalize_media_refs(md, None) == md


def test_read_text_units(tmp_path: Path) -> None:
    p = tmp_path / "book.md"
    p.write_text(
        "# 第一章\n\n第一段内容。\n\n第二段内容。\n\n## 第一节\n\n小节内容。\n",
        encoding="utf-8",
    )
    doc = read_text(str(p))
    assert isinstance(doc, SourceDocument)
    assert doc.fmt == "text"
    assert len(doc.units) >= 1
    first = doc.units[0]
    assert first.segments[0].kind == KIND_HEADING
    assert any(s.kind == KIND_TEXT for s in first.segments)


def test_read_text_single_unit_without_heading(tmp_path: Path) -> None:
    p = tmp_path / "plain.txt"
    p.write_text("只有一段。\n", encoding="utf-8")
    doc = read_text(str(p))
    assert len(doc.units) == 1
    assert doc.units[0].segments[0].kind == KIND_TEXT


def test_parse_markdown_units() -> None:
    content = "# Title\n\nPara one.\n\nPara two.\n\n## Sub\n\nBody.\n"
    units = parse_markdown_units(content)
    assert units[0].title == "Title"
    assert any(s.kind == KIND_TEXT for s in units[0].segments)


def test_load_document_md(tmp_path: Path) -> None:
    p = tmp_path / "book.md"
    p.write_text("# 第一章\n\n正文。\n", encoding="utf-8")
    doc = load_document(p)
    assert doc.fmt == "text"


def test_load_document_unsupported(tmp_path: Path) -> None:
    p = tmp_path / "book.xyz"
    p.write_text("x", encoding="utf-8")
    with pytest.raises(IngestError):
        load_document(p)


def test_load_document_pdf_text_layer(tmp_path: Path) -> None:
    import fitz

    pdf_path = tmp_path / "book.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 100), "Hello PDF text layer.")
    pdf.save(str(pdf_path))
    pdf.close()

    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    doc = load_document(pdf_path, store=store)
    assert doc.fmt == "pdf"
    raw_dir = store.structured_dir / "raw"
    page_files = list(raw_dir.glob("page-*.json"))
    assert len(page_files) >= 1
    assert any("Hello" in s.source for u in doc.units for s in u.segments)


def test_load_document_pdf_no_text_raises(tmp_path: Path) -> None:
    import fitz

    pdf_path = tmp_path / "blank.pdf"
    pdf = fitz.open()
    pdf.new_page()
    pdf.save(str(pdf_path))
    pdf.close()
    with pytest.raises(IngestError):
        load_document(pdf_path)


def test_load_document_pdf_ocr_fallback(tmp_path: Path) -> None:
    import fitz

    from auto_epublizer.ingest.ocr import FakeOcrBackend

    pdf_path = tmp_path / "scan.pdf"
    pdf = fitz.open()
    pdf.new_page()  # 无文字层
    pdf.save(str(pdf_path))
    pdf.close()

    doc = load_document(pdf_path, ocr_backend=FakeOcrBackend(text="OCR 识别出的正文"))
    assert doc.fmt == "pdf"
    assert any("OCR 识别出的正文" in s.source for u in doc.units for s in u.segments)


def test_load_document_pdf_ocr_persists_page_renders(tmp_path: Path) -> None:
    """扫描页渲染图持久化到 raw/pages/（agent 逐页阅读找插图的素材）。"""
    import fitz

    from auto_epublizer.ingest.ocr import FakeOcrBackend
    from auto_epublizer.ingest.pdf_reader import read_pdf

    pdf_path = tmp_path / "scan.pdf"
    pdf = fitz.open()
    pdf.new_page()
    pdf.new_page()
    pdf.save(str(pdf_path))
    pdf.close()

    raw_dir = tmp_path / "raw"
    read_pdf(pdf_path, raw_dir=raw_dir, ocr_backend=FakeOcrBackend(text="页文本"))
    p1 = raw_dir / "pages" / "p001.png"
    p2 = raw_dir / "pages" / "p002.png"
    assert p1.is_file() and p2.is_file()
    assert p1.read_bytes().startswith(b"\x89PNG")


def test_fake_ocr_backend() -> None:
    backend = FakeOcrBackend(text="识别文本")
    assert backend.ocr_image("nope.png") == "识别文本"


def test_create_ocr_backend() -> None:
    backend = create_ocr_backend("fake")
    assert backend.ocr_image("x.png") == "OCR 占位文本"
    with pytest.raises(ValueError):
        create_ocr_backend("nope")


def test_rapidocr_available_is_a_capability_probe() -> None:
    """能力探测归 ingest.ocr（C 组）：返回 bool，与 importlib 探测同口径。"""
    import importlib.util

    from auto_epublizer.ingest.ocr import rapidocr_available

    expected = any(
        importlib.util.find_spec(name) is not None for name in ("rapidocr", "rapidocr_onnxruntime")
    )
    assert rapidocr_available() is expected


def test_normalize_to_workspace(tmp_path: Path) -> None:
    src = tmp_path / "book.md"
    src.write_text("# 第一章\n\n正文。\n", encoding="utf-8")
    store = init_workspace(src, workspace_dir=tmp_path / "ws")
    doc = load_document(src, store=store)
    assert doc.fmt == "text"


def _make_pdf(path: Path, pages: list[list[tuple[str, float]]]) -> Path:
    """构造多页 PDF：每页一组 (文本, 字号)，字号>正文即标题信号。"""
    import fitz

    pdf = fitz.open()
    for page_items in pages:
        page = pdf.new_page()
        y = 72
        for text, size in page_items:
            page.insert_text((72, y), text, fontsize=size)
            y += max(size * 1.5, 24)
    pdf.save(str(path))
    pdf.close()
    return path


def test_load_document_pdf_chapter_aggregation(tmp_path: Path) -> None:
    """PDF 按字号/章节关键词切分章节单元（C9）：大字号标题 → 多单元。"""
    pdf_path = _make_pdf(
        tmp_path / "book.pdf",
        [
            [("Chapter One", 24), ("The opening paragraph of the first chapter.", 12)],
            [("Chapter Two", 24), ("Second chapter body text here.", 12)],
        ],
    )
    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    doc = load_document(pdf_path, store=store)
    titles = [u.title for u in doc.units]
    assert titles == ["Chapter One", "Chapter Two"], f"应聚合为两章，got {titles}"
    assert [u.id for u in doc.units] == ["ch01", "ch02"]
    # 每章首段是标题 kind=heading
    assert doc.units[0].segments[0].kind == "heading"
    assert doc.units[1].segments[0].kind == "heading"


def test_load_document_pdf_chapter_aggregation_keyword(tmp_path: Path) -> None:
    """章节关键词兜底：同字号下「第N章」文本也命中标题（C9 纯函数层）。

    直接用 aggregate_pdf_chapters 构造段，避免 PDF 默认字体无法渲染 CJK
    字形导致抽取文本变成占位符。
    """
    from auto_epublizer.ingest.models import KIND_TEXT, SourceSegment
    from auto_epublizer.ingest.pdf_reader import aggregate_pdf_chapters

    def seg(text: str, size: float = 12.0) -> SourceSegment:
        return SourceSegment(
            index=0,
            source=text,
            kind=KIND_TEXT,
            meta={"source_page": 1, "source_font_size": size},
        )

    segments = [
        seg("第一章 开始"),
        seg("正文内容若干。"),
        seg("第二章 发展"),
        seg("更多正文。"),
    ]
    units = aggregate_pdf_chapters(segments, book_title="book", page_count=2)
    assert [u.title for u in units] == ["第一章 开始", "第二章 发展"]
    assert units[0].segments[0].kind == "heading"


def test_pdf_number_heading_merges_with_next_heading() -> None:
    """回归 #31：大字号章节号行（"1"）与紧随标题合并为一个单元。"""
    from auto_epublizer.ingest.models import KIND_TEXT, SourceSegment
    from auto_epublizer.ingest.pdf_reader import aggregate_pdf_chapters

    def seg(text: str, size: float) -> SourceSegment:
        return SourceSegment(
            index=0, source=text, kind=KIND_TEXT, meta={"source_page": 1, "source_font_size": size}
        )

    segments = [
        seg("1", 30.0),
        seg("The Extensible Language", 30.0),
        seg("body one.", 12.0),
        seg("body two.", 12.0),
        seg("body three.", 12.0),
        seg("2", 30.0),
        seg("Functions", 30.0),
        seg("body four.", 12.0),
        seg("body five.", 12.0),
        seg("body six.", 12.0),
    ]
    units = aggregate_pdf_chapters(segments, book_title="book", page_count=1)
    assert [u.title for u in units] == ["1 The Extensible Language", "2 Functions"]


def test_pdf_body_sentence_with_chapter_keyword_not_heading() -> None:
    """回归 #31：正文句中出现 "Chapter 11" 不应被当标题（关键词须在行首）。"""
    from auto_epublizer.ingest.models import KIND_TEXT, SourceSegment
    from auto_epublizer.ingest.pdf_reader import _is_chapter_heading, _median_font_size

    def seg(text: str, size: float) -> SourceSegment:
        return SourceSegment(
            index=0, source=text, kind=KIND_TEXT, meta={"source_page": 1, "source_font_size": size}
        )

    median = _median_font_size([seg("body a", 12.0), seg("body b", 12.0)])
    sentence = "This new operator and others like it form the subject of Chapter 11"
    assert _is_chapter_heading(seg(sentence, 12.0), median) is False
    assert _is_chapter_heading(seg("Chapter 11", 12.0), median) is True


def test_read_pdf_progress_callback(tmp_path: Path) -> None:
    """#30 §4.4：read_pdf 逐页回调进度（确定性、离线）。"""
    from auto_epublizer.ingest.pdf_reader import read_pdf

    pdf_path = _make_pdf(
        tmp_path / "book.pdf",
        [
            [("Page one body.", 12)],
            [("Page two body.", 12)],
            [("Page three body.", 12)],
        ],
    )
    calls: list[tuple[int, int]] = []
    read_pdf(pdf_path, progress=lambda p, t: calls.append((p, t)))
    assert calls == [(1, 3), (2, 3), (3, 3)]


def test_load_document_pdf_no_heading_single_unit(tmp_path: Path) -> None:
    """无标题信号（同字号正文）时保持单单元回退（C9 不破坏旧行为）。"""
    pdf_path = _make_pdf(
        tmp_path / "book.pdf",
        [
            [("Plain running text page one.", 12)],
            [("More plain running text page two.", 12)],
        ],
    )
    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    doc = load_document(pdf_path, store=store)
    assert len(doc.units) == 1
    assert doc.units[0].id == "ch01"
    assert doc.units[0].meta.get("aggregated") is not True


def test_load_document_pdf_toc_chapter_split(tmp_path: Path) -> None:
    """书签 TOC 优先切章：首条目前的页归 frontmatter，末章延伸到末页。"""
    import fitz

    pdf_path = tmp_path / "book.pdf"
    pdf = fitz.open()
    for i in range(3):
        page = pdf.new_page()
        page.insert_text((72, 72), f"Page {i + 1} body text.")
    pdf.set_toc([[1, "Chapter One", 2], [1, "Chapter Two", 3]])
    pdf.save(str(pdf_path))
    pdf.close()

    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    doc = load_document(pdf_path, store=store)
    assert [(u.id, u.kind, u.title) for u in doc.units] == [
        ("fm01", "frontmatter", "book"),
        ("ch01", "chapter", "Chapter One"),
        ("ch02", "chapter", "Chapter Two"),
    ]
    assert [u.meta["page_range"] for u in doc.units] == [[1, 1], [2, 2], [3, 3]]
    # 章内容按页归属
    assert any("Page 2" in s.source for s in doc.units[1].segments)
    assert not any("Page 1" in s.source for u in doc.units[1:] for s in u.segments)


def test_load_document_pdf_toc_invalid_falls_back_to_heuristic(tmp_path: Path) -> None:
    """书签不足 2 条 / 单调性破坏时回落字号启发式（向后兼容 C9）。"""
    pdf_path = _make_pdf(
        tmp_path / "book.pdf",
        [
            [("Chapter One", 24), ("The opening paragraph of the first chapter.", 12)],
            [("Chapter Two", 24), ("Second chapter body text here.", 12)],
        ],
    )
    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    # 单条 level-1 书签：无效 → 启发式
    import fitz

    pdf = fitz.open(str(pdf_path))
    pdf.set_toc([[1, "Only One", 1]])
    pdf.saveIncr()
    pdf.close()
    doc = load_document(pdf_path, store=store)
    assert [u.title for u in doc.units] == ["Chapter One", "Chapter Two"]


def test_load_document_pdf_embedded_images(tmp_path: Path) -> None:
    """内嵌图提取：落盘 raw/media/ + inserts 记录 + md 引用段 + 阅读顺序正确。"""
    import json as _json

    import fitz

    from auto_epublizer.ingest.inserts import read_inserts

    pdf_path = tmp_path / "book.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 72), "Text before image.")
    png = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 48, 48)).tobytes("png")
    page.insert_image(fitz.Rect(72, 100, 220, 248), stream=png)
    page.insert_image(fitz.Rect(400, 400, 410, 410), stream=png)  # 10px：装饰，忽略
    page.insert_text((72, 300), "Text after image.")
    pdf.save(str(pdf_path))
    pdf.close()

    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    doc = load_document(pdf_path, store=store)
    raw_dir = store.structured_dir / "raw"

    # 媒体与记录
    media_files = list((raw_dir / "media").glob("p001-img*"))
    assert len(media_files) == 1
    records = read_inserts(raw_dir)
    assert len(records) == 1
    rec = records[0]
    assert rec.id == "p001-img01" and rec.type == "image"
    assert rec.source.method == "embedded" and rec.source.page == 1
    assert rec.source.xref > 0 and rec.source.bbox is not None
    assert rec.file == "media/p001-img01.png"
    assert (raw_dir / rec.file).read_bytes()[:4] == b"\x89PNG"

    # md 引用作为独立段存在
    refs = [s for u in doc.units for s in u.segments if s.source.startswith("![p001-img01]")]
    assert len(refs) == 1
    assert "(raw/media/p001-img01.png)" in refs[0].source
    assert refs[0].meta.get("insert_type") == "image"

    # page-001.json 含 image block 且阅读顺序：前文 → 图 → 后文
    data = _json.loads((raw_dir / "page-001.json").read_text(encoding="utf-8"))
    texts = [blk.get("text", "") for blk in data["blocks"]]
    assert "image" in {blk["type"] for blk in data["blocks"]}
    i_before = texts.index("Text before image.")
    i_img = next(i for i, t in enumerate(texts) if "p001-img01" in t)
    i_after = texts.index("Text after image.")
    assert i_before < i_img < i_after


@pytest.mark.parametrize(
    "cs_name",
    [
        "DeviceN(1,DeviceCMYK,Black)",
        "Separation(DeviceCMYK,Black)",
        "ICCBased(RGB,Generic RGB Profile)",
        "Indexed(16,DeviceCMYK)",
        "Indexed(255,ICCBased(RGB,Adobe RGB (1998)))",
        "DeviceCMYK",
    ],
)
def test_extract_embedded_images_renders_nonstandard_colorspaces(
    tmp_path: Path, cs_name: str
) -> None:
    """嵌套 Indexed／CMYK／专色／ICC 原始流不能直接当普通图片写盘。"""
    import fitz

    from auto_epublizer.ingest.images import extract_embedded_images

    class FakePixmap:
        def save(self, path: str) -> None:
            Path(path).write_bytes(b"rendered-png")

    class FakePage:
        number = 0
        rect = fitz.Rect(0, 0, 100, 100)

        def get_images(self, full: bool = False):
            return [(7, 0, 48, 48, 8, "DeviceN", "DeviceCMYK", "R7", "DCTDecode", 0)]

        def get_image_rects(self, xref: int):
            return [fitz.Rect(10, 10, 58, 58)]

        def get_pixmap(self, **kwargs):
            return FakePixmap()

    class FakeDoc:
        def extract_image(self, xref: int):
            return {
                "image": b"raw-jpeg",
                "ext": "jpeg",
                "width": 48,
                "height": 48,
                "cs-name": cs_name,
            }

    records = []
    media_dir = tmp_path / "media"
    blocks = extract_embedded_images(FakeDoc(), FakePage(), records=records, media_dir=media_dir)

    assert len(blocks) == 1
    assert blocks[0]["file"] == "media/p001-img01.png"
    assert (media_dir / "p001-img01.png").read_bytes() == b"rendered-png"


def test_extract_embedded_images_keeps_raw_rgb_bytes(tmp_path: Path) -> None:
    """普通 RGB 图仍保留原始压缩字节，避免无谓重编码。"""
    import fitz

    from auto_epublizer.ingest.images import extract_embedded_images

    class FakePage:
        number = 0
        rect = fitz.Rect(0, 0, 100, 100)

        def get_images(self, full: bool = False):
            return [(8, 0, 48, 48, 8, "DeviceRGB", "DeviceRGB", "R8", "DCTDecode", 0)]

        def get_image_rects(self, xref: int):
            return [fitz.Rect(10, 10, 58, 58)]

        def get_pixmap(self, **kwargs):  # pragma: no cover - 普通 RGB 不应渲染
            raise AssertionError("ordinary RGB image must not be rendered")

    class FakeDoc:
        def extract_image(self, xref: int):
            return {
                "image": b"raw-rgb-jpeg",
                "ext": "jpeg",
                "width": 48,
                "height": 48,
                "cs-name": "DeviceRGB",
            }

    records = []
    media_dir = tmp_path / "media"
    blocks = extract_embedded_images(FakeDoc(), FakePage(), records=records, media_dir=media_dir)

    assert blocks[0]["file"] == "media/p001-img01.jpeg"
    assert (media_dir / "p001-img01.jpeg").read_bytes() == b"raw-rgb-jpeg"


def test_extract_embedded_images_renders_transparent_draw_state(tmp_path: Path) -> None:
    """页面 ExtGState 的 ca<1 必须走页面渲染，不能把 40% 标志写成纯黑。"""
    import fitz

    from auto_epublizer.ingest.images import extract_embedded_images

    class FakePixmap:
        def save(self, path: str) -> None:
            Path(path).write_bytes(b"composited-png")

    class FakePage:
        number = 0
        xref = 4
        rect = fitz.Rect(0, 0, 100, 100)

        def get_images(self, full: bool = False):
            return [(8, 0, 48, 48, 8, "DeviceRGB", "DeviceRGB", "R8", "DCTDecode", 0)]

        def get_image_rects(self, xref: int):
            return [fitz.Rect(10, 10, 58, 58)]

        def get_xobjects(self):
            return []

        def get_image_info(self, xrefs: bool = False):
            return [{"xref": 8, "has-mask": False}]

        def get_pixmap(self, **kwargs):
            assert kwargs["alpha"] is False
            return FakePixmap()

    class FakeDoc:
        def extract_image(self, xref: int):
            return {
                "image": b"raw-rgb",
                "ext": "png",
                "width": 48,
                "height": 48,
                "cs-name": "DeviceRGB",
            }

        def xref_get_key(self, owner: int, key: str):
            assert key == "Resources/ExtGState"
            return "dict", "<</GS0 9 0 R>>"

        def xref_object(self, xref: int):
            return "<< /Type /ExtGState /ca .399994 /CA .399994 >>"

    records = []
    media_dir = tmp_path / "media"
    blocks = extract_embedded_images(FakeDoc(), FakePage(), records=records, media_dir=media_dir)
    assert blocks[0]["file"] == "media/p001-img01.png"
    assert (media_dir / "p001-img01.png").read_bytes() == b"composited-png"


def test_load_document_pdf_full_page_image_route(tmp_path: Path) -> None:
    """整页图版路由：图占满页且文字极少 → 渲染整页（method=full_page）。"""
    import fitz

    from auto_epublizer.ingest.inserts import read_inserts

    pdf_path = tmp_path / "plates.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    png = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 48, 48)).tobytes("png")
    page.insert_image(page.rect, stream=png)
    page.insert_text((72, 60), "Plate I")  # 少量文字仍走整页路由
    pdf.save(str(pdf_path))
    pdf.close()

    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    doc = load_document(pdf_path, store=store)
    raw_dir = store.structured_dir / "raw"
    records = read_inserts(raw_dir)
    assert len(records) == 1
    rec = records[0]
    assert rec.source.method == "full_page"
    assert rec.file == "media/p001-page.png"
    assert (raw_dir / rec.file).is_file()
    assert rec.source.xref is None  # 整页渲染，无内嵌对象号
    # 段引用整页图
    refs = [s for u in doc.units for s in u.segments if "p001-page.png" in s.source]
    assert len(refs) == 1


def test_load_document_pdf_scan_background_not_extracted(tmp_path: Path) -> None:
    """扫描背景守卫：文字多的整页背景图不提取（不污染 media/inserts）。"""
    import fitz

    from auto_epublizer.ingest.inserts import read_inserts

    pdf_path = tmp_path / "scan.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    png = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 48, 48)).tobytes("png")
    page.insert_image(page.rect, stream=png)
    body = " ".join(["Running body text sentence."] * 30)  # 远超 200 字
    page.insert_text((72, 72), body[:200], fontsize=10)
    page.insert_text((72, 92), body[200:400], fontsize=10)
    page.insert_text((72, 112), body[400:], fontsize=10)
    pdf.save(str(pdf_path))
    pdf.close()

    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    load_document(pdf_path, store=store)
    raw_dir = store.structured_dir / "raw"
    assert read_inserts(raw_dir) == []
    assert not (raw_dir / "media").exists() or not list((raw_dir / "media").iterdir())


def test_apply_sub_toc_three_strategies() -> None:
    """level≥2 书签落段三策略：全等升级 / 子串切分 / 无匹配插入；index 重排。"""
    from auto_epublizer.ingest.models import KIND_HEADING, KIND_TEXT, SourceSegment
    from auto_epublizer.ingest.pdf_reader import _apply_sub_toc

    def seg(text: str, page: int) -> SourceSegment:
        return SourceSegment(index=0, source=text, kind=KIND_TEXT, meta={"source_page": page})

    segs = [
        seg("Chapter intro.", 1),
        seg("Section A", 2),  # 全等升级
        seg("Section B body continues here.", 3),  # 子串切分
        seg("Unrelated paragraph.", 5),
    ]
    subs = [
        (2, "Section A", 2),
        (3, "Section B", 2),
        (4, "Inserted Section", 3),
    ]
    _apply_sub_toc(segs, subs)
    assert [(s.kind, s.source) for s in segs[:4]] == [
        (KIND_TEXT, "Chapter intro."),
        (KIND_HEADING, "Section A"),
        (KIND_HEADING, "Section B"),
        (KIND_TEXT, "body continues here."),
    ]
    inserted = segs[4]
    assert inserted.kind == KIND_HEADING and inserted.source == "Inserted Section"
    assert inserted.meta["heading_level"] == 3 and inserted.meta["source_page"] == 4
    # 升级段携带层级；index 重排为 0..n-1
    assert segs[1].meta["heading_level"] == 2
    assert segs[2].meta["heading_level"] == 2
    assert [s.index for s in segs] == list(range(len(segs)))


def test_load_document_pdf_sub_toc(tmp_path: Path) -> None:
    """多级书签：level≥2 落为章内标题段（导航层级链路打通）。"""
    import fitz

    pdf_path = tmp_path / "book.pdf"
    pdf = fitz.open()
    for i in range(3):
        page = pdf.new_page()
        page.insert_text((72, 72), f"Page {i + 1} body text.")
    pdf.set_toc(
        [
            [1, "Chapter One", 2],
            [2, "Section A", 2],
            [1, "Chapter Two", 3],
        ]
    )
    pdf.save(str(pdf_path))
    pdf.close()

    store = init_workspace(pdf_path, workspace_dir=tmp_path / "ws")
    doc = load_document(pdf_path, store=store)
    ch01 = doc.units[1]
    assert ch01.id == "ch01"
    heads = [s for s in ch01.segments if s.kind == "heading"]
    assert len(heads) == 1
    assert heads[0].source == "Section A"
    assert heads[0].meta["heading_level"] == 2
