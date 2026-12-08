"""
presentation/build_pipeline_slide.py
====================================
Builds the "Prediction Pipeline" slide with python-pptx, in the format of slide 11 of
``DhatuBodh_EDAX_Final_Progress_Internship_PPT (1).pptx``:

    * title top-left (Times New Roman 26 pt bold), GHRCE logo, corner graphic and
      footer strip copied from the source deck
    * numbered orange step badges joined by a vertical connector line
    * step title (Calibri 13.5 pt bold) with a one-line description (11.5 pt grey)
    * formula cards on the right (light-orange rounded rectangles)

The source deck is used as the base, so the output keeps its theme and 16:9 size
(9144000 x 5143500 EMU). All of its slides are removed and only the pipeline slide
is written. Edit ``TITLE``, ``STEPS`` and ``FORMULA_CARDS`` to change the content;
the step spacing adapts to the number of steps.

Requires python-pptx (``pip install python-pptx``).

Usage:
    python presentation/build_pipeline_slide.py
    python presentation/build_pipeline_slide.py --out outputs/pipeline.pptx
    python presentation/build_pipeline_slide.py --source other.pptx --decor-slide 11
"""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = ROOT / "DhatuBodh_EDAX_Final_Progress_Internship_PPT (1).pptx"
DEFAULT_OUT = ROOT / "outputs" / "prediction_pipeline.pptx"

# --------------------------------------------------------------------------- content

TITLE = "Prediction Pipeline"

# (step title, one-line description)
STEPS: list[tuple[str, str]] = [
    ("Ingestion and extraction", "PDF, DOCX, Excel or manual wt% entry"),
    ("Site grouping and particle pooling", "Spectra of one site become one particle"),
    ("Metal-basis normalisation", "Drop C, O, N, F, Ca, K, Na, Cl, Mg; rescale to 100 wt%"),
    ("Material family matching", "Element bands plus ratio gates"),
    ("Component ranking", "Fingerprint z-distance (median, IQR) or historic priors"),
    ("Abstention and conflict check", "Weak evidence gives “unknown”; flags declared-material conflicts"),
    ("Result, history and feedback", "Saved with rule-set version; analyst confirms or corrects"),
]

# (caption, formula, optional note); cards are stacked bottom-up from FORMULA_BOTTOM
FORMULA_CARDS: list[tuple[str, str, str | None]] = [
    ("Metal-basis normalisation", "x_i = 100 × m_i / Σ m_j", None),
    ("Component compatibility", "C = S × exp(−D / 8)", "capped at 0.98"),
]

# --------------------------------------------------------------------------- style
# Colours, fonts and positions (EMU) measured from slide 11 of the source deck.

ORANGE = RGBColor(0xEE, 0x70, 0x1E)      # step badges
CONNECTOR = RGBColor(0xF2, 0xC9, 0xAE)   # vertical line behind the badges
CARD_FILL = RGBColor(0xFD, 0xF1, 0xE8)   # formula card background
TITLE_COLOR = RGBColor(0x1A, 0x1A, 0x1A)
STEP_TITLE_COLOR = RGBColor(0x26, 0x26, 0x26)
GREY = RGBColor(0x59, 0x59, 0x59)
FORMULA_COLOR = RGBColor(0x94, 0x00, 0x00)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

TITLE_BOX = (1874519, 201168, 4754880, 731520)  # left, top, width, height

BADGE_LEFT = 457200
BADGE_SIZE = 310896
FIRST_BADGE_TOP = 1188720
STEP_PITCH = 457200          # vertical distance between steps (7 steps fit exactly)
STEPS_AREA_BOTTOM = 4300000  # last step text must end above the footer strip
TEXT_LEFT = 914400
TEXT_WIDTH = 5120640
TEXT_HEIGHT = 420624
CONNECTOR_WIDTH = Pt(2)

CARD_LEFT = 6217920
CARD_WIDTH = 2468880
CARD_HEIGHT = 914400
CARD_GAP = 137160
CARD_INSET = (128016, 64008)  # text inset from the card edge (x, y)
FORMULA_BOTTOM = 4480560      # bottom edge of the lowest card


