import pytest
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDateEdit, QDialog
from test_product_refunds import repository, purchase_args
from valenza.gui.app import MainWindow, create_application


def test_change_date_preserves_order_and_rejects_invalid_dates(repository):
    repository.create_order(**purchase_args())
    before = repository.get_order('order')
    repository.update_order_date('order', '2026-08-15')
    after = repository.get_order('order')
    assert after['ordered_at'] == '2026-08-15'
    for key in ('charged_cents', 'allocations', 'product_refunds', 'import_evidence'):
        assert after[key] == before[key]
    with pytest.raises(ValueError):
        repository.update_order_date('order', '2026-02-30')
    with pytest.raises(ValueError):
        repository.update_order_date('missing', '2026-08-15')
    assert repository.get_order('order')['ordered_at'] == '2026-08-15'


def test_date_editor_saves_selected_date(repository, monkeypatch):
    repository.create_order(**purchase_args())
    app = create_application([])
    window = MainWindow(database=repository.database, test_mode=True)
    window.orders_table.selectRow(0)
    monkeypatch.setattr(window, '_show_information', lambda *_: None)

    def accept(dialog):
        dialog.findChild(QDateEdit).setDate(QDate(2026, 8, 15))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, 'exec', accept)
    window.edit_order_date_button.click()
    assert repository.get_order('order')['ordered_at'] == '2026-08-15'
    window.database = None
    window.close()
    app.processEvents()
