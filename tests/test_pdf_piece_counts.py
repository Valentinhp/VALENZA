import pymupdf
import pytest

from valenza.gui.family_pdf import write_report


@pytest.mark.parametrize('manual', [False, True])
def test_pdf_preserves_two_pieces_from_purchase(tmp_path, manual):
    products = [dict(description='Organizadores de cocina', quantity=2, unit=5000,
                     allocations={'mama': 10000})]
    class Repository:
        def get_order(self, order_id):
            return dict(manual_concepts=[dict(description=products[0]['description'],
                        amount_cents=10000, allocations={'mama': 10000})] if manual else [],
                        import_evidence={'products': products}, product_refunds=[])

    statement = dict(person='Persona de ejemplo', remaining_cents=10000,
                     assigned_cents=10000, paid_cents=0, rows=[dict(
                         order_id='example', user_id='mama', sale_cents=10000,
                         participant_role='FAMILY', concepts=[], receipts=[])])
    path = tmp_path / 'piezas.pdf'
    write_report(statement, path, repository=Repository(), issued_at='2026-10-19')
    with pymupdf.open(path) as document:
        page = next(p for p in document if 'Organizadores de cocina' in p.get_text())
        assert 'Piezas' in page.get_text()
        assert any(w[4]=='2' and 364<=w[0]<=424 for w in page.get_text('words'))
        assert '$100.00 MXN' in page.get_text()
        page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5)).save(tmp_path / 'piezas.png')