# --------------------------------------------------------------------------- helpers

def _style_run(run, size: float, color: RGBColor, bold=False, italic=False, font="Calibri") -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = font
    run.font.color.rgb = color


def _add_paragraph(text_frame, text: str, first: bool, **run_style):
    para = text_frame.paragraphs[0] if first else text_frame.add_paragraph()
    para.alignment = run_style.pop("align", PP_ALIGN.LEFT)
    space_after = run_style.pop("space_after", None)
    if space_after is not None:
        para.space_after = Pt(space_after)
    run = para.add_run()
    run.text = text
    _style_run(run, **run_style)
    return para


def _zero_insets(text_frame) -> None:
    text_frame.margin_left = text_frame.margin_right = 0
    text_frame.margin_top = text_frame.margin_bottom = 0


def _flat(shape, fill: RGBColor) -> None:
    """Solid fill, no outline and no theme shadow (empty effect list)."""
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    sp_pr = shape._element.spPr
    if sp_pr.find(qn("a:effectLst")) is None:
        sp_pr.append(sp_pr.makeelement(qn("a:effectLst"), {}))


def _remove_all_slides(prs) -> None:
    sld_id_lst = prs.slides._sldIdLst
    for sld_id in list(sld_id_lst):
        prs.part.drop_rel(sld_id.rId)
        sld_id_lst.remove(sld_id)


def _blank_layout(prs):
    for layout in prs.slide_layouts:
        if layout.name.strip().upper() == "BLANK":
            return layout
    return prs.slide_layouts[len(prs.slide_layouts) - 1]


def _collect_decor(slide) -> list[tuple[bytes, int, int, int, int]]:
    """Logo, corner graphic and footer strip: every picture on the source slide."""
    return [
        (shape.image.blob, shape.left, shape.top, shape.width, shape.height)
        for shape in slide.shapes
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE
    ]


# --------------------------------------------------------------------------- slide parts

def add_title(slide, text: str) -> None:
    box = slide.shapes.add_textbox(*(Emu(v) for v in TITLE_BOX))
    box.name = "Title"
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = tf.margin_right = 0
    _add_paragraph(tf, text, first=True, size=26, color=TITLE_COLOR, bold=True, font="Times New Roman")


