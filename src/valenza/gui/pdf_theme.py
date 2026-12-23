"""Shared letter-size page furniture for Valenza documents."""
from pathlib import Path

PAGE_WIDTH, PAGE_HEIGHT = 612, 792
LEFT, RIGHT, BOTTOM = 42, 570, 730
INK = (0.161, 0.153, 0.141)
MUTED = (0.42, 0.40, 0.37)
TERRACOTTA = (0.78, 0.42, 0.27)
ORDER_BAND = (0.70, 0.29, 0.16)
CREAM = (0.97, 0.95, 0.92)
RULE = (0.88, 0.84, 0.79)


def page_header(page, title, period, issued):
    import pymupdf
    logo = Path(__file__).parent / 'assets/monograma.png'
    page.insert_image(pymupdf.Rect(LEFT-5, 20, LEFT+47, 72), filename=str(logo))
    page.insert_text((LEFT+52, 47), 'Valenza', fontsize=25, fontname='hebo', color=INK)
    page.insert_text((LEFT+53, 60), 'Finanzas compartidas', fontsize=10, color=TERRACOTTA)
    page.insert_text((RIGHT-145, 34), title, fontsize=8, fontname='hebo', color=MUTED)
    page.insert_text((RIGHT-145, 47), period, fontsize=8, color=MUTED)
    page.insert_text((RIGHT-145, 60), 'Emitido: '+issued, fontsize=8, color=MUTED)
    page.draw_line((LEFT, 77), (RIGHT, 77), color=RULE, width=.6)
    page.draw_line((LEFT, 77), (LEFT+55, 77), color=TERRACOTTA, width=2.5)


def page_footer(page, number, total):
    page.draw_line((LEFT, 752), (RIGHT, 752), color=RULE, width=.5)
    page.insert_text((LEFT, 770), 'Valenza', fontsize=9, fontname='hebo', color=INK)
    page.insert_text((LEFT+44, 770), '| Finanzas compartidas', fontsize=8, color=TERRACOTTA)
    value = f'{number} / {total}'
    import pymupdf
    page.insert_text((RIGHT-pymupdf.get_text_length(value, fontsize=8), 770), value, fontsize=8, color=MUTED)
