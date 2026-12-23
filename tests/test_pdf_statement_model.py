from datetime import date

import pymupdf
import pytest

from test_product_refunds import repository
from valenza.gui.family_pdf import final_concepts, write_report
from valenza.gui.pdf_statement import build_statement, month_date, period_for_due


def test_refund_difference_is_separate_from_products_and_msi(repository, tmp_path):
    from test_product_refunds import purchase_args
    from valenza.gui.pdf_report import dashboard_summary
    args = purchase_args(status='ACCREDITED')
    args.update(purchase_mode='MSI', financing_specs=('2026-11-05', '2026-12-05', '2027-01-05'))
    repository.create_order(**args)
    before = repository.database.connection.total_changes
    statement = repository.family_statement('mama')
    projection = build_statement(statement, repository, date(2026,10,20), final_concepts)
    record = projection['groups'][0]['records'][0]
    assert record['concepts'] == []
    assert len(record['adjustments']) == 1
    assert record['adjustments'][0]['amount_cents'] == 2122
    assert record['adjustments'][0]['description'] == 'Diferencia asumida'
    assert record['adjustments'][0]['quantity'] is None
    assert sum(e['amount_cents'] for e in record['entries'] if not e['is_adjustment']) == 0
    assert sum(e['amount_cents'] for e in record['entries'] if e['is_adjustment']) == 2122
    assert not [f for f in statement['forecasts'] if f['kind']=='MSI']
    summary = dashboard_summary(statement, projection['groups'])
    assert summary['products'] == summary['pieces'] == 0
    assert summary['orders'] == 1
    assert summary['remaining_cents'] == 2122
    path = tmp_path / 'difference-separate.pdf'
    write_report(statement, path, repository=repository, issued_at='2026-10-20')
    with pymupdf.open(path) as document:
        text = ''.join(p.get_text() for p in document)
        assert 'Diferencias asumidas / Fuera de productos y mensualidades' in text
        assert 'Te falta pagar de este pedido: $21.22 MXN' in text
        assert 'Mensualidades pendientes' not in text
        document[0].get_pixmap().save(tmp_path / 'difference-separate.png')
    assert repository.database.connection.total_changes == before


def test_refund_difference_does_not_inflate_other_products_or_monthly_amount(repository):
    from test_product_refunds import purchase_args
    args = purchase_args(status='ACCREDITED')
    args['allocations'] = ({'user_id':'owner','amount_cents':0}, {'user_id':'mama','amount_cents':60287})
    for product in args['import_evidence']['products']:
        product['allocations'] = {'owner':0, 'mama':product['quantity']*product['unit']}
    args.update(purchase_mode='MSI', financing_specs=('2026-11-05', '2026-12-05', '2027-01-05'))
    repository.create_order(**args)
    statement = repository.family_statement('mama')
    projection = build_statement(statement, repository, date(2026,10,20), final_concepts)
    record = projection['groups'][0]['records'][0]
    assert len(record['concepts']) == 4
    assert sum(c['amount_cents'] for c in record['concepts']) == 39508
    assert sum(c['amount_cents'] for c in record['adjustments']) == 2122
    monthly = [e for e in record['entries'] if not e['is_adjustment']]
    assert [e['full_cents'] for e in monthly] == [13170,13169,13169]
    assert sum(e['amount_cents'] for e in record['entries']) == statement['remaining_cents'] == 41630
    assert sum(f['amount_cents'] for f in statement['forecasts'] if f['kind']=='MSI') == 39508


def purchase(repo, identity, day, amount=12000):
    repo.create_order(order_id=identity, ordered_at=day, merchant='Comercio '+identity,
        instrument_id='card', original_cents=amount, charged_cents=amount, discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':amount}),
        concepts=[dict(description='Producto '+identity, amount_cents=amount, allocations={'mama':amount})])


def model(repo, day):
    statement = repo.family_statement('mama')
    return build_statement(statement,repo,date.fromisoformat(day),final_concepts)


