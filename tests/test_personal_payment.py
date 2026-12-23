from datetime import date
import pymupdf
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QTableWidget
from test_product_refunds import repository
from test_bank_period_experience import calendar
from test_bank_reconciliation import financial_snapshot
from valenza.gui.personal_payment import personal_payment
from valenza.gui.personal_payment_view import PersonalPaymentView
from valenza.gui.app import create_application,write_family_pdf


def populate(repo):
    calendar(repo)
    repo.create_order(order_id='discounted-owner',ordered_at='2026-09-10',merchant='Compra compartida',
        instrument_id='card',original_cents=10000,discount_cents=1000,charged_cents=9000,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}),
        purchase_mode='MSI',financing_specs=('2026-11-10','2026-12-10'))
    repo.add_instrument('second','bank','Tarjeta dos','CREDIT_CARD')
    repo.save_instrument_calendar(calendar_id='calendar-two',instrument_id='second',effective_from='2026-01-01',closing_day=20,due_day=10)
    repo.create_order(order_id='second-owner',ordered_at='2026-09-25',merchant='Mi segunda compra',
        instrument_id='second',original_cents=2000,discount_cents=0,charged_cents=2000,
        allocations=({'user_id':'owner','amount_cents':2000},))


def test_owner_discount_is_not_spread_to_family_and_cards_are_independent(repository):
    populate(repository);before=financial_snapshot(repository)
    first=personal_payment(repository,date(2026,10,1),'card')
    assert first['assigned_cents']==4000 and first['discount_cents']==1000
    assert first['month_cents']==1500 and first['total_cents']==3000
    second=personal_payment(repository,date(2026,10,1),'second')
    assert second['month_cents']==second['total_cents']==2000
    total=personal_payment(repository,date(2026,10,1))
    assert total['month_cents']==3500 and total['total_cents']==5000
    assert financial_snapshot(repository)==before


def test_personal_receipt_subtracted_once_and_credit_is_preserved(repository):
    populate(repository)
    repository.record_receipt(payment_id='personal',receivable_id='order:discounted-owner:owner',amount_cents=500,received_at='2026-10-10')
    value=personal_payment(repository,date(2026,10,1),'card')
    assert value['month_cents']==1000 and value['total_cents']==2500
    assert sum(value[k] for k in ('current_cents','overdue_cents','future_cents','undated_cents'))==value['total_cents']


def test_discount_greater_than_my_share_is_shown_as_credit(repository):
    calendar(repository)
    repository.create_order(order_id='owner-credit',ordered_at='2026-09-25',merchant='Descuento a mi favor',
        instrument_id='card',original_cents=10000,discount_cents=1000,charged_cents=9000,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':10000}))
    value=personal_payment(repository,date(2026,10,1),'card')
    assert value['month_cents']==value['total_cents']==-1000


def test_pdf_does_not_apply_a_later_calendar_to_an_older_purchase(repository,tmp_path):
    repository.create_order(order_id='older-owner',ordered_at='2026-09-30',merchant='Compra anterior',
        instrument_id='card',original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':10000},))
    repository.save_instrument_calendar(calendar_id='later-calendar',instrument_id='card',
        effective_from='2026-10-20',closing_day=15,due_day=25)

    result=personal_payment(repository,date(2026,10,1),'card')
    assert result['month_cents'] is None
    assert result['current_cents']==0 and result['undated_cents']==10000

    path=tmp_path/'older-purchase.pdf'
    write_family_pdf(repository.family_statement('owner'),path,issued_at='2026-10-01',
        repository=repository,personal_as_of=date(2026,10,1))
    with pymupdf.open(path) as pdf:
        text=''.join(page.get_text() for page in pdf)
        assert 'Mi pago del mes: Por confirmar' in text
        assert 'Sin fecha: $100.00 MXN' in text


def test_pdf_keeps_an_older_msi_period_out_of_current_month(repository):
    repository.create_order(order_id='older-msi',ordered_at='2026-09-30',merchant='MSI anterior',
        instrument_id='card',original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':10000},),
        purchase_mode='MSI',financing_specs=('2026-11-05',))
    repository.save_instrument_calendar(calendar_id='later-calendar',instrument_id='card',
        effective_from='2026-10-20',closing_day=31,due_day=5)

    result=personal_payment(repository,date(2026,10,1),'card')
    assert result['current_cents']==0
    assert result['future_cents']==10000


def test_selector_keeps_cards_and_owner_pdf_has_same_net_breakdown(repository,tmp_path):
    populate(repository);app=create_application([])
    for font in ('segoeui.ttf','seguisb.ttf','georgia.ttf'):QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font)
    view=PersonalPaymentView();view.refresh(repository,date(2026,10,1))
    assert not view.findChildren(QTableWidget)
    view.card.setCurrentIndex(view.card.findData('card'));assert view.month.text()=='$15.00 MXN'
    assert view.total.text()=='$30.00 MXN'
    view.card.setCurrentIndex(view.card.findData('second'));assert view.month.text()=='$20.00 MXN'
    view.toggle.click();assert 'Mi segunda compra' in view.details.toPlainText()
    view.card.setCurrentIndex(view.card.findData(None));view.refresh(repository,date(2026,10,1))
    assert view.card.currentData() is None and view.month.text()=='$35.00 MXN'
    view.resize(800,650);view.show();app.processEvents();view.grab().save(str(tmp_path/'personal-picker.png'))
    path=tmp_path/'personal-net.pdf'
    write_family_pdf(repository.family_statement('owner'),path,issued_at='2026-12-01',repository=repository,personal_as_of=date(2026,10,1))
    with pymupdf.open(path) as pdf:
        text=''.join(p.get_text() for p in pdf)
        assert 'Mi pago después de descuentos' in text
        assert '$15.00 MXN' in text and '$30.00 MXN' in text and '$35.00 MXN' in text
        pdf[0].get_pixmap(matrix=pymupdf.Matrix(1.3,1.3)).save(str(tmp_path/'personal-net-page.png'))
    view.close();app.processEvents()
