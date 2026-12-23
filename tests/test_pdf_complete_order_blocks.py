from datetime import date

import pymupdf
import pytest

from valenza.gui.family_pdf import final_concepts,write_report
from valenza.gui.pdf_report import Layout
from valenza.gui.pdf_statement import build_statement


@pytest.mark.parametrize('start',[108,650])
def test_measured_order_is_rendered_once_even_when_rows_are_an_iterator(start,tmp_path):
    layout = Layout(date(2026,10,20))
    layout.new_page()
    layout.y = start
    rows = iter([('Producto completo','2','$200.00 MXN')])
    calls = []
    def draw(p):
        calls.append(True)
        p.card('Tarjeta de ejemplo / Pedido 1')
        p.table(['Producto','Piezas','Total'],[322,60,146],rows)
        p.paragraph('Total de este pedido: $200.00 MXN')
    try:
        layout.keep_block(draw)
        text = '\n'.join(p.get_text() for p in layout.document)
        assert len(calls)==1
        assert 'Producto completo' in text and 'Total de este pedido: $200.00 MXN' in text
        order_page = next(p for p in layout.document if 'Pedido 1' in p.get_text())
        assert 'Producto completo' in order_page.get_text()
        layout.document.save(tmp_path/'bloque.pdf')
        order_page.get_pixmap(matrix=pymupdf.Matrix(1.2,1.2)).save(tmp_path/'bloque.png')
    finally:
        layout.document.close()


def test_missing_product_detail_preserves_order_amount_and_payment_status(tmp_path):
    row = dict(order_id='synthetic-only',source_name='Comercio de ejemplo',source_date='2026-10-01',
               sale_cents=20000,paid_cents=5000,remaining_cents=15000,receipts=[dict(received_at='2026-10-10',amount_cents=5000)])
    statement = dict(person='Persona de ejemplo',rows=[row],assigned_cents=20000,paid_cents=5000,remaining_cents=15000)
    model = build_statement(statement,None,date(2026,10,20),lambda *_:[])
    record = model['groups'][0]['records'][0]
    assert record['concepts']==[dict(description='Detalle de productos no registrado',amount_cents=20000)]
    # Historical records can contain a product with a blank description.
    row['concepts'] = [dict(description='  ',amount_cents=20000)]
    path = tmp_path/'sin-detalle.pdf'
    write_report(statement,path,issued_at='2026-10-20')
    with pymupdf.open(path) as document:
        body = '\n'.join(p.get_text() for p in document).split('Resumen general',1)[0]
        assert 'Pedido 1' in body and 'Producto sin nombre registrado' in body
        assert 'Comercio de ejemplo' in body
        assert 'Total de este pedido: $200.00 MXN' in body
        assert 'Estado: Pago parcial' in body
        assert 'Te falta pagar de este pedido: $150.00 MXN' in body


def test_every_synthetic_order_in_dashboard_has_a_complete_body(tmp_path):
    rows = []
    for index in range(10):
        description = 'Artículo de ejemplo '+str(index+1)+' con descripción amplia para revisar los saltos de página'
        rows.append(dict(order_id=f'synthetic-{index}',source_name='Comercio de ejemplo',source_date=f'2026-10-{index+1:02}',
            sale_cents=20000,paid_cents=0,remaining_cents=20000,receipts=[],concepts=[dict(description=description,amount_cents=20000,quantity=2)]))
    statement = dict(person='Persona de ejemplo',rows=rows,assigned_cents=200000,paid_cents=0,remaining_cents=200000)
    path = tmp_path/'varios-pedidos.pdf'
    write_report(statement,path,issued_at='2026-10-20')
    with pymupdf.open(path) as document:
        text = '\n'.join(p.get_text() for p in document)
        body,dashboard = text.split('Resumen general',1)
        assert body.count('Total de este pedido: $200.00 MXN')==10
        for index in range(10):
            label = f'Pedido {index+1}'
            assert label in body and label in dashboard
            pages = [p for p in document if f'Artículo de ejemplo {index+1} con' in p.get_text()]
            assert len(pages)==1
            assert label in pages[0].get_text()
            assert 'Total de este pedido: $200.00 MXN' in pages[0].get_text()
        for page in document:
            for x0,y0,x1,y1,*_ in page.get_text('blocks'):
                assert 30<=x0<x1<=582 and 20<=y0<y1<=782
