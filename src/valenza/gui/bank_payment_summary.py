"""One read-only monthly/total bank breakdown shared by Home and Cards."""
from PySide6.QtWidgets import QFrame, QVBoxLayout, QLabel, QTableWidget, QTableWidgetItem, QHeaderView
from PySide6.QtCore import Qt
from valenza.gui.bank_reconciliation import official_period_query
from valenza.gui.warm_finance import format_money, period_label, date_label


def bank_payment_summary(repository, as_of, instrument_id=None):
    from valenza.persistence.bank_allocations import funding,family_received,applications
    funding_sources=funding(repository)
    accounts=repository.list_bank_comparisons(as_of=as_of)
    shared_selection = instrument_id is not None and any(instrument_id in a['members'] and len(a['members'])>1 for a in accounts)
    if instrument_id is not None:
        from valenza.gui.home_card_commitments import scoped_comparisons
        accounts=scoped_comparisons(repository,accounts,instrument_id,as_of)
    history=repository.list_bank_reconciliation_history()
    period=as_of.strftime('%Y-%m');rows=[]
    for account in accounts:
        forecast=account['monthly_forecast']
        bank_amount=None
        query=official_period_query(history,account,period)
        if shared_selection:
            query=None
        if query and query['balance_type']=='NO_INTEREST':
            adjusted=0
            snapshot=query.get('payment_snapshot')
            if snapshot is not None:
                entry_periods={e['charge_key']:e['period_date'] for e in forecast['entries']}
                for member in account['members']:
                    for payment in repository.list_institution_payments(member):
                        if payment['payment_status']!='ACTIVE':continue
                        applied=sum(a['amount_cents'] for a in repository.database.connection.execute(
                            "SELECT installment_id,amount_cents FROM installment_payment_application WHERE payment_id=? AND application_status='ACTIVE'",
                            (payment['id'],)) if (entry_periods.get('MSI:'+a['installment_id']) or '')[:7]==period)
                        applied+=sum(a['amount_cents'] for a in applications(repository) if a['payment_id']==payment['id'] and (entry_periods.get(a['charge_key']) or '')[:7]==period)
                        adjusted+=min(max(0,payment['amount_cents']-snapshot.get(payment['id'],0)),applied)
            amount=max(0,query['amount_cents']-adjusted)
            bank_amount=amount
            basis='Referencia del banco · '+date_label(query['consulted_at'])+'; solo se restan pagos nuevos aplicados a este mes'
            if snapshot is None:
                amount=None
                basis='Consulta anterior sin detalle de pagos: conserva su referencia; captura nuevamente el importe del banco para calcular el faltante.'
        elif forecast['pending_complete']:
            amount=forecast['pending_identified_cents'];basis='Estimación pendiente según el corte del mes; conserva la fecha límite de pago'
        else:
            amount=None;basis='Por confirmar · hay importes o aplicaciones sin identificar'
        payments=[p for member in account['members'] for p in repository.list_institution_payments(member) if p['payment_status']=='ACTIVE']
        family_cash=family_received(repository,account['members'])
        family_used=sum(funding_sources.get(p['id'],0) for p in payments)
        funding_complete=all(p['id'] in funding_sources for p in payments)
        available=max(0,family_cash-family_used) if funding_complete and family_cash>=family_used else None
        calculated=forecast['pending_identified_cents'] if forecast['pending_complete'] else None
        rows.append(dict(alias=account['alias'],account_id=account['account_id'],members=account['members'],
            month_cents=amount,basis=basis,query=query,forecast=forecast,
            bank_cents=bank_amount,
            calculated_cents=calculated,difference_cents=amount-calculated if query and query['balance_type']=='NO_INTEREST' and calculated is not None and amount is not None else None,
            paid_cents=forecast['payments_applied_cents'],family_received_cents=family_cash,family_available_cents=available,
            own_needed_cents=max(0,amount-available) if amount is not None and available is not None else None,
            scheduled_cents=forecast['scheduled_cents'],total_cents=account['calculated_cents']))
    complete=all(row['month_cents'] is not None for row in rows)
    return dict(period=period,rows=rows,
        month_cents=sum(r['month_cents'] for r in rows) if complete else None,
        total_cents=sum(r['total_cents'] for r in rows))


class BankPaymentSummary(QFrame):
    def __init__(self,parent=None):
        super().__init__(parent);self.setObjectName('summaryCard')
        layout=QVBoxLayout(self)
        self.heading=QLabel('Pago del mes por tarjeta');self.heading.setObjectName('sectionTitle')
        layout.addWidget(self.heading)
        self.table=QTableWidget(0,3)
        self.table.setHorizontalHeaderLabels(['Tarjeta / cuenta bancaria','Este mes · neto','Deuda total pendiente'])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setWordWrap(True)
        layout.addWidget(self.table)
        self.totals=QLabel();self.totals.setWordWrap(True);layout.addWidget(self.totals)
        note=QLabel('Importes después de descuentos: se usa el cargo real a tarjeta; en MSI, su cuota neta del mes. '
            'Los descuentos ya aplicados no se restan otra vez. El mes ya está incluido en la deuda total. '
            'Incluye lo que se debe al banco por todas las personas. '
            'Una estimación no sustituye el pago informado por el banco; los importes capturados conservan la fecha de su consulta.')
        note.setObjectName('secondaryText');note.setWordWrap(True);layout.addWidget(note)

    def refresh(self,repository,as_of,instrument_id=None):
        data=bank_payment_summary(repository,as_of,instrument_id)
        self.heading.setText('Pago del mes por tarjeta · '+period_label(data['period']))
        self.table.setRowCount(len(data['rows']))
        for index,row in enumerate(data['rows']):
            monthly=(format_money(row['month_cents'])+'\n'+row['basis'] if row['month_cents'] is not None else
                'Por confirmar\nProgramado antes de pagos: '+format_money(row['scheduled_cents']))
            for column,text in enumerate((row['alias'],monthly,format_money(row['total_cents']))):
                item=QTableWidgetItem(text);item.setToolTip(row['basis'])
                if column:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(index,column,item)
        self.table.resizeRowsToContents()
        self.table.setFixedHeight(min(330,self.table.horizontalHeader().height()+sum(
            self.table.rowHeight(i) for i in range(self.table.rowCount()))+6))
        monthly=format_money(data['month_cents']) if data['month_cents'] is not None else 'Por confirmar'
        self.totals.setText('Total a pagar este mes · todas las tarjetas: '+monthly+
            '\nDeuda total pendiente · todas las tarjetas: '+format_money(data['total_cents']))
