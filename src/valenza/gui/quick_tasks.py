"""Direct routes to common tasks. Opening a route never posts a payment."""
from PySide6.QtWidgets import QMenu, QPushButton


def open_collections(window, card=None):
    window._show_page(window.PAGES.index('Cobros'))
    panel = window.person_receipt_panel
    panel.close_detail()
    if card is not None:
        index = panel.instrument.findData(card)
        if index >= 0:
            panel.instrument.setCurrentIndex(index)
    panel.period.setDate(window.dashboard_period_picker.date())
    window.collections_scroll.verticalScrollBar().setValue(0)


def task_menu(window):
    button = QPushButton('¿Cómo hago…?')
    menu = QMenu(button)
    button.setMenu(menu)

    def show(page):
        window._show_page(window.PAGES.index(page))

    def expense():
        show('Pedidos')
        window._open_manual_expense()

    def import_pdf():
        show('Pedidos')
        window._import_order_pdf()

    def history():
        open_collections(window)
        window.history_person.setCurrentIndex(0)
        window.collection_history_toggle.setChecked(True)
        window._scroll_to_collection(window.collection_history)

    menu.addSection('Primeros pasos')
    menu.addAction('Agregar personas o identificarme', lambda: show('Usuarios'))
    menu.addAction('Agregar una tarjeta', lambda: window._open_card_setup('new'))
    menu.addAction('Configurar el corte y la fecha límite', lambda: window._open_card_setup('dates'))
    menu.addSection('Uso diario')
    menu.addAction('Registrar un gasto y repartirlo', expense)
    menu.addAction('Importar un pedido desde un PDF', import_pdf)
    menu.addAction('Registrar pagos y abonos', lambda: open_collections(window))
    menu.addAction('Revisar o corregir un abono', history)
    menu.addAction('Organizar pagos recurrentes', lambda: show('Suscripciones'))
    menu.addSection('Mis datos')
    menu.addAction('Respaldos y diagnóstico', lambda: show('Configuración'))
    return button
