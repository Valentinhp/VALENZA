from __future__ import annotations

from uuid import uuid4
from datetime import date
from calendar import monthrange
from PySide6.QtCore import Signal, Qt, QSignalBlocker
from PySide6.QtWidgets import (QDialog, QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QFormLayout, QBoxLayout, QLineEdit, QLabel,
                              QSizePolicy, QHeaderView,
                              QLayout, QSpinBox, QRadioButton,
                              QTableWidget, QTableWidgetItem, QPushButton, QComboBox, QCheckBox, QMessageBox, QScrollArea, QTextEdit)
from valenza.ocr.order_import import money, validate, RECEIPT_FIELD_NAMES
from valenza.persistence.database import DATABASE_ERRORS
from valenza.finance.refund_repurchase import refund_repurchase_amounts
from valenza.gui.warm_finance import apply_warm_surface, FinancialSummary, line_icon
from valenza.gui.branding import brand_icon
from valenza.gui.order_guidance import OrderHint, split_issue
from valenza.gui.design_system import WarmScrollArea, FlowLayout


def pesos(cents):
    return ('-' if cents < 0 else '') + f'{abs(cents) // 100}.{abs(cents) % 100:02d}'


class ProductAssignment(QWidget):
    changed = Signal()

    def __init__(self, people, original, parent=None):
        super().__init__(parent)
        self.original = original
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        controls = QHBoxLayout()
        self.person = QComboBox()
        self.person.setAccessibleName('Persona responsable del concepto')
        self.person.setToolTip('Elige una persona o usa Dividir para repartir el importe.')
        for person in people:
            self.person.addItem('Yo' if person['is_owner'] else str(person['name']), str(person['id']))
        self.person.setCurrentIndex(next((i for i, p in enumerate(people) if p['is_owner']), -1))
        controls.addWidget(self.person, 1)
        self.shared_summary = QLabel()
        self.shared_summary.hide()
        controls.addWidget(self.shared_summary, 1)
        self.divide = QPushButton('Dividir')
        self.divide.setAccessibleName('Activar o desactivar el reparto compartido')
        self.divide.setCheckable(True)
        controls.addWidget(self.divide)
        layout.addLayout(controls)
        self.split_fields = QWidget()
        form = QFormLayout(self.split_fields)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.amounts = {}
        for person in people:
            edit = QLineEdit('0.00')
            edit.setAccessibleName('Importe asignado a ' + ('Yo, propietario' if person['is_owner'] else str(person['name'])) + ', en MXN')
            self.amounts[str(person['id'])] = edit
            form.addRow(('Yo · propietario' if person['is_owner'] else str(person['name'])) + ' (MXN)', edit)
            edit.textChanged.connect(self._split_changed)
        self.add_person = QComboBox()
        self.add_person.setPlaceholderText('Agregar persona')
        self.add_person.setAccessibleName('Agregar participante al reparto')
        for person in people:
            self.add_person.addItem('Yo' if person['is_owner'] else str(person['name']), str(person['id']))
        self.add_person.setCurrentIndex(-1)
        form.addRow(self.add_person)
        self.equal_split = QPushButton('Dividir por igual')
        self.equal_split.setToolTip('Reparte el importe entre las personas visibles. Los centavos sobrantes se asignan en orden.')
        self.equal_split.clicked.connect(self._equal_split)
        form.addRow(self.equal_split)
        self.split_status = QLabel()
        self.split_status.setWordWrap(True)
        form.addRow(self.split_status)
        self.add_person.currentIndexChanged.connect(self._add_split_person)
        self.split_fields.hide()
        layout.addWidget(self.split_fields)
        self.person.currentIndexChanged.connect(self._select_person)
        self.divide.toggled.connect(self._toggle_split)

    def _select_person(self):
        self.divide.setChecked(False)
        self.changed.emit()

    def _toggle_split(self, divided):
        if divided:
            try:
                original = self.original()
            except ValueError:
                original = 0
            for person, edit in self.amounts.items():
                edit.setText(pesos(original if person == self.person.currentData() else 0))
        self.split_fields.setVisible(divided)
        self.person.setVisible(not divided)
        self.shared_summary.setVisible(divided)
        self._split_changed()
        self.divide.setText('Una persona' if divided else 'Dividir')
        self.changed.emit()

    def _add_split_person(self, index):
        person = self.add_person.itemData(index)
        if person in self.amounts:
            field = self.amounts[person]
            self.split_fields.layout().setRowVisible(field, True)
            field.setFocus()
            field.selectAll()
            self._split_status()
            self.changed.emit()
        with QSignalBlocker(self.add_person):
            self.add_person.setCurrentIndex(-1)

    def _participants(self):
        return [field for field in self.amounts.values() if not field.isHidden()]

    def _equal_split(self):
        fields = self._participants()
        try:
            total = self.original()
        except ValueError:
            return
        if not fields or total <= 0:
            return
        share, extra = divmod(total, len(fields))
        for index, field in enumerate(fields):
            with QSignalBlocker(field):
                field.setText(pesos(share + (index < extra)))
        self._split_changed()

    def _split_status(self):
        if not self.divide.isChecked():
            return
        count = len(self._participants())
        try:
            total = self.original()
            self.equal_split.setEnabled(count > 1 and total > 0)
            message = split_issue(total, self.shares())
            self.split_status.setText(message or ('Agrega a quien comparte el gasto.' if count < 2 else 'Reparto completo'))
        except ValueError:
            self.split_status.setText('Revisa los importes.')

    def _split_changed(self, *_):
        positive = 0
        for field in self.amounts.values():
            try:
                if money(field.text()) > 0:
                    positive += 1
                    self.split_fields.layout().setRowVisible(field, True)
                elif not field.hasFocus():
                    self.split_fields.layout().setRowVisible(field, False)
            except ValueError:
                self.split_fields.layout().setRowVisible(field, True)
        self._split_status()
        self.shared_summary.setText(f'Compartido · {positive} personas')
        self.changed.emit()

    def shares(self):
        if self.divide.isChecked():
            return {person: money(edit.text()) for person, edit in self.amounts.items()}
        selected = self.person.currentData()
        if selected is None:
            raise ValueError('Configura Yo o selecciona una persona para cada producto.')
        return {person: self.original() if person == selected else 0 for person in self.amounts}

    def refresh_people(self, people):
        """Update a live draft without replacing its selection or split text."""
        from PySide6.QtCore import QSignalBlocker
        selected = self.person.currentData()
        with QSignalBlocker(self.person):
            for person in people:
                person_id = str(person['id'])
                label = 'Yo' if person['is_owner'] else str(person['name'])
                split_label = ('Yo · propietario' if person['is_owner'] else str(person['name'])) + ' (MXN)'
                index = self.person.findData(person_id)
                if index < 0:
                    self.person.addItem(label, person_id)
                    edit = QLineEdit('0.00')
                    edit.setAccessibleName('Importe asignado a ' + label + ', en MXN')
                    self.amounts[person_id] = edit
                    self.split_fields.layout().addRow(split_label, edit)
                    edit.textChanged.connect(self._split_changed)
                    self.add_person.addItem(label, person_id)
                else:
                    self.person.setItemText(index, label)
                    self.split_fields.layout().labelForField(self.amounts[person_id]).setText(split_label)
                    self.amounts[person_id].setAccessibleName('Importe asignado a ' + label + ', en MXN')
            self.person.setCurrentIndex(self.person.findData(selected))


