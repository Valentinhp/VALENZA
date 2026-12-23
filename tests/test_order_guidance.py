from test_manual_msi_capture import capture
from test_pdf_import_preview import preview
from valenza.gui.app import create_application


def test_manual_next_step_and_removing_last_row(capture):
    window, repo, errors = capture
    table = window.manual_concepts
    hint = window.manual_hint
    assert hint.target is window.order_merchant
    window.order_merchant.setText('Mercado')
    window.order_instrument.setCurrentIndex(window.order_instrument.findData('nu-card'))
    assert hint.cell == (0, 0)
    table.item(0, 0).setText('Prueba')
    assert hint.cell == (0, 1)
    table.item(0, 1).setText('100.01')
    assert hint.target is window.order_charged
    hint.go.click()
    create_application([]).processEvents()
    assert window.order_charged.hasFocus()
    window.copy_charge.click()
    control = table.cellWidget(0, 2)
    control.divide.click()
    control.add_person.setCurrentIndex(control.add_person.findData('joaquin'))
    control.equal_split.click()
    assert sorted(control.shares().values()) == [5000, 5001]
    assert window.save_order_button.isEnabled()
    control.amounts['joaquin'].setText('60')
    assert 'Sobran' in hint.label.text()
    assert not window.save_order_button.isEnabled()
    table.setCurrentCell(0, 0)
    window.remove_concept_button.click()
    assert table.rowCount() == 0 and not window.order_original.text()
    assert not window.save_order_button.isEnabled()
    assert not errors and not repo.list_orders()


def test_pdf_undo_reinstates_exact_split_and_field_hint(preview):
    dialog, repo, errors = preview
    dialog.show()
    first = dialog.table.cellWidget(0, 3)
    first.divide.click()
    first.add_person.setCurrentIndex(first.add_person.findData('friend'))
    first.equal_split.click()
    assert first.shares() == {'owner':12535, 'friend':12535}
    dialog.all_for_me.click()
    assert first.shares()['owner'] == 25070
    dialog.undo_assignment.click()
    assert first.shares() == {'owner':12535, 'friend':12535}
    first.amounts['friend'].setText('115.35')
    assert 'Producto 1' in dialog.guide.label.text()
    assert 'Faltan $10.00' in dialog.guide.label.text()
    first.amounts['friend'].setText('125.35')
    dialog.table.item(1, 1).setText('x')
    assert dialog.guide.cell == (1, 1)
    dialog.guide.go.click()
    assert dialog.table.currentRow() == 1
    assert not repo.list_orders() and not errors


def test_amount_paste_and_decimal_separator():
    import pytest
    from valenza.gui.app import MainWindow
    parse = MainWindow._parse_mxn_to_cents
    assert parse('$1,250.50 MXN') == 125050
    assert parse('12.50') == 1250
    with pytest.raises(ValueError, match='punto'):
        parse('12,50')
    for value in ('1,2,3', '1e4', '1.000,00', '0'*2 + '9'*50):
        with pytest.raises(ValueError):
            parse(value)