def test_discounted_msi_matches_bank_schedule_and_every_person_forecast(repository,tmp_path):
    repository.create_order(order_id='discount-msi', ordered_at='2026-10-01', merchant='Compra con descuento',
        instrument_id='card', original_cents=245455, discount_cents=26345, charged_cents=219110,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':245455}),
        concepts=[dict(description='Producto sintético',amount_cents=245455,allocations={'mama':245455})],
        purchase_mode='MSI',financing_specs=('2026-11-05','2026-12-05','2027-01-05','2027-02-05'))
    statement = repository.family_statement('mama')
    projection = model(repository,'2026-10-20')
    record = projection['groups'][0]['records'][0]
    bank = repository.list_installments('card')
    expected = [54778,54778,54777,54777]
    assert [r['principal_cents'] for r in bank] == expected
    family_expected=[61364,61364,61364,61363]
    assert [f['amount_cents'] for f in statement['forecasts'] if f['kind']=='MSI'] == family_expected
    assert [e['full_cents'] for e in record['entries'] if not e['outside_msi']] == family_expected
    assert record['unfinanced_cents'] == 0
    assert sum(e['amount_cents'] for e in record['entries']) == statement['remaining_cents'] == 245455
    path = tmp_path/'discounted-msi.pdf'
    write_report(statement,path,repository=repository,issued_at='2026-10-20')
    with pymupdf.open(path) as document:
        text=''.join(page.get_text() for page in document)
        assert '$613.64 MXN' in text and '$613.63 MXN' in text
        assert 'Sus cuotas conservan el importe acordado' in text
        document[0].get_pixmap().save(tmp_path/'discounted-msi.png')


def test_purchase_after_cut_is_future_and_partial_receipts_reduce_current_cycle(repository,tmp_path):
    repository.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=25)
    purchase(repository,'current','2026-10-01')
    purchase(repository,'future','2026-10-16',7000)
    repository.record_receipt(payment_id='p',receivable_id='order:current:mama',amount_cents=5000,received_at='2026-10-18')
    changes = repository.database.connection.total_changes
    result = model(repository,'2026-10-19')
    assert result['totals'] == dict(current=7000,overdue=0,future=7000,undated=0)
    records = {r['id']:r for g in result['groups'] for r in g['records']}
    current = records['current']['entries'][0]
    assert current['due_date'] == '2026-10-25'
    assert current['period'] == (date(2026,9,16),date(2026,10,15))
    assert current['cut_date'] == '2026-10-15'
    assert (current['full_cents'],current['paid_cents'],current['amount_cents']) == (12000,5000,7000)
    assert records['future']['entries'][0]['due_date'] == '2026-11-25'
    assert model(repository,'2026-10-26')['totals']['overdue'] == 0
    assert model(repository,'2026-11-01')['totals']['overdue'] == 7000
    assert sum(model(repository,'2026-10-26')['totals'].values()) == 14000
    write_report(repository.family_statement('mama'),tmp_path/'calendario.pdf',repository=repository,issued_at='2026-10-19')
    assert repository.database.connection.total_changes == changes


def test_installments_use_person_amount_and_cent_residuals_not_bank_charge(repository):
    purchase(repository,'msi','2026-10-01',10001)
    repository.link_order_to_msi('msi',('2026-10-25','2026-11-25','2026-12-25'))
    repository.record_receipt(payment_id='p',receivable_id='order:msi:mama',amount_cents=4000,received_at='2026-10-19')
    result = model(repository,'2026-10-19')
    entries = result['groups'][0]['entries']
    assert [e['full_cents'] for e in entries] == [3334,3334,3333]
    assert [e['paid_cents'] for e in entries] == [3334,666,0]
    assert result['totals'] == dict(current=0,overdue=0,future=6001,undated=0)
    assert sum(e['amount_cents'] for e in entries) == 6001


