from datetime import date
import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel
from test_product_refunds import repository
from test_home_card_selection import seed
from test_bank_reconciliation import financial_snapshot
from valenza.gui.app import MainWindow,create_application
from valenza.gui.personal_payment import personal_payment,payment_text
from valenza.gui.bank_payment_summary import bank_payment_summary
from valenza.gui.warm_finance import format_money


def assert_exposed(window):
    assert len(window._home_summary_cards)==6
    for index,card in enumerate(window._home_summary_cards):
        assert card.isVisible() == (index in (1,4,5) or window.more_indicators.isChecked())
    assert window.dashboard_bar_chart.isVisible()
    assert window.dashboard_donut_chart.isVisible()
    assert window.dashboard_expected.isVisible()==window.dashboard_complete_toggle.isChecked()
    assert window.dashboard_received.isVisible()==window.dashboard_complete_toggle.isChecked()


def test_recovered_indicators_keep_current_amounts_for_all_filters(repository):
    seed(repository);app=create_application([])
    before=financial_snapshot(repository);changes=repository.database.connection.total_changes
    window=MainWindow(database=repository.database,test_mode=True)
    window.resize(1366,768);window.show();window.dashboard_privacy.setChecked(True)
    for month in (9,10,11):
        window.dashboard_period_picker.setDate(QDate(2026,month,1))
        for card in (None,'card','second'):
            window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData(card));app.processEvents()
            assert_exposed(window)
            own=personal_payment(repository,date(2026,month,1),card)
            from valenza.gui.family_month_account import account_entries
            entries = account_entries(repository, date(2026,month,1), card)
            msi = sum(e['monthly']['current_cents'] for e in entries if e['monthly']['is_msi'])
            gross = None if own['month_cents'] is None else own['month_cents'] + own['period_discount_cents']
            assert window.dashboard_personal.findChild(QLabel,'summaryAmount').text()==payment_text(gross)
            assert window.dashboard_personal_account.month.text()==payment_text(own['month_cents'])
            assert window.dashboard_msi.findChild(QLabel,'summaryAmount').text()==format_money(msi)
            assert window.dashboard_debt.findChild(QLabel,'summaryAmount').text()==format_money(window.dashboard_month_commitments)
            discount=repository.database.connection.execute("SELECT COALESCE(SUM(discount_cents),0) FROM order_record WHERE order_status='ACTIVE' AND substr(ordered_at,1,7)=? AND (? IS NULL OR instrument_id=?)",(f'2026-{month:02}',card,card)).fetchone()[0]
            assert window.dashboard_discount.findChild(QLabel,'summaryAmount').text()==format_money(discount)
            if card is None:assert 'suma' in window.dashboard_card_picker.currentText()
    for expanded in (True,False):
        window.dashboard_complete_toggle.setChecked(expanded);app.processEvents();assert_exposed(window)
    window.dashboard_privacy.setChecked(False);app.processEvents();assert_exposed(window)
    assert window.dashboard_personal.findChild(QLabel,'summaryAmount').text()=='\u2022'*4
    assert window.dashboard_personal_account.month.text()=='\u2022'*4
    assert '$' not in window.dashboard_expected.text()
    window.dashboard_privacy.setChecked(True);app.processEvents();assert_exposed(window)
    assert financial_snapshot(repository)==before
    assert repository.database.connection.total_changes==changes
    window.database=None;window.close();app.processEvents()


@pytest.mark.parametrize('size',[(680,600),(1366,768),(1920,1080)])
def test_summary_and_installment_text_fit_without_collapsing_indicators(repository,size,tmp_path):
    seed(repository);app=create_application([])
    window=MainWindow(database=repository.database,test_mode=True)
    window.resize(*size);window.show();window.dashboard_privacy.setChecked(True)
    window.dashboard_period_picker.setDate(QDate(2026,10,1))
    for _ in range(5):app.processEvents()
    assert_exposed(window)
    assert window.dashboard_scroll.widget().width()<=window.dashboard_scroll.viewport().width()
    window.more_indicators.setChecked(True);app.processEvents()
    for card in (*window._home_summary_cards,*window.dashboard_calendar_cards):
        for label in card.findChildren(QLabel):
            pixmap=label.pixmap()
            if pixmap is not None and not pixmap.isNull():continue
            assert label.height()>=label.heightForWidth(label.width()),(label.text(),label.size())
    window.dashboard_calendar_toggle.setChecked(True)
    for _ in range(5):app.processEvents()
    assert_exposed(window)
    for card in window.dashboard_calendar_cards:
        for label in card.findChildren(QLabel):assert label.height()>=label.heightForWidth(label.width())
    window.dashboard_complete_toggle.setChecked(True)
    window.dashboard_summary_toggle.setChecked(True)
    for _ in range(5):app.processEvents()
    for toggle in (window.dashboard_calendar_toggle,window.dashboard_complete_toggle,window.dashboard_summary_toggle):toggle.setChecked(False)
    for _ in range(7):app.processEvents()
    content=window.dashboard_scroll.widget()
    required=max(window.dashboard_scroll.viewport().height(),content.layout().minimumHeightForWidth(content.width()))
    assert content.height()<=required+4
    window.grab().save(str(tmp_path/'restored.png'))
    window.database=None;window.close();app.processEvents()
