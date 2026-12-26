"""Read statements whose fonts give the wrong text (e.g. ICICI Amazon Pay card).

The PDF's character codes are scrambled, but each letter's drawn shape is not. So
look up every shape in a table (glyph_shapes.json) to get the real character.
Works fully offline.
"""
import hashlib
import io
import json
from pathlib import Path

from fontTools.agl import UV2AGL
from fontTools.cffLib import CFFFontSet
from fontTools.pens.recordingPen import RecordingPen
from pdfminer.pdftypes import resolve1

TABLE = Path(__file__).with_name("glyph_shapes.json")


def shape_key(glyph):
    pen = RecordingPen()
    glyph.draw(pen)
    return hashlib.sha1(repr(pen.value).encode()).hexdigest()[:16]


def cff_fonts(resources, found=None):
    """Yield (font name, CFF font) for a page, including fonts inside form objects."""
    found = {} if found is None else found
    resources = resolve1(resources) or {}
    for ref in (resolve1(resources.get("Font")) or {}).values():
        spec = resolve1(ref)
        descriptor = resolve1(spec.get("FontDescriptor")) or {}
        if "FontFile3" not in descriptor or "ToUnicode" in spec:
            continue
        cff = CFFFontSet()
        try:
            cff.decompile(io.BytesIO(resolve1(descriptor["FontFile3"]).get_data()), None)
            found[spec["BaseFont"].name] = cff[0]
        except Exception:
            continue
    for ref in (resolve1(resources.get("XObject")) or {}).values():
        inner = resolve1(ref).attrs.get("Resources")
        if inner:
            cff_fonts(inner, found)
    return found


def decode_chars(page):
    """Return the page's characters with scrambled ones corrected, or None if none were."""
    table = json.loads(TABLE.read_text())
    lookups = {}
    for name, font in cff_fonts(page.page_obj.resources).items():
        shapes = {g: table.get(shape_key(font.CharStrings[g])) for g in font.charset[1:]}
        if sum(v is not None for v in shapes.values()) >= len(shapes) * 0.8:
            lookups[name] = (font.charset, shapes)
    if not lookups:
        return None
    chars = []
    for char in page.chars:
        if char["fontname"] in lookups:
            charset, shapes = lookups[char["fontname"]]
            raw = char["text"]
            if raw == "(cid:0)":
                glyph = charset[1]
            else:
                glyph = UV2AGL.get(ord(raw)) if len(raw) == 1 else None
            char = {**char, "text": shapes.get(glyph) or "\ufffd"}
        chars.append(char)
    return chars