def test_paid_previous_month_msi_is_not_listed_as_pending_in_pdf(repository,tmp_path):
    repository.create_order(order_id='paid-previous-month',ordered_at='2026-09-01',merchant='Compra MSI pagada',
        instrument_id='card',original_cents=9000,charged_cents=9000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':9000}),
        purchase_mode='MSI',financing_specs=('2026-10-25','2026-11-25','2026-12-25'))
    account=next(a for a in repository.person_receipt_accounts('mama',include_future=True)
        if a['order_id']=='paid-previous-month')
    first=next(item for item in repository.list_installments('card')
        if item['order_id']=='paid-previous-month' and item['number']==1)
    repository.record_global_receipt(payment_id='october-payment',user_id='mama',amount_cents=3000,
        received_at='2026-10-31',applications={account['receivable_id']:3000},
        expected_balances={account['receivable_id']:account['remaining_cents']},include_future=True,
        installment_targets={account['receivable_id']:{first['id']:3000}})

    statement=repository.family_statement('mama')
    result=build_statement(statement,repository,date(2026,11,2),final_concepts)
    record=result['groups'][0]['records'][0]
    assert [(entry['label'],entry['amount_cents']) for entry in record['entries'] if entry['amount_cents']]==[
        ('Mensualidad 2 de 3',3000),('Mensualidad 3 de 3',3000)]
    path=tmp_path/'cuota-pagada-no-pendiente.pdf'
    write_report(statement,path,repository=repository,issued_at='2026-11-02')
    with pymupdf.open(path) as document:
        text=''.join(page.get_text() for page in document)
        assert 'Mensualidad 1 de 3' not in text
        assert 'Mensualidad 2 de 3' in text
        assert 'Pago del 31/10/2026' in text


def test_undated_and_paid_records_do_not_become_current_debt(repository):
    purchase(repository,'undated','2026-10-01',5000)
    purchase(repository,'paid','2026-10-01',1000)
    repository.record_receipt(payment_id='p',receivable_id='order:paid:mama',amount_cents=1000,received_at='2026-10-18')
    result = model(repository,'2026-10-19')
    assert result['totals'] == dict(current=0,overdue=0,future=0,undated=5000)
    assert result['receipts'][0]['applications'][0]['source'] == 'paid'


def test_calendar_revision_keeps_existing_cut_and_saved_installment_calendar(repository):
    repository.save_instrument_calendar(calendar_id='old',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=25)
    purchase(repository,'msi','2026-10-01',9000)
    repository.link_order_to_msi('msi',('2026-10-25','2026-11-25','2026-12-25'))
    repository.save_instrument_calendar(calendar_id='new',instrument_id='card',effective_from='2026-11-01',closing_day=20,due_day=5)
    result = model(repository,'2026-11-02')
    assert result['totals'] == dict(current=3000,overdue=3000,future=3000,undated=0)
    assert result['groups'][0]['entries'][1]['period'] == (date(2026,10,16),date(2026,11,15))


def test_period_boundaries_year_and_short_month():
    calendar = dict(closing_day=31,due_day=5)
    assert period_for_due(date(2027,1,5),calendar) == (date(2026,12,1),date(2026,12,31))
    assert period_for_due(date(2028,3,5),calendar) == (date(2028,2,1),date(2028,2,29))
    assert period_for_due(date(2028,3,6),calendar) is None
    assert month_date(date(2026,12,1),1,31) == date(2027,1,31)


def test_mp_credit_card_purchase_without_calendar_is_kept_in_purchase_month(repository,tmp_path):
    repository.add_instrument('mp-card','bank','Mercado Pago','CREDIT_CARD')
    repository.create_order(order_id='mp-purchase',ordered_at='2026-10-10',merchant='Pedido MP',
        instrument_id='mp-card',original_cents=12345,charged_cents=12345,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':12345}),
        concepts=[dict(description='Producto MP',amount_cents=12345,allocations={'mama':12345})])
    path=tmp_path/'mp-periodo.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-20',
                 repository=repository,personal_as_of=date(2026,10,1))
    with pymupdf.open(path) as document:
        text=''.join(page.get_text() for page in document)
        assert 'Pedido MP' not in text  # The PDF names records numerically.
        assert 'Mercado Pago / Pedido 1' in text
        assert 'Producto MP' in text
        assert '$123.45 MXN' in text
        assert 'Sin pedidos registrados.' not in text


