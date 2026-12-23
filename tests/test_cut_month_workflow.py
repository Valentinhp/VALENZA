"""Cut-month views preserve payment deadlines and every financial record."""
from datetime import date

import pytest
from PySide6.QtCore import QDate
from test_product_refunds import repository
from test_bank_reconciliation import financial_snapshot
from valenza.persistence.bank_periods import normal_cut, normal_due, period_forecast
from valenza.gui.order_months import payment_months
from valenza.gui.personal_payment import personal_payment
from valenza.gui.family_month_account import account_entries
from valenza.gui.home_month_summary import home_month_summary
from valenza.gui.bank_payment_summary import bank_payment_summary
from valenza.gui.bank_reconciliation import official_period_query


def seed(repo, *, msi=False):
    repo.save_instrument_calendar(calendar_id='calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=23,due_day=3)
    repo.create_order(order_id='order',ordered_at='2026-10-26',merchant='Ejemplo ficticio',instrument_id='card',
        original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}),
        **(dict(purchase_mode='MSI',financing_specs=('2026-12-03','2027-01-03')) if msi else {}))


@pytest.mark.parametrize('purchased,cut,due',[
    ('2026-10-26','2026-11-23','2026-12-03'),
    ('2026-10-23','2026-10-23','2026-11-03'),
    ('2026-10-24','2026-11-23','2026-12-03'),
    ('2026-12-26','2027-01-23','2027-02-03'),
])
def test_cut_and_deadline_are_separate(repository,purchased,cut,due):
    seed(repository)
    c=repository.database.connection
    assert normal_cut(c,'card',purchased)==cut
    assert normal_due(c,'card',purchased)==due


@pytest.mark.parametrize('closing,due,purchased,cut,deadline',[
    (5,25,'2026-10-26','2026-11-05','2026-11-25'),
    (31,3,'2027-02-28','2027-02-28','2027-03-03'),
    (31,3,'2026-12-31','2026-12-31','2027-01-03'),
])
def test_same_month_deadlines_and_short_months(repository,closing,due,purchased,cut,deadline):
    repository.save_instrument_calendar(calendar_id='calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=closing,due_day=due)
    c=repository.database.connection
    assert normal_cut(c,'card',purchased)==cut
    assert normal_due(c,'card',purchased)==deadline


@pytest.mark.parametrize('msi',[False,True])
def test_home_cards_orders_and_family_agree_without_writes(repository,msi):
    repo=repository;seed(repo,msi=msi)
    before=financial_snapshot(repo)
    selected=date(2026,11,1)
    amount=5000 if msi else 10000
    forecast=period_forecast(repo,['card'],selected)
    assert forecast['scheduled_cents']==amount
    assert forecast['entries'][0]['due_date']=='2026-12-03'
    assert forecast['entries'][0]['period_date']=='2026-11-23'
    comparisons=repo.list_bank_comparisons(as_of=selected)
    assert home_month_summary(repo,comparisons,selected)['current_cents']==amount
    assert bank_payment_summary(repo,selected)['rows'][0]['scheduled_cents']==amount
    assert personal_payment(repo,selected,'card')['current_cents']==(2000 if msi else 4000)
    family=next(r for r in account_entries(repo,selected,'card') if r['user_id']=='mama')
    assert family['month_assigned_cents']==(3000 if msi else 6000)
    assert family['monthly']['current_cents']==(3000 if msi else 6000)
    assert payment_months(repo,repo.get_order('order'))==({'2026-11','2026-12'} if msi else {'2026-11'})
    assert period_forecast(repo,['card'],date(2026,12,1))['scheduled_cents']==(5000 if msi else 0)
    assert financial_snapshot(repo)==before


@pytest.mark.parametrize('msi',[False,True])
def test_official_reference_and_new_payments_use_cut_month(repository,msi):
    from valenza.persistence.bank_allocations import apply
    repo=repository;seed(repo,msi=msi)
    selected=date(2026,11,1);amount=5000 if msi else 10000
    repo.record_bank_balance('card',amount,'2026-11-24',balance_type='NO_INTEREST',
        period='2026-11',closing_date='2026-11-23',due_date='2026-12-03')
    repo.record_institution_payment(payment_id='bank',instrument_id='card',amount_cents=1000,paid_at='2026-12-01')
    charge='MSI:'+repo.get_order('order')['installments'][0]['id'] if msi else 'NORMAL:order'
    apply(repo,payment_id='bank',charge_key=charge,amount_cents=1000)
    row=bank_payment_summary(repo,selected)['rows'][0]
    assert row['bank_cents']==amount-1000
    assert row['paid_cents']==1000
    assert row['calculated_cents']==amount-1000
    assert row['difference_cents']==0


def test_legacy_reference_uses_explicit_cut_without_rewriting_it():
    account=dict(account_id='card',members=['card'])
    query=dict(account_id='card',members=['card'],period='2026-12',closing_date='2026-11-23',balance_type='NO_INTEREST')
    assert official_period_query([query],account,'2026-11') is query
    assert official_period_query([query],account,'2026-12') is None
    assert query['period']=='2026-12'
    assert official_period_query([dict(query,closing_date=None)],account,'2026-11') is None


def test_capture_rejects_limit_month_instead_of_cut_month(repository):
    seed(repository)
    before=financial_snapshot(repository)
    with pytest.raises(ValueError,match='mes seleccionado'):
        repository.record_bank_balance('card',10000,'2026-11-24',balance_type='NO_INTEREST',
            period='2026-12',closing_date='2026-11-23',due_date='2026-12-03')
    assert financial_snapshot(repository)==before


def test_legacy_card_summary_also_uses_cut_month(repository,monkeypatch):
    import valenza.persistence.repository as module
    class November(date):
        @classmethod
        def today(cls):
            return cls(2026,11,1)
    seed(repository,msi=True)
    monkeypatch.setattr(module,'date',November)
    card=next(c for c in repository.list_card_summaries() if c['instrument_id']=='card')
    assert card['scheduled_month_cents']==5000
    assert card['scheduled_future_cents']==5000
    assert card['remaining_cents']==10000


def test_missing_calendar_keeps_explicit_msi_dates_and_normal_undated(repository):
    seed(repository,msi=True)
    repository.database.connection.execute('DELETE FROM installment_period_assignment')
    repository.database.connection.execute('DELETE FROM instrument_calendar')
    repository.create_order(order_id='normal',ordered_at='2026-10-26',merchant='Sin calendario',instrument_id='card',
        original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':10000},))
    assert period_forecast(repository,['card'],date(2026,12,1))['scheduled_cents']==5000
    assert period_forecast(repository,['card'],date(2026,12,1))['undated_cents']==10000


@pytest.mark.parametrize('msi',[False,True])
def test_month_picker_and_calendar_use_cut_month(repository,tmp_path,msi):
    from valenza.gui.app import MainWindow,create_application
    seed(repository,msi=msi)
    app=create_application([])
    before=financial_snapshot(repository)
    window=MainWindow(database=repository.database,test_mode=True)
    try:
        window.dashboard_period_picker.setDate(QDate(2026,11,1))
        assert window.dashboard_period_picker.accessibleName()=='Mes de corte'
        assert window.dashboard_month_commitments==(5000 if msi else 10000)
        assert window.dashboard_bank_payments.data['rows'][0]['scheduled_cents']==(5000 if msi else 10000)
        window.resize(1100,850);window.show();app.processEvents()
        window.grab().save(str(tmp_path/'cut-month-home.png'))
        assert financial_snapshot(repository)==before
    finally:
        window.database=None
        window.close()
        app.processEvents()
