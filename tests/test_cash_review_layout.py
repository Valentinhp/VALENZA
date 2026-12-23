"""Check real widget geometry, including editors embedded in tree rows."""
import pytest
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QAbstractItemView
from test_global_receipts import repo
from test_cash_review import financial
from valenza.gui.app import create_application
from valenza.gui.cash_review import CashReviewDialog


@pytest.mark.parametrize('size',[(680,480),(900,650),(1040,610),(1080,740),(1280,800)])
def test_count_editors_and_footer_fit_with_orders_open_or_closed(repo,tmp_path,size):
    app=create_application([])
    for font in ('segoeui.ttf','seguisb.ttf','georgia.ttf'):
        QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font)
    repo.create_order(order_id='long-layout-order',ordered_at='2026-10-01',
        merchant='Tienda con un nombre largo para comprobar la separación de los pedidos de cada persona',
        instrument_id='card',original_cents=12345678,charged_cents=12345678,discount_cents=0,
        allocations=({'user_id':'mama','amount_cents':12345678},{'user_id':'owner','amount_cents':0}),
        concepts=[dict(description='Producto con descripción extensa para revisar el espacio de los detalles',
            amount_cents=12345678,allocations={'mama':12345678,'owner':0})])
    before=financial(repo)
    dialog=CashReviewDialog(repo);dialog.show();app.processEvents()
    dialog.resize(*size);app.processEvents()
    available=dialog.screen().availableGeometry()
    assert dialog.width()<=size[0] and dialog.height()<=size[1]
    assert dialog.frameGeometry().width()<=available.width() and dialog.frameGeometry().height()<=available.height()
    buttons=(dialog.save_button,dialog.save_local_button,dialog.new_button,
        dialog.old_button,dialog.history_button,dialog.close_button)
    for expanded in (False,True):
        for row in dialog.rows:row['item'].setExpanded(expanded)
        app.processEvents()
        for button in buttons:
            assert button.isVisible()
            rect=button.rect().translated(button.mapTo(dialog,QPoint()))
            assert dialog.rect().contains(rect)
            assert not rect.intersects(dialog.tree.geometry())
        for row in dialog.rows:
            dialog.tree.scrollToItem(row['item'],QAbstractItemView.ScrollHint.PositionAtTop);app.processEvents()
            item_rect=dialog.tree.visualItemRect(row['item'])
            controls=dialog.tree.itemWidget(row['item'],3)
            field=row['field'];check=row['checked']
            assert item_rect.height()>=controls.minimumHeight()
            assert field.height()>=field.sizeHint().height()
            for widget in (field,check):
                rect=widget.rect().translated(widget.mapTo(controls,QPoint()))
                assert controls.rect().contains(rect)
            editor_rect=field.rect().translated(field.mapTo(dialog.tree.viewport(),QPoint()))
            assert dialog.tree.viewport().rect().contains(editor_rect)
        dialog.tree.scrollToTop();app.processEvents()
        assert dialog.grab().save(str(tmp_path/f'layout-{size[0]}-{expanded}.png'))
    # Summary content remains reachable without displacing the footer.
    bar=dialog.overview.verticalScrollBar();bar.setValue(bar.maximum());app.processEvents()
    assert dialog.tree.viewport().height()>=60
    assert financial(repo)==before
    dialog.dirty=False;dialog.close();app.processEvents()


def test_saved_cut_with_missing_order_can_be_reopened(repo):
    from valenza.gui.preparation_record import FORMAT
    app=create_application([])
    before=financial(repo)
    historical=dict(format=FORMAT,name='Corte histórico',date='2026-10-17',
        saved_at='2026-10-17T10:00:00',card_id='card',card_label='Tarjeta sintética',
        target_cents=5000,own_cents=0,rows=[dict(item=dict(
            receivable_id='historical-row',order_id='missing-order',user_id='mama',
            user_name='Persona del corte',source_name='Pedido histórico conservado',
            source_date='2026-10-01',sale_cents=5000,paid_cents=0,remaining_cents=5000),
            contributions=[dict(amount_cents=2000,included=True)])])
    dialog=CashReviewDialog(repo)
    dialog.show_old_cut(historical)
    row=dialog.rows[0]
    assert 'missing-' in row['item'].text(0)
    assert 'Pedido histórico conservado' in row['item'].text(0)
    assert row['field'].text()=='20.00'
    dialog.save_review();dialog.close()
    # Opening the card again follows load_card -> show_old_cut, as in the report.
    again=CashReviewDialog(repo)
    assert again.rows[0]['field'].text()=='20.00'
    assert again.snapshot()['manual_counts'][0]['amount_cents']==2000
    assert financial(repo)==before
    again.dirty=False;again.close();app.processEvents()


@pytest.mark.parametrize('available',[
    QRect(0,0,1067,683),QRect(0,0,960,640),QRect(1920,120,1024,700)])
def test_window_and_footer_fit_inside_available_monitor_area(repo,available,tmp_path):
    app=create_application([])
    for font in ('segoeui.ttf','seguisb.ttf','georgia.ttf'):
        QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font)
    dialog=CashReviewDialog(repo);dialog.show();app.processEvents()
    dialog.resize(1080,900);dialog.move(available.right()-100,available.bottom()-100)
    dialog.fit_to_available_screen(available);app.processEvents()
    assert available.contains(dialog.frameGeometry())
    for button in (dialog.save_button,dialog.new_button,dialog.close_button):
        rect=button.rect().translated(button.mapToGlobal(QPoint()))
        assert available.contains(rect)
        assert dialog.rect().contains(button.rect().translated(button.mapTo(dialog,QPoint())))
    assert dialog.overview.verticalScrollBar().maximum()==0
    assert dialog.grab().save(str(tmp_path/'screen-fit.png'))
    dialog.dirty=False;dialog.close();app.processEvents()
