import pymupdf

from test_product_refunds import repository
from valenza.gui.family_pdf import payment_groups, write_report


def test_cards_months_deadlines_and_partial_payment_are_person_specific(repository, tmp_path):
    repository.add_instrument('second', 'bank', 'Segunda tarjeta', 'CREDIT_CARD')
    for order_id, instrument, total in [('first', 'card', 10001), ('second', 'second', 6000), ('undated', 'wallet', 5000)]:
        repository.create_order(order_id=order_id, ordered_at='2026-10-01', merchant='Compra '+order_id,
            instrument_id=instrument, original_cents=total, discount_cents=0, charged_cents=total,
            allocations=({'user_id': 'owner', 'amount_cents': 0}, {'user_id': 'mama', 'amount_cents': total}),
            concepts=[dict(description='Producto '+order_id, amount_cents=total, allocations={'mama': total})])
    repository.link_order_to_msi('first', ('2026-10-25', '2026-11-25', '2026-12-25'))
    repository.link_order_to_msi('second', ('2026-11-10', '2026-12-10'))
    repository.record_receipt(payment_id='partial', receivable_id='order:first:mama',
        amount_cents=1000, received_at='2026-10-19')
    statement = repository.family_statement('mama')
    changes = repository.database.connection.total_changes
    groups = payment_groups(statement, repository)
    by_alias = {g['alias']: g for g in groups}
    assert [p['amount_cents'] for p in by_alias['Tarjeta ficticia']['payments']] == [2334, 3334, 3333]
    assert [p['due_date'] for p in by_alias['Segunda tarjeta']['payments']] == ['2026-11-10', '2026-12-10']
    assert by_alias['Billetera ficticia']['payments'][0]['due_date'] is None
    assert sum(p['amount_cents'] for g in groups for p in g['payments']) == statement['remaining_cents'] == 20001
    path = tmp_path / 'tarjetas-y-meses.pdf'
    write_report(statement, path, repository=repository, issued_at='2026-10-19')
    with pymupdf.open(path) as document:
        text = '\n'.join(p.get_text() for p in document)
        assert 'Fecha de corte' in text and 'Por confirmar' in text
        assert '25/10/2026' not in text and 'Último día para pagar' not in text
        assert 'Mensualidades pendientes (incluyen meses futuros)' in text
        assert 'Saldo total pendiente' in text
        assert '$33.34 MXN' in text and '$33.33 MXN' in text
        for index, page in enumerate(document):
            for x0, y0, x1, y1, *_ in page.get_text('blocks'):
                assert 30 <= x0 < x1 <= 582 and 20 <= y0 < y1 <= 782
            page.get_pixmap(matrix=pymupdf.Matrix(1.2, 1.2)).save(tmp_path / f'review-{index}.png')
    assert repository.database.connection.total_changes == changes


def test_undated_installment_stays_undated_and_aliases_do_not_merge():
    rows = [dict(order_id=key, sale_cents=100, paid_cents=0, remaining_cents=100) for key in ('a', 'b')]
    forecasts = [dict(kind='MSI', source_id=key, instrument_id=key, alias='Mismo nombre',
        amount_cents=100, due_date=None, description='Cuota sin fecha') for key in ('a', 'b')]
    groups = payment_groups(dict(rows=rows, forecasts=forecasts))
    assert len(groups) == 2
    assert all(len(g['payments']) == 1 and g['payments'][0]['due_date'] is None for g in groups)