def test_pdf_orders_purchases_by_date_without_reordering_products(repository,tmp_path):
    repository.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=25)
    for identity,day in [('a-last','2026-10-10'),('m-middle','2026-10-05'),('z-first','2026-10-02')]:
        repository.create_order(order_id=identity,ordered_at=day,merchant=identity,instrument_id='card',
            original_cents=1000,charged_cents=1000,discount_cents=0,
            allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':1000}),
            concepts=[dict(description='Zeta producto '+identity,amount_cents=600,allocations={'mama':600}),
                      dict(description='Alfa producto '+identity,amount_cents=400,allocations={'mama':400})])
    statement = repository.family_statement('mama')
    before = repository.database.connection.total_changes
    result = model(repository,'2026-10-19')
    assert [r['id'] for r in result['groups'][0]['records']] == ['z-first','m-middle','a-last']
    path = tmp_path/'fechas.pdf'
    write_report(statement,path,issued_at='2026-10-19',repository=repository)
    with pymupdf.open(path) as document:
        text = '\n'.join(page.get_text() for page in document)
        assert text.index('Pedido 1') < text.index('Pedido 2') < text.index('Pedido 3')
        for identity,day in [('a-last','10/10/2026'),('m-middle','05/10/2026'),('z-first','02/10/2026')]:
            assert 'Fecha de compra: '+day in text
            assert text.index('Zeta producto '+identity) < text.index('Alfa producto '+identity)
        for page in document:
            for x0,y0,x1,y1,*_ in page.get_text('blocks'):
                assert 30<=x0<x1<=582 and 20<=y0<y1<=782
    assert repository.database.connection.total_changes == before


def test_purchase_dates_missing_last_and_same_date_ties_are_stable():
    rows = [dict(order_id=key,source_date=day,sale_cents=100,paid_cents=0,receipts=[],
                 concepts=[dict(description=key,amount_cents=100)])
            for key,day in [('missing',None),('b','2026-10-02'),('a','2026-10-02'),('invalid','sin fecha')]]
    statement = dict(rows=rows,remaining_cents=400)
    result = build_statement(statement,None,date(2026,10,19),final_concepts)
    assert [r['id'] for r in result['groups'][0]['records']] == ['a','b','invalid','missing']
    assert result['totals']['undated'] == 400


def test_user_without_payment_dates_sees_real_debt_and_products_at_the_front(repository,tmp_path):
    purchase(repository,'sin-calendario','2026-10-02',12000)
    repository.record_receipt(payment_id='p',receivable_id='order:sin-calendario:mama',amount_cents=2000,received_at='2026-10-18')
    before = repository.database.connection.total_changes
    path = tmp_path/'usuario-sin-fechas.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-19',repository=repository)
    with pymupdf.open(path) as document:
        first = document[0].get_text()
        assert 'Saldo total pendiente' in first
        assert '$100.00 MXN' in first
        assert 'Pendiente de los periodos actuales' not in first
        assert 'Sin pagos actuales' not in first
        assert 'Producto sin-calendario' in first
        assert '02/10/2026' in first
        assert 'Fecha de corte: Por confirmar' in first
        assert 'Total a tu cargo: $120.00 MXN' in first
        assert 'Ya pagaste: $20.00 MXN' in first
        for index,page in enumerate(document):
            for x0,y0,x1,y1,*_ in page.get_text('blocks'):
                assert 30<=x0<x1<=582 and 20<=y0<y1<=782
            page.get_pixmap(matrix=pymupdf.Matrix(1.3,1.3)).save(tmp_path/f'sin-fechas-{index}.png')
    assert repository.database.connection.total_changes == before


def test_future_only_balance_is_not_presented_as_zero(repository,tmp_path):
    purchase(repository,'futuro','2026-10-01',9000)
    repository.link_order_to_msi('futuro',('2026-11-25','2026-12-25','2027-01-25'))
    path = tmp_path/'futuro.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-19',repository=repository)
    with pymupdf.open(path) as document:
        first = document[0].get_text()
        assert 'Saldo total pendiente' in first and '$90.00 MXN' in first
        assert 'Pendiente de los periodos actuales' not in first
        assert 'Producto futuro' in first
        assert 'Mensualidades pendientes (incluyen meses futuros)' in first
        assert '25/11/2026' not in first


