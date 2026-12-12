# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 Misaka0x26FE
"""issue #106：注标吞页码末位与句末裸注号必须成为可定位卫生候选。"""

from __future__ import annotations

from auto_epublizer.hygiene import scan_unit


def test_note_marker_after_digit_is_reported() -> None:
    findings = scan_unit(
        "ch01",
        "# Chapter\n\n(Vail’ and Genis 1996, 19[^ref-000008]–99) and text.\n",
    )
    assert any(item["code"] == "note_marker_digit" for item in findings)


def test_note_marker_after_page_range_dash_is_reported() -> None:
    findings = scan_unit(
        "ch01",
        "# Chapter\n\n(Vail’ and Genis 1996, 19–[^ref-000008]–99) and text.\n",
    )
    assert any(item["code"] == "note_marker_digit" for item in findings)


def test_bare_number_after_sentence_is_reported_only_for_note_unit() -> None:
    markdown = "# Chapter\n\nReference ends.[^ref-000008] The sentence.8\n"
    findings = scan_unit("ch01", markdown)
    assert any(item["code"] == "bare_note_number" for item in findings)
    plain = scan_unit("ch02", "# Chapter\n\nThe sentence.8\n")
    assert not any(item["code"] == "bare_note_number" for item in plain)


def test_year_is_not_bare_note_number() -> None:
    findings = scan_unit(
        "ch01",
        "# Chapter\n\nReference ends.[^ref-000008] The year.1945\n",
    )
    assert not any(item["code"] == "bare_note_number" for item in findings)
