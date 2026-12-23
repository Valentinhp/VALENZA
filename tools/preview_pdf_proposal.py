"""Synthetic, standalone layout proposal. Does not modify the live PDF exporter."""
from pathlib import Path

import pymupdf

from valenza.gui import pdf_theme as theme


def generate():
    output = Path('output/pdf')
    output.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    ink, muted, accent = theme.INK, theme.MUTED, theme.TERRACOTTA

    def txt(x, y, value, size=10, bold=False, color=ink):
        page.insert_text((x, y), value, fontsize=size, fontname='hebo' if bold else 'helv', color=color)

    def right(x, y, value, size=10, bold=False, color=ink):
        font = 'hebo' if bold else 'helv'
        txt(x-pymupdf.get_text_length(value, fontsize=size, fontname=font), y, value, size, bold, color)

    def rule(y):
        page.draw_line((42, y), (570, y), color=theme.RULE, width=.6)

    def box(y, h):
        page.draw_rect(pymupdf.Rect(42, y, 570, y+h), color=None, fill=theme.CREAM)

    def new_page(section):
        nonlocal page
        page = document.new_page(width=612, height=792)
        theme.page_header(page, 'ESTADO DE CUENTA', 'Emisión: 10/2026', '19/10/2026')
        txt(42, 102, 'VISTA PREVIA / DATOS FICTICIOS', 8, True, accent)
        right(570, 102, section, 8, color=muted)

    page = None
    new_page('01 / TU PAGO DEL PERIODO')
    txt(42, 137, 'Mariana', 25, True)
    right(570, 135, 'Octubre de 2026', 11, color=muted)
    box(155, 78)
    txt(56, 177, 'Pendiente de los periodos actuales', 11, True, accent)
    txt(56, 214, '$550.00 MXN', 29, True, accent)
    txt(350, 180, 'Próxima fecha límite', 9, color=muted)
    txt(350, 202, '20 de octubre', 16, True)
    txt(350, 220, 'Tarjeta B / $200.00 MXN', 9, color=muted)
    txt(42, 255, 'Qué pagar y hasta cuándo', 13, True)
    box(269, 26)
    for x, label in [(52, 'Tarjeta'), (158, 'Periodo de corte'), (322, 'Fecha límite'), (462, 'Pendiente')]:
        txt(x, 286, label, 9, True)
    for y, card, period, due, value in [
        (318, 'Tarjeta A', '16 sep. - 15 oct.', '25 oct. 2026', '$350.00'),
        (351, 'Tarjeta B', '6 sep. - 5 oct.', '20 oct. 2026', '$200.00'),
    ]:
        txt(52, y, card, 10, True)
        txt(158, y, period)
        txt(322, y, due)
        right(558, y, value, 11, True)
        rule(y+12)
    txt(42, 386, 'Los importes ya descuentan los abonos aplicados a cada compra.', 9, color=muted)

    def card_detail(y, name, deadline, product, pieces, total, installment, payment, balance):
        box(y, 30)
        txt(54, y+20, name, 12, True)
        right(558, y+20, 'Pagar a más tardar el '+deadline, 10, True, accent)
        txt(52, y+51, product, 11, True)
        unit = 'pieza' if pieces == '1' else 'piezas'
        txt(52, y+69, f'{pieces} {unit} en la compra  /  Total a tu cargo: {total} MXN', 9, color=muted)
        txt(52, y+91, 'Mensualidad 2 de 3', 9, color=muted)
        txt(52, y+109, installment+' MXN', 12, True)
        txt(231, y+91, 'Abonos del periodo', 9, color=muted)
        txt(231, y+109, payment+' MXN', 12, True)
        txt(419, y+91, 'Pendiente', 9, color=muted)
        txt(419, y+109, balance+' MXN', 12, True, accent)
        rule(y+122)

    card_detail(409, 'Tarjeta A', '25/10/2026', 'Compra A-001 / Organizadores de cocina', '2', '$1,200.00', '$400.00', '$50.00', '$350.00')
    card_detail(550, 'Tarjeta B', '20/10/2026', 'Compra B-001 / Audífonos inalámbricos', '1', '$900.00', '$300.00', '$100.00', '$200.00')
    txt(42, 703, 'Meses futuros y saldos por confirmar: consulta la siguiente página.', 9, color=muted)

    new_page('02 / LO QUE VIENE DESPUÉS')
    txt(42, 137, 'Saldo y próximos pagos', 23, True)
    txt(42, 160, 'El saldo total incluye otros periodos y cantidades pendientes de clasificar.', 10, color=muted)
    box(180, 80)
    for x, label, value in [(55, 'Periodo actual', '$550.00'), (229, 'Meses futuros', '$700.00'), (402, 'Sin fecha confirmada', '$180.00')]:
        txt(x, 202, label, 9, color=muted)
        txt(x, 226, value, 20, True)
    txt(55, 247, 'Saldo total pendiente: $1,430.00 MXN', 10, True, accent)
    txt(42, 292, 'Mensualidades futuras', 14, True)
    txt(42, 311, 'No corresponden al pago del periodo actual. Ya forman parte del saldo total.', 9, color=muted)
    box(324, 26)
    for x, label in [(52, 'Mes'), (151, 'Tarjeta / cuota'), (345, 'Fecha límite'), (480, 'Importe')]:
        txt(x, 341, label, 9, True)
    for y, card, due, value in [(372, 'Tarjeta B / 3 de 3', '20/11/2026', '$300.00'), (403, 'Tarjeta A / 3 de 3', '25/11/2026', '$400.00')]:
        txt(52, y, 'Noviembre')
        txt(151, y, card)
        txt(345, y, due)
        right(558, y, value, 10, True)
        rule(y+10)
    txt(52, 435, 'Total previsto de noviembre', 10, True)
    right(558, 435, '$700.00 MXN', 11, True, accent)
    txt(42, 475, 'Pendiente de confirmar', 13, True)
    txt(42, 496, 'Tarjeta A / Compra A-002 / Papelería / 3 piezas / $180.00 MXN', 10)
    txt(42, 514, 'Falta confirmar el periodo y la fecha límite. No se suma a los $550.00 actuales.', 9, color=muted)
    rule(529)
    txt(42, 555, 'Tus abonos recientes', 13, True)
    txt(42, 576, '18/10/2026 / Transferencia recibida: $150.00 MXN', 10, True)
    txt(42, 595, 'Aplicación: $50.00 a la compra A-001 y $100.00 a la compra B-001.', 9, color=muted)
    txt(42, 612, 'Estos abonos ya están descontados en los pendientes de la primera página.', 9, color=muted)
    rule(627)
    txt(42, 653, 'Suscripciones previstas', 13, True)
    txt(42, 674, 'Tarjeta B / Servicio de ejemplo / Próximo cargo: 05/11/2026 / $99.00 MXN', 9)
    txt(42, 692, 'Cargo todavía no generado. No se incluye en el saldo pendiente de $1,430.00.', 9, color=muted)
    for number, page in enumerate(document, 1):
        theme.page_footer(page, number, len(document))
    document.set_metadata({'title': 'Valenza - Propuesta de estado de cuenta', 'creator': 'Valenza', 'subject': 'Vista previa con datos ficticios'})
    path = output / 'valenza-preview-organizacion.pdf'
    document.save(path, deflate=True)
    for index, page in enumerate(document, 1):
        for x0, y0, x1, y1, *_ in page.get_text('blocks'):
            assert 30 <= x0 < x1 <= 582 and 20 <= y0 < y1 <= 782
        page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).save(output / f'valenza-preview-{index}.png')
    assert 350+200 == 550 and 550+700+180 == 1430
    document.close()
    print(path.resolve())


if __name__ == '__main__':
    generate()