class ProductRefundEditor(QWidget):
    changed = Signal()

    def __init__(self, people, instruments, original, parent=None):
        super().__init__(parent)
        self.original = original
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        form = QGridLayout(self)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(3)
        self.product_name = QLabel()
        self.product_name.setWordWrap(True)
        self.product_name.setMaximumHeight(42)
        self.amount = QLineEdit()
        self.amount.setAccessibleName('Importe de la devolución en MXN')
        self.amount.setMaximumWidth(100)
        self.status = QComboBox()
        self.status.setAccessibleName('Estado real del reembolso: pendiente o acreditado')
        self.status.addItem('Pendiente', 'PENDING')
        self.status.addItem('Acreditado', 'ACCREDITED')
        self.destination = QComboBox()
        self.destination.setAccessibleName('Destino real del reembolso')
        self.destination.addItem('Confirma el destino real', None)
        for instrument in instruments:
            kind = {'WALLET_BALANCE': 'Billetera', 'CREDIT_CARD': 'Tarjeta',
                    'CREDIT_LINE': 'Crédito', 'OTHER': 'Otro'}[instrument['instrument_type']]
            self.destination.addItem(brand_icon(instrument.get('institution_name', ''), 'institution'), f"{instrument['alias']} ({kind})", instrument['id'])
        self.accredited_at = QLineEdit()
        self.accredited_at.setAccessibleName('Fecha real de acreditación del reembolso, AAAA-MM-DD')
        self.accredited_at.setPlaceholderText('AAAA-MM-DD')
        self.accredited_at.setMaximumWidth(125)
        self.accredited_at.setEnabled(False)
        self.allocation = ProductAssignment(people, self.net_cost, self)
        self.repurchase = QPushButton('Lo compré de nuevo')
        self.repurchase.setCheckable(True)
        self.repurchase_fields = QWidget()
        purchase_layout = QHBoxLayout(self.repurchase_fields)
        purchase_layout.setContentsMargins(0, 0, 0, 0)
        self.repurchase_amount = QLineEdit()
        self.repurchase_amount.setAccessibleName('Importe de la recompra en MXN')
        self.repurchase_amount.setMaximumWidth(100)
        self.repurchase_date = QLineEdit()
        self.repurchase_date.setAccessibleName('Fecha de la recompra, AAAA-MM-DD')
        self.repurchase_date.setPlaceholderText('AAAA-MM-DD')
        self.repurchase_date.setMaximumWidth(125)
        self.repurchase_instrument = QComboBox()
        self.repurchase_instrument.setAccessibleName('Cuenta o medio de pago de la recompra')
        self.repurchase_instrument.addItem('Confirma el medio de pago', None)
        for instrument in instruments:
            self.repurchase_instrument.addItem(brand_icon(instrument.get('institution_name', ''), 'institution'), instrument['alias'], instrument['id'])
        self.apply_surplus = QCheckBox('Aplicar sobrante a compra original')
        for widget in (QLabel('Recompra $'), self.repurchase_amount, QLabel('Fecha'),
                       self.repurchase_date, self.repurchase_instrument, self.apply_surplus):
            purchase_layout.addWidget(widget)
        self.repurchase_fields.hide()
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.outcome = QTextEdit()
        self.outcome.setReadOnly(True)
        self.outcome.setMinimumHeight(120)
        self.outcome.setMaximumHeight(180)
        self.outcome.hide()
        form.addWidget(self.product_name, 0, 0, 1, 2)
        form.addWidget(QLabel('Reembolso del PDF'), 0, 2)
        form.addWidget(self.amount, 0, 3)
        form.addWidget(self.status, 0, 4)
        form.addWidget(QLabel('Destino'), 1, 0)
        form.addWidget(self.destination, 1, 1, 1, 2)
        form.addWidget(QLabel('Acreditado el'), 1, 3)
        form.addWidget(self.accredited_at, 1, 4)
        self.allocation_label = QLabel('Diferencia no reembolsada a cargo de')
        self.allocation_label.setWordWrap(True)
        form.addWidget(self.allocation_label, 2, 0)
        form.addWidget(self.allocation, 2, 1, 1, 2)
        form.addWidget(self.repurchase, 2, 3, 1, 2)
        form.addWidget(self.repurchase_fields, 3, 0, 1, 5)
        form.addWidget(self.summary, 4, 0, 1, 5)
        form.addWidget(self.outcome, 5, 0, 1, 5)
        self.repurchase.toggled.connect(self.repurchase_fields.setVisible)
        self.repurchase.toggled.connect(lambda checked: self.allocation_label.setText(
            'Reparto final del producto (diferencia y sustituto)' if checked
            else 'Diferencia no reembolsada a cargo de'))
        self.repurchase.toggled.connect(lambda _checked: self.changed.emit())
        self.apply_surplus.toggled.connect(lambda _checked: self.changed.emit())
        for widget in (self.repurchase_amount, self.repurchase_date):
            widget.textChanged.connect(lambda _text: self.changed.emit())
        self.repurchase_instrument.currentIndexChanged.connect(lambda _index: self.changed.emit())
        form.setColumnStretch(1, 1)
        for widget in (self.amount, self.accredited_at):
            widget.textChanged.connect(lambda _text: self.changed.emit())
        self.allocation.changed.connect(self.changed.emit)
        self.destination.currentIndexChanged.connect(lambda _index: self.changed.emit())
        self.status.currentIndexChanged.connect(self._status_changed)

    def _status_changed(self):
        credited = self.status.currentData() == 'ACCREDITED'
        self.accredited_at.setEnabled(credited)
        if not credited:
            self.accredited_at.clear()
        self.changed.emit()

    def net_cost(self):
        return refund_repurchase_amounts(self.original(), money(self.amount.text()),
            money(self.repurchase_amount.text()) if self.repurchase.isChecked() else None,
            self.apply_surplus.isChecked())['final_total']

    def repurchase_proposal(self):
        if not self.repurchase.isChecked():
            return None
        return dict(amount_cents=money(self.repurchase_amount.text()), ordered_at=self.repurchase_date.text().strip(),
                    instrument_id=self.repurchase_instrument.currentData(), apply_surplus=self.apply_surplus.isChecked())


class ExistingOrderRefundDialog(QDialog):
    def __init__(self, repository, order, parent=None, *, refund=None):
        super().__init__(parent)
        self.repository, self.order = repository, order
        self.refund = refund
        self.setWindowTitle('Devolución de pedido existente')
        self.resize(850, 550)
        layout = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        body = QVBoxLayout(content)
        body.addWidget(QLabel('Selecciona el producto o concepto que devolviste.'))
        self.product = QComboBox()
        concepts = repository.editable_order_concepts(order)
        sources = (order['import_evidence'] or {}).get('products', [])
        returned = {r['product_index'] for r in order['product_refunds']}
        self.concepts = {}
        for i, concept in enumerate(concepts):
            index = sources[i].get('source_index', i) if i < len(sources) else i
            if index not in returned or refund and index == refund['product_index']:
                self.concepts[index] = concept
                self.product.addItem(f"{concept['description']} · ${pesos(concept['amount_cents'])}", index)
        body.addWidget(self.product)
        people = [p for p in repository.list_people() if p['active'] and
                  p['id'] in {a['user_id'] for a in order['allocations']}]
        self.editor = ProductRefundEditor(people, [i for i in repository.list_all_instruments() if i['active']],
                                         lambda: self.current()['amount_cents'], self)
        body.addWidget(self.editor)
        body.addStretch()
        scroll.setWidget(content)
        layout.addWidget(scroll)
        save = QPushButton('Guardar devolución y recompra')
        save.clicked.connect(self.save)
        save.setEnabled(bool(self.concepts))
        layout.addWidget(save)
        self.product.currentIndexChanged.connect(self.select_product)
        self.editor.changed.connect(self.preview)
        if self.concepts:
            self.select_product()
        if refund:
            self.setWindowTitle('Editar devolución y acreditación')
            self.product.setCurrentIndex(self.product.findData(refund['product_index']))
            self.product.setEnabled(False)
            self.editor.amount.setText(pesos(refund['amount_cents']))
            self.editor.destination.setCurrentIndex(self.editor.destination.findData(refund['destination_id']))
            self.editor.status.setCurrentIndex(self.editor.status.findData(refund['status']))
            self.editor.accredited_at.setText(refund['accredited_at'] or '')
            self.editor.allocation.divide.setChecked(True)
            for user, field in self.editor.allocation.amounts.items():
                adjustment = next((a for a in refund['adjustments'] if a['user_id'] == user), None)
                field.setText(pesos(adjustment['final_cents'] if adjustment else 0))
            self.editor.repurchase.hide()
            save.setText('Guardar cambios de devolución')

    def current(self):
        return self.concepts[self.product.currentData()]

    def select_product(self):
        concept = self.current()
        self.editor.product_name.setText(concept['description'])
        participant = next((u for u, amount in concept['allocations'].items() if amount), None)
        self.editor.allocation.person.setCurrentIndex(self.editor.allocation.person.findData(participant))
        self.editor.amount.setText(pesos(concept['amount_cents']))
        self.preview()

    def preview(self):
        try:
            self.editor.summary.setText(f"Costo final a repartir: ${pesos(self.editor.net_cost())}")
        except (ValueError, KeyError):
            self.editor.summary.setText('Completa los importes para consultar el costo final.')

    def save(self):
        editor = self.editor
        try:
            proposal = dict(product_index=self.product.currentData(), amount_cents=money(editor.amount.text()),
                            destination_id=editor.destination.currentData(), status=editor.status.currentData(),
                            accredited_at=editor.accredited_at.text().strip() or None,
                            final_allocations=editor.allocation.shares())
            if sum(proposal['final_allocations'].values()) != editor.net_cost():
                raise ValueError('El reparto debe sumar el costo final del producto.')
            if editor.repurchase.isChecked():
                proposal['repurchase'] = editor.repurchase_proposal()
            if self.refund:
                self.repository.update_product_refund(self.refund['id'], proposal)
            else:
                self.repository.register_product_refund(self.order['id'], proposal)
        except (ValueError, *DATABASE_ERRORS) as error:
            QMessageBox.warning(self, 'Revisa la devolución', str(error))
            return
        self.accept()