def test_actual_current_and_unclassified_debt_both_remain_visible(repository,tmp_path):
    purchase(repository,'current-msi','2026-10-01',9000)
    repository.link_order_to_msi('current-msi',('2026-10-25','2026-11-25','2026-12-25'))
    purchase(repository,'sin-fecha','2026-10-02',6000)
    path = tmp_path/'mixto.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-19',repository=repository)
    with pymupdf.open(path) as document:
        first = document[0].get_text()
        assert 'Saldo total pendiente' in first and '$150.00 MXN' in first
        assert '$30.00 MXN' in first


def test_friendly_order_numbers_replace_internal_ids_in_detail_future_and_payments(repository,tmp_path):
    ids = ['c8b63452-10ac-4eed-9fee-example1','d7a81273-33bd-4ffd-8aaa-example2']
    repository.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=25)
    for index,identity in enumerate(ids):
        repository.create_order(order_id=identity,ordered_at=f'2026-10-0{index+1}',merchant='Tienda de ejemplo',instrument_id='card',
            original_cents=12000,charged_cents=12000,discount_cents=0,
            allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':12000}),
            concepts=[dict(description=f'Producto {index+1}',amount_cents=12000,allocations={'mama':12000})])
        repository.link_order_to_msi(identity,('2026-10-25','2026-11-25','2026-12-25'))
    repository.record_receipt(payment_id='payment',receivable_id='order:'+ids[0]+':mama',amount_cents=1000,received_at='2026-10-18')
    path = tmp_path/'pedidos-sencillos.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-19',repository=repository)
    with pymupdf.open(path) as document:
        text = '\n'.join(page.get_text() for page in document)
        assert all(identity not in text for identity in ids)
        assert 'Pedido 1' in text and 'Pedido 2' in text
        assert 'Fecha de corte' in text and '15/10/2026' in text
        assert 'Último día para pagar' not in text and '25/10/2026' not in text
        assert text.index('Pedido 1') < text.index('Pedido 2')
        payments = text.split('Pagos registrados',1)[1]
        assert 'Pedido 1' in payments
        for page in document:
            for x0,y0,x1,y1,*_ in page.get_text('blocks'):
                assert 30<=x0<x1<=582 and 20<=y0<y1<=782


def test_order_with_products_totals_and_installments_stays_on_one_page(repository,tmp_path):
    repository.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=25)
    for index in range(4):
        identity = f'block-{index}'
        repository.create_order(order_id=identity,ordered_at=f'2026-10-0{index+1}',merchant='Tienda de ejemplo',instrument_id='card',
            original_cents=6000,charged_cents=6000,discount_cents=0,
            allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':6000}),
            concepts=[dict(description=f'Producto {index+1}-{n}',amount_cents=1000,allocations={'mama':1000}) for n in range(6)])
        repository.link_order_to_msi(identity,('2026-10-25','2026-11-25'))
    path = tmp_path/'pedidos-completos.pdf'
    before = repository.database.connection.total_changes
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-19',repository=repository)
    with pymupdf.open(path) as document:
        for index in range(4):
            pages = [page for page in document if f'Producto {index+1}-0' in page.get_text()]
            assert len(pages)==1
            text = pages[0].get_text()
            assert f'Pedido {index+1}' in text
            assert all(f'Producto {index+1}-{n}' in text for n in range(6))
            assert 'Te falta pagar de este pedido: $60.00 MXN' in text
            assert 'Mensualidad 1 de 2' in text and 'Mensualidad 2 de 2' in text
            assert '15/10/2026' in text and '15/11/2026' in text
        assert all('Último día para pagar' not in page.get_text() for page in document)
    assert repository.database.connection.total_changes==before


