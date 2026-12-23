from datetime import date
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QMessageBox
from test_product_refunds import repository
from test_payment_preparation import prepared_repo,msi_preparation_order,snapshot
from valenza.gui.app import MainWindow,create_application
from valenza.gui.cash_review import CashReviewDialog


def test_cash_month_selector_preserves_saved_months_and_never_changes_debts(prepared_repo,monkeypatch):
    app=create_application([]);msi_preparation_order(prepared_repo)
    before=snapshot(prepared_repo)
    dialog=CashReviewDialog(prepared_repo)
    dialog.period.setDate(QDate(2026,10,1))
    assert dialog.review_period=='2026-10'
    assert any(r['share'].get('installment_number')==2 for r in dialog.rows)
    row=next(r for r in dialog.rows if r['share'].get('is_msi'))
    row['checked'].setChecked(True)
    marked=dialog.snapshot()['manual_counts']
    monkeypatch.setattr(QMessageBox,'question',lambda *a,**kw:QMessageBox.StandardButton.No)
    dialog.period.setDate(QDate(2026,11,1))
    assert dialog.review_period=='2026-10'
    assert dialog.period.date().toString('yyyy-MM')=='2026-10'
    assert dialog.snapshot()['manual_counts']==marked
    dialog.save_review()
    dialog.next_month.click()
    assert dialog.review_period=='2026-11'
    assert not dialog.snapshot()['manual_counts']
    assert all(r['share'].get('installment_number')==3 for r in dialog.rows if r['share'].get('is_msi'))
    dialog.previous_month.click()
    assert dialog.snapshot()['manual_counts']==marked
    after=snapshot(prepared_repo)
    assert {k:v for k,v in after.items() if k!='audit_event'}=={k:v for k,v in before.items() if k!='audit_event'}
    dialog.dirty=False;dialog.close();app.processEvents()


def test_orders_search_reset_and_secondary_actions(repository):
    app=create_application([])
    for identity,merchant,concept in [('one','Supermercado','Manzanas rojas'),('two','Farmacia','Vitaminas')]:
        repository.create_order(order_id=identity,ordered_at='2026-10-01',merchant=merchant,instrument_id='card',
            original_cents=1000,discount_cents=0,charged_cents=1000,
            allocations=({'user_id':'owner','amount_cents':1000},),
            concepts=[dict(description=concept,amount_cents=1000,allocations={'owner':1000})])
    window=MainWindow(database=repository.database,test_mode=True)
    changes=repository.database.connection.total_changes
    assert window.order_actions_panel.isHidden()
    window.order_search.setText('MANZANAS supermercado')
    assert window.orders_table.rowCount()==1
    assert window.orders_table.item(0,8).text()=='one'
    assert '1 pedido' in window.order_results_label.text()
    window._select_overview_order('one')
    window.order_actions_toggle.setChecked(True)
    assert not window.order_actions_panel.isHidden()
    window.order_search.setText('no matching order')
    assert window.orders_table.rowCount()==0
    assert not window.order_actions_toggle.isEnabled()
    window.order_clear_filters.click()
    assert window.order_search.text()=='' and window.orders_table.rowCount()==2
    assert repository.database.connection.total_changes==changes
    window.database=None;window.close();app.processEvents()
