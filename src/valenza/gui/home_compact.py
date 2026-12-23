"""Home-only presentation of existing monthly bank and person values."""
from html import escape
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, QComboBox, QSizePolicy, QFrame
from valenza.gui.bank_month_view import BankMonthView, money
from valenza.gui.bank_payment_summary import bank_payment_summary
from valenza.gui.warm_finance import warm_section, period_label
from valenza.gui.design_system import FlowLayout
from valenza.gui.home_style import card_heading, person_initial
from valenza.gui.month_settlement import month_balance, cut_dates
from valenza.gui.family_month_account import account_entries


class CompactBankMonthView(BankMonthView):
    pay_month_requested = Signal(str)
    collect_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layout().setAlignment(Qt.AlignmentFlag.AlignTop)
        self.body.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.picker = QComboBox()
        self.picker.setMinimumContentsLength(10)
        self.picker.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.picker.setAccessibleName('Tarjeta del resumen bancario')
        self.layout().insertWidget(1, self.picker)
        self.picker.currentIndexChanged.connect(self.render)

    def refresh(self, repository, as_of, instrument_id=None):
        self.repository, self.as_of = repository, as_of
        self.data = bank_payment_summary(repository, as_of, instrument_id)
        self.entries = account_entries(repository, as_of, instrument_id)
        selected = self.picker.currentData()
        self.picker.blockSignals(True)
        self.picker.clear()
        for row in self.data['rows']:
            self.picker.addItem(row['alias'], row['account_id'])
        index = self.picker.findData(selected)
        self.picker.setCurrentIndex(max(0, index))
        self.picker.blockSignals(False)
        self.heading.setText('Tarjetas · ' + period_label(self.data['period']))
        self.render()

    def render(self, *_):
        if not hasattr(self, 'data'): return
        while self.body.count():
            widget = self.body.takeAt(0).widget()
            if widget: widget.hide(); widget.deleteLater()
        rows = self.data['rows']
        if not rows:
            self.body.addWidget(QLabel('Agrega una tarjeta para consultar sus pagos del mes.'))
        for row in rows:
            self.render_row(row)

    def render_row(self, row):
        frame, body = warm_section(row['alias'])
        body.setContentsMargins(14,12,14,12)
        body.setSpacing(10)
        members = row['members']
        balance = month_balance(self.entries, members)
        card_heading(body, row['alias'], balance)
        grid = QGridLayout();grid.setHorizontalSpacing(8);body.addLayout(grid)
        for i, (caption, value) in enumerate((('Total del mes', balance.assigned),
                ('Pagado', balance.paid), ('Pendiente', balance.pending))):
            cell = QWidget(); stack = QVBoxLayout(cell); stack.setContentsMargins(0, 0, 0, 0)
            title = QLabel(caption); title.setObjectName('secondaryText'); stack.addWidget(title)
            amount = QLabel(money(value)); amount.setObjectName('summaryAmount'); amount.setWordWrap(True)
            ink=('#26343c','#48705a','#a74b2e' if balance.pending else '#48705a')[i]
            amount.setStyleSheet(f'font-size:17px; font-weight:600; color:{ink};')
            amount.ensurePolished()
            amount.setMinimumHeight(amount.fontMetrics().height() + 3)
            stack.setSpacing(3)
            amount.setMinimumWidth(0); amount.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            title.setWordWrap(True); title.setMinimumWidth(0)
            amount.setToolTip('Suma de las partes de todas las personas, incluida la tuya.'); stack.addWidget(amount)
            grid.addWidget(cell, 0, i); grid.setColumnStretch(i, 1)
        actions = FlowLayout()
        action = balance.action(members)
        dates = QLabel(cut_dates(row, self.data['period']))
        dates.setWordWrap(True)
        dates.setObjectName('secondaryText')
        body.addWidget(dates)
        pay = QPushButton(action.label)
        pay.setObjectName('primaryAction' if action.enabled else 'secondaryAction')
        pay.setAccessibleName(f"{action.label} · {row['alias']} · {self.data['period']}")
        pay.setMinimumHeight(36)
        pay.setEnabled(action.enabled)
        pay.setToolTip(action.explanation)
        if action.enabled:
            pay.clicked.connect(lambda _, identity=members[0]: self.pay_month_requested.emit(identity))
        if len(members) == 1:
            collect = QPushButton('Cobrar por persona' if balance.pending else 'Ver cuentas')
            collect.setObjectName('primaryAction' if balance.pending else 'secondaryAction')
            collect.clicked.connect(lambda _, card=members[0]: self.collect_requested.emit(card))
            actions.addWidget(collect)
        pay.setObjectName('secondaryAction')
        actions.addWidget(pay)
        details = QPushButton('Ver desglose')
        details.setCheckable(True); actions.addWidget(details)
        body.addLayout(actions)
        expanded = QWidget(); expanded_body = QVBoxLayout(expanded)
        expanded_body.setContentsMargins(0, 4, 0, 0)
        for entry in self.entries:
            bucket = entry['monthly']
            if (bucket['instrument_id'] in members and entry['participant_role'] in ('PERSONAL','FAMILY')
                    and (entry.get('month_assigned_cents') or bucket['current_cents'])):
                status = money(bucket['current_cents']) if bucket['current_cents'] else 'Pagado'
                label = QLabel(f"{entry['source_name']} · {entry['user_name']} · {status}")
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                expanded_body.addWidget(label)
        explanation = QLabel('Las compras posteriores al corte pasan al siguiente. Cada cuota MSI cuenta solo en su mes.')
        explanation.setWordWrap(True)
        expanded_body.addWidget(explanation)
        body.addWidget(expanded)
        expanded.hide()
        details.toggled.connect(expanded.setVisible)
        note = QLabel(action.explanation)
        note.setObjectName('secondaryText'); note.setWordWrap(True)
        if balance.review or len(members)>1:
            body.addWidget(note)
        else:
            expanded_body.addWidget(note)
        self.body.addWidget(frame)

    def show_details(self, row):
        # Keep the original movement dialog, including warnings and all periods.
        super().show_details(row)