def add_steps(slide, steps: list[tuple[str, str]]) -> None:
    if not steps:
        return
    # Keep the source-slide pitch, shrink it only when the steps would run into the footer.
    # Last text box bottom = last badge centre + TEXT_HEIGHT / 2.
    available = STEPS_AREA_BOTTOM - FIRST_BADGE_TOP - BADGE_SIZE // 2 - TEXT_HEIGHT // 2
    pitch = STEP_PITCH if len(steps) == 1 else min(STEP_PITCH, available // (len(steps) - 1))
    badge_tops = [FIRST_BADGE_TOP + i * pitch for i in range(len(steps))]
    centre_x = BADGE_LEFT + BADGE_SIZE // 2

    # Connector first so the badges are drawn on top of it.
    if len(steps) > 1:
        line = slide.shapes.add_connector(
            MSO_CONNECTOR.STRAIGHT,
            Emu(centre_x), Emu(badge_tops[0] + BADGE_SIZE // 2),
            Emu(centre_x), Emu(badge_tops[-1] + BADGE_SIZE // 2),
        )
        line.name = "Pipeline connector"
        line.line.color.rgb = CONNECTOR
        line.line.width = CONNECTOR_WIDTH

    for number, ((title, description), top) in enumerate(zip(steps, badge_tops), start=1):
        badge = slide.shapes.add_shape(MSO_SHAPE.OVAL, Emu(BADGE_LEFT), Emu(top), Emu(BADGE_SIZE), Emu(BADGE_SIZE))
        badge.name = f"Step badge {number}"
        _flat(badge, ORANGE)
        btf = badge.text_frame
        _zero_insets(btf)
        btf.word_wrap = False
        btf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _add_paragraph(btf, str(number), first=True, size=12, color=WHITE, bold=True, align=PP_ALIGN.CENTER)

        text_top = top + BADGE_SIZE // 2 - TEXT_HEIGHT // 2
        box = slide.shapes.add_textbox(Emu(TEXT_LEFT), Emu(text_top), Emu(TEXT_WIDTH), Emu(TEXT_HEIGHT))
        box.name = f"Step text {number}"
        tf = box.text_frame
        _zero_insets(tf)
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        _add_paragraph(tf, title, first=True, size=13.5, color=STEP_TITLE_COLOR, bold=True, space_after=0)
        _add_paragraph(tf, description, first=False, size=11.5, color=GREY)


def add_formula_cards(slide, cards: list[tuple[str, str, str | None]]) -> None:
    count = len(cards)
    for index, (caption, formula, note) in enumerate(cards):
        top = FORMULA_BOTTOM - (count - index) * CARD_HEIGHT - (count - index - 1) * CARD_GAP
        card = slide.shapes.add_shape(
            MSO_SHAPE.ROUNDED_RECTANGLE, Emu(CARD_LEFT), Emu(top), Emu(CARD_WIDTH), Emu(CARD_HEIGHT)
        )
        card.name = f"Formula card {index + 1}"
        card.adjustments[0] = 0.07
        _flat(card, CARD_FILL)

        inset_x, inset_y = CARD_INSET
        box = slide.shapes.add_textbox(
            Emu(CARD_LEFT + inset_x), Emu(top + inset_y),
            Emu(CARD_WIDTH - 2 * inset_x + 27432), Emu(CARD_HEIGHT - 2 * inset_y + 36576),
        )
        box.name = f"Formula {index + 1}"
        tf = box.text_frame
        _zero_insets(tf)
        tf.word_wrap = True
        tf.vertical_anchor = MSO_ANCHOR.TOP
        _add_paragraph(tf, caption, first=True, size=11.5, color=GREY, space_after=2)
        _add_paragraph(tf, formula, first=False, size=15, color=FORMULA_COLOR, bold=True, italic=True,
                       font="Times New Roman")
        if note:
            _add_paragraph(tf, note, first=False, size=11.5, color=GREY)


def _find_slide_by_title(slides, title: str):
    for slide in slides:
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text_frame.text.strip() == title:
                return slide
    return None


def build(source: Path, out: Path, decor_slide: int | None) -> Path:
    prs = Presentation(str(source))
    slides = list(prs.slides)
    if decor_slide is None:
        template_slide = _find_slide_by_title(slides, TITLE)
        if template_slide is None:
            raise SystemExit(f"No slide titled {TITLE!r} in {source.name}; pass --decor-slide N")
    elif 1 <= decor_slide <= len(slides):
        template_slide = slides[decor_slide - 1]
    else:
        raise SystemExit(f"--decor-slide must be between 1 and {len(slides)} for {source.name}")
    decor = _collect_decor(template_slide)

    _remove_all_slides(prs)
    slide = prs.slides.add_slide(_blank_layout(prs))

    # Same z-order as the source: corner graphic and footer under the content, logo on top.
    for blob, left, top, width, height in decor:
        slide.shapes.add_picture(io.BytesIO(blob), left, top, width, height)
    add_title(slide, TITLE)
    add_steps(slide, STEPS)
    add_formula_cards(slide, FORMULA_CARDS)

    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Prediction Pipeline slide with python-pptx.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE,
                        help="deck that supplies the theme, slide size and logos")
    parser.add_argument("--decor-slide", type=int, default=None,
                        help="1-based slide (presentation order) in --source whose pictures (logos, "
                             "footer) are copied; default: the slide titled TITLE")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output .pptx path")
    args = parser.parse_args(argv)

    if not args.source.is_file():
        print(f"Source deck not found: {args.source}", file=sys.stderr)
        return 1
    out = build(args.source, args.out, args.decor_slide)
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