class RefundManagementDialog(QDialog):
    def __init__(self, repository, order_id, parent=None):
        super().__init__(parent)
        self.repository, self.order_id = repository, order_id
        self.setWindowTitle('Ver, editar y eliminar devoluciones')
        self.resize(760, 530)
        layout = QVBoxLayout(self)
        self.selector = QComboBox()
        self.selector.setAccessibleName('Devolución a revisar')
        layout.addWidget(self.selector)
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        layout.addWidget(self.detail)
        actions = QHBoxLayout()
        self.edit_button = QPushButton('Editar importe, destino o acreditación')
        self.pending_button = QPushButton('Deshacer acreditación')
        self.delete_button = QPushButton('Eliminar devolución y recompra')
        self.delete_button.setObjectName('dangerAction')
        for button in (self.edit_button, self.pending_button, self.delete_button):
            actions.addWidget(button)
        layout.addLayout(actions)
        close = QPushButton('Cerrar')
        close.clicked.connect(self.accept)
        layout.addWidget(close)
        self.selector.currentIndexChanged.connect(self.show_refund)
        self.edit_button.clicked.connect(self.edit_refund)
        self.pending_button.clicked.connect(self.undo_credit)
        self.delete_button.clicked.connect(self.delete_refund)
        self.reload()

    def reload(self):
        selected = self.selector.currentData()
        self.order = self.repository.get_order(self.order_id)
        self.refunds = self.repository.list_product_refunds(self.order_id)
        with QSignalBlocker(self.selector):
            self.selector.clear()
            for refund in self.refunds:
                state = 'Pendiente' if refund['status'] == 'PENDING' else 'Acreditada'
                self.selector.addItem(f"Producto {refund['product_index'] + 1} · ${pesos(refund['amount_cents'])} MXN · {state}", refund['id'])
            if self.selector.findData(selected) >= 0:
                self.selector.setCurrentIndex(self.selector.findData(selected))
        self.show_refund()

    def current(self):
        return next((r for r in self.refunds if r['id'] == self.selector.currentData()), None)

    def show_refund(self, *_):
        refund = self.current()
        active = bool(refund and self.order['order_status'] == 'ACTIVE')
        self.edit_button.setEnabled(active and not refund.get('repurchase'))
        self.pending_button.setEnabled(active and refund['status'] == 'ACCREDITED' and not refund.get('repurchase'))
        self.delete_button.setEnabled(active)
        if not refund:
            self.detail.setPlainText('Este pedido no tiene devoluciones registradas.')
            return
        names = {p['id']: p['name'] for p in self.repository.list_people()}
        concepts = self.repository.editable_order_concepts(self.order)
        sources = (self.order['import_evidence'] or {}).get('products', [])
        product_name = next((c['description'] for i, c in enumerate(concepts)
            if (sources[i].get('source_index', i) if i < len(sources) else i) == refund['product_index']), 'Producto registrado')
        text = [f"Producto: {product_name}", f"Importe: ${pesos(refund['amount_cents'])} MXN", f"Destino: {refund['destination_name']}",
                'Estado: ' + ('Acreditada' if refund['status'] == 'ACCREDITED' else 'Pendiente, sin efecto en saldos'),
                'Fecha de acreditación: ' + (refund['accredited_at'] or 'Sin acreditar'),
                'Pedido: ' + ('Activo' if active else 'Anulado; sin efecto en saldos'), '', 'Reparto del producto:']
        text.extend(f"{names.get(a['user_id'], a['user_id'])}: ${pesos(a['original_cents'])} → ${pesos(a.get('effective_final_cents', a['final_cents']))} MXN" for a in refund['adjustments'])
        if refund['repurchase']:
            text.extend(['', f"Recompra vinculada: ${pesos(refund['repurchase']['charged_cents'])} MXN",
                         'Para rehacer esta devolución, elimínala junto con su recompra; después puedes registrarla de nuevo.'])
        text.extend(['', 'Deshacer acreditación devuelve el reembolso a pendiente y revierte su efecto en saldos y participaciones.',
                     'Eliminar quita la devolución y anula su recompra vinculada. El historial de cambios se conserva.',
                     'Estas acciones solo modifican los registros de Valenza, no las operaciones del banco.'])
        self.detail.setPlainText('\n'.join(text))

    def edit_refund(self):
        refund = self.current()
        if refund:
            ExistingOrderRefundDialog(self.repository, self.repository.get_order(self.order_id), self, refund=refund).exec()
            self.reload()

    def undo_credit(self):
        refund = self.current()
        if not refund:
            return
        if QMessageBox.question(self, 'Deshacer acreditación',
                f"El reembolso de ${pesos(refund['amount_cents'])} MXN volverá a pendiente. Se revertirán sus efectos en los saldos y el reparto. ¿Continuar?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        proposal = dict(product_index=refund['product_index'], amount_cents=refund['amount_cents'],
                        destination_id=refund['destination_id'], status='PENDING', accredited_at=None,
                        final_allocations={a['user_id']: a['final_cents'] for a in refund['adjustments']})
        try:
            self.repository.update_product_refund(refund['id'], proposal)
        except (ValueError, *DATABASE_ERRORS) as error:
            QMessageBox.warning(self, 'Revisa la devolución', str(error))
        self.reload()

    def delete_refund(self):
        refund = self.current()
        if not refund:
            return
        if QMessageBox.question(self, 'Eliminar devolución',
                f"¿Eliminar el reembolso de ${pesos(refund['amount_cents'])} MXN y revertir sus efectos? Si tiene recompra, también se anulará. El pedido original se conserva.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        try:
            self.repository.delete_product_refund(refund['id'])
        except (ValueError, *DATABASE_ERRORS) as error:
            QMessageBox.warning(self, 'Revisa la devolución', str(error))
        self.reload()


class RefundRepurchaseDialog(QDialog):
    """The same compact editor for an already saved returned product."""
    def __init__(self, repository, refund, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Lo compré de nuevo')
        self.repository, self.refund = repository, refund
        self.editing_allocations = bool(refund.get('repurchase'))
        self.saved_allocations = {a['user_id']: a.get('effective_final_cents', a['final_cents'])
                                  for a in refund['adjustments']}
        layout = QVBoxLayout(self)
        # Child layout requests (e.g. Dividir) must resize the scroll content,
        # never impose its growing minimum height on the top-level dialog.
        layout.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        people = [p for p in repository.list_people() if p['active']]
        if self.editing_allocations:
            allowed = {a['user_id'] for a in repository.get_order(refund['order_id'])['allocations']}
            people = [p for p in people if p['id'] in allowed]
            self.setWindowTitle('Editar reparto de devolución/recompra')
        self.editor = ProductRefundEditor(people,
            [i for i in repository.list_all_instruments() if i['active']], lambda: refund['original_cents'], self)
        self.editor.product_name.setText(f"Producto devuelto #{refund['product_index'] + 1}")
        self.editor.amount.setText(pesos(refund['amount_cents']))
        self.editor.status.setCurrentIndex(self.editor.status.findData(refund['status']))
        self.editor.accredited_at.setText(refund['accredited_at'] or '')
        self.editor.destination.setCurrentIndex(self.editor.destination.findData(refund['destination_id']))
        self.editor.repurchase_instrument.setCurrentIndex(self.editor.repurchase_instrument.findData(refund['destination_id']))
        for widget in (self.editor.amount, self.editor.status, self.editor.accredited_at, self.editor.destination):
            widget.setEnabled(False)
        participant = next((a['user_id'] for a in refund['adjustments'] if a['original_cents']), None)
        self.editor.allocation.person.setCurrentIndex(self.editor.allocation.person.findData(participant))
        self.editor.repurchase.setChecked(True)
        self.editor.repurchase.setEnabled(False)
        # Only this dialog uses a vertical form. Reuse the same field instances
        # so resizing and scrolling never replace entered values.
        form = self.editor.layout()
        form.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        labels = [form.itemAtPosition(row, column).widget()
                  for row, column in ((0, 2), (1, 0), (1, 3), (2, 0))]
        while form.count():
            form.takeAt(0)
        form.addWidget(self.editor.product_name, 0, 0, 1, 2)
        for row, (label, widget) in enumerate(zip(
                (labels[0], QLabel('Estado'), labels[1], labels[2]),
                (self.editor.amount, self.editor.status, self.editor.destination,
                 self.editor.accredited_at)), 1):
            form.addWidget(label, row, 0)
            form.addWidget(widget, row, 1)
        form.addWidget(labels[3], 5, 0, 1, 2)
        form.addWidget(self.editor.allocation, 6, 0, 1, 2)
        self.editor.allocation.split_fields.layout().setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addWidget(self.editor.repurchase, 7, 0, 1, 2)
        form.addWidget(self.editor.repurchase_fields, 8, 0, 1, 2)
        form.addWidget(self.editor.summary, 9, 0, 1, 2)
        purchase_layout = self.editor.repurchase_fields.layout()
        while purchase_layout.count():
            item = purchase_layout.takeAt(0)
            if isinstance(item.widget(), QLabel):
                item.widget().hide()
        purchase_form = QFormLayout()
        purchase_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        purchase_form.addRow('Recompra $', self.editor.repurchase_amount)
        purchase_form.addRow('Fecha de recompra', self.editor.repurchase_date)
        purchase_form.addRow('Medio de pago', self.editor.repurchase_instrument)
        purchase_form.addRow(self.editor.apply_surplus)
        purchase_layout.addLayout(purchase_form)
        self.scroll_area = WarmScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.scroll_area.setMinimumHeight(0)
        self.scroll_area.setWidget(self.editor)
        layout.addWidget(self.scroll_area, 1)
        self.footer = QWidget(self)
        self.footer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        actions = QHBoxLayout(self.footer)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.addStretch()
        cancel = QPushButton('Descartar cambios' if self.editing_allocations else 'Cancelar recompra')
        cancel.clicked.connect(self.reject)
        save = QPushButton('Guardar recompra')
        self.cancel_button, self.save_button = cancel, save
        save.clicked.connect(self.save)
        actions.addWidget(cancel)
        actions.addWidget(save)
        layout.addWidget(self.footer, 0)
        self.editor.changed.connect(self.update_summary)
        if self.editing_allocations:
            linked = refund['repurchase']
            self.editor.repurchase_amount.setText(pesos(linked['charged_cents']))
            self.editor.repurchase_date.setText(linked['ordered_at'])
            # The source remains the instrument used by the registered repurchase.
            order = repository.get_order(linked['order_id'])
            self.editor.repurchase_instrument.setCurrentIndex(
                self.editor.repurchase_instrument.findData(order['instrument_id']))
            self.editor.apply_surplus.setChecked(bool(linked['applied_cents']))
            for widget in (self.editor.repurchase_amount, self.editor.repurchase_date,
                           self.editor.repurchase_instrument, self.editor.apply_surplus):
                widget.setEnabled(False)
            self.editor.allocation.divide.setChecked(True)
            for user, edit in self.editor.allocation.amounts.items():
                edit.setText(pesos(self.saved_allocations.get(user, 0)))
            self.save_button.setText('Guardar reparto')
            self.update_summary()
        self.setMinimumSize(480, 240)
        self.resize(760, 560)

    def showEvent(self, event):
        super().showEvent(event)
        # Reserve space for the native window frame in the available desktop,
        # which already excludes the taskbar. The cap survives field toggles.
        available = self.screen().availableGeometry()
        self.setMaximumHeight(max(240, available.height() - 48))
        self.resize(self.width(), min(self.height(), self.maximumHeight()))

    def update_summary(self):
        try:
            proposal = self.editor.repurchase_proposal()
            surplus = self.refund['amount_cents'] - proposal['amount_cents']
            self.editor.summary.setText(
                f"Original ${pesos(self.refund['original_cents'])} · Reembolso ${pesos(self.refund['amount_cents'])} · "
                f"Recompra ${pesos(proposal['amount_cents'])} · Sobrante ${pesos(surplus)} · "
                f"Aplicado ${pesos(surplus if proposal['apply_surplus'] else 0)} · Pendiente ${pesos(self.editor.net_cost())}\n"
                'Sustituye el reparto anterior sin otro reembolso ni pago bancario. Descuento general separado.')
            if self.editing_allocations:
                linked = self.refund['repurchase']
                difference = self.refund['original_cents'] - self.refund['amount_cents']
                unused = self.refund['amount_cents'] - linked['charged_cents'] - linked['applied_cents']
                explanation = f"Diferencia original ${pesos(difference)} + recompra ${pesos(linked['charged_cents'])}"
                if unused:
                    explanation += f" + sobrante sin aplicar ${pesos(unused)}"
                explanation += f" = pendiente a repartir ${pesos(self.refund['original_cents'] - linked['applied_cents'])}."
                self.editor.summary.setText(explanation + '\n' + self.editor.summary.text()
                    + '\nSolo cambia el reparto familiar; se conservan cargo, reembolso y recompra.')
        except ValueError as error:
            self.editor.summary.setText(str(error))

    def save(self):
        try:
            if self.editing_allocations:
                allocations = self.editor.allocation.shares()
                required = self.refund['original_cents'] - self.refund['repurchase']['applied_cents']
                if sum(allocations.values()) != required:
                    raise ValueError(f'Las participaciones deben sumar exactamente ${pesos(required)}.')
                people = {p['id']: 'Yo' if p['is_owner'] else p['name'] for p in self.repository.list_people()}
                changes = '\n'.join(f"{people[user]}: ${pesos(self.saved_allocations.get(user, 0))} → ${pesos(amount)}"
                                    for user, amount in allocations.items())
                if QMessageBox.question(self, 'Confirmar corrección del reparto',
                    changes + '\n\nSe registrará una corrección auditable, sin repetir el reembolso ni la recompra. ¿Guardar?',
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                    return
                self.repository.update_refund_repurchase_allocations(self.refund['id'], allocations,
                    expected_allocations=self.saved_allocations)
                self.accept()
                return
            proposal = self.editor.repurchase_proposal()
            proposal['final_allocations'] = self.editor.allocation.shares()
            self.repository.register_refund_repurchase(self.refund['id'], proposal)
        except (ValueError, RuntimeError) as error:
            QMessageBox.warning(self, 'Revisar recompra', str(error))
            return
        self.accept()


class ImportPreview(QDialog):
    def __init__(self, repository, draft, parent=None):
        super().__init__(parent)
        apply_warm_surface(self, 'warmPdfReview')
        self.repository, self.draft = repository, draft
        self.is_service = draft.get('kind') == 'MOBILE_TOPUP'
        self.refund_source = None
        self.setWindowTitle('Importar PDF — revisar antes de guardar')
        self.resize(1200, 680)
        self.setMinimumSize(640, 280)
        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        root.setContentsMargins(12, 12, 12, 12)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.scroll_area.setMinimumHeight(0)
        self.form_content = QWidget()
        self.form_content.setObjectName('warmPdfReviewContent')
        layout = QVBoxLayout(self.form_content)
        layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.scroll_area.setWidget(self.form_content)
        root.addWidget(self.scroll_area, 1)
        self.header = QWidget()
        self.header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        header_layout = QVBoxLayout(self.header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        title = QLabel('Revisar comprobante')
        title.setObjectName('pageTitle')
        header_layout.addWidget(title)
        essential = QGridLayout()
        essential.setColumnStretch(1, 2)
        essential.setColumnStretch(3, 1)
        self.details = QWidget()
        self.details.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        details_layout = QVBoxLayout(self.details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        secondary = QGridLayout()
        self.fields = {}
        for key, label in [('date', 'Fecha (AAAA-MM-DD)'), ('number', 'Número de comprobante'),
                           ('payment', 'Medio de pago extraído'), ('discount', 'Descuento de la compra (sin devolución)'),
                           ('refund', 'Devolución incluida en PDF'), ('charged', 'Cargo después del descuento, antes de devolución'),
                           ('paid', 'Neto del PDF después de descuento y devolución')] + (
                               [('service', 'Servicio'), ('company', 'Compañía'), ('time', 'Hora (HH:MM:SS)')]
                               if self.is_service else [('time', 'Hora')] if draft.get('time') else []):
            value = draft[key]
            edit = QLineEdit('' if value is None else pesos(value) if isinstance(value, int) else value)
            edit.setAccessibleName(label + ', leído del comprobante')
            self.fields[key] = edit
            explanations = {
                'discount': 'Solo descuento o cupón de la compra. No incluyas el reembolso. Productos menos este descuento debe dar el cargo.',
                'charged': 'Importe cobrado después del descuento y antes del reembolso. No es la suma original de productos ni el neto después de devolver.',
                'refund': 'Importe de devolución indicado por el comercio, aunque siga pendiente en el banco. Su estado se confirma abajo.',
                'paid': 'Importe final del comprobante después del descuento y la devolución. No confirma que el banco ya recibió el reembolso.',
            }
            if key in explanations:
                edit.setToolTip(explanations[key])
            if key not in ('date', 'paid'):
                index = len([k for k in self.fields if k not in ('date', 'paid')]) - 1
                row, column = divmod(index, 3)
                caption=QLabel(label);caption.setWordWrap(True);caption.setMinimumWidth(0)
                secondary.addWidget(caption, row * 2, column)
                secondary.addWidget(edit, row * 2 + 1, column)
        from valenza.gui.order_names import choices, picker, populate
        names, merchants = choices(repository, draft)
        self.order_title = picker('Título del pedido')
        populate(self.order_title, names, names[0])
        self.merchant_picker = picker('Comercio del comprobante')
        populate(self.merchant_picker, merchants, draft.get('merchant') or draft.get('company') or 'Mercado Pago')
        self.merchant = self.merchant_picker.lineEdit()
        title_row = QHBoxLayout()
        title_row.addWidget(QLabel('Título del pedido'))
        title_row.addWidget(self.order_title, 1)
        header_layout.addLayout(title_row)
        self.merchant.setAccessibleName('Comercio del comprobante, obligatorio')
        self.instrument = QComboBox()
        self.instrument.setMinimumContentsLength(12)
        self.instrument.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.instrument.setAccessibleName('Cuenta o tarjeta del comprobante, obligatoria')
        self.instrument.addItem('Selecciona la tarjeta o medio de pago', None)
        for instrument in repository.list_all_instruments():
            if instrument['active']:
                self.instrument.addItem(brand_icon(instrument['institution_name'], 'institution'), str(instrument['alias']), instrument['id'])
        for row, column, label, widget in [(0, 0, 'Comercio', self.merchant_picker),
                                           (0, 2, 'Fecha', self.fields['date']),
                                           (1, 0, 'Tarjeta / instrumento', self.instrument),
                                           (1, 2, 'Neto del PDF (después de devolución)', self.fields['paid'])]:
            caption=QLabel(label);caption.setWordWrap(True);caption.setMinimumWidth(0)
            essential.addWidget(caption, row, column)
            essential.addWidget(widget, row, column + 1)
        header_layout.addLayout(essential)
        self.details_toggle = QPushButton('Mostrar detalles del comprobante')
        self.details_toggle.setCheckable(True)
        self.details_toggle.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        header_layout.addWidget(self.details_toggle)
        details_layout.addLayout(secondary)
        if not self.is_service:
            field_guide = QLabel('Productos: suma de cantidades × precios, antes de descuentos y devoluciones.\n'
                'Descuento: solo cupón o rebaja; no incluye la devolución.\n'
                'Cargo: productos menos descuento, antes de la devolución.\n'
                'Devolución: reembolso indicado en el PDF, recibido o pendiente.\n'
                'Neto del PDF: cargo menos devolución; no es la deuda actual de la tarjeta.')
            field_guide.setWordWrap(True)
            details_layout.addWidget(field_guide)
            self.reconcile_amounts_button = QPushButton('Calcular cargo y descuento desde neto + devolución')
            self.reconcile_amounts_button.clicked.connect(self._reconcile_receipt_amounts)
            details_layout.addWidget(self.reconcile_amounts_button)
        warning = QLabel('\n'.join(draft['warnings']) + '\nLas participaciones suman el valor original. Descuentos y devoluciones no se reparten automáticamente.')
        warning.setWordWrap(True)
        details_layout.addWidget(warning)
        origins = draft.get('provenance', {})
        if origins:
            evidence = QLabel('\n'.join(f'{RECEIPT_FIELD_NAMES[key]}: {origin}' for key, origin in origins.items()))
            evidence.setWordWrap(True)
            details_layout.addWidget(evidence)
        if draft.get('source_amounts'):
            source_values = QLabel('Importes leídos del documento:\n' + '\n'.join(
                f"{RECEIPT_FIELD_NAMES[key]}: " + ' / '.join(entry['raw'] for entry in entries)
                for key, entries in draft['source_amounts'].items()))
            source_values.setWordWrap(True)
            details_layout.addWidget(source_values)
        self.review_confirmation = QCheckBox('Revisé y corregí los campos señalados contra el documento')
        self.review_confirmation.setVisible(bool(draft.get('review_fields')))
        header_layout.addWidget(self.review_confirmation)
        self.details.hide()
        self.details_toggle.toggled.connect(self.details.setVisible)
        self.details_toggle.toggled.connect(lambda expanded: self.details_toggle.setText(
            'Ocultar detalles del comprobante' if expanded else 'Mostrar detalles del comprobante'))
        header_layout.addWidget(self.details)
        if draft.get('review_fields'):
            self.details_toggle.setChecked(True)
        layout.addWidget(self.header, 0)
        self.msi_enabled = QCheckBox('Compra a MSI')
        self.msi_enabled.hide()
        payment_choice = QWidget()
        payment_layout = QVBoxLayout(payment_choice)
        payment_layout.setContentsMargins(0, 0, 0, 0)
        payment_layout.addWidget(QLabel('¿Cómo pagaste esta compra?'))
        self.single_payment = QRadioButton('Un solo pago')
        self.installment_payment = QRadioButton('Meses sin intereses (MSI)')
        self.single_payment.setChecked(True)
        payment_layout.addWidget(self.single_payment)
        payment_layout.addWidget(self.installment_payment)
        self.installment_payment.toggled.connect(self.msi_enabled.setChecked)
        self.msi_enabled.toggled.connect(self.installment_payment.setChecked)
        payment_choice.setVisible(not self.is_service)
        layout.addWidget(payment_choice)
        self.msi_options = QWidget()
        msi_layout = QFormLayout(self.msi_options)
        msi_layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        msi_layout.setContentsMargins(0, 0, 0, 0)
        self.msi_count = QSpinBox(); self.msi_count.setRange(2,60); self.msi_count.setValue(3)
        self.msi_count.setAccessibleName('Número de mensualidades del comprobante')
        self.msi_first_due = QLineEdit(); self.msi_first_due.setPlaceholderText('AAAA-MM-DD')
        self.msi_first_due.setAccessibleName('Primer vencimiento MSI confirmado manualmente')
        self.msi_first_due.setToolTip('Confirma la fecha de la primera mensualidad con tu banco; no es la fecha de compra.')
        msi_layout.addRow('Mensualidades',self.msi_count)
        msi_layout.addRow('Primer vencimiento',self.msi_first_due)
        self.msi_suggest=QPushButton('Usar fecha sugerida por la tarjeta')
        self.msi_suggest.clicked.connect(lambda:self._suggest_msi_due(force=True))
        msi_layout.addRow(self.msi_suggest)
        self.msi_enabled.toggled.connect(self._suggest_msi_due)
        self.instrument.currentIndexChanged.connect(self._suggest_msi_due)
        self.fields['date'].textChanged.connect(self._suggest_msi_due)
        self.msi_options.hide()
        self.msi_enabled.toggled.connect(self.msi_options.setVisible)
        layout.addWidget(self.msi_options)
        self.msi_preview = QLabel(); self.msi_preview.setWordWrap(True)
        self.msi_preview.hide();layout.addWidget(self.msi_preview)
        self.msi_enabled.toggled.connect(self.update_msi_preview)
        self.msi_count.valueChanged.connect(self.update_msi_preview)
        self.fields['charged'].textChanged.connect(self.update_msi_preview)
        for key in ('paid', 'discount', 'refund'):
            self.fields[key].textChanged.connect(self.update_msi_preview)
        self.msi_first_due.textChanged.connect(self.update_msi_preview)
        self.people = [p for p in repository.list_people() if p['active']]
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Producto', 'Cantidad', 'Precio unitario', 'Persona / Dividir'])
        if self.is_service:
            self.table.setHorizontalHeaderLabels(['Concepto', 'Cantidad', 'Importe', 'Persona / Dividir'])
            self.table.setMinimumHeight(110)
        self.table.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.table.setMinimumWidth(420)
        self.table.setMinimumHeight(80)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(True)
        self.table.setTextElideMode(Qt.TextElideMode.ElideNone)
        self.table.verticalHeader().setMinimumSectionSize(52)
        self.table.verticalHeader().hide()
        columns = self.table.horizontalHeader()
        columns.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        for column in (1, 2, 3):
            columns.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 76)
        self.table.setColumnWidth(2, 125)
        self.table.setColumnWidth(3, 300)
        toolbar = FlowLayout()
        self.all_for_me = QPushButton('Todo para mí')
        self.all_for_me.clicked.connect(lambda: self.assign_all(next((str(p['id']) for p in self.people if p['is_owner']), None)))
        self.all_for_me.setEnabled(any(p['is_owner'] for p in self.people))
        toolbar.addWidget(self.all_for_me)
        self.bulk_person = QComboBox()
        self.bulk_person.setAccessibleName('Persona para asignar todos los conceptos del comprobante')
        for person in self.people:
            self.bulk_person.addItem('Yo' if person['is_owner'] else str(person['name']), str(person['id']))
        toolbar.addWidget(self.bulk_person)
        self.all_for_person = QPushButton()
        self.bulk_person.currentTextChanged.connect(lambda name: self.all_for_person.setText('Todo para ' + name))
        self.all_for_person.setText('Todo para ' + self.bulk_person.currentText())
        self.all_for_person.setEnabled(bool(self.people))
        self.all_for_person.clicked.connect(lambda: self.assign_all(self.bulk_person.currentData()))
        toolbar.addWidget(self.all_for_person)
        self.undo_assignment = QPushButton('Deshacer reparto')
        self.undo_assignment.setToolTip('Recupera el reparto anterior a la última asignación de todo el pedido.')
        self.undo_assignment.clicked.connect(self._restore_assignments)
        self.undo_assignment.hide()
        toolbar.addWidget(self.undo_assignment)
        layout.addLayout(toolbar, 0)
        layout.addWidget(self.table, 0)
        self.refund_editor = ProductRefundEditor(self.people, [i for i in repository.list_all_instruments() if i['active']],
            lambda: self.product_original(self.refund_source), self)
        self.refund_editor.hide()
        layout.addWidget(self.refund_editor, 0)
        self.refund_notice = QLabel()
        self.refund_notice.setWordWrap(True)
        layout.addWidget(self.refund_notice)
        self.footer = QWidget()
        self.footer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        footer_layout = QVBoxLayout(self.footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        self.guide = OrderHint(self.scroll_area)
        root.addWidget(self.guide)
        self.assignment_totals = FinancialSummary()
        self.assignment_totals.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.assignment_totals.setWordWrap(True)
        layout.addWidget(self.assignment_totals, 0)
        self.table.itemChanged.connect(self.update_totals)
        for index, product in enumerate(draft['products']):
            self.add_row(product, source_index=index)
        self.update_totals()
        add = QPushButton('Agregar producto')
        def add_product():
            self.add_row(dict(description='', quantity=1, unit=0))
            row = self.table.rowCount() - 1
            self.table.setCurrentCell(row, 0)
            self.scroll_area.ensureWidgetVisible(self.table)
            self.table.scrollToItem(self.table.item(row, 0))
            self.table.editItem(self.table.item(row, 0))
        add.clicked.connect(add_product)
        self.add_product = add
        product_actions = FlowLayout()
        product_actions.addWidget(add)
        remove = QPushButton('Eliminar producto seleccionado')
        remove.clicked.connect(self.remove_row)
        remove.setEnabled(self.table.currentRow() >= 0)
        self.table.currentCellChanged.connect(lambda row, *_: remove.setEnabled(row >= 0))
        product_actions.addWidget(remove)
        layout.insertLayout(layout.indexOf(self.table), product_actions)
        if self.is_service:
            add.hide()
            remove.hide()
            for key in ('discount', 'refund'):
                self.fields[key].setReadOnly(True)
            self.table.setMinimumHeight(110)
        actions = QHBoxLayout()
        self.refund_toggle = QPushButton('Asignar devolución al producto seleccionado')
        self.refund_toggle.setCheckable(True)
        self.refund_toggle.clicked.connect(self._toggle_refund)
        if not self.is_service:
            refund_actions = QHBoxLayout()
            refund_actions.addWidget(self.refund_toggle)
            refund_actions.addStretch()
            footer_layout.addLayout(refund_actions)
        self.refund_toggle.setVisible(not self.is_service)
        actions.addStretch(1)
        self.cancel_button = QPushButton('Cancelar importación')
        self.cancel_button.clicked.connect(self.reject)
        actions.addWidget(self.cancel_button)
        self.save_button = QPushButton('Confirmar y guardar pedido')
        self.save_button.setObjectName('primaryAction')
        self.save_button.clicked.connect(self.save)
        actions.addWidget(self.save_button)
        footer_layout.addLayout(actions)
        root.addWidget(self.footer, 0)
        for button in self.findChildren(QPushButton):
            button.setIcon(line_icon('receipt', '#fffaf4' if button is self.save_button else '#b86642'))
        self.refund_editor.changed.connect(self.update_totals)
        for key in ('discount', 'refund', 'paid', 'charged'):
            self.fields[key].textChanged.connect(self.update_totals)
        self.fields['refund'].textChanged.connect(self._update_refund_notice)
        self.refund_editor.changed.connect(self.update_msi_preview)
        self._update_refund_notice()
        self.instrument.currentIndexChanged.connect(self._default_refund_destination)
        if not self.is_service and self.table.rowCount() == 1 and draft.get('refund', 0):
            self.table.selectRow(0)
            self.refund_toggle.setChecked(True)
            self._toggle_refund(True)
        self.table.horizontalHeader().sectionResized.connect(lambda *_: self.table.resizeRowsToContents())
        self.details_toggle.toggled.connect(lambda *_: self._fit_review_table())
        self.instrument.currentIndexChanged.connect(self.update_totals)
        self.review_confirmation.toggled.connect(self.update_totals)
        self.msi_enabled.toggled.connect(self.update_totals)
        self.msi_first_due.textChanged.connect(self.update_totals)
        self.merchant.textChanged.connect(self.update_totals)
        self.fields['date'].textChanged.connect(self.update_totals)
        self.update_totals()

    def _suggest_msi_due(self,*_,force=False):
        if not self.msi_enabled.isChecked():return
        if not force and self.msi_first_due.text().strip() and self.msi_first_due.text().strip()!=getattr(self,'_last_suggested_due',None):return
        from valenza.persistence.bank_periods import normal_due
        due=normal_due(self.repository.database.connection,self.instrument.currentData(),self.fields['date'].text().strip())
        if due:
            self._last_suggested_due=due;self.msi_first_due.setText(due)

    def _fit_review_table(self):
        if not hasattr(self, 'table'):
            return
        self.header.layout().activate()
        wanted=self.header.layout().totalHeightForWidth(max(100,self.scroll_area.viewport().width()))
        self.header.setMaximumHeight(max(wanted,self.header.sizeHint().height()))
        if hasattr(self, 'footer'):
            self.footer.layout().setDirection(QBoxLayout.Direction.LeftToRight if self.width() >= 1000 else QBoxLayout.Direction.TopToBottom)
            self.footer.layout().activate()
            self.footer.setFixedHeight(self.footer.layout().sizeHint().height())
            self.layout().activate()
        width = max(420, (self.scroll_area.viewport().width() if self.isVisible() else self.width()-36)-8)
        self.table.setColumnWidth(3, max(260, min(340, int(width * .4))))
        self.table.setColumnWidth(0, max(150, width-self.table.columnWidth(3)-self.table.columnWidth(1)-self.table.columnWidth(2)-8))
        self.table.resizeRowsToContents()
        self.table.setFixedHeight(max(80, min(540, self.table.horizontalHeader().sizeHint().height()
            + sum(self.table.rowHeight(row) for row in range(self.table.rowCount())) + 8
            + (self.table.horizontalScrollBar().sizeHint().height() if self.table.horizontalScrollBar().maximum() else 0))))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'table'):
            self._fit_review_table()

    def showEvent(self, event):
        super().showEvent(event)
        available = self.screen().availableGeometry()
        self.setMaximumHeight(max(280, available.height() - 48))
        self.resize(self.width(), min(self.height(), self.maximumHeight()))
        self._fit_review_table()

    def add_row(self, product, source_index=None):
        row = self.table.rowCount()
        self.table.insertRow(row)
        values = [product['description'], '' if product['quantity'] is None else str(product['quantity']),
                  '' if product['unit'] is None else pesos(product['unit'])]
        for column, value in enumerate(values):
            item = QTableWidgetItem(value)
            if column in (1, 2):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(row, column, item)
        assignment = ProductAssignment(self.people, lambda: self.product_original(assignment), self.table)
        assignment.source_index = source_index
        self.table.setCellWidget(row, 3, assignment)
        assignment.changed.connect(self.update_totals)
        self.update_totals()

    def product_original(self, assignment):
        row = next(row for row in range(self.table.rowCount()) if self.table.cellWidget(row, 3) is assignment)
        quantity = int(self.table.item(row, 1).text())
        if quantity <= 0:
            raise ValueError('La cantidad debe ser positiva.')
        return quantity * money(self.table.item(row, 2).text())

    def remove_row(self):
        if self.table.currentRow() >= 0:
            if self.table.cellWidget(self.table.currentRow(), 3) is self.refund_source:
                self.refund_toggle.setChecked(False)
                self._toggle_refund(False)
            self.table.removeRow(self.table.currentRow())
            self.update_totals()

    def _reconcile_receipt_amounts(self):
        try:
            gross = sum(self.product_original(self.table.cellWidget(row, 3)) for row in range(self.table.rowCount()))
            net = money(self.fields['paid'].text())
            refund = money(self.fields['refund'].text())
            charge = net + refund
            discount = gross - charge
            if discount < 0:
                raise ValueError('El neto más la devolución supera el total de productos. Revisa los precios, el neto y la devolución; no se cambiaron los campos.')
            message = (f'Con los importes actuales:\n\nProductos: ${pesos(gross)} MXN\n'
                f'Neto del PDF: ${pesos(net)} MXN\nDevolución: ${pesos(refund)} MXN\n\n'
                f'Cargo antes de devolución: ${pesos(net)} + ${pesos(refund)} = ${pesos(charge)} MXN\n'
                f'Descuento calculado: ${pesos(gross)} − ${pesos(charge)} = ${pesos(discount)} MXN\n\n'
                'Se actualizarán solo cargo y descuento. Confirma que neto y devolución son los del PDF. ¿Aplicar?')
            if QMessageBox.question(self, 'Revisar cálculo del comprobante', message,
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            self.fields['discount'].setText(pesos(discount))
            self.fields['charged'].setText(pesos(charge))
            self.update_totals()
            self.update_msi_preview()
        except ValueError as error:
            QMessageBox.warning(self, 'Revisa los importes', str(error))

    def _default_refund_destination(self, *_):
        if self.refund_editor.destination.currentData() is None:
            self.refund_editor.destination.setCurrentIndex(
                self.refund_editor.destination.findData(self.instrument.currentData()))

    def _update_refund_notice(self, *_):
        try:
            amount = money(self.fields['refund'].text())
        except ValueError:
            amount = 0
        self.refund_notice.setVisible(amount > 0 and not self.is_service)
        self.refund_notice.setText(f'Devolución detectada en el PDF: ${pesos(amount)} MXN. '
            'Selecciona el producto y pulsa «Asignar devolución al producto seleccionado». '
            'Pendiente de recibir no reduce tu deuda. Confirma la acreditación solo cuando llegue el dinero; '
            'el neto del comprobante no confirma que el banco lo haya recibido.')

    def _toggle_refund(self, enabled):
        if self.is_service:
            return
        if enabled:
            row = self.table.currentRow()
            if row < 0 or self.table.cellWidget(row, 3).source_index is None:
                self.refund_toggle.setChecked(False)
                QMessageBox.warning(self, 'Selecciona un producto', 'Selecciona una fila de producto importado para asociar la devolución.')
                return
            self.refund_source = self.table.cellWidget(row, 3)
            editor = self.refund_editor
            editor.product_name.setText('Devuelto: ' + self.table.item(row, 0).text())
            editor.product_name.setToolTip(self.table.item(row, 0).text())
            editor.amount.setText(self.fields['refund'].text())
            if editor.destination.currentData() is None:
                editor.destination.setCurrentIndex(editor.destination.findData(self.instrument.currentData()))
            editor.allocation.divide.setChecked(False)
            editor.allocation.person.setCurrentIndex(editor.allocation.person.findData(self.refund_source.person.currentData()))
            self.refund_toggle.setText('Quitar asignación de devolución')
        else:
            self.refund_source = None
            self.refund_toggle.setText('Asignar devolución al producto seleccionado')
        self.refund_editor.setVisible(enabled)
        self.update_totals()
        self.update_msi_preview()

    def _refund_proposal(self):
        if self.refund_source is None:
            return None
        editor = self.refund_editor
        amount = money(editor.amount.text())
        if not 0 < amount <= money(self.fields['refund'].text()):
            raise ValueError('El importe asignado debe ser positivo y no exceder la devolución ya incluida en el PDF.')
        final = editor.allocation.shares()
        if sum(final.values()) != editor.net_cost():
            raise ValueError('Las participaciones después de la devolución deben sumar el costo restante del producto.')
        result = dict(product_index=self.refund_source.source_index, amount_cents=amount,
                    destination_id=editor.destination.currentData(), status=editor.status.currentData(),
                    accredited_at=editor.accredited_at.text().strip() or None, final_allocations=final)
        if editor.repurchase.isChecked():
            result['repurchase'] = editor.repurchase_proposal()
        return result

    def _restore_assignments(self):
        for row in range(self.table.rowCount()):
            assignment = self.table.cellWidget(row, 3)
            if assignment not in self._prior_assignments:
                continue
            person, divided, amounts = self._prior_assignments[assignment]
            with QSignalBlocker(assignment):
                assignment.person.setCurrentIndex(assignment.person.findData(person))
                assignment.divide.setChecked(divided)
                if divided:
                    for key, value in amounts.items():
                        assignment.amounts[key].setText(value)
        self._prior_assignments.clear()
        self.undo_assignment.hide()
        self.update_totals()

    def assign_all(self, person):
        self._prior_assignments = {}
        for row in range(self.table.rowCount()):
            assignment = self.table.cellWidget(row, 3)
            self._prior_assignments[assignment] = (
                assignment.person.currentData(), assignment.divide.isChecked(),
                {key: field.text() for key, field in assignment.amounts.items()})
            with QSignalBlocker(assignment):
                assignment.divide.setChecked(False)
                assignment.person.setCurrentIndex(assignment.person.findData(person))
        self.undo_assignment.setVisible(bool(self._prior_assignments))
        self.update_totals()

    def _show_refund_outcome(self, proposed, before, after, gross):
        replacement = proposed.get('repurchase')
        calculation = refund_repurchase_amounts(gross, proposed['amount_cents'],
            replacement['amount_cents'] if replacement else None,
            replacement.get('apply_surplus', False) if replacement else False)
        credited = proposed['status'] == 'ACCREDITED'
        effective = after if credited else before
        lines = ['Vista previa del producto seleccionado — antes de guardar']
        for person in self.people:
            identity = str(person['id'])
            name = 'Yo' if person['is_owner'] else person['name']
            lines.append(f"{name}: antes ${pesos(before.get(identity, 0))} → después ${pesos(effective.get(identity, 0))}")
        lines.append(f"Diferencia no reembolsada: ${pesos(calculation['difference'])}.")
        lines.append(f"Sobrante: ${pesos(calculation['surplus'])} · Compensación propuesta: ${pesos(calculation['applied'])}.")
        if replacement:
            lines.append('La compensación reduce el total a repartir de la compra original. El reparto final es el que seleccionas en Persona / Dividir.')
            lines.append('Para asumir solo la diferencia y asignar la recompra a Mamá, usa Dividir y revisa los importes de cada persona.')
            lines.append('El selector reparte el saldo completo, no solamente la diferencia ni el destino del reembolso. La recompra no genera otra deuda familiar.')
        responsible = [identity for identity, value in before.items() if value > 0]
        if calculation['applied'] and len(responsible) == 1:
            beneficiary = next((p for p in self.people if str(p['id']) == responsible[0]), None)
            if beneficiary:
                name = 'Yo' if beneficiary['is_owner'] else beneficiary['name']
                decrease = before[responsible[0]] - effective.get(responsible[0], 0)
                if credited and decrease >= calculation['applied']:
                    lines.append(f"Compensación de ${pesos(calculation['applied'])} a favor de {name}, sobre su participación original; no es un abono que haya entregado.")
        order_before = {str(p['id']): 0 for p in self.people}
        for row in range(self.table.rowCount()):
            for identity, value in self.table.cellWidget(row, 3).shares().items():
                order_before[identity] += value
        order_after = {identity: value - before.get(identity, 0) + effective.get(identity, 0)
                       for identity, value in order_before.items()}
        lines.append('Pedido completo: asignaciones antes de cualquier abono posterior')
        for person in self.people:
            identity = str(person['id'])
            name = 'Yo' if person['is_owner'] else person['name']
            other_products = order_before[identity] - before.get(identity, 0)
            lines.append(f"{name}: otros productos ${pesos(other_products)} + producto revisado ${pesos(effective.get(identity, 0))} = ${pesos(order_after[identity])}.")
        lines.append(f"Descuento general ${self.fields['discount'].text()}: beneficio personal separado; no se resta otra vez de las participaciones familiares.")
        existing_applied = 0
        existing_found = False
        for identity in self.repository.find_import_duplicates(self.draft):
            saved = self.repository.get_order(identity)
            if not saved or saved['order_status'] != 'ACTIVE':
                continue
            evidence = saved.get('import_evidence') or {}
            same_receipt = (self.draft.get('fingerprint') and evidence.get('fingerprint') == self.draft['fingerprint']) or (
                self.draft.get('number') and evidence.get('number') == self.draft['number'])
            if not same_receipt:
                continue
            for refund in saved['product_refunds']:
                if refund['product_index'] == proposed['product_index']:
                    existing_found = True
                    linked = refund.get('repurchase')
                    existing_applied += int(linked['applied_cents']) if linked else 0
        lines.append(f'Compensación ya registrada para este comprobante/producto: ${pesos(existing_applied)}.')
        if existing_found:
            lines.append('Esta devolución ya está registrada. No vuelvas a importarla; revisa el pedido existente. No se proyecta otro ingreso ni otra recompra en Wallet.')
        wallet = next((card for card in self.repository.list_card_summaries(include_inactive=True)
                       if card['instrument_id'] == proposed['destination_id'] and card['instrument_type'] == 'WALLET_BALANCE'), None)
        wallet_after = None
        if wallet:
            current = wallet['wallet_balance_cents']
            delta = 0 if existing_found or not credited else calculation['wallet_change']
            if replacement and replacement['instrument_id'] != proposed['destination_id']:
                lines.append('Revisa el medio de recompra: debe ser la misma Wallet que recibe el reembolso.')
            else:
                if not existing_found and self.instrument.currentData() == wallet['instrument_id']:
                    delta -= money(self.fields['charged'].text())
                wallet_after = current + delta
                lines.append(f"Origen y destino del reembolso: {wallet['alias']}; la recompra usa ese saldo.")
                lines.append(f"Wallet registrada ahora: ${pesos(current)} → prevista después de guardar: ${pesos(wallet_after)}.")
                lines.append('Aplicar el sobrante al reparto NO retira dinero de Wallet ni registra un pago bancario.')
        else:
            lines.append('Confirma Wallet como destino para mostrar su saldo real registrado y el saldo previsto.')
        if not credited:
            lines.append('Reembolso pendiente: los saldos y participaciones todavía no cambian. La recompra requiere acreditación.')
        self.refund_preview_data = dict(calculation, before=dict(before), after=dict(effective),
                                        wallet_after=wallet_after, existing_applied=existing_applied,
                                        existing_refund=existing_found,
                                        order_before=order_before, order_after=order_after)
        self.refund_editor.outcome.setPlainText('\n'.join(lines))
        self.refund_editor.outcome.show()

    def update_totals(self):
        totals = {str(p['id']): 0 for p in self.people}
        original = 0
        incomplete = False
        try:
            for row in range(self.table.rowCount()):
                assignment = self.table.cellWidget(row, 3)
                if assignment is None:
                    continue
                gross = self.product_original(assignment)
                shares = assignment.shares()
                original += gross
                incomplete |= sum(shares.values()) != gross
                for person, amount in shares.items():
                    totals[person] += amount
            self.assignment_totals.setText(' · '.join(
                f"{'Yo' if p['is_owner'] else p['name']}: ${pesos(totals[str(p['id'])])}" for p in self.people
            ) + f'\nTotal asignado: ${pesos(sum(totals.values()))} · Valor original: ${pesos(original)}'
              + ('\nRevisa el reparto: hay productos cuyo importe no cuadra.' if incomplete else ''))
            charge = original - money(self.fields['discount'].text())
            if (self.draft.get('provenance', {}).get('charged') == 'sin determinar'
                    and 'charged' not in self.draft.get('source_amounts', {})
                    and not self.fields['charged'].text() and charge >= 0):
                # A corrected missing discount/price now permits the same exact derivation.
                self.fields['charged'].blockSignals(True)
                self.fields['charged'].setText(pesos(charge))
                self.fields['charged'].blockSignals(False)
            calculated = charge - money(self.fields['refund'].text())
            receipt_total = money(self.fields['paid'].text())
            self.assignment_totals.setText(self.assignment_totals.text()
                + f'\nTotal calculado: ${pesos(calculated)} · Neto para validar: ${pesos(receipt_total)}'
                + f' · Diferencia: ${pesos(calculated - receipt_total)}')
            if self.refund_source is not None:
                proposed = self._refund_proposal()
                gross = self.product_original(self.refund_source)
                before = self.refund_source.shares()
                after = proposed['final_allocations']
                self._show_refund_outcome(proposed, before, after, gross)
                self.refund_editor.summary.setText(
                    f"Original ${pesos(gross)} · Reembolso ${pesos(proposed['amount_cents'])} · "
                    f"Diferencia / costo restante ${pesos(gross - proposed['amount_cents'])} · "
                    'El descuento general queda en el pedido.')
                if proposed.get('repurchase'):
                    repurchase = proposed['repurchase']
                    surplus = proposed['amount_cents'] - repurchase['amount_cents']
                    self.refund_editor.summary.setText(
                        f"Original ${pesos(gross)} · Reembolso ${pesos(proposed['amount_cents'])} · "
                        f"Recompra ${pesos(repurchase['amount_cents'])} · Sobrante ${pesos(surplus)} · "
                        f"Aplicado ${pesos(surplus if repurchase['apply_surplus'] else 0)} · "
                        f"Pendiente ${pesos(self.refund_editor.net_cost())}\n"
                        'Sin abono a tarjeta · Descuento general separado · '
                        f"Neto PDF ${pesos(money(self.fields['paid'].text()))} / cargo ${pesos(money(self.fields['charged'].text()))}: "
                        f"diferencia ${pesos(money(self.fields['charged'].text()) - money(self.fields['paid'].text()))}, revisar.")
                effective = dict(totals)
                if proposed['status'] == 'ACCREDITED':
                    for user in effective:
                        effective[user] += after.get(user, 0) - before.get(user, 0)
                changes = ' · '.join(f"{'Yo' if p['is_owner'] else p['name']}: "
                    f"${pesos(before[str(p['id'])])} → ${pesos(after[str(p['id'])])}" for p in self.people)
                message = '\nProducto devuelto — ' + changes
                if proposed['status'] == 'PENDING':
                    message += '\nPendiente: el reparto propuesto no cambia los saldos hasta acreditar el reembolso.'
                else:
                    message += '\nTotal después del ajuste: $' + pesos(sum(effective.values())) + ' · Reembolso registrado una sola vez.'
                unassigned = money(self.fields['refund'].text()) - proposed['amount_cents']
                if unassigned:
                    message += ' · Devolución aún sin asignar: $' + pesos(unassigned)
                self.assignment_totals.setText(self.assignment_totals.text().replace('\n', ' · ', 1) + message)
        except ValueError as error:
            self.assignment_totals.setText('Revisa las cantidades, precios y participaciones para calcular los totales.')
            if self.refund_source is not None:
                self.refund_editor.outcome.setPlainText('Vista previa pendiente: ' + str(error))
                self.refund_editor.outcome.show()
                self.refund_preview_data = None
        self._guide_import()
        self.table.resizeRowsToContents()
        self._fit_review_table()

    def _guide_import(self):
        hint = self.guide.set_hint
        total = 0
        for row in range(self.table.rowCount()):
            assignment = self.table.cellWidget(row, 3)
            if assignment is None:
                continue
            assignment._split_status()
            prefix = f'Producto {row+1}. '
            if not self.table.item(row, 0).text().strip():
                return hint(prefix+'Escribe la descripción.', self.table, (row, 0))
            try:
                count = int(self.table.item(row, 1).text())
                if count < 1:
                    raise ValueError
            except ValueError:
                return hint(prefix+'Escribe una cantidad entera mayor que cero.', self.table, (row, 1))
            try:
                gross = count * money(self.table.item(row, 2).text())
            except ValueError:
                return hint(prefix+'Revisa el precio por unidad.', self.table, (row, 2))
            total += gross
            try:
                issue = split_issue(gross, assignment.shares())
            except ValueError as error:
                issue = str(error)
            if issue:
                return hint(prefix+issue, self.table, (row, 3))
        if not self.table.rowCount():
            return hint('Agrega al menos un producto.', getattr(self, 'add_product', self.table))
        if not self.merchant.text().strip():
            return hint('Escribe el comercio.', self.merchant)
        try:
            date.fromisoformat(self.fields['date'].text().strip())
        except ValueError:
            return hint('Revisa la fecha de compra (AAAA-MM-DD).', self.fields['date'])
        if self.instrument.currentData() is None:
            return hint('Elige la tarjeta o cuenta con la que pagaste.', self.instrument)
        for key in ('paid', 'discount', 'refund', 'charged'):
            try:
                money(self.fields[key].text())
            except ValueError:
                return hint('Revisa el importe de ' + RECEIPT_FIELD_NAMES[key].lower() + '.',
                            self.fields[key], reveal=None if key == 'paid' else self.details_toggle)
        charge = total - money(self.fields['discount'].text())
        difference = charge - money(self.fields['refund'].text()) - money(self.fields['paid'].text())
        if difference:
            return hint(f'El neto difiere por ${pesos(abs(difference))}. Revisa los precios y descuentos.', self.fields['discount'], reveal=self.details_toggle)
        if charge != money(self.fields['charged'].text()):
            return hint('Revisa el cargo original y el descuento del comprobante.', self.fields['charged'], reveal=self.details_toggle)
        if self.draft.get('review_fields') and not self.review_confirmation.isChecked():
            return hint('Comprueba los campos señalados y confirma la revisión.', self.review_confirmation)
        if self.msi_enabled.isChecked():
            try:
                self._msi_dates()
            except ValueError:
                return hint('Revisa el primer vencimiento (AAAA-MM-DD).', self.msi_first_due)
        if money(self.fields['refund'].text()) and self.refund_source is None:
            return hint('Hay una devolución. Selecciona el producto para asignarla.', self.table)
        if self.refund_source is not None:
            try:
                self._refund_proposal()
            except ValueError:
                return hint('Revisa el importe y el reparto de la devolución.', self.refund_editor.amount)
        count = self.table.rowCount()
        products = '1 producto' if count == 1 else f'{count} productos'
        net = money(self.fields['paid'].text())
        hint(f'{products} · Antes de descuentos ${pesos(total)} · Neto ${pesos(net)}')

    def _msi_dates(self):
        try:
            first = date.fromisoformat(self.msi_first_due.text().strip())
        except ValueError:
            raise ValueError('Confirma el primer vencimiento MSI con una fecha válida (AAAA-MM-DD).') from None
        dates = []
        for offset in range(self.msi_count.value()):
            index = first.year * 12 + first.month - 1 + offset
            year, month = divmod(index, 12)
            dates.append(date(year, month + 1, min(first.day, monthrange(year, month + 1)[1])).isoformat())
        return tuple(dates)

    def update_msi_preview(self, *_):
        self.msi_preview.setVisible(self.msi_enabled.isChecked())
        if hasattr(self, 'save_button'):
            self.save_button.setText('Guardar compra a MSI' if self.msi_enabled.isChecked() else 'Confirmar y guardar pedido')
        if not self.msi_enabled.isChecked():
            return
        try:
            charge = money(self.fields['charged'].text())
            if charge <= 0:
                raise ValueError
            each,residue = divmod(charge,self.msi_count.value())
            amounts = [each+(i<residue) for i in range(self.msi_count.value())]
            try:
                dates = self._msi_dates()
                schedule = '\n'.join(f'{i+1} de {len(amounts)} · {date.fromisoformat(due).strftime("%d/%m/%Y")} · ${pesos(amount)} MXN'
                                     for i, (due, amount) in enumerate(zip(dates, amounts)))
            except ValueError as error:
                schedule = str(error)
            refund = money(self.fields['refund'].text())
            refund_state = ('acreditada' if self.refund_source is not None
                            and self.refund_editor.status.currentData() == 'ACCREDITED' else 'pendiente de recibir')
            self.msi_preview.setText(f'Cargo original después de descuentos: ${pesos(charge)} MXN · {len(amounts)} mensualidades sin intereses\n'
                + 'Cuotas: '+', '.join('$'+pesos(v) for v in amounts) + ' MXN\n' + schedule
                + (f'\nDevolución {refund_state}: ${pesos(refund)} MXN.' if refund else '')
                + '\nEl reembolso se registra por separado una sola vez. No modifica automáticamente las cuotas originales del banco.'
                + '\nUn pedido · Un plan MSI · Sin pagos registrados.')
        except ValueError:
            self.msi_preview.setText('Revisa el cargo original después de descuentos para calcular las cuotas; debe ser positivo.')

    def save(self):
        try:
            if self.is_service and self.refund_source is not None:
                raise ValueError('Una recarga no admite devoluciones de productos.')
            draft = dict(self.draft)
            draft['review_confirmed'] = self.review_confirmation.isChecked()
            for key, edit in self.fields.items():
                draft[key] = money(edit.text()) if key in ('discount', 'refund', 'charged', 'paid') else edit.text().strip()
            draft['merchant'] = self.merchant.text().strip()
            draft['review_corrections'] = {
                key: dict(original=self.draft.get(key), confirmed=draft[key])
                for key in self.fields if draft[key] != self.draft.get(key)
            }
            draft['products'] = []
            totals = {str(p['id']): 0 for p in self.people}
            for row in range(self.table.rowCount()):
                cells = [self.table.item(row, col).text() for col in range(3)]
                product = dict(description=cells[0], quantity=int(cells[1]), unit=money(cells[2]))
                source_index = self.table.cellWidget(row, 3).source_index
                if source_index is not None:
                    product['source_index'] = source_index
                    original_product = self.draft['products'][source_index]
                    if 'declared_subtotal' in original_product:
                        product['declared_subtotal'] = original_product['declared_subtotal']
                shares = self.table.cellWidget(row, 3).shares()
                if sum(shares.values()) != product['quantity'] * product['unit']:
                    raise ValueError(f'Las participaciones del producto {row + 1} no suman su valor original.')
                product['allocations'] = shares
                draft['products'].append(product)
                for person, amount in shares.items():
                    totals[person] += amount
            original = validate(draft)
            if self.refund_source is not None:
                proposed = self._refund_proposal()
                self._show_refund_outcome(proposed, self.refund_source.shares(),
                                          proposed['final_allocations'], self.product_original(self.refund_source))
                if self.refund_preview_data['existing_refund']:
                    raise ValueError('Esta devolución ya está registrada. Revisa el pedido existente; no se repetirá la compensación ni la recompra.')
            if self.instrument.currentData() is None:
                raise ValueError('Selecciona una tarjeta o instrumento existente.')
            duplicates = self.repository.find_import_duplicates(draft)
            if duplicates and QMessageBox.question(self, 'Posible duplicado',
                'Ya existe un comprobante con la misma huella, número o fecha e importe. ¿Guardar otro pedido?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            dates = None
            if self.msi_enabled.isChecked():
                if self.is_service:
                    raise ValueError('Una recarga no admite MSI.')
                dates = self._msi_dates()
            self.repository.create_order(order_id=str(uuid4()), ordered_at=draft['date'],
                title=self.order_title.currentText().strip() or self.order_title.itemText(0),
                merchant=self.merchant.text(), instrument_id=str(self.instrument.currentData()),
                original_cents=original, discount_cents=draft['discount'], charged_cents=draft['charged'],
                allocations=tuple(dict(user_id=person, amount_cents=amount) for person, amount in totals.items()),
                import_evidence=draft, allow_duplicate=bool(duplicates),
                purchase_mode='MSI' if dates else 'CASH', financing_specs=tuple(dates) if dates else None,
                product_refunds=(self._refund_proposal(),) if self.refund_source is not None else ())
        except (ValueError, RuntimeError, *DATABASE_ERRORS) as error:
            message = ('No se pudo guardar la importación. No se guardaron operaciones parciales; '
                       'conserva la captura y revisa el almacenamiento.'
                       if isinstance(error, DATABASE_ERRORS) else str(error))
            QMessageBox.warning(self, 'Revisa la importación', message)
            return
        self.accept()
