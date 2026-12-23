from test_manual_msi_capture import capture
from test_pdf_import_preview import preview
from valenza.gui.order_names import choices
from valenza.persistence.search import search_records


def test_manual_title_reuse_and_rename(capture):
    w, repo, errors = capture
    assert w.order_title.currentText() == 'Pedido 1'
    w.order_title.setEditText('Regalo de cumpleaños')
    w.merchant_picker.setCurrentText('Amazon')
    w.order_instrument.setCurrentIndex(w.order_instrument.findData('nu-card'))
    w._title_as_concept()
    assert w.manual_concepts.item(0, 0).text() == 'Regalo de cumpleaños'
    w.manual_concepts.item(0, 1).setText('100.00')
    w.copy_charge.click()
    assert w.save_order_button.isEnabled()
    w.save_order_button.click()
    assert not errors
    order, = repo.list_orders()
    assert order['title'] == 'Regalo de cumpleaños' and order['merchant'] == 'Amazon'
    w._open_manual_expense()
    assert w.order_title.currentText() == 'Pedido 2'
    assert w.order_title.findText(order['title']) >= 0
    w.manual_dialog.close()
    repo.update_order_title(order['id'], 'Fiesta familiar')
    for term in ('Fiesta', 'Amazon'):
        w.order_search.setText(term)
        assert w.orders_table.item(0, 0).text() == 'Fiesta familiar'
        assert any(r['title']=='Fiesta familiar' for r in search_records(repo,term)['results'])
    assert repo.get_order(order['id'])['merchant'] == 'Amazon'


def test_import_title_and_topup(preview):
    dialog, repo, errors = preview
    assert choices(repo, dict(kind='MOBILE_TOPUP',company='Telcel'))[0][0]=='Recarga de Telcel'
    assert dialog.order_title.currentText() == 'Pedido 1'
    dialog.order_title.setCurrentText('Farmacia')
    merchant = dialog.merchant.text()
    dialog.save()
    assert not errors
    order, = repo.list_orders()
    assert order['title']=='Farmacia' and order['merchant']==merchant
    assert repo.get_order(order['id'])['import_evidence']['merchant']==merchant
