"""Monthly bank comparison and payment destinations shared by Home and Cards."""
from html import escape
from decimal import Decimal
from PySide6.QtCore import Qt,Signal
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QPushButton,
 QComboBox,QLineEdit,QDialog,QTextBrowser,QMessageBox)
from valenza.gui.warm_finance import warm_section,format_money,period_label,apply_warm_surface
from valenza.gui.bank_payment_summary import bank_payment_summary
from valenza.persistence.bank_allocations import payment_used,apply,set_funding,funding
from valenza.persistence.database import DATABASE_ERRORS
from valenza.gui.person_receipts import cents
from valenza.gui.design_system import FlowLayout
from valenza.gui.home_style import card_heading


def money(value):return 'Por revisar' if value is None else format_money(value)


class BankMonthView(QWidget):
    changed=Signal()
    query_requested=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.heading=QLabel('Tus tarjetas este mes');self.heading.setObjectName('sectionTitle');layout.addWidget(self.heading)
        self.body=QVBoxLayout();layout.addLayout(self.body)

    def refresh(self,repository,as_of):
        self.repository=repository;self.as_of=as_of;self.data=bank_payment_summary(repository,as_of)
        self.heading.setText('Tarjetas · '+period_label(self.data['period']))
        while self.body.count():
            item=self.body.takeAt(0)
            if item.widget():
                item.widget().hide();item.widget().deleteLater()
        from valenza.gui.month_settlement import month_balance, cut_dates
        from valenza.gui.family_month_account import account_entries
        entries = account_entries(repository, as_of)
        for row in self.data['rows']:
            frame,body=warm_section(row['alias'])
            body.itemAt(0).widget().setTextFormat(Qt.TextFormat.PlainText)
            balance = month_balance(entries, row['members'])
            card_heading(body, row['alias'], balance)
            action = balance.action(row['members'])
            status = 'Pendiente' if balance.pending and not balance.review else action.label
            heading = QLabel(f'{status} · Total {money(balance.assigned)} · Pendiente {money(balance.pending)}'
                             if not balance.pending else
                             f'Total {money(balance.assigned)} · Pagado {money(balance.paid)} · Pendiente {money(balance.pending)}'
                             + (' · Por revisar' if balance.review else ''))
            heading.setWordWrap(True)
            body.addWidget(heading)
            dates = QLabel(cut_dates(row, self.data['period']))
            dates.setObjectName('secondaryText')
            dates.setWordWrap(True)
            body.addWidget(dates)
            toggle = QPushButton('Ver registro bancario opcional')
            toggle.setCheckable(True)
            body.addWidget(toggle)
            extra = QWidget()
            body.addWidget(extra)
            extra.hide()
            toggle.toggled.connect(extra.setVisible)
            body = QVBoxLayout(extra)
            grid=QGridLayout();body.addLayout(grid)
            fields=[('Banco pide · pendiente ajustado',row['bank_cents']),('Registro bancario independiente',row['calculated_cents']),
                ('Diferencia banco − Valenza',row['difference_cents']),('Pagos registrados al banco',row['paid_cents'])]
            for i,(caption,value) in enumerate(fields):
                label=QLabel(caption+'\n'+money(value));label.setWordWrap(True);label.setMinimumWidth(0)
                label.setObjectName('monthlyBankValue')
                if value is None:
                    label.setToolTip('Sin referencia bancaria confirmada para este mes.')
                label.setTextFormat(Qt.TextFormat.PlainText);grid.addWidget(label,i//2,i%2)
            grid.setColumnStretch(0,1);grid.setColumnStretch(1,1)
            buttons=FlowLayout();details=QPushButton('Revisar diferencia');assign=QPushButton('Asignar pagos / origen del dinero')
            capture=QPushButton('Capturar importe del banco')
            capture.clicked.connect(lambda _,r=row:self.query_requested.emit(r['members'][0]))
            buttons.addWidget(capture);buttons.addWidget(details);buttons.addWidget(assign);body.addLayout(buttons)
            note=QLabel(row['basis']);note.setWordWrap(True);note.setObjectName('secondaryText');body.addWidget(note)
            details.clicked.connect(lambda _,r=row:self.show_details(r))
            assign.clicked.connect(lambda _,r=row:BankAllocationDialog(self,r).exec())
            self.body.addWidget(frame)
        if not self.data['rows']:self.body.addWidget(QLabel('Agrega una tarjeta para consultar sus pagos del mes.'))

    def show_details(self,row):
        dialog=QDialog(self);dialog.setWindowTitle('Movimientos del periodo · '+row['alias']);apply_warm_surface(dialog,'bankMonthDetails')
        layout=QVBoxLayout(dialog);text=QTextBrowser();layout.addWidget(text)
        parts=['<h3>'+escape(row['alias'])+' · '+self.data['period']+'</h3>',
            '<p>'+escape(row['basis'])+'</p>',
            '<p>La diferencia es una comparación con tus registros, no una confirmación automática del banco. '
            'Una consulta guardada conserva su importe y fecha. Los pagos ya incluidos al guardar no se restan nuevamente.</p>']
        for bucket,title in [('current','Este mes'),('previous','Anteriores'),('future','Próximos meses'),('undated','Sin fecha')]:
            parts.append('<h4>'+title+'</h4>')
            for e in row['forecast']['entries']:
                due=e['period_date'];key='undated' if not due else 'current' if due[:7]==self.data['period'] else 'previous' if due[:7]<self.data['period'] else 'future'
                if key==bucket:parts.append('<p>'+escape(e.get('merchant',e['kind']))+' · '+escape('Corte: '+(due or 'Sin fecha')+' ? L?mite: '+(e['due_date'] or 'Sin fecha'))+
                    ' · Cargo '+money(e['amount_cents'])+' · Aplicado '+money(e['applied_cents'])+' · Falta '+money(e['remaining_cents'])+'</p>')
        parts.append('<p>'+'<br>'.join(escape(w) for w in row['forecast']['warnings'])+'</p>')
        parts.append('<p>Para conocer el dinero familiar disponible, identifica el origen de los pagos existentes. '
                     'El saldo a favor sin compra asignada se conserva en Cobros y no se atribuye a una tarjeta.</p>')
        text.setHtml(''.join(parts));close=QPushButton('Cerrar');close.clicked.connect(dialog.accept);layout.addWidget(close)
        dialog.resize(680,520);dialog.exec()


class BankAllocationDialog(QDialog):
    def __init__(self,view,row):
        super().__init__(view);self.view=view;self.row=row;apply_warm_surface(self,'bankAllocation')
        self.setWindowTitle('Asignar un pago existente');body=QVBoxLayout(self)
        note=QLabel('Elige un pago y el cargo que cubre. No se registrará otro pago.');note.setWordWrap(True);body.addWidget(note)
        self.payment=QComboBox();self.charge=QComboBox();self.amount=QLineEdit();self.amount.setPlaceholderText('Importe a aplicar (MXN)')
        for combo in (self.payment,self.charge):
            combo.setMinimumContentsLength(18)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.currentTextChanged.connect(combo.setToolTip)
        for member in row['members']:
            for p in view.repository.list_institution_payments(member):
                if p['payment_status']=='ACTIVE':self.payment.addItem(p['paid_at']+' · '+money(p['amount_cents'])+' · '+str(p['reference'] or ''),p)
        body.addWidget(QLabel('Pago ya registrado'));body.addWidget(self.payment)
        self.available=QLabel();self.available.setWordWrap(True);body.addWidget(self.available)
        body.addWidget(QLabel('Cargo / mensualidad de destino'));body.addWidget(self.charge);body.addWidget(self.amount)
        save=QPushButton('Confirmar aplicación a este cargo');save.clicked.connect(self.commit);body.addWidget(save)
        self.apply_button=save;self._saving=False
        body.addWidget(QLabel('De todo este pago, dinero recibido de familiares (MXN)'))
        self.family=QLineEdit();self.family.setPlaceholderText('0.00 si fue completamente dinero tuyo');body.addWidget(self.family)
        funding_button=QPushButton('Guardar origen del pago');funding_button.clicked.connect(self.save_funding);body.addWidget(funding_button)
        reset=QPushButton('Quitar asignaciones de este pago');reset.clicked.connect(self.clear_applications);body.addWidget(reset)
        self.error=QLabel();self.error.setWordWrap(True);body.addWidget(self.error)
        close=QPushButton('Cerrar');close.clicked.connect(self.accept);body.addWidget(close)
        self.payment.currentIndexChanged.connect(self.select_payment);self.select_payment();self.resize(620,430)

    def select_payment(self):
        self.charge.clear();p=self.payment.currentData()
        if not p:return
        from valenza.persistence.bank_periods import period_forecast
        self.available.setText('Disponible para asignar: '+money(p['amount_cents']-payment_used(self.view.repository,p['id'])))
        values=period_forecast(self.view.repository,[p['instrument_id']],self.view.as_of)['entries']
        for e in sorted(values,key=lambda e:(e['due_date'] or '9999',e['charge_key'])):
            if e['remaining_cents']>0:self.charge.addItem((e['due_date'] or 'Sin fecha')+' · '+e.get('merchant',e['kind'])+
                (' · cuota '+str(e['number']) if e['kind']=='MSI' else '')+' · '+money(e['remaining_cents']),e)
        value=funding(self.view.repository).get(p['id'])
        self.family.setText('' if value is None else f'{Decimal(value)/100:.2f}')

    def commit(self):
        if self._saving:return
        self._saving=True;self.apply_button.setEnabled(False)
        try:
            p=self.payment.currentData();e=self.charge.currentData()
            if not p or not e:raise ValueError('Selecciona el pago y el cargo.')
            apply(self.view.repository,payment_id=p['id'],charge_key=e['charge_key'],amount_cents=cents(self.amount.text()),expected_remaining=e['remaining_cents'])
            self.amount.clear()
            self.view.changed.emit();self.select_payment();self.error.setText('Pago aplicado. El pendiente del periodo quedó actualizado.')
        except (ValueError,*DATABASE_ERRORS) as error:self.error.setText(str(error))
        finally:self._saving=False;self.apply_button.setEnabled(True)

    def save_funding(self):
        try:
            p=self.payment.currentData()
            if not p:raise ValueError('Selecciona un pago.')
            set_funding(self.view.repository,p['id'],cents(self.family.text()))
            self.view.changed.emit();self.error.setText('Origen guardado; el dinero familiar utilizado ya no se cuenta como disponible.')
        except (ValueError,*DATABASE_ERRORS) as error:self.error.setText(str(error))

    def clear_applications(self):
        from valenza.persistence.bank_allocations import clear
        p=self.payment.currentData()
        if not p:return
        if QMessageBox.question(self,'Corregir destinos','¿Quitar las asignaciones de este pago? El pago real se conserva; sus cargos volverán a mostrar pendiente.',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        try:
            clear(self.view.repository,p['id']);self.view.changed.emit();self.select_payment()
            self.error.setText('Asignaciones revertidas. Puedes repartir nuevamente el mismo pago.')
        except (ValueError,*DATABASE_ERRORS) as error:self.error.setText(str(error))
