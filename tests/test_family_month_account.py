from datetime import date
from test_product_refunds import repository
from test_bank_period_experience import calendar
from test_bank_reconciliation import financial_snapshot
from valenza.gui.family_month_account import account_entries
from valenza.gui.home_people_month import people_month_breakdown


def test_family_gross_schedule_preserves_partial_receipt_and_months(repository):
    calendar(repository)
    repository.create_order(order_id='family',ordered_at='2026-09-10',merchant='Familia',
        instrument_id='card',original_cents=120000,charged_cents=90000,discount_cents=30000,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':120000}),
        purchase_mode='MSI',financing_specs=('2026-11-10','2026-12-10','2027-01-10'))
    repository.record_receipt(payment_id='partial',receivable_id='order:family:mama',
        amount_cents=10000,received_at='2026-10-20')
    before=financial_snapshot(repository)
    row=next(r for r in account_entries(repository,date(2026,10,1)) if r['user_id']=='mama')
    assert row['month_assigned_cents']==40000
    assert row['month_paid_cents']==10000
    assert row['monthly']['current_cents']==30000
    assert row['monthly']['future_cents']==80000
    row=next(r for r in account_entries(repository,date(2026,11,1)) if r['user_id']=='mama')
    assert row['month_assigned_cents']==40000
    assert row['month_paid_cents']==0
    assert row['previous_months']=={'2026-10':30000}
    assert row['monthly']['future_cents']==40000
    assert row['paid_cents']==10000
    assert financial_snapshot(repository)==before


def test_normal_family_purchase_uses_cut_month_not_purchase_or_carryover(repository):
    calendar(repository)
    repository.create_order(order_id='normal',ordered_at='2026-09-25',merchant='Normal',
        instrument_id='card',original_cents=10000,charged_cents=10000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':10000}))
    assert people_month_breakdown(repository,date(2026,9,1))['amounts']['mama']==0
    assert people_month_breakdown(repository,date(2026,10,1))['amounts']['mama']==10000
    assert people_month_breakdown(repository,date(2026,11,1))['amounts']['mama']==0
    row=next(r for r in account_entries(repository,date(2026,11,1)) if r['user_id']=='mama')
    assert row['previous_months']=={'2026-10':10000}
