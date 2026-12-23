"""Monthly shares, independent from the date a person paid."""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from valenza.gui.family_month_account import account_entries
from valenza.gui.month_settlement import month_balance
from valenza.gui.warm_finance import format_money, period_label


def months(end):
    last = end.year * 12 + end.month - 1
    return [date(i // 12, i % 12 + 1, 1) for i in range(last - 5, last + 1)]


def comparison(values):
    previous, current = values[-2:]
    delta = current - previous
    if not delta:
        return 'Sin cambio frente al mes anterior' if current else 'Sin gasto registrado en los dos últimos meses'
    change = ('Subió ' if delta > 0 else 'Bajó ') + format_money(abs(delta))
    if previous:
        change += f' ({Decimal(abs(delta)) * 100 / previous:.1f} %)'
    return change + ' frente al mes anterior'


def monthly_report(repository, end, card=None, person=None):
    aliases = {item['id']: item['alias'] for item in repository.list_all_instruments()}
    series = defaultdict(lambda: [0] * 6)
    details = defaultdict(list)
    labels = []
    reviews = set()
    for i, month in enumerate(months(end)):
        labels.append(period_label(month.strftime('%Y-%m')))
        for entry in account_entries(repository, month, card):
            uid = entry['user_id']
            if entry['participant_role'] not in ('PERSONAL', 'FAMILY') or (person is not None and uid != person):
                continue
            bucket = entry['monthly']
            instrument = bucket['instrument_id']
            balance = month_balance([entry], [instrument])
            if i == 5 and balance.review:
                reviews.add(uid)
            if not balance.assigned:
                continue
            series[uid][i] += balance.assigned
            if i == 5:
                alias = aliases.get(instrument, 'Sin tarjeta')
                source = entry.get('source_name') or 'Compra'
                if bucket['is_msi']:
                    source += ' (cuota)'
                details[uid].append((alias, source, balance.assigned, balance.paid, balance.pending))
    people = {p['id']: p['name'] for p in repository.list_people()
              if (person is None or p['id'] == person) and
              (p['active'] or p['id'] in series or p['id'] in reviews)}
    return dict(labels=labels, series=dict(series), people=people, details=dict(details),
                scope=aliases.get(card, 'Todas las tarjetas'), reviews=reviews,
                totals=[sum(v[i] for v in series.values()) for i in range(6)])


def show_spending(window, report):
    from PySide6.QtWidgets import (QDialog, QVBoxLayout, QGridLayout, QLabel,
                                   QProgressBar, QComboBox, QPushButton)
    from PySide6.QtCore import Qt
    from valenza.gui.warm_finance import apply_warm_surface, warm_section
    dialog = QDialog(window)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setWindowTitle('Gastos por mes')
    dialog.resize(540, 420)
    apply_warm_surface(dialog, 'warmSpending')
    layout = QVBoxLayout(dialog)
    picker = QComboBox()
    picker.setAccessibleName('Comparar gastos de')
    picker.addItem('Todos', None)
    for uid, name in report['people'].items():
        picker.addItem(name, uid)
    layout.addWidget(picker)
    frame, body = warm_section('Gastos por mes')
    layout.addWidget(frame)
    scope = QLabel()
    scope.setTextFormat(Qt.TextFormat.PlainText)
    scope.setText(report['scope'] + ' · ' + report['labels'][-1])
    scope.setWordWrap(True)
    body.addWidget(scope)
    headline = QLabel()
    headline.setObjectName('summaryAmount')
    body.addWidget(headline)
    change = QLabel()
    change.setWordWrap(True)
    body.addWidget(change)
    grid = QGridLayout()
    grid.setColumnStretch(1, 1)
    body.addLayout(grid)
    rows = []
    for i, label in enumerate(report['labels']):
        bar = QProgressBar()
        bar.setTextVisible(False)
        bar.setRange(0, 1000)
        bar.setAccessibleName(label)
        if i == 5:
            bar.setStyleSheet('QProgressBar::chunk {background:#a85032;border-radius:4px;}')
        amount = QLabel()
        grid.addWidget(QLabel(label), i, 0)
        grid.addWidget(bar, i, 1)
        grid.addWidget(amount, i, 2, Qt.AlignmentFlag.AlignRight)
        rows.append((bar, amount))
    note = QLabel('Compras y cuotas asignadas a cada corte antes de descuentos personales. Los pagos no reducen el gasto. Un mes sin registros se muestra en cero.')
    note.setWordWrap(True)
    body.addWidget(note)
    close = QPushButton('Cerrar')
    close.clicked.connect(dialog.accept)
    layout.addWidget(close)

    def refresh():
        uid = picker.currentData()
        values = report['totals'] if uid is None else report['series'].get(uid, [0]*6)
        headline.setText(format_money(values[-1]))
        change.setText(comparison(values))
        peak = max(values) or 1
        for (bar, amount), value in zip(rows, values):
            bar.setValue(round(1000 * value / peak))
            amount.setText(format_money(value))
            bar.setAccessibleDescription(amount.text())

    picker.currentIndexChanged.connect(refresh)
    refresh()
    dialog.open()
    return dialog
