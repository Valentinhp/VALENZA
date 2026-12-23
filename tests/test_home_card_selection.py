from datetime import date,datetime
import subprocess
import types
from pathlib import Path

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel
from test_product_refunds import repository
from test_bank_reconciliation import financial_snapshot
from valenza.gui.app import MainWindow,create_application
from valenza.gui.home_card_commitments import card_commitments,commitment_trace
from valenza.gui.home_month_summary import home_month_summary


def seed(repo):
    repo.database.connection.execute("UPDATE payment_instrument SET alias='MI NU' WHERE id='card'")
    repo.add_instrument('second','bank','Tarjeta dos','CREDIT_CARD')
    for key,card,amount,dates in [('unequal','card',10001,('2026-09-10','2026-10-10','2026-11-10')),
                                  ('undated','card',1000,(None,)),
                                  ('normal','card',5000,None),('two','second',9000,('2026-10-10','2026-11-10'))]:
        repo.create_order(order_id=key,ordered_at='2026-09-01',merchant=key,instrument_id=card,
            original_cents=amount+500 if key=='normal' else amount,discount_cents=500 if key=='normal' else 0,charged_cents=amount,
            allocations=({'user_id':'owner','amount_cents':3000},{'user_id':'mama','amount_cents':2500}) if key=='normal' else ({'user_id':'owner','amount_cents':amount},),
            **(dict(purchase_mode='MSI',financing_specs=dates) if dates else {}))
    # Synthetic saved correction, deliberately unequal; preserve the plan total.
    for n,amount in enumerate([1000,3000,6001],1):
        repo.database.connection.execute('UPDATE installment SET principal_cents=? WHERE id=?',(amount,f'plan:unequal-{n}'))
    repo.database.connection.commit()
    repo.record_institution_payment(payment_id='bank',instrument_id='card',amount_cents=1200,paid_at='2026-10-10')
    repo.apply_institution_payment_to_installment(payment_id='bank',installment_id='plan:unequal-2',amount_cents=700)
    repo.record_receipt(payment_id='family',receivable_id='order:normal:mama',amount_cents=500,received_at='2026-10-10')


def test_two_instruments_use_due_schedule_without_mutations(repository):
    seed(repository);repo=repository;before=financial_snapshot(repo)
    for month,first,second in [(9,1000,0),(10,2300,4500),(11,6001,4500),(12,0,0)]:
        when=date(2026,month,1);accounts=repo.list_bank_comparisons(as_of=when)
        assert card_commitments(repo,accounts,when,'card')['current_cents']==first
        assert card_commitments(repo,accounts,when,'second')['current_cents']==second
        assert card_commitments(repo,accounts,when)['current_cents']==first+second
    october=card_commitments(repo,repo.list_bank_comparisons(),date(2026,10,1),'card')
    assert october['future_cents']==6001 and october['overdue_cents']==1000 and october['undated_cents']==6000
    assert not october['pending_complete']
    assert financial_snapshot(repo)==before


def test_shared_account_no_duplicate_and_instrument_is_exclusive(repository):
    seed(repository);repo=repository
    repo.set_bank_reconciliation_scope('second','card')
    when=date(2026,10,1);accounts=repo.list_bank_comparisons(as_of=when)
    assert len(accounts)==1 and len(accounts[0]['members'])==2
    assert card_commitments(repo,accounts,when)['current_cents']==6800
    assert card_commitments(repo,accounts,when,'card')['current_cents']==2300
    assert card_commitments(repo,accounts,when,'second')['current_cents']==4500
    assert card_commitments(repo,accounts+accounts,when)['current_cents']==6800


def test_ui_selector_month_globals_and_old_layout(repository):
    seed(repository);app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_period_picker.setDate(QDate(2026,10,1))
    window.dashboard_privacy.setChecked(True)
    before=financial_snapshot(repository)
    cards=[window.dashboard_personal,window.dashboard_receivables,window.dashboard_discount,window.dashboard_msi]
    values=lambda:[c.findChild(QLabel,'summaryAmount').text() for c in cards]+[window.dashboard_expected.text(),window.dashboard_net_pending.text()]
    global_before=values()
    assert hasattr(window,'dashboard_bank_payments')
    assert not window.dashboard_debt.isHidden()
    assert window.dashboard_summary_toggle.parent()!=window.dashboard_debt
    # The owner owes one third of 10001. The separate bank payment does not settle a person.
    for key,expected in [('card',3334),('second',4500),(None,7834)]:
        window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData(key));app.processEvents()
        assert window.dashboard_month_commitments==expected
        if key is None:
            assert values()==global_before
        else:
            assert values()!=global_before
            assert window.dashboard_personal_account.card.currentData()==key
    window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('second'))
    window.dashboard_period_picker.setDate(QDate(2026,11,1));app.processEvents()
    assert window.dashboard_card_picker.currentData()=='second'
    assert window.dashboard_month_commitments==4500
    assert financial_snapshot(repository)==before
    window.database=None;window.close();app.processEvents()


