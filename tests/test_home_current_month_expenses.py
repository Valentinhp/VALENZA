from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel
from test_product_refunds import repository
from test_bank_period_experience import purchase, twelve_dates, calendar
from valenza.gui.app import MainWindow, create_application


def test_initial_expenses_exclude_other_months(repository):
    calendar(repository)
    purchase(repository, dates=twelve_dates())
    purchase(repository, key='normal', amount=150000, purchased='2026-09-05')
    app = create_application([])
    window = MainWindow(database=repository.database, test_mode=True)
    try:
        window.dashboard_privacy.setChecked(True)
        window.dashboard_period_picker.setDate(QDate(2026,10,1))
        from datetime import date
        from valenza.gui.personal_payment import personal_payment
        from valenza.gui.warm_finance import format_money
        expected = personal_payment(repository, date(2026,10,1))
        assert window.dashboard_personal.findChild(QLabel,'summaryAmount').text() == format_money(expected['current_cents'])
        assert window.dashboard_msi.findChild(QLabel,'summaryAmount').text() == format_money(100000)
        window.dashboard_period_picker.setDate(QDate(2027,10,1))
        assert window.dashboard_msi.findChild(QLabel,'summaryAmount').text() == format_money(0)
        assert window.dashboard_personal.findChild(QLabel,'summaryAmount').text() == format_money(0)
    finally:
        window.database = None
        window.close()
        app.processEvents()
