"""One row per person for the selected card and cut month."""
from collections import defaultdict
from datetime import date
from html import escape
from uuid import uuid4

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QGridLayout, QInputDialog, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from valenza.gui.design_system import FlowLayout
from valenza.gui.home_style import person_initial
from valenza.gui.family_month_account import account_entries
from valenza.gui.warm_finance import format_money
from valenza.persistence.collection_notes import notes_for_month, save_note
from valenza.persistence.database import DATABASE_ERRORS


def plain(text):
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    label.setWordWrap(True)
    label.setMinimumWidth(0)
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return label


class CollectionPeople(QWidget):
    detail_requested = Signal(str)

    def __init__(self, panel):
        super().__init__(panel)
        self.panel = panel
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(4)
        self.busy = False

    def refresh(self):
        while self.body.count():
            item = self.body.takeAt(0).widget()
            item.hide()
            item.deleteLater()
        panel = self.panel
        card = panel.instrument.currentData()
        self.scope = (card, panel.selected_period())
        self.entries = {}
        self.month_entries = []
        self.notes = {}
        if not card:
            self.body.addWidget(plain('Elige una tarjeta para ver las cuentas del mes.'))
            return
        period = self.scope[1]
        self.notes = notes_for_month(panel.repository, card, period.strftime('%Y-%m'))
        grouped = defaultdict(list)
        for entry in account_entries(panel.repository, period, card):
            if entry['participant_role'] in ('PERSONAL', 'FAMILY') and entry['monthly']['instrument_id'] == card:
                grouped[entry['user_id']].append(entry)
                self.month_entries.append(entry)
        for index in range(panel.person.count()):
            user = panel.person.itemData(index)
            name = panel.person.itemText(index)
            rows = grouped[user]
            pending = sum(r['monthly']['current_cents'] for r in rows)
            earlier = sum(r['monthly']['overdue_cents'] for r in rows)
            assigned = sum(r.get('month_assigned_cents', 0) for r in rows)
            self.entries[user] = rows
            status = 'Pendiente' if pending else 'Pagado' if assigned else 'Sin cargos'
            if any(r['monthly']['inconsistent'] for r in rows):
                status = 'Por revisar'
            self.add_row(user, name, pending, earlier, status, self.notes.get(user, ''))
        if not panel.person.count():
            self.body.addWidget(plain('Agrega una persona en Usuarios para empezar.'))

    def add_row(self, user, name, pending, earlier, status, note):
        frame = QFrame()
        frame.setObjectName('personPayment')
        frame.setStyleSheet('QFrame#personPayment {border-bottom:1px solid #e7dfd5;}')
        grid = QGridLayout(frame)
        grid.setContentsMargins(4, 6, 4, 6)
        grid.setVerticalSpacing(6)
        heading = plain(name)
        heading.setObjectName('sectionTitle')
        heading_row = QGridLayout()
        heading_row.addWidget(person_initial(name, self.body.count()), 0, 0)
        heading_row.addWidget(heading, 0, 1)
        heading_row.setColumnStretch(1, 1)
        grid.addLayout(heading_row, 0, 0)
        amount = QLabel(format_money(pending))
        amount.setStyleSheet('font-weight:600;color:#26343c;font-size:16px;')
        grid.addWidget(amount, 0, 1)
        badge = QLabel(status)
        colors = {'Pagado': ('#e0efe4','#245d39'), 'Pendiente': ('#fae6ce','#86400c')}
        background, ink = colors.get(status, ('#eee9e3','#53473f'))
        badge.setStyleSheet(f'background:{background};color:{ink};border-radius:6px;padding:3px 8px')
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setMinimumWidth(96)
        grid.addWidget(badge, 0, 2)
        grid.setColumnStretch(0, 1)
        actions = FlowLayout()
        scope = self.scope
        if status == 'Pendiente':
            pay = QPushButton('Marcar pagado')
            pay.setObjectName('primaryAction')
            pay.setAccessibleName(f'Marcar pagado · {name} · {format_money(pending)}')
            pay.setToolTip('Registra solo el saldo de esta persona en el corte elegido.')
            pay.clicked.connect(lambda: self.pay(user, name, pending, scope))
            actions.addWidget(pay)
        details = QPushButton('Ver detalle')
        details.setAccessibleName('Ver detalle de ' + name)
        details.clicked.connect(lambda: self.detail_requested.emit(user))
        actions.addWidget(details)
        edit = QPushButton('Editar nota' if note else 'Añadir nota')
        edit.setAccessibleName(edit.text() + ' · ' + name)
        edit.clicked.connect(lambda: self.edit_note(user, name, note, scope))
        actions.addWidget(edit)
        if earlier:
            previous = plain('Pendiente anterior · ' + format_money(earlier))
            previous.setObjectName('secondaryText')
            grid.addWidget(previous, 1, 0, 1, 3)
        if note:
            preview = plain('Nota · ' + ' '.join(note.split())[:100] + ('…' if len(note) > 100 else ''))
            preview.setToolTip('<p>' + escape(note).replace('\n', '<br>') + '</p>')
            grid.addWidget(preview, 2, 0, 1, 3)
        grid.addLayout(actions, 3, 0, 1, 3)
        self.body.addWidget(frame)

    def edit_note(self, user, name, note, scope):
        card, period = scope
        panel = self.panel
        text, accepted = QInputDialog.getMultiLineText(
            self, 'Nota privada · ' + name,
            f'{panel.instrument.currentText()} · {period:%m/%Y}\n¿Qué quedó pendiente o qué acordaron?\n'
            'La nota no cambia el saldo ni aparece en el PDF. Deja el campo vacío para quitarla.', note)
        if not accepted:
            return
        try:
            save_note(panel.repository, card, period.strftime('%Y-%m'), user, text, previous=note)
            self.refresh()
            panel.refresh_note()
            panel.error.clear()
        except ValueError as error:
            panel.error.setText(str(error))
        except DATABASE_ERRORS:
            panel.error.setText('No se pudo guardar la nota. Revisa el almacenamiento.')

    def pay(self, user, name, expected, scope):
        if self.busy or scope != self.scope:
            return
        panel = self.panel
        self.busy = True
        try:
            accounts = panel._person_month_accounts(user)
            if expected <= 0 or sum(a['month_cents'] for a in accounts) != expected:
                raise ValueError('El saldo cambió. Revisa los importes antes de volver a marcar.')
            panel.repository.record_global_receipt(
                payment_id=str(uuid4()), user_id=user, amount_cents=expected,
                received_at=date.today().isoformat(), reference=f'Cobro del corte {scope[1]:%Y-%m}',
                applications={a['receivable_id']: a['month_cents'] for a in accounts},
                expected_balances={a['receivable_id']: a['remaining_cents'] for a in accounts},
                expected_reconciliation={a['receivable_id']: {k: a[k] for k in ('undistributed_cents','eligible_cents')}
                                         for a in accounts},
                include_future=True,
                installment_targets={a['receivable_id']: a['month_targets'] for a in accounts if a['month_targets']})
            panel.error.clear()
            panel.changed()
            panel.feedback.setText(f'{name} · {format_money(expected)} · Pagado en {scope[1]:%m/%Y}')
            panel.feedback.show()
        except ValueError as error:
            panel.error.setText(str(error))
        except DATABASE_ERRORS:
            panel.error.setText('No se pudo registrar el abono. Revisa el historial antes de reintentar.')
        finally:
            self.busy = False
