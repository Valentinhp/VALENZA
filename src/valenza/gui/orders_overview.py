"""Readable order summaries that fit a narrow window without horizontal scrolling."""
from PySide6.QtCore import Signal,Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QGridLayout,QLabel,QPushButton
from valenza.gui.warm_finance import warm_section,date_label


class OrdersOverview(QWidget):
    selected=Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);self.body=QVBoxLayout(self);self.body.setContentsMargins(0,0,0,0)
        self.limit=6;self.values=[];self.period=''

    def set_rows(self,values):
        self.values=values;self.render()

    def render(self):
        while self.body.count():
            item=self.body.takeAt(0)
            if item.widget():item.widget().hide();item.widget().deleteLater()
        for values in self.values[:self.limit]:
            frame,body=warm_section(values[0])
            body.itemAt(0).widget().setTextFormat(Qt.TextFormat.PlainText)
            merchant = getattr(self, 'merchants', {}).get(values[8], '')
            meta=QLabel((merchant+' · ' if merchant else '')+date_label(values[1])+' · Pedido completo · '+values[7]);meta.setWordWrap(True);meta.setObjectName('secondaryText');body.addWidget(meta)
            amounts=QGridLayout()
            amounts.setVerticalSpacing(2)
            for index,(caption,value) in enumerate([('Total de la compra con descuento',values[3]),('Descuento de la compra',values[4])]):
                label=QLabel(caption)
                label.setObjectName('secondaryText')
                label.setWordWrap(True)
                amounts.addWidget(label,0,index)
                amount=QLabel(value)
                amount.setWordWrap(True)
                amount.setStyleSheet('font-size:17px;font-weight:600;color:#804728;')
                amounts.addWidget(amount,1,index)
            amounts.setColumnStretch(0,1);amounts.setColumnStretch(1,1);body.addLayout(amounts)
            for text in [('Tarjeta · '+values[9]) if values[9]!='Contado' else 'Compra en un solo pago',
                         self.period+' · Pendiente por persona · '+(values[11] or 'Sin reparto'),
                         'Por cobrar a familiares en todos los meses · '+values[10]]:
                label=QLabel(text);label.setWordWrap(True);label.setTextFormat(Qt.TextFormat.PlainText);body.addWidget(label)
            if values[4] not in ('$0.00 MXN', '$0.00') and values[7]!='Anulado':
                note=QLabel('El descuento se aplica a tu parte. El reparto familiar conserva los importes asignados.')
                note.setWordWrap(True)
                note.setObjectName('secondaryText')
                body.addWidget(note)
            button=QPushButton('Ver / editar pedido')
            button.clicked.connect(lambda _,identity=values[8]:self.selected.emit(identity));body.addWidget(button,0,Qt.AlignmentFlag.AlignLeft)
            self.body.addWidget(frame)
        if len(self.values)>self.limit:
            more=QPushButton('Mostrar más pedidos');more.clicked.connect(self.more);self.body.addWidget(more)

    def more(self):self.limit+=6;self.render()
