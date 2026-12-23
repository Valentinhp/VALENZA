from datetime import date
from PySide6.QtCore import QDate
from test_product_refunds import repository
from test_bank_period_experience import calendar
from valenza.gui.app import MainWindow,create_application


def test_filters_paid_state_and_msi_date_suggestion(repository):
    repo=repository;calendar(repo)
    for key,when in [('older','2026-09-01'),('newer','2026-09-25')]:
        repo.create_order(order_id=key,ordered_at=when,merchant=key,instrument_id='card',original_cents=10000,
            charged_cents=9000,discount_cents=1000,allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':10000}))
    repo.record_receipt(payment_id='paid',receivable_id='order:older:mama',amount_cents=10000,received_at='2026-10-01')
    app=create_application([]);window=MainWindow(database=repo.database,test_mode=True)
    assert [window.orders_table.item(r,8).text() for r in range(2)]==['newer','older']
    window.order_paid_filter.setCurrentIndex(window.order_paid_filter.findData('PAID'))
    assert window.orders_table.rowCount()==1 and window.orders_table.item(0,8).text()=='older'
    window.order_paid_filter.setCurrentIndex(0)
    window.order_month_filter.setCurrentIndex(window.order_month_filter.findData('2026-10'))
    assert window.orders_table.rowCount()==1 and window.orders_table.item(0,8).text()=='newer'
    window.order_month_filter.setCurrentIndex(window.order_month_filter.findData('2026-09'))
    assert window.orders_table.rowCount()==1 and window.orders_table.item(0,8).text()=='older'
    window.order_month_filter.setCurrentIndex(0)
    window.order_date.setText('2026-09-25')
    window.order_instrument.setCurrentIndex(window.order_instrument.findData('card'))
    window.order_purchase_mode.setCurrentIndex(window.order_purchase_mode.findData('MSI'))
    assert window.order_first_due_date.text()=='2026-11-10'
    window._msi_due_manual=True;window.order_first_due_date.setText('2026-12-10')
    window.order_date.setText('2026-09-01')
    assert window.order_first_due_date.text()=='2026-12-10'
    window.order_suggest_due.click();assert window.order_first_due_date.text()=='2026-10-10'
    window.manual_edit_id=None;window.database=None
    window._msi_due_manual=False
    window.close();app.processEvents()


def test_personal_order_paid_state_uses_final_cost_without_changing_gross_price(repository):
    repo=repository;calendar(repo)
    repo.create_order(order_id='own-paid',ordered_at='2026-09-01',merchant='Propio',instrument_id='card',
        original_cents=10000,charged_cents=8000,discount_cents=2000,
        allocations=({'user_id':'owner','amount_cents':10000},))
    repo.record_receipt(payment_id='personal',receivable_id='order:own-paid:owner',amount_cents=8000,received_at='2026-10-01')
    app=create_application([]);window=MainWindow(database=repo.database,test_mode=True)
    window._forecast_period='2026-10';window._refresh_orders()
    assert window.orders_table.item(0,7).text()=='Pagado'
    assert window.orders_table.item(0,2).text()=='$100.00 MXN'
    assert window.orders_table.item(0,5).text()=='$100.00 MXN'
    assert 'pago neto: $0.00 MXN' in window.orders_table.item(0,11).text()
    window.database=None;window.close();app.processEvents()


def test_order_date_sort_applies_to_cards_and_table_and_survives_filters(repository):
    # Registration order differs from purchase dates, including a year boundary.
    for identity, when in [('january', '2026-01-15'), ('december', '2025-12-30'),
                           ('march', '2026-03-02')]:
        repository.create_order(order_id=identity, ordered_at=when, merchant='Compra '+identity,
            instrument_id='card', original_cents=1000, charged_cents=1000, discount_cents=0,
            allocations=({'user_id': 'owner', 'amount_cents': 1000},))
    app = create_application([])
    window = MainWindow(database=repository.database, test_mode=True)
    changes = repository.database.connection.total_changes

    def identities():
        table = [window.orders_table.item(row, 8).text() for row in range(window.orders_table.rowCount())]
        assert table == [values[8] for values in window.orders_overview.values]
        return table

    try:
        assert window.order_sort.currentData() == 'DATE_DESC'
        assert identities() == ['march', 'january', 'december']
        window.orders_table.selectRow(0)
        window.order_sort.setCurrentIndex(window.order_sort.findData('DATE_ASC'))
        assert identities() == ['december', 'january', 'march']
        assert window._table_id(window.orders_table, 8) == 'march'
        assert 'más antiguos primero' in window.order_results_label.text()
        window.order_search.setText('january')
        assert identities() == ['january']
        window.order_clear_filters.click()
        assert identities() == ['december', 'january', 'march']
        window._refresh_orders()
        assert identities() == ['december', 'january', 'march']
        window.order_sort.setCurrentIndex(window.order_sort.findData('DATE_DESC'))
        assert identities() == ['march', 'january', 'december']
        assert repository.database.connection.total_changes == changes
        repository.update_order_date('december', '2026-04-01')
        window.data_changed.emit('orders')
        assert identities() == ['december', 'march', 'january']
    finally:
        window.database = None
        window.close()
        app.processEvents()


def test_order_opens_with_edit_actions_and_preserves_list_position(repository, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QPushButton, QInputDialog

    for index in range(9):
        repository.create_order(order_id=f'order-{index}', ordered_at='2026-10-01',
            merchant=f'Compra {index}', instrument_id='card', original_cents=1000,
            charged_cents=1000, discount_cents=0,
            allocations=({'user_id': 'owner', 'amount_cents': 1000},))
    repository.cancel_order('order-8', reason='Registro duplicado')
    app = create_application([])
    window = MainWindow(database=repository.database, test_mode=True)
    window.resize(1000, 700)
    window.navigation.setCurrentRow(window.PAGES.index('Pedidos'))
    window.show()
    for _ in range(5):
        app.processEvents()
    assert window.order_filter.currentData() == 'ACTIVE'
    assert window.orders_table.rowCount() == 8
    window.orders_overview.more()
    for _ in range(5):
        app.processEvents()
    scrollbar = window.orders_scroll.verticalScrollBar()
    scrollbar.setValue(scrollbar.maximum())
    position = scrollbar.value()
    assert position > 0
    # Open the last card through the same button used in the list.
    buttons = [b for b in window.orders_overview.findChildren(QPushButton)
               if b.text() == 'Ver / editar pedido' and not b.isHidden()]
    buttons[-1].click()
    app.processEvents()
    assert window.order_detail_dialog.isVisible()
    assert 'Compra 0' in window.order_detail_heading.text()
    assert scrollbar.value() == position
    for size in ((900, 640), (500, 400)):
        window.order_detail_dialog.resize(*size)
        app.processEvents()
        for button in (window.edit_order_button, window.edit_order_date_button, window.edit_concepts_button):
            assert button.isVisible()
            assert window.order_detail_dialog.rect().contains(button.mapTo(window.order_detail_dialog, button.rect().bottomRight()))
        assert window.order_detail_scroll.horizontalScrollBar().maximum() == 0
        window.order_detail_dialog.grab().save(str(tmp_path / f'pedido-{size[0]}.png'))
    monkeypatch.setattr(QInputDialog, 'getText', lambda *a, **kw: ('Compra corregida', True))
    monkeypatch.setattr(window, '_show_information', lambda *_: None)
    window.edit_order_button.click()
    app.processEvents()
    assert repository.get_order('order-0')['merchant'] == 'Compra corregida'
    assert 'Compra corregida' in window.order_detail_heading.text()
    assert window.order_detail_dialog.isVisible()
    assert scrollbar.value() == position
    window.order_detail_dialog.close()
    app.processEvents()
    assert not window.order_detail_dialog.isVisible()
    assert scrollbar.value() == position
    window.order_filter.setCurrentIndex(window.order_filter.findData('CANCELLED'))
    assert window.orders_table.rowCount() == 1
    window.order_clear_filters.click()
    assert window.order_filter.currentData() == 'ACTIVE'
    assert window.orders_table.rowCount() == 8
    window.database = None
    window.close()
    app.processEvents()


def test_selected_order_can_be_settled_for_one_person_and_month(repository,monkeypatch):
    from PySide6.QtWidgets import QMessageBox,QInputDialog

    calendar(repository)
    repository.create_order(order_id='selected-order',ordered_at='2026-10-01',merchant='Pedido elegido',
        instrument_id='card',original_cents=10000,charged_cents=10000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}))
    app=create_application([])
    window=MainWindow(database=repository.database,test_mode=True)
    window._forecast_period='2026-10'
    window.orders_table.selectRow(0)
    choices=iter([('MAMÁ',True),('2026-10',True)])
    monkeypatch.setattr(QInputDialog,'getItem',lambda *args,**kwargs:next(choices))
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(window,'_show_information',lambda *_:None)

    window.settle_order_button.click()

    monthly=repository.collection_monthly_summaries(as_of=date(2026,10,1))
    assert monthly['order:selected-order:mama']['current_cents']==0
    assert monthly['order:selected-order:owner']['current_cents']==4000
    assert not repository.list_institution_payments('card')
    assert next(row for row in repository.people_debt_summary()
                if row['user_id']=='mama')['paid_cents']==6000
    window.database=None
    window.close();app.processEvents()
