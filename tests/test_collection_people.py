from datetime import date

import pytest
from PySide6.QtCore import QDate
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QInputDialog, QPushButton

from test_global_receipts import repo
from test_product_refunds import repository
from valenza.gui.app import MainWindow, create_application
from valenza.persistence.collection_notes import notes_for_month, save_note
from valenza.persistence.database import LocalDatabase
from valenza.persistence.repository import FinanceRepository


def test_detail_partial_payment_keeps_scope_and_recalculates(repo,monkeypatch):
    from valenza.gui.person_receipts import ReceiptPreview
    app = create_application([])
    window = MainWindow(database=repo.database,test_mode=True)
    try:
        window.navigation.setCurrentRow(3)
        panel = window.person_receipt_panel
        panel.period.setDate(QDate(2026,10,1))
        window.show()
        panel.open_person('mama')
        app.processEvents()
        assert panel.details.isVisible() and not panel.month_settlement.isVisible()
        assert 'Pedido sintético msi' in panel.month_lines.text()
        assert panel.received_date.isHidden()
        panel.amount.setText('150')
        assert '$50.00' in panel.after_payment.text() and 'favor' in panel.after_payment.text()
        panel.amount.setText('25')
        assert '$75.00' in panel.after_payment.text() and not panel.full_payment.isEnabled()
        panel.period.setDate(QDate(2026,11,1))
        assert not panel.amount.text()
        panel.period.setDate(QDate(2026,10,1))
        assert panel.amount.text()=='25'
        panel.more_fields.click()
        panel.received_date.setText('2026-10-21')
        def confirm(dialog):
            assert dialog.table.isColumnHidden(2)
            assert '$75.00' in dialog.credit.text()
            dialog.confirm.click()
            return dialog.result()
        monkeypatch.setattr(ReceiptPreview,'exec',confirm)
        panel.register.click()
        assert '$75.00' in panel.summary.text() and panel.full_payment.isEnabled()
        panel.full_payment.click()
        assert 'Mes pagado' in panel.summary.text() and not panel.partial.isVisible()
        assert repo.count('user_payment')==2 and repo.count('institution_payment')==0
        panel.back.click()
        assert panel.people_rows.isVisible() and not panel.details.isVisible()
    finally:
        window.database=None
        window.close()
        app.processEvents()


def test_notes_persist_in_encrypted_database(tmp_path):
    path = tmp_path / 'notes.db'
    db = LocalDatabase.open(path, 'synthetic')
    db.migrate()
    r = FinanceRepository(db)
    r.add_person('a', 'Ana', is_owner=True)
    r.add_person('b', 'Luis')
    r.add_institution('bank', 'Banco')
    for card in ('one','two'):
        r.add_instrument(card, 'bank', card, 'CREDIT_CARD')
    save_note(r, 'one', '2026-10', 'a', 'Paga el viernes', previous='')
    db.close()
    db = LocalDatabase.open(path, 'synthetic')
    try:
        r = FinanceRepository(db)
        assert notes_for_month(r,'one','2026-10') == {'a':'Paga el viernes'}
        assert not notes_for_month(r,'two','2026-10')
        assert not notes_for_month(r,'one','2026-11')
        with pytest.raises(ValueError):
            save_note(r,'one','2026-10','a','Otra',previous='')
        save_note(r,'one','2026-10','a','Pagó',previous='Paga el viernes')
        save_note(r,'one','2026-10','a','',previous='Pagó')
        assert not notes_for_month(r,'one','2026-10')['a']
        assert r.count('user_payment') == r.count('institution_payment') == 0
    finally:
        db.close()


