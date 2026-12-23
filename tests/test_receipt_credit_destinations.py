from datetime import date
import pytest
from test_product_refunds import repository
from test_bank_period_experience import calendar


def setup_plan(repo):
    calendar(repo)
    repo.create_order(order_id='future',ordered_at='2026-09-01',merchant='Plan familiar',instrument_id='card',
        original_cents=120000,charged_cents=90000,discount_cents=30000,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':120000}),
        purchase_mode='MSI',financing_specs=('2030-10-10','2030-11-10','2030-12-10'))


def test_surplus_saved_and_used_without_new_income_or_bank_payment(repository):
    repo=repository;setup_plan(repo)
    kwargs=dict(payment_id='cash',user_id='mama',amount_cents=50000,received_at='2026-10-23',
        applications={'order:future:mama':10000},expected_balances={'order:future:mama':120000},
        include_future=True,keep_credit=True)
    assert repo.record_global_receipt(**kwargs)
    assert repo.record_global_receipt(**kwargs) is False
    credit=repo.person_unapplied_receipts('mama')[0]
    assert credit['credit_cents']==40000
    bank=repo.list_card_summaries()
    repo.use_person_credit(payment_id='cash',receivable_id='order:future:mama',amount_cents=15000,expected_credit_cents=40000)
    assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==25000
    assert repo.count('user_payment')==1
    assert repo.dashboard_summary()['family_received_cents']==50000
    assert repo.list_card_summaries()==bank
    with pytest.raises(ValueError,match='cambió'):
        repo.use_person_credit(payment_id='cash',receivable_id='order:future:mama',amount_cents=100,expected_credit_cents=40000)
    repo.cancel_user_payment('cash',reason='Reversión sintética')
    assert repo.person_unapplied_receipts('mama')==[]


def test_specific_future_installment_keeps_previous_ones_unpaid_and_reverses(repository):
    repo=repository;setup_plan(repo)
    kwargs=dict(payment_id='advance',user_id='mama',amount_cents=40000,received_at='2026-10-23',
        applications={'order:future:mama':40000},expected_balances={'order:future:mama':120000},
        include_future=True,installment_targets={'order:future:mama':{'plan:future-3':40000}})
    bank=repo.list_card_summaries()
    assert repo.record_global_receipt(**kwargs)
    assert repo.record_global_receipt(**kwargs) is False
    rows=repo.collection_monthly_summaries(as_of=date(2030,10,1))
    assert rows['order:future:mama']['current_cents']==40000
    assert rows['order:future:mama']['future_cents']==40000
    assert repo.collection_monthly_summaries(as_of=date(2030,12,1))['order:future:mama']['current_cents']==0
    assert repo.list_card_summaries()==bank
    with pytest.raises(ValueError):
        repo.record_global_receipt(**dict(kwargs,payment_id='duplicate',expected_balances={'order:future:mama':80000}))
    assert repo.count('user_payment')==1
    repo.cancel_user_payment('advance',reason='Reversión sintética')
    assert repo.collection_monthly_summaries(as_of=date(2030,12,1))['order:future:mama']['current_cents']==40000


def test_entire_receipt_can_remain_credit_without_receivable(repository):
    repo=repository
    repo.record_global_receipt(payment_id='only-credit',user_id='mama',amount_cents=5000,
        received_at='2026-10-23',applications={},expected_balances={},keep_credit=True)
    assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==5000
    assert repo.count('receipt_application')==0


def test_credit_can_target_future_quota_and_failed_audit_rolls_back(repository,monkeypatch):
    repo=repository;setup_plan(repo)
    repo.record_global_receipt(payment_id='credit',user_id='mama',amount_cents=40000,
        received_at='2026-10-23',applications={},expected_balances={},keep_credit=True)
    original=repo._insert_person_audit
    def reject(*args,**kwargs):
        if len(args)>2 and args[2]=='RECEIPT_DESTINATION_ASSIGNED':raise RuntimeError('synthetic failure')
        return original(*args,**kwargs)
    monkeypatch.setattr(repo,'_insert_person_audit',reject)
    with pytest.raises(RuntimeError):repo.use_person_credit(payment_id='credit',receivable_id='order:future:mama',
        amount_cents=40000,expected_credit_cents=40000,installment_id='plan:future-3')
    assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==40000
    monkeypatch.setattr(repo,'_insert_person_audit',original)
    repo.use_person_credit(payment_id='credit',receivable_id='order:future:mama',amount_cents=40000,
        expected_credit_cents=40000,installment_id='plan:future-3')
    assert repo.collection_monthly_summaries(as_of=date(2030,12,1))['order:future:mama']['current_cents']==0
    assert repo.collection_monthly_summaries(as_of=date(2030,10,1))['order:future:mama']['current_cents']==40000


def test_owner_net_summary_respects_specific_future_receipt(repository):
    from valenza.gui.personal_payment import personal_payment
    repo=repository;calendar(repo)
    repo.create_order(order_id='own',ordered_at='2026-09-01',merchant='Compra propia',instrument_id='card',
        original_cents=120000,charged_cents=90000,discount_cents=30000,
        allocations=({'user_id':'owner','amount_cents':120000},),purchase_mode='MSI',
        financing_specs=('2030-10-10','2030-11-10','2030-12-10'))
    repo.record_global_receipt(payment_id='own-advance',user_id='owner',amount_cents=30000,received_at='2026-10-23',
        applications={'order:own:owner':30000},expected_balances={'order:own:owner':120000},include_future=True,
        installment_targets={'order:own:owner':{'plan:own-3':30000}})
    december=personal_payment(repo,date(2030,12,1))
    october=personal_payment(repo,date(2030,10,1))
    assert december['current_cents']==0 and october['current_cents']==30000
    assert december['assigned_cents']==120000 and december['discount_cents']==30000
    assert december['paid_cents']==30000 and december['total_cents']==60000


def test_dialogs_select_future_destination_and_show_unassigned_surplus(repository):
    from valenza.gui.app import create_application
    from valenza.gui.person_receipts import PersonReceiptPanel,ReceiptDestinationDialog,ReceiptPreview
    repo=repository;setup_plan(repo);app=create_application([])
    panel=PersonReceiptPanel(repo,lambda:None)
    panel.person.setCurrentIndex(panel.person.findData('mama'))
    panel.received_date.setText('2026-10-23')
    dialog=ReceiptDestinationDialog(panel,False)
    assert dialog.target.count()==3
    dialog.target.setCurrentIndex(2);dialog.amount.setText('400.00');dialog.commit()
    assert dialog.result()==dialog.DialogCode.Accepted
    assert repo.collection_monthly_summaries(as_of=date(2030,12,1))['order:future:mama']['current_cents']==0
    # No current-month obligation: all of this receipt stays available.
    preview=ReceiptPreview(panel,[],5000)
    assert '$50.00 MXN' in preview.credit.text()
    preview.commit()
    assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==5000
    use=ReceiptDestinationDialog(panel,True)
    use.amount.setText('20.00');use.commit()
    assert use.result()==use.DialogCode.Accepted
    assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==3000
    assert repo.count('user_payment')==2
    for widget in (use,preview,dialog,panel):widget.close()
    app.processEvents()