def test_official_bank_payment_remains_separate_in_shared_account(repository):
    seed(repository);repo=repository
    repo.set_bank_reconciliation_scope('second','card')
    repo.record_bank_balance('card',9999,datetime.now().astimezone().isoformat(),
                             balance_type='NO_INTEREST',period='2026-10')
    before=financial_snapshot(repo);app=create_application([])
    window=MainWindow(database=repo.database,test_mode=True)
    window.dashboard_period_picker.setDate(QDate(2026,10,1))
    window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('second'))
    assert window.dashboard_month_commitments==4500
    text=window.dashboard_month_accounts.text()
    assert '$99.99 MXN' in text and 'no exclusiva de esta tarjeta' in text
    assert 'Pago para no generar intereses' in text
    assert financial_snapshot(repo)==before
    window.database=None;window.close();app.processEvents()


def test_monthly_discounts_and_all_dashboard_sources_follow_card(repository):
    seed(repository)
    for key in ('card','second'):
        repository.save_instrument_calendar(calendar_id='dates-'+key,instrument_id=key,effective_from='2026-01-01',closing_day=15,due_day=25)
    repository.create_order(order_id='october-discount',ordered_at='2026-10-01',merchant='Only second',instrument_id='second',
        original_cents=12000,discount_cents=2000,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':8000},{'user_id':'mama','amount_cents':4000}))
    before=financial_snapshot(repository)
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_privacy.setChecked(True)
    window.dashboard_period_picker.setDate(QDate(2026,10,1))
    for key,discount in [('card','$0.00 MXN'),('second','$20.00 MXN'),(None,'$20.00 MXN')]:
        window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData(key));app.processEvents()
        assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()==discount
        ids={window.dashboard_movements.item(i).data(256)['id'] for i in range(window.dashboard_movements.count()) if window.dashboard_movements.item(i).data(256)}
        if key=='card':assert 'october-discount' not in ids and 'two' not in ids
        if key=='second':assert 'normal' not in ids and 'family' not in ids and 'bank' not in ids
        if key is not None:
            assert all(set(row['members'])=={key} for row in window.dashboard_bank_payments.data['rows'])
            from valenza.gui.home_card_commitments import scoped_shares
            allowed={s['receivable_id'] for s in scoped_shares(repository,key)}
            assert all(e['receivable_id'] in allowed for sources in window._dashboard_chart_breakdown['sources'].values() for e in sources)
            window.dashboard_person_toggle.setChecked(True);app.processEvents()
            assert all(e['receivable_id'] in allowed for section in window.dashboard_person_details.sections.values() for e in section.entries)
            calendar_text=' '.join(c.toolTip() for c in window.dashboard_calendar_cards)
            if key=='card':assert 'two' not in calendar_text
            if key=='second':assert 'unequal' not in calendar_text
    window.dashboard_period_picker.setDate(QDate(2026,9,1));app.processEvents()
    assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()=='$5.00 MXN'
    window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('second'));app.processEvents()
    assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()=='$0.00 MXN'
    assert financial_snapshot(repository)==before
    window.database=None;window.close();app.processEvents()


def test_global_receipt_is_attributed_only_to_each_card_application(repository):
    from valenza.gui.home_card_commitments import dashboard_scope
    seed(repository)
    repository.create_order(order_id='second-family',ordered_at='2026-09-01',merchant='Second family',instrument_id='second',
        original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'mama','amount_cents':10000},{'user_id':'owner','amount_cents':0}))
    repository.record_global_receipt(payment_id='split',user_id='mama',amount_cents=1500,received_at='2026-10-12',
        applications={'order:normal:mama':500,'order:second-family:mama':1000},
        expected_balances={'order:normal:mama':2000,'order:second-family:mama':10000},include_undated=True)
    first=dashboard_scope(repository,'card');second=dashboard_scope(repository,'second')
    assert first['family_received_cents']==1000
    assert second['family_received_cents']==1000
    assert next(m for m in first['recent_movements'] if m['id']=='split')['amount_cents']==500
    assert next(m for m in second['recent_movements'] if m['id']=='split')['amount_cents']==1000
