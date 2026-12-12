# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""印刷目录按身份回填，不把相同条数或标题子串当定位证据。"""

from auto_epublizer.pdftoc import (
    canonical_href,
    inject_anchor_markers,
    is_toc_document,
    member_href,
    rewrite_toc,
)


def test_paragraph_toc_titles_can_span_multiple_blocks() -> None:
    entries = [(1, "Long title and subtitle", "OEBPS/ch.xhtml")]
    result = rewrite_toc(
        "<h1>Contents</h1><p>Long title</p><p>and subtitle 3</p>",
        entries,
        {"OEBPS/ch.xhtml": 17},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "and subtitle 17" in result.html
    assert result.updates[0]["href"] == "OEBPS/ch.xhtml"
    assert not result.findings


def test_chapter_number_at_end_of_a_title_fragment_is_not_overwritten_as_page() -> None:
    entries = [(1, "Chapter 2 New directions", "OEBPS/ch.xhtml")]
    result = rewrite_toc(
        "<p>Chapter 2</p><p>New directions 39</p>",
        entries,
        {"OEBPS/ch.xhtml": 12},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "Chapter 2" in result.html
    assert "New directions 12" in result.html
    assert not result.findings


def test_list_toc_preserves_author_markup_when_replacing_roman_page() -> None:
    entries = [(1, "序", "OEBPS/preface.xhtml")]
    result = rewrite_toc(
        "<li><strong>序</strong> — vii <em>Alice Author</em></li>",
        entries,
        {"OEBPS/preface.xhtml": 8},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "— 8 " in result.html
    assert "<em>Alice Author</em>" in result.html
    assert not result.findings


def test_explicit_link_disambiguates_identical_titles_and_keeps_fragment_identity() -> None:
    entries = [(1, "Introduction", "OEBPS/a.xhtml#one"), (1, "Introduction", "OEBPS/b.xhtml#two")]
    result = rewrite_toc(
        '<p><a href="../b.xhtml#two">Introduction</a> 7</p>',
        entries,
        {"OEBPS/a.xhtml#one": 10, "OEBPS/b.xhtml#two": 26},
        owner_href="OEBPS/front/toc.xhtml",
    )
    assert "> 26<" in result.html or " 26</p>" in result.html
    assert result.updates[0]["href"] == "OEBPS/b.xhtml#two"


def test_flat_toc_prefers_unique_top_level_label_over_nested_duplicate() -> None:
    entries = [
        (1, "导论", "OEBPS/intro.xhtml"),
        (1, "第五章", "OEBPS/ch05.xhtml"),
        (2, "导论", "OEBPS/ch05.xhtml#intro"),
    ]
    result = rewrite_toc(
        "<p>导论 1</p>",
        entries,
        {"OEBPS/intro.xhtml": 13, "OEBPS/ch05.xhtml#intro": 223},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "导论 13" in result.html
    assert result.updates[0]["href"] == "OEBPS/intro.xhtml"
    assert not result.findings


def test_equal_counts_in_a_different_order_do_not_pair_by_position() -> None:
    entries = [(1, "Alpha", "OEBPS/a.xhtml"), (1, "Beta", "OEBPS/b.xhtml")]
    result = rewrite_toc(
        "<p>Beta 1</p><p>Alpha 2</p>",
        entries,
        {"OEBPS/a.xhtml": 10, "OEBPS/b.xhtml": 20},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "Beta 20" in result.html and "Alpha 10" in result.html


def test_page_number_digit_growth_replaces_old_digits() -> None:
    """页码从 1 位变 2 位时，旧数字必须整体替换，不能残留。"""
    entries = [(1, "Chapter One", "OEBPS/ch01.xhtml")]
    result = rewrite_toc(
        "<p>Chapter One 9</p>",
        entries,
        {"OEBPS/ch01.xhtml": 10},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "Chapter One 10" in result.html
    assert "Chapter One 9" not in result.html
    assert result.updates[0]["old_page"] == "9"


def test_toc_hint_lines_are_not_treated_as_entries() -> None:
    """Contents/§ 提示行没有页码，不能吞掉后续条目的页码或被当未定位。"""
    entries = [(1, "§ 1 Early", "OEBPS/ch01.xhtml")]
    result = rewrite_toc(
        "<p>Contents</p><p>§</p><p>§ 1 Early 7</p>",
        entries,
        {"OEBPS/ch01.xhtml": 21},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "§ 1 Early 21" in result.html
    assert ">Contents</p>" in result.html
    assert not [f for f in result.findings if f["code"].startswith("E_")]


def test_long_title_spanning_three_blocks_keeps_page_at_end() -> None:
    entries = [(1, "A Very Long Title With Subtitle And Author Name", "OEBPS/ch01.xhtml")]
    result = rewrite_toc(
        "<p>A Very Long Title</p><p>With Subtitle</p><p>And Author Name 5</p>",
        entries,
        {"OEBPS/ch01.xhtml": 123},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "And Author Name 123" in result.html
    assert "With Subtitle" in result.html
    assert not result.findings


def test_two_section_entries_are_matched_by_label_not_position() -> None:
    entries = [
        (1, "§ 1 Early", "OEBPS/ch01.xhtml#s1"),
        (1, "§ 2 Late", "OEBPS/ch02.xhtml#s2"),
    ]
    result = rewrite_toc(
        "<p>§ 2 Late 40</p><p>§ 1 Early 3</p>",
        entries,
        {"OEBPS/ch01.xhtml#s1": 12, "OEBPS/ch02.xhtml#s2": 44},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "§ 1 Early 12" in result.html and "§ 2 Late 44" in result.html
    assert {u["href"] for u in result.updates} == {
        "OEBPS/ch01.xhtml#s1",
        "OEBPS/ch02.xhtml#s2",
    }


def test_ambiguous_or_unlocated_toc_entries_do_not_borrow_nearby_pages() -> None:
    entries = [
        (1, "Introduction", "OEBPS/a.xhtml"),
        (1, "Introduction", "OEBPS/b.xhtml"),
        (1, "Missing", "OEBPS/c.xhtml"),
    ]
    result = rewrite_toc(
        "<p>Introduction 7</p><p>Missing 9</p>",
        entries,
        {"OEBPS/a.xhtml": 10, "OEBPS/b.xhtml": 20},
        owner_href="OEBPS/toc.xhtml",
    )
    assert not result.updates
    assert len(result.findings) == 2
    assert "未定位" in result.html
    assert "原版页码" in result.html  # 保留数字时必须在成品中明确来源，不仅写日志


def test_unlinked_section_row_keeps_original_page_with_explicit_warning() -> None:
    """源目录独有 § 行没有产品目标：保留原书页并明确标注，不阻断严格 PDF。"""
    result = rewrite_toc(
        "<p>第一章 1841 年关税 3</p><p>§1 税则总体制订 8</p>",
        [(1, "第一章 1841 年关税", "OEBPS/ch01.xhtml")],
        {"OEBPS/ch01.xhtml": 12},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch01.xhtml": "第一章 1841 年关税"},
    )
    assert "第一章 1841 年关税 12" in result.html
    assert "§1 税则总体制订 8" in result.html
    assert "[原版页码]" in result.html
    assert not [f for f in result.findings if f["level"] == "error"]
    assert any(f["code"] == "W_PDF_TOC_ORIGINAL_ONLY" for f in result.findings)


def test_index_document_is_not_implicitly_a_toc() -> None:
    assert not is_toc_document("<h1>Index</h1><p>Alpha 7</p>", title="Index")
    assert is_toc_document("<h1>Contents</h1><p>Alpha 7</p>", title="Contents")
    assert is_toc_document(
        '<section epub:type="toc"><p>Alpha 7</p></section>', title="Book outline"
    )


def test_text_only_prefix_stays_escaped_after_toc_rewrite() -> None:
    result = rewrite_toc(
        "&lt;script&gt;literal example&lt;/script&gt;<p>Alpha 7</p>",
        [(1, "Alpha", "OEBPS/a.xhtml")],
        {"OEBPS/a.xhtml": 10},
        owner_href="OEBPS/toc.xhtml",
    )
    assert "&lt;script&gt;" in result.html
    assert "<script>" not in result.html


def test_linked_row_without_original_page_still_reports_missing_target() -> None:
    result = rewrite_toc(
        '<li><a href="a.xhtml">Alpha</a></li>',
        [(1, "Alpha", "OEBPS/a.xhtml")],
        {},
        owner_href="OEBPS/toc.xhtml",
    )
    assert any(f["code"] == "E_PDF_TOC_UNLOCATED" for f in result.findings)
    assert "未定位" in result.html


def test_url_identity_keeps_literal_hash_filename_separate_from_fragment() -> None:
    assert (
        canonical_href("../text/part%23one.xhtml#first%20section", "OEBPS/front/toc.xhtml")
        == "OEBPS/text/part%23one.xhtml#first%20section"
    )
    assert member_href("part%2523one.xhtml", "OEBPS/nav.xhtml") == "OEBPS/part%23one.xhtml"
    assert member_href("#target", "OEBPS/nav.xhtml") == "OEBPS/nav.xhtml"
    assert member_href("", "OEBPS/nav.xhtml") is None


def test_anchor_marker_is_bound_to_actual_id_not_an_earlier_title_echo() -> None:
    inner = '<p>序 appears in the contents.</p><h2 id="preface">序</h2>'
    result = inject_anchor_markers(
        inner, [(1, "序", "OEBPS/ch.xhtml#preface")], owner_href="OEBPS/ch.xhtml"
    )
    marker = result.markers["OEBPS/ch.xhtml#preface"]
    assert result.html.index(marker) > result.html.index('id="preface"')
    assert result.html.startswith("<p>序 appears in the contents.</p>")
    assert not result.findings


def test_missing_and_duplicate_anchor_ids_remain_unlocated() -> None:
    result = inject_anchor_markers(
        '<h2 id="dup">One</h2><h2 id="dup">Two</h2>',
        [(1, "X", "OEBPS/ch.xhtml#missing"), (1, "Y", "OEBPS/ch.xhtml#dup")],
        owner_href="OEBPS/ch.xhtml",
    )
    assert not result.markers
    assert {f["code"] for f in result.findings} == {
        "E_PDF_ANCHOR_MISSING",
        "E_PDF_ANCHOR_AMBIGUOUS",
    }


def test_nested_generated_toc_rewrites_parent_and_child_rows() -> None:
    """#73：父 li 含子 ol 时，父行仍按自己的 toc-row 回填，不被整行跳过。"""
    inner = (
        '<nav epub:type="toc"><ol>'
        '<li><div class="toc-row"><a href="ch2.xhtml">Chapter</a></div>'
        '<ol><li><div class="toc-row"><a href="ch2.xhtml#s1">§1</a>'
        '<span class="toc-page">999</span></div></li></ol></li>'
        "</ol></nav>"
    )
    entries = [
        (1, "Chapter", "OEBPS/ch2.xhtml"),
        (2, "§1", "OEBPS/ch2.xhtml#s1"),
    ]
    result = rewrite_toc(
        inner,
        entries,
        {"OEBPS/ch2.xhtml": 5, "OEBPS/ch2.xhtml#s1": 6},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch2.xhtml": "Chapter"},
    )
    assert not result.findings
    assert "Chapter" in result.html and "> 5<" in result.html
    assert '<span class="toc-page">6</span>' in result.html


def test_no_fragment_subheading_is_not_silently_mapped_to_chapter_start() -> None:
    """#92：nav 的 § 条目没有 fragment 时，不得静默写章首页。"""
    entries = [(2, "§1 关税政策", "OEBPS/ch2.xhtml")]
    result = rewrite_toc(
        "<p><a href='ch2.xhtml'>§1 关税政策</a> 999</p>",
        entries,
        {"OEBPS/ch2.xhtml": 6},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch2.xhtml": "第二章 总论"},
    )
    assert "999" in result.html  # 保留原数字，不改成 6
    assert any(f["code"] == "E_PDF_TOC_UNLOCATED" for f in result.findings)
    assert any(f.get("reason") == "no_fragment_for_subheading" for f in result.findings)


def test_no_fragment_entry_matching_document_title_uses_chapter_start() -> None:
    entries = [(1, "第二章 总论", "OEBPS/ch2.xhtml")]
    result = rewrite_toc(
        "<p>第二章 总论 999</p>",
        entries,
        {"OEBPS/ch2.xhtml": 6},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch2.xhtml": "第二章 总论"},
    )
    assert "第二章 总论 6" in result.html
    assert not result.findings


def test_plain_nested_list_parent_row_is_rewritten_without_swallowing_child() -> None:
    """#73：纯 <li> 嵌套目录（父行自带页码 + 子 ol）父/子都要回填。"""
    inner = (
        '<nav epub:type="toc"><ol>'
        '<li><a href="ch2.xhtml">Chapter</a> 999'
        '<ol><li><a href="ch2.xhtml#s1">§1</a> 888</li></ol></li>'
        "</ol></nav>"
    )
    entries = [
        (1, "Chapter", "OEBPS/ch2.xhtml"),
        (2, "§1", "OEBPS/ch2.xhtml#s1"),
    ]
    result = rewrite_toc(
        inner,
        entries,
        {"OEBPS/ch2.xhtml": 5, "OEBPS/ch2.xhtml#s1": 6},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch2.xhtml": "Chapter"},
    )
    assert not result.findings
    assert "Chapter</a> 5" in result.html
    assert "§1</a> 6" in result.html
    assert len(result.updates) == 2


def test_translated_toc_label_matching_nav_title_uses_chapter_start() -> None:
    """#92 反向：目录标签是 nav 的章级标题、正文 h1 是译文时，不得误报未定位。"""
    result = rewrite_toc(
        "<p>Chapter Two 999</p>",
        [(1, "Chapter Two", "OEBPS/ch2.xhtml")],
        {"OEBPS/ch2.xhtml": 6},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch2.xhtml": "第二章 总论"},
    )
    assert "Chapter Two 6" in result.html
    assert not [f for f in result.findings if f["code"] == "E_PDF_TOC_UNLOCATED"]


def test_wrapped_nested_list_does_not_leak_child_link_into_parent() -> None:
    """#73：子列表包在 div 里时，父行仍只绑定自己的链接与页码。"""
    inner = (
        '<nav epub:type="toc"><ol><li><div class="toc-row">'
        '<a href="ch2.xhtml">Chapter</a> 999'
        '<div><ol><li><a href="ch2.xhtml#s1">§1</a> 888</li></ol></div>'
        "</div></li></ol></nav>"
    )
    entries = [(1, "Chapter", "OEBPS/ch2.xhtml"), (2, "§1", "OEBPS/ch2.xhtml#s1")]
    result = rewrite_toc(
        inner,
        entries,
        {"OEBPS/ch2.xhtml": 5, "OEBPS/ch2.xhtml#s1": 6},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch2.xhtml": "Chapter"},
    )
    assert "Chapter</a> 5" in result.html
    assert "§1</a> 6" in result.html
    assert not [f for f in result.findings if f["code"] == "E_PDF_TOC_UNLOCATED"]


def test_no_token_parent_marker_stays_before_child_list() -> None:
    """无页码父行的未定位标记必须放在子列表之前，不破坏目录层级版式。"""
    inner = '<nav epub:type="toc"><ol><li><a href="ch2.xhtml">Beta</a><ol><li>child</li></ol></li></ol></nav>'
    result = rewrite_toc(
        inner,
        [(1, "Beta", "OEBPS/ch2.xhtml")],
        {"OEBPS/ch2.xhtml": 6},
        owner_href="OEBPS/toc.xhtml",
        document_titles={"OEBPS/ch2.xhtml": "Different"},
    )
    assert result.html.index("aep-pdf-page") < result.html.index("<ol><li>child")