@pytest.mark.parametrize('payments,state,pending',[
    ([], 'Pendiente de pago',20000),
    ([('2026-10-10',5000)],'Pago parcial',15000),
    ([('2026-10-10',5000),('2026-10-18',15000)],'Pagado el 18/10/2026',0),
])
def test_order_summary_shows_paid_status_amounts_and_actual_receipt_dates(repository,tmp_path,payments,state,pending):
    purchase(repository,'status','2026-10-01',20000)
    for index,(day,value) in enumerate(payments):
        repository.record_receipt(payment_id=f'p{index}',receivable_id='order:status:mama',amount_cents=value,received_at=day)
    before = repository.database.connection.total_changes
    path = tmp_path/'estado-pedido.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-19',repository=repository)
    with pymupdf.open(path) as document:
        page = next(p for p in document if 'Producto status' in p.get_text())
        text = page.get_text()
        assert 'Total de este pedido: $200.00 MXN' in text
        assert 'Estado: '+state in text
        if pending:
            assert 'Te falta pagar de este pedido: '+f'${pending/100:,.2f} MXN' in text
        else:
            assert 'Te falta pagar de este pedido:' not in text
        if not payments:
            assert 'Sin pagos registrados.' in text
            assert 'Pagado el' not in text
        for day,value in payments:
            assert 'Pago del '+date.fromisoformat(day).strftime('%d/%m/%Y')+': '+f'${value/100:,.2f} MXN' in text
        for index,p in enumerate(document):
            for x0,y0,x1,y1,*_ in p.get_text('blocks'):
                assert 30<=x0<x1<=582 and 20<=y0<y1<=782
            p.get_pixmap(matrix=pymupdf.Matrix(1.2,1.2)).save(tmp_path/f'estado-{index}.png')
    assert repository.database.connection.total_changes==before


def test_final_dashboard_counts_orders_products_pieces_and_balances_once(repository,tmp_path):
    from valenza.gui.pdf_report import dashboard_summary
    for identity,amount,concepts in [
        ('a',20000,[dict(description='Artículo A',quantity=2,amount_cents=10000,allocations={'mama':10000}),
                    dict(description='Artículo B',amount_cents=10000,allocations={'mama':10000})]),
        ('b',30000,[dict(description='Artículo C',quantity=3,amount_cents=30000,allocations={'mama':30000})]),
        ('c',10000,[dict(description='Artículo D',quantity=1,amount_cents=10000,allocations={'mama':10000})]),
    ]:
        repository.create_order(order_id=identity,ordered_at='2026-10-01',merchant='Ejemplo',instrument_id='card',
            original_cents=amount,charged_cents=amount,discount_cents=0,concepts=concepts,
            allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':amount}))
    repository.link_order_to_msi('a',('2026-10-25','2026-11-25','2026-12-25'))
    repository.record_receipt(payment_id='partial',receivable_id='order:a:mama',amount_cents=5000,received_at='2026-10-18')
    repository.record_receipt(payment_id='full',receivable_id='order:b:mama',amount_cents=30000,received_at='2026-10-18')
    statement = repository.family_statement('mama')
    before = repository.database.connection.total_changes
    projection = model(repository,'2026-10-19')
    data = dashboard_summary(statement,projection['groups'])
    assert (data['orders'],data['products'],data['pieces'],data['unknown_quantities']) == (3,4,6,1)
    assert data['states'] == dict(paid=1,partial=1,unpaid=1)
    assert (data['total_cents'],data['paid_cents'],data['remaining_cents']) == (60000,35000,25000)
    path = tmp_path/'dashboard.pdf'
    write_report(statement,path,repository=repository,issued_at='2026-10-19')
    with pymupdf.open(path) as document:
        text = '\n'.join(p.get_text() for p in document)
        final = text.split('Resumen general',1)[1]
        assert all(label in final for label in ('Totales por pedido','Totales por tarjeta','Productos y conceptos','Piezas registradas'))
        assert all(value in final for value in ('$600.00 MXN','$350.00 MXN','$250.00 MXN'))
        assert 'Pagados: 1' in final and 'Con abonos: 1' in final and 'Sin pagos: 1' in final
        assert '1 producto o concepto sin cantidad' in final
        for index,page in enumerate(document):
            for x0,y0,x1,y1,*_ in page.get_text('blocks'):
                assert 30<=x0<x1<=582 and 20<=y0<y1<=782
            if 'Resumen general' in page.get_text():
                page.get_pixmap(matrix=pymupdf.Matrix(1.3,1.3)).save(tmp_path/f'dashboard-{index}.png')
    assert repository.database.connection.total_changes==before


def test_paid_order_keeps_its_recorded_cut_date(repository,tmp_path):
    repository.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=25)
    purchase(repository,'paid','2026-10-01',20000)
    repository.record_receipt(payment_id='p',receivable_id='order:paid:mama',amount_cents=20000,received_at='2026-10-18')
    path = tmp_path/'pagado-con-corte.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-10-20',repository=repository)
    with pymupdf.open(path) as document:
        text = '\n'.join(p.get_text() for p in document)
        assert 'Fecha de corte: 15/10/2026' in text
        assert 'Estado: Pagado el 18/10/2026' in text


