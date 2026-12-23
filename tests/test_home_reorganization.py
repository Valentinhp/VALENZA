from datetime import date
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel
from test_product_refunds import repository
from test_home_card_selection import seed
from test_bank_reconciliation import financial_snapshot
from valenza.gui.app import MainWindow,create_application
from valenza.gui.bank_payment_summary import bank_payment_summary


def test_organization_keeps_existing_data_and_all_actions(repository):
    seed(repository);app=create_application([])
    before=financial_snapshot(repository);changes=repository.database.connection.total_changes
    window=MainWindow(database=repository.database,test_mode=True)
    assert window._organized_home
    for month in (9,10,11):
        window.dashboard_period_picker.setDate(QDate(2026,month,1))
        for card in (None,'card','second'):
            window.dashboard_card_picker.setCurrentIndex(window.dashboard_card_picker.findData(card))
            assert window.dashboard_bank_payments.data==bank_payment_summary(repository,date(2026,month,1),card)
    assert sum(not window.dashboard_movements.item(i).isHidden() for i in range(window.dashboard_movements.count()))==min(3,window.dashboard_movements.count())
    window.dashboard_movements_toggle.setChecked(True)
    assert all(not window.dashboard_movements.item(i).isHidden() for i in range(window.dashboard_movements.count()))
    assert window.dashboard_secondary.isHidden()
    window.dashboard_complete_toggle.setChecked(True)
    assert not window.dashboard_secondary.isHidden()
    window.dashboard_distribution_toggle.setChecked(True)
    assert not window.dashboard_donut_chart.isHidden()
    window.dashboard_calendar_toggle.setChecked(True)
    assert not window.dashboard_calendar_total.isHidden()
    window.dashboard_people_rows.select(0)
    identity=window.dashboard_people.item(0,5).text()
    assert window.dashboard_person_details.sections[identity].toggle.isChecked()
    assert len(window.dashboard_navigation_menu.menu().actions())==3
    window.dashboard_navigation_menu.menu().actions()[0].trigger()
    assert window.pages.currentIndex()==window.PAGES.index('Pedidos')
    assert financial_snapshot(repository)==before
    assert repository.database.connection.total_changes==changes
    window.database=None;window.close();app.processEvents()


def test_incomplete_family_scope_is_explained(repository):
    seed(repository)
    repository.create_order(order_id='family-undated',ordered_at='2026-09-01',merchant='Sin fecha',instrument_id='card',original_cents=9000,discount_cents=0,charged_cents=9000,
        allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':9000}),purchase_mode='MSI',financing_specs=(None,))
    app=create_application([]);window=MainWindow(database=repository.database,test_mode=True)
    window.dashboard_period_picker.setDate(QDate(2026,10,1))
    assert 'sin fecha' in window.dashboard_family_scope_notice.text()
    assert 'Por revisar' in window.dashboard_family_scope_notice.text()
    assert any(window.dashboard_people.item(i,1).text()=='Por revisar' for i in range(window.dashboard_people.rowCount()))
    for label in window.dashboard_bank_payments.findChildren(QLabel):
        if label.text().startswith('Banco pide'):assert '$0.00' not in label.text()
    window.database=None;window.close();app.processEvents()