class FamilyNameLabel(QLabel):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        width = event.size().width()
        if width > 0:
            self.setMinimumHeight(max(0, self.heightForWidth(width)))


class PeopleRows(QWidget):
    """Compact monthly list; the existing table remains the source of truth."""
    def __init__(self, table, open_details, parent=None):
        super().__init__(parent); self.table=table;self.open_details=open_details
        self.limit=5;self.expanded=False;self.rows=[]
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Maximum)
        self.body=QVBoxLayout(self);self.body.setContentsMargins(0,0,0,0);self.body.setSpacing(0);self.body.setAlignment(Qt.AlignmentFlag.AlignTop)

    def refresh(self):
        while self.body.count():
            widget=self.body.takeAt(0).widget()
            if widget:widget.hide();widget.deleteLater()
        self.rows=[]
        heading=QWidget();heading.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Maximum);header=QHBoxLayout(heading);header.setContentsMargins(10,4,8,5)
        person_caption=QLabel('Persona');person_caption.setObjectName('secondaryText')
        month_caption=QLabel('Falta este mes');month_caption.setObjectName('secondaryText')
        header.addWidget(person_caption,1);header.addWidget(month_caption);header.addSpacing(54)
        self.body.addWidget(heading)
        for index in range(self.table.rowCount()):
            values=[self.table.item(index,c).text() for c in range(4)]
            frame=QFrame();frame.setObjectName('compactFamilyRow')
            frame.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Maximum)
            frame.setStyleSheet('QFrame#compactFamilyRow {background:transparent;border-bottom:1px solid #ede9e2;}')
            grid=QGridLayout(frame);grid.setContentsMargins(10,8,8,8);grid.setHorizontalSpacing(10);grid.setVerticalSpacing(3)
            name=FamilyNameLabel(values[0]);name.setObjectName('familyPersonName')
            name.setTextFormat(Qt.TextFormat.PlainText);name.setWordWrap(True);name.setMinimumWidth(0)
            name_policy=QSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
            name_policy.setHeightForWidth(True);name.setSizePolicy(name_policy)
            name.setToolTip(values[0])
            amount=QLabel(values[1]);amount.setObjectName('familyMonthAmount')
            amount.setTextFormat(Qt.TextFormat.PlainText);amount.setWordWrap(False)
            amount.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
            font=amount.font();font.setBold(True);amount.setFont(font)
            if values[1]=='Saldado':
                amount.setToolTip('Saldado este mes para la tarjeta y el mes seleccionados.')
                amount.setAccessibleName(values[0]+'. Saldado este mes.')
            else:
                amount.setToolTip('Falta este mes: '+values[1])
                amount.setAccessibleName(values[0]+'. Falta este mes: '+values[1])
            button=QPushButton('Ver')
            button.setAccessibleName('Ver compras y cuotas de '+values[0])
            button.setToolTip('Ver compras y cuotas de '+values[0])
            button.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda _,i=index:self.select(i))
            initial=person_initial(values[0], index)
            grid.addWidget(initial,0,0);grid.addWidget(name,0,1);grid.addWidget(amount,0,2);grid.addWidget(button,0,3)
            grid.setColumnStretch(1,1)
            secondary=[]
            for caption,value in [('Abonado',values[2]),('Anteriores',values[3])]:
                if caption=='Abonado' or value not in ('$0.00 MXN','$0.00'):
                    secondary.append(caption+': '+value)
            if secondary:
                note=QLabel('  |  '.join(secondary));note.setObjectName('secondaryText')
                note.setWordWrap(True);note.setTextFormat(Qt.TextFormat.PlainText)
                grid.addWidget(note,1,1,1,3)
            self.rows.append(frame);self.body.addWidget(frame)
        self.more_button=QPushButton()
        self.more_button.clicked.connect(self.toggle_all)
        self.body.addWidget(self.more_button,0,Qt.AlignmentFlag.AlignLeft)
        self.update_visible_rows()

    def toggle_all(self):
        self.expanded=not self.expanded;self.update_visible_rows()

    def update_visible_rows(self):
        for index,row in enumerate(self.rows):row.setVisible(self.expanded or index<self.limit)
        remaining=max(0,len(self.rows)-self.limit)
        self.more_button.setVisible(bool(remaining))
        self.more_button.setText('Mostrar menos' if self.expanded else 'Ver '+str(remaining)+' personas más')
        self.more_button.setAccessibleName('Mostrar menos personas' if self.expanded else 'Ver todas las personas: '+str(len(self.rows)))

    def select(self,index):
        if index>=self.limit:
            self.expanded=True;self.update_visible_rows()
        self.table.selectRow(index);self.open_details.setChecked(True)
        window=self.window()
        identity=self.table.item(index,5).text()
        section=window.dashboard_person_details.sections.get(identity)
        if section is not None:
            section.toggle.setChecked(True)
            window.dashboard_scroll.ensureWidgetVisible(section)
