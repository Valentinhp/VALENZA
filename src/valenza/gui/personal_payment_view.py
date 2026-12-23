"""Card-style owner balances with an instrument picker and optional breakdown."""
from html import escape
from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPushButton,QTextBrowser,QGridLayout
from valenza.gui.warm_finance import warm_section,format_money,period_label
from valenza.gui.personal_payment import personal_payment, payment_text


class PersonalPaymentView(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent);layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        top=QHBoxLayout();top.addWidget(QLabel('Mi cuenta / tarjeta'))
        self.card=QComboBox();self.card.setAccessibleName('Elegir tarjeta para mi pago después de descuentos')
        top.addWidget(self.card,1);layout.addLayout(top)
        self.heading=QLabel();self.heading.setObjectName('sectionTitle');layout.addWidget(self.heading)
        self.cards=QWidget();grid=QGridLayout(self.cards);grid.setContentsMargins(0,0,0,0)
        self.month_frame,month=warm_section('Mi parte de las cuotas del mes')
        self.month=QLabel();self.month.setObjectName('summaryAmount');self.month.setWordWrap(True);month.addWidget(self.month)
        self.total_frame,total=warm_section('Mi pendiente · todos los meses')
        self.total=QLabel();self.total.setObjectName('summaryAmount');self.total.setWordWrap(True);total.addWidget(self.total)
        grid.addWidget(self.month_frame,0,0);grid.addWidget(self.total_frame,0,1);layout.addWidget(self.cards)
        self.note=QLabel();self.note.setWordWrap(True);layout.addWidget(self.note)
        self.gross_summary=QLabel();self.gross_summary.setWordWrap(True);layout.addWidget(self.gross_summary)
        self.toggle=QPushButton('Ver mi pago después de descuentos');self.toggle.setCheckable(True)
        layout.addWidget(self.toggle,alignment=Qt.AlignmentFlag.AlignLeft)
        self.pdf=QPushButton('Exportar mi desglose a PDF')
        layout.addWidget(self.pdf,alignment=Qt.AlignmentFlag.AlignLeft)
        self.details=QTextBrowser();self.details.setMinimumHeight(200);self.details.setMaximumHeight(380)
        self.details.hide();layout.addWidget(self.details)
        self.toggle.toggled.connect(self.details.setVisible)
        self.card.currentIndexChanged.connect(self.render)

    def refresh(self,repository,as_of):
        self.repository=repository;self.as_of=as_of;selected=self.card.currentData();had_selection=self.card.count()>0
        with QSignalBlocker(self.card):
            self.card.clear()
            for i in repository.list_all_instruments():
                if i['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE'):self.card.addItem(i['alias'],i['id'])
            self.card.addItem('Todas mis tarjetas · suma',None)
            if had_selection and self.card.findData(selected)>=0:self.card.setCurrentIndex(self.card.findData(selected))
        self.render()

    def render(self,*_):
        if not hasattr(self,'repository'):return
        self.data=personal_payment(self.repository,self.as_of,self.card.currentData())
        self.heading.setText(self.card.currentText()+' · '+period_label(self.data['period']))
        self.month.setText(payment_text(self.data['month_cents']));self.total.setText(payment_text(self.data['total_cents']))
        self.gross_summary.setText('Desglose completo de mis compras\nTotal de compras sin descuentos: '+format_money(self.data['assigned_cents'])+
            '\nMenos: total de descuentos: −'+format_money(self.data['discount_cents'])+
            '\nTotal real a pagar: '+payment_text(self.data['assigned_cents']-self.data['discount_cents'])+
            '\nMis abonos: '+format_money(self.data['paid_cents'])+' · Pendiente: '+payment_text(self.data['total_cents']))
        self.note.setText('Solo mi parte. Descuentos a mi favor aplicados una vez; abonos personales registrados descontados. '
            'Meses futuros: '+payment_text(self.data['future_cents'])+' · Anteriores: '+payment_text(self.data['overdue_cents'])+
            ' · Sin fecha: '+payment_text(self.data['undated_cents'])+'. El mes está incluido en el total. No es el saldo completo del banco.')
        parts=[]
        for group in self.data['groups']:
            parts.append('<h3>'+escape(group['alias'])+'</h3>')
            for row in group['rows']:
                parts.append('<p><b>'+escape(row['name'])+'</b><br>Mi parte: '+format_money(row['assigned_cents'])+
                    ' · Sin descontar</p>')
            parts.append('<p>Total de mis compras sin descuentos: '+format_money(group['assigned_cents'])+
                '<br>Menos: total de mis descuentos: −'+format_money(group['discount_cents'])+
                '<br><b>Total real a pagar: '+payment_text(group['assigned_cents']-group['discount_cents'])+'</b>'+
                '<br>Mis abonos registrados: '+format_money(group['paid_cents'])+
                '<br>Pendiente después de abonos: '+payment_text(group['total_cents'])+'</p>')
            discounts=[r for r in group['rows'] if r['discount_cents']]
            if discounts:
                parts.append('<p>Origen de los descuentos:<br>'+'<br>'.join(
                    escape(r['name'])+': '+format_money(r['discount_cents']) for r in discounts)+'</p>')
            parts.append('<p>Desglose completo de compras de esta tarjeta. El calendario mensual se consulta por separado; '
                         'los descuentos ya incluidos en sus cuotas no se restan otra vez.</p>')
        self.details.setHtml(''.join(parts) or 'Sin compras personales en esta tarjeta.')

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'cards'):
            grid=self.cards.layout();grid.removeWidget(self.total_frame)
            grid.addWidget(self.total_frame,1 if self.width()<650 else 0,0 if self.width()<650 else 1)
