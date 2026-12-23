from datetime import date
import json
import pytest
from PySide6.QtWidgets import QLabel,QMessageBox,QInputDialog
from test_product_refunds import repository,purchase_args
from valenza.gui.app import MainWindow,create_application
from valenza.gui.person_receipts import ReceiptPreview
from valenza.persistence.msi_date_review import calendar_conflicts

def create(repo,key='discounted',card='card',original=120000,discount=20000,dates=('2026-10-10','2026-11-10'),review=False,reason=None):
    repo.create_order(order_id=key,ordered_at='2026-09-01',merchant='Comercio '+key,instrument_id=card,
        original_cents=original,discount_cents=discount,charged_cents=original-discount,
        allocations=({'user_id':'owner','amount_cents':original//2},{'user_id':'mama','amount_cents':original-original//2}),
        purchase_mode='MSI',financing_specs=dates,review_calendar=review,calendar_exception_reason=reason)

def account(repo,key='discounted',user='mama'):
    return repo.collection_reconciliation(as_of=date(2026,10,1))[f'order:{key}:{user}']

def preserved(repo):
    c=repo.database.connection
    return {name:[tuple(r) for r in c.execute('SELECT * FROM '+name+' ORDER BY rowid')]
            for name in ('order_record','financing_plan','installment','installment_period_assignment',
                         'institution_payment','installment_payment_application','order_allocation','receivable','imported_product_refund','product_refund_adjustment')}

def test_family_discount_does_not_create_unfinanced_residual(repository):
    repo=repository;create(repo)
    before=account(repo)
    assert before['distributed_cents']==60000 and before['undistributed_cents']==0
    repo.record_receipt(payment_id='prior',receivable_id='order:discounted:mama',amount_cents=50000,received_at='2026-10-10')
    old=[tuple(r) for r in repo.database.connection.execute("SELECT * FROM user_payment WHERE id='prior'")]
    assert account(repo)['future_cents']==10000
    data=preserved(repo);bank=repo.list_card_summaries()
    kwargs=dict(payment_id='rest',user_id='mama',amount_cents=10000,received_at='2026-10-21',applications={'order:discounted:mama':10000},expected_balances={'order:discounted:mama':10000})
    with pytest.raises(ValueError,match='elegible'):repo.record_global_receipt(**kwargs)
    assert repo.record_global_receipt(**kwargs,include_future=True)
    assert repo.record_global_receipt(**kwargs,include_future=True) is False
    assert account(repo)['distributed_cents']==0
    assert repo.list_card_summaries()==bank and preserved(repo)==data
    assert [tuple(r) for r in repo.database.connection.execute("SELECT * FROM user_payment WHERE id='prior'")]==old


def test_unassigned_credit_does_not_consume_unselected_future_quotas(repository):
    repo=repository;create(repo,dates=('2030-01-10','2030-02-10'))
    assert account(repo)['future_cents']==60000 and account(repo)['undistributed_cents']==0
    repo.record_global_receipt(payment_id='only-credit',user_id='mama',amount_cents=5000,received_at='2026-10-21',
        applications={},expected_balances={},keep_credit=True)
    assert account(repo)['future_cents']==60000
    assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==5000
    repo.cancel_user_payment('only-credit',reason='Prueba de reversi?n')
    assert account(repo)['future_cents']==60000
    assert repo.person_unapplied_receipts('mama')==[]


@pytest.mark.parametrize('discount,count',[(0,3),(1,7),(20000,2),(60000,6)])
def test_cents_unequal_quotas_and_partial_receipts_reconcile(repository,discount,count):
    repo=repository;dates=tuple(f'2026-{m:02d}-10' for m in range(1,count+1))
    create(repo,original=120001,discount=discount,dates=dates)
    # A deliberate synthetic unequal schedule, preserving its exact total.
    c=repo.database.connection;amount=120001-discount
    for number in range(1,count+1):
        value=number if number<count else amount-sum(range(1,count))
        c.execute('UPDATE installment SET principal_cents=? WHERE id=?',(value,f'plan:discounted-{number}'))
    c.commit()
    repo.record_receipt(payment_id='partial',receivable_id='order:discounted:mama',amount_cents=123,received_at='2026-10-21')
    snapshot=preserved(repo)
    remaining={i['receivable_id']:i['remaining_cents'] for i in repo.list_collection_items()}
    for identity,row in repo.collection_reconciliation().items():
        assert not row['inconsistent'] and row['undistributed_cents']>=0
        assert row['distributed_cents']+row['undistributed_cents']==remaining[identity]
    assert sum(r['distributed_cents']+r['undistributed_cents'] for r in repo.collection_reconciliation().values())==sum(remaining.values())
    assert preserved(repo)==snapshot

@pytest.mark.parametrize('refund_status',['PENDING','ACCREDITED'])
def test_accredited_refund_and_partial_payment_reconcile_without_rewriting(repository,refund_status):
    repo=repository;repo.create_order(**purchase_args(status=refund_status));repo.link_order_to_msi('order',('2026-10-10','2026-11-10','2026-12-10'))
    share=next(i for i in repo.list_collection_items() if i['user_id']=='mama')
    repo.record_receipt(payment_id='refund-partial',receivable_id=share['receivable_id'],amount_cents=1000,received_at='2026-10-21')
    before=preserved(repo)
    remaining={i['receivable_id']:i['remaining_cents'] for i in repo.list_collection_items()}
    for identity,row in repo.collection_reconciliation().items():
        assert not row['inconsistent']
        assert row['distributed_cents']+row['undistributed_cents']==remaining[identity]
    assert preserved(repo)==before
    bank=repo.list_card_summaries()
    current=next(i for i in repo.list_collection_items() if i['user_id']=='mama')
    repo.record_global_receipt(payment_id='refund-rest',user_id='mama',amount_cents=current['remaining_cents'],received_at='2026-10-21',
        applications={current['receivable_id']:current['remaining_cents']},expected_balances={current['receivable_id']:current['remaining_cents']},
        include_future=True,include_undated=True,include_undistributed=True)
    assert repo.collection_reconciliation()[current['receivable_id']]['distributed_cents']==0
    assert repo.collection_reconciliation()[current['receivable_id']]['undistributed_cents']==0
    assert preserved(repo)==before and repo.list_card_summaries()==bank

def test_distribution_exceeds_debt_is_visible_and_blocked(repository,monkeypatch):
    repo=repository;create(repo);real=repo.collection_monthly_summaries
    def broken(**kwargs):
        rows=real(**kwargs);rows['order:discounted:mama']['current_cents']=999999;return rows
    monkeypatch.setattr(repo,'collection_monthly_summaries',broken)
    row=account(repo);assert row['inconsistent'] and row['reconciliation_difference_cents']<0
    item=next(a for a in repo.person_receipt_accounts('mama',include_undistributed=True) if a['order_id']=='discounted')
    assert item['eligible_cents']==0
    before=preserved(repo)
    with pytest.raises(ValueError,match='Inconsistencia'):
        repo.record_global_receipt(payment_id='bad',user_id='mama',amount_cents=100,received_at='2026-10-21',applications={'order:discounted:mama':100},expected_balances={'order:discounted:mama':60000},include_undistributed=True)
    assert preserved(repo)==before and repo.count('user_payment')==0

def test_preview_rejects_changed_distribution_even_when_debt_is_unchanged(repository):
    repo=repository;create(repo,dates=('2030-01-10','2030-02-10'))
    before=next(a for a in repo.person_receipt_accounts('mama') if a['order_id']=='discounted')
    repo.database.connection.execute("UPDATE installment SET due_date=? WHERE id='plan:discounted-1'",(date.today().replace(day=10).isoformat(),))
    repo.database.connection.commit()
    with pytest.raises(ValueError,match='distribución cambió'):
        repo.record_global_receipt(payment_id='stale',user_id='mama',amount_cents=10000,received_at='2026-10-21',
            applications={before['receivable_id']:10000},expected_balances={before['receivable_id']:60000},
            expected_reconciliation={before['receivable_id']:{key:before[key] for key in ('undistributed_cents','eligible_cents')}})
    assert repo.count('user_payment')==0


def test_two_cards_global_receipt_single_cash_and_per_person_equality(repository):
    repo=repository;create(repo);repo.add_instrument('second','bank','Segunda','CREDIT_CARD');create(repo,'two','second')
    bank=repo.list_card_summaries();data=preserved(repo)
    repo.record_global_receipt(payment_id='both',user_id='mama',amount_cents=120000,received_at='2026-10-21',applications={'order:discounted:mama':60000,'order:two:mama':60000},expected_balances={'order:discounted:mama':60000,'order:two:mama':60000},include_future=True,include_undistributed=True)
    assert repo.count('user_payment')==1 and repo.count('receipt_application')==2
    assert repo.dashboard_summary()['family_received_cents']==120000
    assert all(r['distributed_cents']+r['undistributed_cents']==0 for k,r in repo.collection_reconciliation().items() if k.endswith(':mama'))
    assert repo.list_card_summaries()==bank and preserved(repo)==data

def test_calendar_review_requires_reason_and_is_atomic(repository):
    repo=repository;repo.save_instrument_calendar(calendar_id='cal',instrument_id='card',effective_from='2026-01-01',closing_day=5,due_day=25)
    with pytest.raises(ValueError,match='calendario'):create(repo,review=True)
    assert repo.count('order_record')==0 and repo.count('installment')==0
    create(repo,review=True,reason='Fecha confirmada por el banco')
    audit=json.loads(repo.database.connection.execute("SELECT new_value FROM audit_event WHERE action='MSI_CALENDAR_EXCEPTION'").fetchone()[0])
    assert audit['reason']=='Fecha confirmada por el banco' and audit['instrument_id']=='card' and audit['explicitly_confirmed']
    old=repo.get_order('discounted')['installments']
    with pytest.raises(ValueError):repo.correct_installment_due_date(installment_id='plan:discounted-1',due_date='2026-10-12',review_calendar=True)
    assert repo.get_order('discounted')['installments']==old
    repo.correct_installment_due_date(installment_id='plan:discounted-1',due_date='2026-10-12',review_calendar=True,calendar_exception_reason='Corrección del banco')
    assert repo.get_order('discounted')['installments'][0]['due_date']=='2026-10-12'

def test_calendar_own_card_and_month_end(repository):
    repo=repository;repo.add_instrument('second','bank','Otra','CREDIT_CARD')
    for key,day in [('card',10),('second',31)]:repo.save_instrument_calendar(calendar_id='cal-'+key,instrument_id=key,effective_from='2026-01-01',closing_day=5,due_day=day)
    assert not calendar_conflicts(repo,'card','2026-01-01',('2026-02-10',))
    assert not calendar_conflicts(repo,'second','2026-01-01',('2026-02-28',))
    assert calendar_conflicts(repo,'second','2026-01-01',('2026-02-10',))

def test_cobros_filter_preview_and_manual_date_warning(repository,monkeypatch,tmp_path):
    repo=repository;create(repo);repo.add_instrument('second','bank','Segunda','CREDIT_CARD');create(repo,'two','second')
    for key,day in [('card',10),('second',25)]:repo.save_instrument_calendar(calendar_id='cal-'+key,instrument_id=key,effective_from='2026-01-01',closing_day=5,due_day=day)
    app=create_application([]);window=MainWindow(database=repo.database,test_mode=True)
    global_values=[w.findChild(QLabel,'summaryAmount').text() for w in (window.collection_family_card,window.collection_personal_card)]
    window.collection_card_filter.setCurrentIndex(window.collection_card_filter.findData('second'));app.processEvents()
    assert window.collection_items.rowCount()==2
    assert all(window.collection_items.item(r,14).text()=='Segunda' and window.collection_items.item(r,15).text()=='MSI' for r in range(2))
    assert global_values==[w.findChild(QLabel,'summaryAmount').text() for w in (window.collection_family_card,window.collection_personal_card)]
    window.order_purchase_mode.setCurrentIndex(window.order_purchase_mode.findData('MSI'));window.order_date.setText('2026-09-01')
    window.order_institution.setCurrentIndex(window.order_institution.findData('bank'))
    window.order_instrument.setCurrentIndex(window.order_instrument.findData('card'));window.order_first_due_date.setText('2026-10-10')
    window.order_instrument.setCurrentIndex(window.order_instrument.findData('second'))
    assert window.order_first_due_date.text()=='2026-10-10' and '25' in window.order_calendar_notice.text()
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.StandardButton.No)
    with pytest.raises(ValueError):window._confirm_msi_calendar_exception('second','2026-09-01',('2026-10-10',))
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**k:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QInputDialog,'getText',lambda *a,**k:('Motivo confirmado',True))
    assert window._confirm_msi_calendar_exception('second','2026-09-01',('2026-10-10',))=='Motivo confirmado'
    panel=window.person_receipt_panel;panel.person.setCurrentIndex(panel.person.findData('mama'));panel.undistributed.setChecked(True)
    accounts=repo.person_receipt_accounts('mama',include_future=True,include_undistributed=True)
    preview=ReceiptPreview(panel,accounts,10000)
    assert 'Pendiente sin vencimiento distribuido' in preview.table.item(0,0).text()
    preview.close();window.database=None;window.close();app.processEvents()