def test_pdf_contains_only_selected_cut_month_even_when_prior_period_is_partial(repository,tmp_path):
    repository.save_instrument_calendar(calendar_id='pdf-calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=15,due_day=25)
    purchase(repository,'previous-paid','2026-10-01',10000)
    purchase(repository,'current-paid','2026-10-20',8000)
    purchase(repository,'previous-partial','2026-10-02',6000)
    repository.record_receipt(payment_id='old-payment',receivable_id='order:previous-paid:mama',
        amount_cents=10000,received_at='2026-10-29')
    repository.record_receipt(payment_id='current-payment',receivable_id='order:current-paid:mama',
        amount_cents=8000,received_at='2026-11-01')
    repository.record_receipt(payment_id='partial-payment',receivable_id='order:previous-partial:mama',
        amount_cents=3000,received_at='2026-10-30')

    path=tmp_path/'periodo-seleccionado.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-11-02',
        repository=repository,personal_as_of=date(2026,11,1))

    with pymupdf.open(path) as document:
        text=''.join(page.get_text() for page in document)
        assert 'Producto previous-paid' not in text
        assert 'Pago del 29/10/2026' not in text
        assert 'Producto current-paid' in text
        assert 'Producto previous-partial' not in text
        assert 'Pago del 30/10/2026' not in text
        assert 'Periodo del PDF: 11/2026' in text


def test_pdf_uses_each_card_cutoff_not_one_shared_card_calendar(repository,tmp_path):
    repository.add_instrument('second-card','bank','Otra tarjeta ficticia','CREDIT_CARD')
    repository.save_instrument_calendar(calendar_id='first-calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=15,due_day=25)
    repository.save_instrument_calendar(calendar_id='second-calendar',instrument_id='second-card',
        effective_from='2026-01-01',closing_day=28,due_day=8)
    for identity,instrument,day in [
        ('previous-cycle','card','2026-10-10'),
        ('selected-cycle','card','2026-10-17'),
        ('other-card-cycle','second-card','2026-10-17'),
    ]:
        repository.create_order(order_id=identity,ordered_at=day,merchant=identity,
            instrument_id=instrument,original_cents=10000,charged_cents=10000,discount_cents=0,
            allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':10000}),
            concepts=[dict(description='Producto '+identity,amount_cents=10000,allocations={'mama':10000})])

    path=tmp_path/'cortes-por-tarjeta.pdf'
    write_report(repository.family_statement('mama'),path,issued_at='2026-11-02',
        repository=repository,personal_as_of=date(2026,11,1))

    with pymupdf.open(path) as document:
        text=''.join(page.get_text() for page in document)
        assert 'Producto selected-cycle' in text
        assert 'Producto previous-cycle' not in text
        assert 'Producto other-card-cycle' not in text
        assert '$100.00 MXN' in text


def test_existing_installment_uses_calendar_added_later_only_when_valid_for_purchase(repository):
    purchase(repository,'msi','2026-10-01',9000)
    repository.link_order_to_msi('msi',('2026-10-25','2026-11-25','2026-12-25'))
    repository.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=25)
    before = repository.database.connection.total_changes
    entries = model(repository,'2026-10-20')['groups'][0]['entries']
    assert [e['cut_date'] for e in entries] == ['2026-10-15','2026-11-15','2026-12-15']
    assert repository.database.connection.total_changes==before


def test_current_calendar_does_not_invent_a_cut_for_older_purchase(repository):
    purchase(repository,'old','2026-09-01',9000)
    repository.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-10-20',closing_day=15,due_day=25)
    record = model(repository,'2026-10-20')['groups'][0]['records'][0]
    assert all(e['cut_date'] is None for e in record['entries'])
    assert all(e['bucket']=='undated' for e in record['entries'])
    assert record['cut_note'] == 'El calendario de la tarjeta no cubre la fecha de esta compra.'
