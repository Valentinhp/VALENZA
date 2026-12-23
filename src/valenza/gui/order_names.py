"""Editable presets shared by manual expenses and PDF review."""
import re
from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QComboBox, QSizePolicy


def choices(repository, draft=None):
    orders = repository.list_orders('ALL') if repository else []
    names = [order['title'] for order in orders if order['title']]
    number = len(orders) + 1
    while f'Pedido {number}' in names:
        number += 1
    options = [f'Pedido {number}']
    if draft and draft.get('kind') == 'MOBILE_TOPUP':
        options.insert(0, 'Recarga de ' + (draft.get('company') or 'celular'))
    options.extend(name for name in names if not re.fullmatch(r'Pedido [0-9]+', name))
    options.extend(['Supermercado', 'Comida', 'Compras para casa', 'Farmacia', 'Gasolina',
                    'Transporte', 'Ropa', 'Recarga de celular', 'Recarga de Telcel', 'Recarga de AT&T', 'Recarga de Movistar', 'Internet', 'Luz', 'Suscripción'])
    merchants = [order['merchant'] for order in orders]
    merchants.extend(['Mercado Libre', 'Mercado Pago', 'Amazon', 'Walmart', 'OXXO', 'Telcel', 'AT&T', 'Movistar'])
    return list(dict.fromkeys(options)), list(dict.fromkeys(merchants))


def picker(label):
    combo = QComboBox()
    combo.setEditable(True)
    combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    combo.setAccessibleName(label)
    combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
    combo.lineEdit().setMaxLength(180)
    combo.completer().setFilterMode(Qt.MatchFlag.MatchContains)
    return combo


def populate(combo, options, value):
    with QSignalBlocker(combo), QSignalBlocker(combo.lineEdit()):
        combo.clear()
        combo.addItems(options)
        combo.setCurrentIndex(combo.findText(value))
        combo.setEditText(value)
