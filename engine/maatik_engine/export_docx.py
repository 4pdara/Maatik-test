"""A manuscript as a Word document, for delivery to the customer.

Right-to-left throughout. Each page opens with its folio heading ("דף 3א" when the page has a
label, otherwise "עמוד 3"), as a Word heading so it shows in the navigation pane. Then the lines
in reading order, one paragraph per manuscript line. Margin and interlinear lines are marked in
brackets in a smaller size: [בשוליים: ...] and [בין השורות: ...]. A heading line is bold;
page numbers and catchwords are left out.
"""
from __future__ import annotations

import io

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

from . import textmarks

FONT = "David"  # ships with Windows and Office; Word substitutes if missing
BODY_PT = 14
NOTE_PT = 12
REGION_NOTE = {"margin": "בשוליים", "interlinear": "בין השורות", "signature": "חתימה"}


def _rtl_run_props(rpr, size_pt: float | None = None, bold: bool | None = None) -> None:
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), FONT)
    for tag in ("w:rtl", "w:bCs") if bold else ("w:rtl",):
        if rpr.find(qn(tag)) is None:
            rpr.append(OxmlElement(tag))
    if size_pt is not None:
        for tag in ("w:sz", "w:szCs"):
            el = rpr.find(qn(tag))
            if el is None:
                el = OxmlElement(tag)
                rpr.append(el)
            el.set(qn("w:val"), str(int(size_pt * 2)))
    lang = rpr.find(qn("w:lang"))
    if lang is None:
        lang = OxmlElement("w:lang")
        rpr.append(lang)
    lang.set(qn("w:bidi"), "he-IL")


def _bidi(paragraph_or_style_ppr) -> None:
    if paragraph_or_style_ppr.find(qn("w:bidi")) is None:
        paragraph_or_style_ppr.append(OxmlElement("w:bidi"))


def _para(doc, text: str, *, style: str | None = None, size: float = BODY_PT, bold: bool = False,
          after: float = 0, before: float = 0, grey: bool = False):
    p = doc.add_paragraph(style=style)
    _bidi(p._p.get_or_add_pPr())
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    r = p.add_run(text)
    r.bold = bold or None
    r.font.size = Pt(size)
    if grey:
        r.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    _rtl_run_props(r._r.get_or_add_rPr(), size, bold)
    return p


def _setup(doc) -> None:
    sect = doc.sections[0]._sectPr
    _bidi(sect)  # right-to-left page: page numbers, columns and margins mirror
    normal = doc.styles["Normal"]
    _rtl_run_props(normal.element.get_or_add_rPr(), BODY_PT)
    _bidi(normal.element.get_or_add_pPr())
    for name in ("Title", "Heading 2"):
        st = doc.styles[name] if name in [s.name for s in doc.styles] else doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        st.font.color.rgb = RGBColor(0, 0, 0)
        _rtl_run_props(st.element.get_or_add_rPr())
        _bidi(st.element.get_or_add_pPr())


def page_heading(n: int, label: str | None) -> str:
    return label.strip() if label and label.strip() else f"עמוד {n}"


def build(name: str, pages: list[tuple[int, str | None, dict]], *,
          approved_only: bool = False, source: str = "current") -> bytes:
    """pages: (page number, folio label or None, page JSON), in page order."""
    doc = Document()
    _setup(doc)
    _para(doc, name, style="Title", size=20, bold=True, after=12)
    for n, label, page in pages:
        _para(doc, page_heading(n, label), style="Heading 2", size=14, bold=True, before=14, after=6)
        lines = sorted(page["lines"], key=lambda l: l["order"])
        if approved_only:
            lines = [l for l in lines if l["status"] == "approved"]
        for l in lines:
            if source == "model":
                text = (l.get("engine_text") or "").strip()
            else:
                # Erased words and holes the proofreader marked become their signs (textmarks).
                text = textmarks.render(l["text"], l.get("marks")).strip()
            if not text:
                continue
            region = l.get("region", "main")
            if region in ("folio", "catchword", "decoration"):
                continue  # page number, catchword and ornament are not part of the text
            note = REGION_NOTE.get(region)
            if region == "heading":
                _para(doc, text, bold=True, before=4)
            elif note:
                _para(doc, f"[{note}: {text}]", size=NOTE_PT, grey=True)
            else:
                _para(doc, text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
