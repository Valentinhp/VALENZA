from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel
from test_product_refunds import repository
from test_personal_payment import populate
from valenza.gui.app import MainWindow, create_application


def test_month_indicators_show_before_and_after_discounts(repository):
    populate(repository)
    app=create_application([])
    window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_period_picker.setDate(QDate(2026,10,1))
    window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData('card'))
    window.dashboard_privacy.setChecked(True)
    assert window.dashboard_personal.findChild(QLabel,'summaryAmount').text()=='$20.00 MXN'
    assert window.dashboard_personal_account.month.text()=='$15.00 MXN'
    assert 'antes de descuentos' in window._home_summary_subtitles[0].text()
    assert 'restar descuentos' in window._home_summary_subtitles[5].text()
    window.dashboard_privacy.setChecked(False)
    assert '$' not in window.dashboard_personal.findChild(QLabel,'summaryAmount').text()
    window.database=None
    window.close()
    app.processEvents()
