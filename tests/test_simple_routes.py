from datetime import date

from PySide6.QtCore import QDate
from PySide6.QtWidgets import QPushButton

from test_product_refunds import repository
from valenza.gui.app import MainWindow, create_application
from valenza.persistence.database import LocalDatabase


def test_first_run_to_card_and_purchase(tmp_path, monkeypatch):
    app = create_application([])
    db = LocalDatabase.open(tmp_path/'empty.db', 'synthetic')
    db.migrate()
    w = MainWindow(database=db, test_mode=True)
    errors = []
    monkeypatch.setattr(w, '_show_error', errors.append)
    monkeypatch.setattr(w, '_show_information', lambda *args: None)
    try:
        w.resize(800,600)
        w.show()
        app.processEvents()
        assert w.setup_frame.isVisible()
        w.setup_action.click()
        assert w.navigation.currentRow() == w.pages.currentIndex() == 1
        w.person_name.setText('Yo')
        w.person_owner.setChecked(True)
        w.create_person_button.click()
        assert not errors
        w._show_page(0)
        assert w.setup_step == 'card'
        w.setup_action.click()
        app.processEvents()
        assert w.admin_institution_name.isVisible()
        w.admin_institution_name.setText('Banco de prueba')
        w._add_institution()
        assert not errors
        w.admin_card_name.setText('Azul')
        w._add_instrument()
        app.processEvents()
        assert not errors
        assert w._selected_card_id()
        assert w.card_dates_toggle.isChecked()
        w.card_calendar_effective.setDate(QDate(2026,1,1))
        w.card_closing_day.setDate(QDate(2026,10,20))
        w.card_due_day.setDate(QDate(2026,11,10))
        w._save_card_calendar()
        assert not errors
        w._show_page(0)
        assert w.setup_step == 'expense'
        w.setup_action.click()
        assert w.manual_dialog.isVisible()
        w.manual_dialog.hide()
        assert not w.repository.list_orders()
    finally:
        w.database=None
        w.close()
        db.close()
        app.processEvents()


def test_home_to_payment_and_pdf_keeps_card_and_month(repository, monkeypatch):
    repository.add_instrument('other-card','bank','Otra tarjeta','CREDIT_CARD')
    repository.save_instrument_calendar(calendar_id='dates', instrument_id='other-card',
        effective_from='2026-01-01', closing_day=20, due_day=10)
    repository.create_order(order_id='one', ordered_at='2026-10-01', merchant='Compra',
        instrument_id='other-card', original_cents=5000, charged_cents=5000, discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':5000}))
    app=create_application([])
    exports=[]
    monkeypatch.setattr(MainWindow, '_export_family_pdf', lambda self,user:exports.append(user))
    w=MainWindow(database=repository.database,test_mode=True)
    try:
        w.show()
        w.dashboard_period_picker.setDate(QDate(2026,10,1))
        w.dashboard_card_picker.setCurrentIndex(w.dashboard_card_picker.findData('other-card'))
        app.processEvents()
        next(b for b in w.dashboard_bank_payments.findChildren(QPushButton)
             if b.isVisible() and b.text()=='Cobrar por persona').click()
        panel=w.person_receipt_panel
        assert w.navigation.currentRow()==w.pages.currentIndex()==3
        assert panel.selected_period()==date(2026,10,1)
        assert panel.instrument.currentData()=='other-card'
        assert w.collection_archive.isHidden()
        panel.open_person('mama')
        assert panel.person_pdf.isVisible()
        panel.person_pdf.click()
        assert exports==['mama']
        panel.close_detail()
        w.collection_archive_toggle.click()
        assert w.collection_archive.isVisible()
        assert not repository.count('user_payment')
        assert not repository.count('institution_payment')
    finally:
        w.database=None
        w.close()
        app.processEvents()


def test_unsaved_draft_detected_across_months(repository):
    app=create_application([])
    w=MainWindow(database=repository.database,test_mode=True)
    try:
        assert not w._unsaved_sections()
        w._open_manual_expense()
        w.manual_concepts.item(0,1).setText('25.00')
        assert 'Pedidos' in w._unsaved_sections()
        w.manual_concepts.item(0,0).setText('Transporte')
        w.copy_charge.click()
        assert w.order_charged.text() == '25.00'
        w.manual_dialog.hide()
        panel=w.person_receipt_panel
        panel.amount.setText('22')
        panel.period.setDate(panel.period.date().addMonths(1))
        assert 'Cobros' in w._unsaved_sections()
        w.dashboard_period_picker.setDate(w.dashboard_period_picker.date().addMonths(-1))
        assert panel.amount.text()=='22'
        w.dashboard_period_picker.setDate(w.dashboard_period_picker.date().addMonths(1))
        assert not panel.amount.text()
        w.card_payment_amount.insert('37')
        assert 'Tarjetas' in w._unsaved_sections()
        assert not repository.list_orders()
    finally:
        w.database=None
        w.close()
        app.processEvents()


def test_scan_after_cover_is_read_or_identified(tmp_path,monkeypatch):
    import pymupdf
    import pytest
    from valenza.ocr import order_import
    path=tmp_path/'mixed.pdf'
    with pymupdf.open() as doc:
        doc.new_page().insert_text((20,30),'Portada')
        page=doc.new_page(width=200,height=200)
        image=pymupdf.Pixmap(pymupdf.csRGB,pymupdf.IRect(0,0,20,20),False)
        image.clear_with(100)
        page.insert_image(page.rect,pixmap=image)
        doc.save(path)
    monkeypatch.setattr(order_import.shutil,'which',lambda _:None)
    with pytest.raises(ValueError,match='página 2'):
        order_import.read_receipt(path)
    monkeypatch.setattr(order_import.shutil,'which',lambda _:'local')
    monkeypatch.setattr(order_import,'run_tesseract',lambda _: 'Escaneo')
    monkeypatch.setattr(order_import,'parse_receipt',lambda text, review: {'read':text})
    pages=[]
    result=order_import.read_receipt(path,lambda index,total:pages.append((index,total)))
    assert pages==[(1,2),(2,2)]
    assert 'Portada' in result['read'] and 'Escaneo' in result['read']
