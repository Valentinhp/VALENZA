from datetime import date

import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel
from test_product_refunds import repository
from test_bank_reconciliation import financial_snapshot
from valenza.gui.home_discounts import home_discounts
from valenza.persistence.bank_periods import period_forecast


def purchase(repo,key='discount',card='card',msi=False):
    repo.create_order(order_id=key,ordered_at='2026-10-26',merchant='Descuento ficticio',instrument_id=card,
        original_cents=10000,discount_cents=1001,charged_cents=8999,
        allocations=({'user_id':'owner','amount_cents':10000},),
        **(dict(purchase_mode='MSI',financing_specs=('2026-12-03','2027-01-03')) if msi else {}))


def calendar(repo,card='card'):
    repo.save_instrument_calendar(calendar_id='calendar-'+card,instrument_id=card,
        effective_from='2026-01-01',closing_day=23,due_day=3)


@pytest.mark.parametrize('msi',[False,True])
def test_full_savings_belong_to_november_cut_once_even_for_msi(repository,msi):
    calendar(repository);purchase(repository,msi=msi)
    before=financial_snapshot(repository)
    bank_before=period_forecast(repository,['card'],date(2026,11,1))
    values=[home_discounts(repository,date(2026,m,1))['current_cents'] for m in (10,11,12)]
    assert values==[0,1001,0]
    assert home_discounts(repository,date(2027,1,1))['current_cents']==0
    summary=home_discounts(repository,date(2026,11,1),'card')
    assert summary['entries']==[dict(order_id='discount',amount_cents=1001,period_date='2026-11-23',provisional=False)]
    assert summary['provisional_cents']==0
    assert period_forecast(repository,['card'],date(2026,11,1))==bank_before
    assert bank_before['scheduled_cents']==(4500 if msi else 8999)
    assert financial_snapshot(repository)==before


def test_card_filter_and_cancellations_do_not_duplicate_savings(repository):
    repository.add_instrument('second','bank','Segunda ficticia','CREDIT_CARD')
    for card in ('card','second'):
        calendar(repository,card);purchase(repository,key=card,card=card)
    purchase(repository,key='cancelled')
    repository.cancel_order('cancelled',reason='Prueba ficticia')
    before=financial_snapshot(repository)
    when=date(2026,11,1)
    assert home_discounts(repository,when)['current_cents']==2002
    assert home_discounts(repository,when,'card')['current_cents']==1001
    assert home_discounts(repository,when,'second')['current_cents']==1001
    assert home_discounts(repository,when,'wallet')['current_cents']==0
    assert financial_snapshot(repository)==before


def test_missing_calendar_retains_earned_savings_with_provisional_basis(repository):
    purchase(repository)
    october=home_discounts(repository,date(2026,10,1))
    assert october['current_cents']==october['provisional_cents']==1001
    assert home_discounts(repository,date(2026,11,1))['current_cents']==0


def test_wallet_uses_purchase_month_without_a_banking_cut(repository):
    purchase(repository,card='wallet')
    summary=home_discounts(repository,date(2026,10,1))
    assert summary['current_cents']==1001 and summary['provisional_cents']==0


@pytest.mark.parametrize('msi',[False,True])
def test_home_shows_savings_in_selected_cut_and_hides_them_in_privacy(repository,msi):
    from valenza.gui.app import MainWindow,create_application
    calendar(repository);purchase(repository,msi=msi)
    before=financial_snapshot(repository)
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    try:
        window.dashboard_privacy.setChecked(True)
        value=window.dashboard_discount.findChild(QLabel,'summaryAmount')
        for month,expected in [(10,'$0.00 MXN'),(11,'$10.01 MXN'),(12,'$0.00 MXN')]:
            window.dashboard_period_picker.setDate(QDate(2026,month,1))
            assert value.text()==expected
        window.dashboard_period_picker.setDate(QDate(2026,11,1))
        window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('card'))
        assert value.text()=='$10.01 MXN'
        assert 'Corte de' in window._home_summary_subtitles[2].text()
        window.dashboard_privacy.setChecked(False)
        assert '$' not in value.text()
        assert financial_snapshot(repository)==before
    finally:
        window.database=None;window.close();app.processEvents()
