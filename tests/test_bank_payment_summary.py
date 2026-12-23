from datetime import date
from PySide6.QtCore import QDate
from test_product_refunds import repository
from test_bank_period_experience import calendar,purchase,twelve_dates
from test_bank_reconciliation import financial_snapshot
from valenza.gui.bank_payment_summary import bank_payment_summary
from valenza.gui.app import MainWindow,create_application


def test_cards_month_and_total_are_separate_and_never_include_wallet(repository):
    calendar(repository);purchase(repository,dates=twelve_dates())
    repository.add_instrument('second','bank','Segunda tarjeta','CREDIT_CARD')
    repository.create_order(order_id='second-order',ordered_at='2026-10-01',merchant='Segundo pedido',
        instrument_id='second',original_cents=200000,charged_cents=200000,discount_cents=0,
        allocations=({'user_id':'mama','amount_cents':200000},{'user_id':'owner','amount_cents':0}),purchase_mode='MSI',
        financing_specs=('2026-10-15','2026-11-15'))
    before=financial_snapshot(repository)
    result=bank_payment_summary(repository,date(2026,10,1))
    assert len(result['rows'])==2
    assert result['month_cents']==200000
    assert result['total_cents']==1400000
    assert sorted((r['month_cents'],r['total_cents']) for r in result['rows'])==[(100000,200000),(100000,1200000)]
    assert financial_snapshot(repository)==before


def test_unassigned_payment_does_not_invent_a_monthly_payment(repository):
    calendar(repository);purchase(repository,dates=twelve_dates())
    repository.record_institution_payment(payment_id='unassigned',instrument_id='card',amount_cents=50000,paid_at='2026-10-15')
    result=bank_payment_summary(repository,date(2026,10,1))
    assert result['month_cents'] is None
    assert result['total_cents']==1150000
    repository.record_bank_balance('card',76543,'2026-10-20T10:00:00-06:00',balance_type='NO_INTEREST',period='2026-10')
    result=bank_payment_summary(repository,date(2026,10,1))
    assert result['month_cents']==76543 and result['total_cents']==1150000
    assert bank_payment_summary(repository,date(2026,11,1))['month_cents'] is None


def test_home_and_cards_show_identical_bank_breakdown(repository,tmp_path):
    calendar(repository);purchase(repository,dates=twelve_dates())
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_period_picker.setDate(QDate(2026,10,1));window._refresh_cards()
    home=window.dashboard_bank_payments;cards=window.cards_month_bank
    assert home.data==cards.data
    assert home.data['month_cents']==100000 and home.data['total_cents']==1200000
    assert not window.dashboard_debt.isVisible()
    window.show();app.processEvents()
    home.grab().save(str(tmp_path/'bank-payment-summary.png'))
    window.close();app.processEvents()


def test_monthly_msi_uses_net_charge_after_discounts_once(repository):
    calendar(repository)
    repository.create_order(order_id='discounted',ordered_at='2026-09-10',merchant='Compra con descuento',
        instrument_id='card',original_cents=120000,discount_cents=12000,charged_cents=108000,
        allocations=({'user_id':'owner','amount_cents':120000},),purchase_mode='MSI',
        financing_specs=twelve_dates())
    before=financial_snapshot(repository)
    result=bank_payment_summary(repository,date(2026,10,1))
    assert result['month_cents']==9000  # $1,080 netos / 12, no $1,200 / 12.
    assert result['total_cents']==108000
    assert financial_snapshot(repository)==before


def test_normal_monthly_purchase_uses_net_charge_after_discounts_once(repository):
    calendar(repository)
    repository.create_order(order_id='discounted-normal',ordered_at='2026-09-25',merchant='Compra normal con descuento',
        instrument_id='card',original_cents=120000,discount_cents=12000,charged_cents=108000,
        allocations=({'user_id':'owner','amount_cents':120000},))
    result=bank_payment_summary(repository,date(2026,10,1))
    assert result['month_cents']==108000
    assert result['total_cents']==108000
