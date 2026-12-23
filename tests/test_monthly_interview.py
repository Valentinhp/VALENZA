from datetime import date

from test_product_refunds import repository
from test_bank_period_experience import calendar, purchase
from test_bank_reconciliation import financial_snapshot
from valenza.gui.home_month_summary import home_month_summary
from valenza.gui.personal_payment_view import PersonalPaymentView
from valenza.gui.app import create_application


def monthly(repo, month):
    when = date(2026, month, 1)
    return home_month_summary(repo, repo.list_bank_comparisons(as_of=when), when)


def test_two_plans_starting_different_months_only_sum_due_installments(repository):
    calendar(repository)
    purchase(repository, key='first', amount=120000,
             dates=('2026-11-10', '2026-12-10', '2027-01-10'))
    purchase(repository, key='second', amount=60000,
             dates=('2026-12-10', '2027-01-10', '2027-02-10'))
    before = financial_snapshot(repository)
    assert monthly(repository, 10)['current_cents'] == 40000
    november = monthly(repository, 11)
    assert november['current_cents'] == 60000
    assert november['overdue_cents'] == 40000
    assert november['future_cents'] == 80000
    assert financial_snapshot(repository) == before


def test_normal_purchase_is_not_carried_into_unrelated_months(repository):
    calendar(repository)
    purchase(repository, key='normal', amount=150000, purchased='2026-10-25')
    assert monthly(repository, 10)['current_cents'] == 0
    assert monthly(repository, 11)['current_cents'] == 150000
    assert monthly(repository, 12)['current_cents'] == 0


def test_discount_summary_keeps_gross_purchases_and_receipts_separate(repository):
    calendar(repository)
    for key, gross, discount in [('first', 60000, 12000), ('second', 40000, 8000)]:
        repository.create_order(order_id=key, ordered_at='2026-09-10', merchant=key,
            instrument_id='card', original_cents=gross, charged_cents=gross-discount,
            discount_cents=discount, allocations=({'user_id':'owner', 'amount_cents':gross},))
    repository.record_receipt(payment_id='personal', receivable_id='order:first:owner',
                              amount_cents=10000, received_at='2026-10-10')
    before = financial_snapshot(repository)
    app = create_application([])
    view = PersonalPaymentView()
    view.refresh(repository, date(2026, 10, 1))
    text = view.details.toPlainText()
    assert 'Mi parte: $600.00 MXN · Sin descontar' in text
    assert 'Mi parte: $400.00 MXN · Sin descontar' in text
    assert 'Total de mis compras sin descuentos: $1,000.00 MXN' in text
    assert 'total de mis descuentos: −$200.00 MXN' in text
    assert 'Total real a pagar: $800.00 MXN' in text
    assert 'Pendiente después de abonos: $700.00 MXN' in text
    assert financial_snapshot(repository) == before
    view.close()
    app.processEvents()
