from datetime import date

import pytest
from PySide6.QtCore import QDate
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QPushButton
from test_product_refunds import repository
from test_home_card_selection import seed
from test_bank_reconciliation import financial_snapshot
from valenza.gui.app import MainWindow, create_application
from valenza.gui.bank_payment_summary import bank_payment_summary


@pytest.mark.parametrize('size', [(680, 600), (1366, 768), (1920, 1080)])
def test_home_compact_keeps_values_and_actions(repository, size):
    seed(repository)
    app = create_application([])
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/segoeui.ttf')
    app.setFont(QFont('Segoe UI', 10))
    before = financial_snapshot(repository)
    changes = repository.database.connection.total_changes
    window = MainWindow(database=repository.database, test_mode=True)
    window.dashboard_period_picker.setDate(QDate(2026, 10, 1))
    window.resize(*size); window.show()
    for _ in range(5): app.processEvents()
    assert window.dashboard_scroll.widget().width() <= window.dashboard_scroll.viewport().width()
    view = window.dashboard_bank_payments
    expected = bank_payment_summary(repository, date(2026, 10, 1))
    assert view.data == expected
    for index in range(view.picker.count()):
        view.picker.setCurrentIndex(index); app.processEvents()
        row = next(r for r in expected['rows'] if r['account_id'] == view.picker.currentData())
        assert view.data['rows'][index] == row
    button = next(b for b in view.findChildren(QPushButton) if b.text() == 'Ver desglose' and b.isVisible())
    button.click(); app.processEvents()
    assert window.dashboard_scroll.widget().width() <= window.dashboard_scroll.viewport().width()
    assert any(b.accessibleName().endswith('2026-10') and b.isVisible() for b in view.findChildren(QPushButton))
    assert not any(b.text() == 'Asignar pagos / origen del dinero' and b.isVisible() for b in view.findChildren(QPushButton))
    window.dashboard_people_rows.select(0); app.processEvents()
    person_id = window.dashboard_people.item(0, 5).text()
    assert window.dashboard_person_details.sections[person_id].toggle.isChecked()
    window.dashboard_summary_toggle.setChecked(True); app.processEvents()
    assert window.dashboard_card_picker.isVisible()
    assert not window.dashboard_personal.isVisible()
    window.more_indicators.click()
    window.dashboard_complete_toggle.setChecked(True)
    app.processEvents()
    assert window.dashboard_personal.isVisible() and window.dashboard_bar_chart.isVisible()
    window.dashboard_complete_toggle.setChecked(False); app.processEvents()
    assert window.dashboard_personal.isVisible() and window.dashboard_bar_chart.isVisible()
    assert window.dashboard_bank_payments.isVisible()
    assert financial_snapshot(repository) == before
    assert repository.database.connection.total_changes == changes
    window.database = None; window.close(); app.processEvents()


def test_home_payment_button_records_one_month_and_updates_home(repository):
    repository.save_instrument_calendar(calendar_id='one-click',instrument_id='card',
        effective_from='2026-01-01',closing_day=15,due_day=25)
    repository.create_order(order_id='one-click',ordered_at='2026-10-01',merchant='Mes seleccionado',instrument_id='card',
        original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}))
    app=create_application([])
    window=MainWindow(database=repository.database,test_mode=True)
    messages=[]
    window._show_information=messages.append
    try:
        window.dashboard_period_picker.setDate(QDate(2026,10,1))
        window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('card'))
        window.show();app.processEvents()
        button=next(b for b in window.dashboard_bank_payments.findChildren(QPushButton)
                    if b.text()=='Marcar todo como pagado' and b.isVisible())
        panel = window.person_receipt_panel
        assert panel.selected_period() == date(2026,10,1)
        panel.instrument.setCurrentIndex(panel.instrument.findData('card'))
        button.click();app.processEvents()
        assert bank_payment_summary(repository,date(2026,10,1),'card')['rows'][0]['month_cents']==10000
        assert window.dashboard_month_commitments == 0
        monthly=repository.collection_monthly_summaries(as_of=date(2026,10,1))
        assert monthly['order:one-click:owner']['current_cents']==0
        assert monthly['order:one-click:mama']['current_cents']==0
        assert repository.count('institution_payment')==0
        assert repository.count('user_payment')==2
        assert messages and '10/2026 saldado' in messages[0]
        paid = next(b for b in window.dashboard_bank_payments.findChildren(QPushButton)
                    if b.text()=='Pagado' and b.isVisible())
        assert not paid.isEnabled() and not panel.month_settlement.isEnabled()
        paid.click()
        panel.month_settlement.click()
        assert repository.count('institution_payment')==0
        assert repository.count('user_payment')==2
    finally:
        window.database=None;window.close();app.processEvents()
