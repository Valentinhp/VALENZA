from datetime import date
import json
import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel, QDateEdit
from test_product_refunds import repository, purchase_args
from valenza.gui.app import MainWindow, create_application
from valenza.gui.personal_payment import personal_payment


def test_discount_follows_cut_month_and_msi_distributes_exact_cents(repository):
    repository.save_instrument_calendar(calendar_id='dates',instrument_id='card',effective_from='2026-01-01',closing_day=15,due_day=5)
    repository.create_order(order_id='normal',ordered_at='2026-09-25',merchant='Normal',instrument_id='card',
        original_cents=10000,discount_cents=1000,charged_cents=9000,
        allocations=({'user_id':'owner','amount_cents':10000},))
    assert personal_payment(repository,date(2026,9,1),'card')['period_discount_cents']==0
    assert personal_payment(repository,date(2026,10,1),'card')['period_discount_cents']==1000
    repository.create_order(order_id='msi',ordered_at='2026-09-10',merchant='MSI',instrument_id='card',
        original_cents=10000,discount_cents=1001,charged_cents=8999,
        allocations=({'user_id':'owner','amount_cents':10000},),purchase_mode='MSI',
        financing_specs=('2026-11-05','2026-12-05','2027-01-05'))
    values=[personal_payment(repository,d,'card')['period_discount_cents'] for d in
            (date(2026,10,1),date(2026,11,1),date(2026,12,1))]
    assert values==[1334,334,333]  # October cut: normal discount plus the first MSI share.
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_privacy.setChecked(True)
    window.dashboard_period_picker.setDate(QDate(2026,11,1))
    assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()=='$0.00 MXN'
    window.dashboard_period_picker.setDate(QDate(2027,1,1))
    assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()=='$0.00 MXN'
    window.dashboard_period_picker.setDate(QDate(2026,9,1))
    assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()=='$10.01 MXN'
    window.dashboard_period_picker.setDate(QDate(2026,10,1))
    assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()=='$10.00 MXN'
    window.database=None;window.close();app.processEvents()


def test_home_net_pending_counts_credited_refund_and_discount_once(repository):
    args=purchase_args(status='PENDING',absorbs='owner')
    args['allocations']=({'user_id':'owner','amount_cents':60287},{'user_id':'mama','amount_cents':0})
    args['import_evidence']['products'][4]['allocations']={'owner':20779,'mama':0}
    repository.create_order(**args)
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_privacy.setChecked(True)
    window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('card'))
    amount=lambda:window.dashboard_personal_account.total.text()
    assert amount()=='$542.58 MXN'
    identity=repository.list_product_refunds('order')[0]['id']
    repository.confirm_product_refund(identity,'2026-10-11');window._refresh_dashboard()
    assert amount()=='$356.01 MXN'
    repository.confirm_product_refund(identity,'2026-10-11');window._refresh_dashboard()
    assert amount()=='$356.01 MXN'
    assert not window.dashboard_msi.isHidden()
    assert window.dashboard_indicator_grid.count()==6
    repository.delete_product_refund(identity);window._refresh_dashboard()
    assert amount()=='$542.58 MXN'
    window.database=None;window.close();app.processEvents()


def test_card_calendar_uses_full_dates_and_retains_saved_reference(repository):
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window._show_information=lambda text:None
    row=next(i for i in range(window.cards_table.rowCount()) if window.cards_table.item(i,12).text()=='card')
    window.cards_table.selectRow(row)
    for field in (window.card_closing_day,window.card_due_day,window.card_calendar_effective):
        assert isinstance(field,QDateEdit)
        assert field.displayFormat()=='dd/MM/yyyy'
    window.card_calendar_effective.setDate(QDate(2026,1,1))
    window.card_closing_day.setDate(QDate(2026,10,15));window.card_due_day.setDate(QDate(2026,11,5))
    window._save_card_calendar()
    saved=repository.database.connection.execute("SELECT new_value FROM audit_event WHERE action='INSTRUMENT_CALENDAR_SAVED' ORDER BY rowid DESC LIMIT 1").fetchone()
    reference=json.loads(saved[0])
    assert reference['closing_date']=='2026-10-15' and reference['due_date']=='2026-11-05'
    window._bank_query_selection=None;window._select_card()
    assert window.card_closing_day.date()==QDate(2026,10,15)
    assert window.card_due_day.date()==QDate(2026,11,5)
    with pytest.raises(ValueError):
        repository.save_instrument_calendar(calendar_id='invalid',instrument_id='card',effective_from='2026-01-01',
            closing_day=15,due_day=5,closing_date='2026-10-15',due_date='2026-10-05')
    window.database=None;window.close();app.processEvents()


def test_home_shows_both_pdf_discounts_in_full_even_for_msi(repository):
    from pathlib import Path
    from valenza.ocr.order_import import parse_receipt
    text=(Path(__file__).parent/'fixtures_synthetic/mp_openpdf.txt').read_text(encoding='utf-8')
    text=text.replace('Descuento\n$ -60.29','Descuentos\n$ -40.00\nDescuento\n$ -20.29')
    evidence=parse_receipt(text)
    assert evidence['discount']==6029 and len(evidence['source_amounts']['discount'])==2
    evidence['fingerprint']='both-discounts-home-synthetic'
    args=purchase_args()
    for product,original in zip(evidence['products'],args['import_evidence']['products']):
        product['allocations']=original['allocations']
        product['source_index']=original['source_index']
    args['import_evidence']=evidence
    repository.create_order(**args)
    repository.link_order_to_msi('order',('2026-11-05','2026-12-05','2027-01-05'))
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_privacy.setChecked(True)
    window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('card'))
    for when,expected in [(QDate(2026,10,1),'$60.29 MXN'),(QDate(2026,11,1),'$0.00 MXN'),
                          (QDate(2027,1,1),'$0.00 MXN')]:
        window.dashboard_period_picker.setDate(when)
        assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()==expected
        assert personal_payment(repository,window._forecast_date(),'card')['discount_cents']==6029
    window.dashboard_privacy.setChecked(False)
    assert '$' not in window.dashboard_discount_month.text()
    window.database=None;window.close();app.processEvents()