def test_single_person_msi_note_history_and_no_duplicate(repo,monkeypatch):
    app = create_application([])
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/segoeui.ttf')
    app.setFont(QFont('Segoe UI',10))
    window = MainWindow(database=repo.database,test_mode=True)
    try:
        window.resize(760,650)
        window.navigation.setCurrentRow(3)
        panel = window.person_receipt_panel
        panel.period.setDate(QDate(2026,10,1))
        window.show()
        app.processEvents()
        def button(prefix):
            return next(b for b in panel.people_rows.findChildren(QPushButton)
                        if b.isVisible() and b.accessibleName().startswith(prefix))
        monkeypatch.setattr(QInputDialog,'getMultiLineText',lambda *args: ('Nota privada',True))
        button('Añadir nota · Mamá').click()
        app.processEvents()
        assert window.collections_scroll.horizontalScrollBar().maximum()==0
        button('Marcar pagado · Mamá').click()
        app.processEvents()
        assert not panel.error.text()
        assert repo.count('institution_payment') == 0 and repo.count('user_payment') == 1
        assert notes_for_month(repo,'card','2026-10')['mama']=='Nota privada'
        bucket = repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:msi:mama']
        assert bucket['current_cents']==0 and bucket['future_cents']==20000
        assert not any(b.isVisible() and b.text()=='Marcar pagado' for b in panel.people_rows.findChildren(QPushButton))
        button('Ver detalle de Mamá').click()
        panel.history_button.click()
        app.processEvents()
        assert window.history_person.currentData()=='mama' and window.collection_history.rowCount()==1
        panel.month_settlement.click()
        assert panel.month_settlement.text() == 'Pagado'
        assert not panel.month_settlement.isEnabled()
        assert repo.count('institution_payment') == 0 and repo.count('user_payment') == 1
    finally:
        window.database=None
        window.close()
        app.processEvents()


def test_two_people_pay_separately_and_cancellation_reopens_only_one_share(repository):
    from PySide6.QtWidgets import QLabel
    repository.save_instrument_calendar(calendar_id='dates', instrument_id='card',
        effective_from='2026-01-01', closing_day=23, due_day=3)
    repository.create_order(order_id='two', ordered_at='2026-10-25', merchant='Compartido',
        instrument_id='card', original_cents=20000, discount_cents=0, charged_cents=20000,
        allocations=({'user_id':'owner','amount_cents':8000},{'user_id':'mama','amount_cents':12000}),
        purchase_mode='MSI', financing_specs=('2026-12-03','2027-01-03'))
    app = create_application([])
    window = MainWindow(database=repository.database, test_mode=True)
    try:
        panel = window.person_receipt_panel
        panel.period.setDate(QDate(2026,11,1))
        assert window._forecast_date() == date(2026,11,1)
        assert window.dashboard_month_commitments == 10000
        for user, remaining in [('mama',4000), ('owner',0)]:
            panel.person.setCurrentIndex(panel.person.findData(user))
            panel.full_payment.click()
            app.processEvents()
            assert not panel.error.text()
            assert panel.balance.pending == window.dashboard_month_commitments == remaining
        assert panel.month_settlement.text() == 'Pagado'
        from valenza.gui.cash_review_items import cash_review_items
        assert sum(item['remaining_cents'] for item in cash_review_items(repository, 'card', as_of=date(2026,11,1))) == 0
        assert 'Pagado' in window._home_summary_subtitles[4].text()
        assert '23 nov 2026' in panel.month_status.text() and '3 dic 2026' in panel.month_status.text()
        assert any(label.text().startswith('Pagado · Total') for label in window.cards_month_bank.findChildren(QLabel))
        assert window.dashboard_calendar_cards[0].findChild(QLabel, 'summaryAmount').text() == '$0.00 MXN'
        assert repository.count('institution_payment') == 0
        panel.period.setDate(QDate(2026,12,1))
        assert window.dashboard_month_commitments == 10000
        panel.period.setDate(QDate(2026,11,1))
        assert window.dashboard_month_commitments == 0
        payment = repository.database.connection.execute(
            "SELECT id FROM user_payment WHERE user_id='mama'").fetchone()[0]
        repository.cancel_user_payment(payment, reason='Corrección')
        window.data_changed.emit('collections')
        assert panel.balance.pending == window.dashboard_month_commitments == 6000
    finally:
        window.database = None
        window.close()
        app.processEvents()
