"""Compact person account and explicit global receipt preview."""
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import uuid4
from PySide6.QtCore import Qt, QDate, QSignalBlocker, Signal
from valenza.gui.collection_people import CollectionPeople, plain
from PySide6.QtWidgets import (QWidget,QDialog,QVBoxLayout,QHBoxLayout,QGridLayout,QLabel,QComboBox,
 QLineEdit,QPushButton,QCheckBox,QTableWidget,QTableWidgetItem,QHeaderView,QFrame,QSizePolicy,QDateEdit,QMessageBox)
from valenza.gui.warm_finance import apply_warm_surface,format_money,date_label
from valenza.persistence.database import DATABASE_ERRORS
from valenza.gui.errors import user_error
from valenza.gui.design_system import FlowLayout
from valenza.gui.month_settlement import month_balance, cut_dates


def cents(text):
 try:
  value=Decimal(text.strip())
  if not value.is_finite() or value<0 or value*100 != (value*100).to_integral_value(): raise ValueError()
  return int(value*100)
 except (InvalidOperation,ValueError):
  raise ValueError('Introduce un importe positivo con hasta dos decimales.')


class PersonReceiptPanel(QFrame):
 history_requested=Signal(str)
 pdf_requested=Signal(str)
 detail_toggled=Signal(bool)
 def __init__(self,repository,changed,parent=None):
  super().__init__(parent)
  self.repository,self.changed=repository,changed
  self._drafts={}
  self._draft_key=None
  self.setObjectName('summaryCard');self._preview_active=False
  body=QVBoxLayout(self);body.setContentsMargins(12,8,12,8)
  header=QHBoxLayout()
  self.person=QComboBox();self.person.setMinimumContentsLength(14);self.person.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
  self.person.setAccessibleName('Persona para consultar y registrar un abono del mes')
  self.back=QPushButton('Volver a la lista')
  self.back.clicked.connect(self.close_detail)
  header.addWidget(self.back)
  header.addWidget(self.person,1)
  scope=QGridLayout()
  self.instrument=QComboBox();self.instrument.setMinimumContentsLength(16)
  self.instrument.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
  self.instrument.setAccessibleName('Tarjeta del mes')
  self.period=QDateEdit(QDate.currentDate());self.period.setCalendarPopup(True);self.period.setDisplayFormat('MM/yyyy')
  self.period.setAccessibleName('Mes que se va a saldar')
  scope.addWidget(QLabel('Tarjeta'),0,0);scope.addWidget(self.instrument,0,1)
  scope.addWidget(QLabel('Mes de corte'),0,2);scope.addWidget(self.period,0,3)
  scope.setColumnStretch(1,1);scope.setColumnStretch(3,1);body.addLayout(scope)
  self.month_status=QLabel();self.month_status.setWordWrap(True)
  self.month_settlement=QPushButton()
  self.month_settlement.setObjectName('primaryAction')
  self.error=plain('');self.error.setStyleSheet('color:#a75340');body.addWidget(self.error)
  self.feedback=plain('');self.feedback.setObjectName('actionFeedback');self.feedback.hide();body.addWidget(self.feedback)
  self.people_rows=CollectionPeople(self)
  self.people_rows.detail_requested.connect(self.open_person)
  body.addWidget(self.people_rows)
  body.addWidget(self.month_status)
  body.addWidget(self.month_settlement)
  self.details=QWidget()
  body.addWidget(self.details)
  self.details.hide()
  body=QVBoxLayout(self.details)
  body.setContentsMargins(0,8,0,0)
  body.setSpacing(10)
  body.addLayout(header)
  balance=QFrame()
  balance.setObjectName('personBalance')
  balance.setStyleSheet('QFrame#personBalance {background:#faecdf;border:1px solid #edd3bb;border-radius:10px;}')
  strip=QGridLayout(balance)
  self.summary=plain('')
  self.summary.setStyleSheet('font-size:17px;font-weight:600;color:#783c22')
  self.full_payment=QPushButton('Marcar pagado')
  self.full_payment.setObjectName('primaryAction')
  self.full_payment.clicked.connect(self.pay_current_person)
  strip.addWidget(self.summary,0,0)
  strip.addWidget(self.full_payment,0,1)
  strip.setColumnStretch(0,1)
  body.addWidget(balance)
  self.note_text=plain('')
  self.note_button=QPushButton('Añadir nota')
  self.note_button.clicked.connect(self.edit_current_note)
  note_row=QHBoxLayout()
  note_row.addWidget(self.note_text,1);note_row.addWidget(self.note_button)
  body.addLayout(note_row)
  self.month_lines=plain('')
  self.month_lines.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
  body.addWidget(self.month_lines)
  self.partial=QWidget()
  body.addWidget(self.partial)
  partial_layout=QVBoxLayout(self.partial)
  partial_layout.setContentsMargins(0,0,0,0)
  self.account_total=plain('')
  self.account_total.setObjectName('secondaryText')
  form=QGridLayout();self.amount=QLineEdit();self.amount.setPlaceholderText('Cuánto recibiste (MXN)')
  self.received_date=QLineEdit(date.today().isoformat());self.reference=QLineEdit();self.reference.setPlaceholderText('Referencia opcional')
  self.form=form
  self.form_labels=(QLabel('Abono parcial (MXN)'),QLabel('Fecha del abono'),QLabel('Referencia'))
  for label,field,name in zip(self.form_labels,(self.amount,self.received_date,self.reference),('Importe del abono de esta persona en MXN','Fecha del abono','Referencia del abono')):
   label.setBuddy(field);field.setAccessibleName(name)
  partial_layout.addLayout(form)
  self.after_payment=plain('')
  self.after_payment.setStyleSheet('font-weight:600;color:#365f4b')
  partial_layout.addWidget(self.after_payment)
  for field in (self.amount,self.reference,self.received_date):field.textChanged.connect(self.preview_balance)
  self.received_date.setPlaceholderText('AAAA-MM-DD')
  self.more_fields=QPushButton('Fecha y referencia')
  self.more_fields.setCheckable(True)
  self.more_fields.toggled.connect(self.show_receipt_fields)
  self.show_receipt_fields(False)
  self.future=QCheckBox('Incluir próximos meses');self.undated=QCheckBox('Incluir saldos sin fecha')
  self.undistributed=QCheckBox('Incluir pendiente sin vencimiento distribuido')
  for permission in (self.future,self.undated,self.undistributed):permission.hide()
  actions=FlowLayout()
  self.register=QPushButton('Revisar abono')
  self.register.setObjectName('primaryAction')
  actions.addWidget(self.register)
  actions.addWidget(self.more_fields)
  partial_layout.addLayout(actions)
  self.person_pdf=QPushButton('Guardar estado de cuenta en PDF')
  self.person_pdf.clicked.connect(lambda: self.pdf_requested.emit(self.person.currentData()))
  body.addWidget(self.person_pdf)
  self.history_button=QPushButton('Historial y correcciones')
  self.history_button.clicked.connect(lambda: self.history_requested.emit(self.person.currentData()))
  self.advance=QPushButton('Adelantar mensualidad')
  self.use_credit=QPushButton('Usar saldo a favor')
  destinations=FlowLayout()
  for button in (self.history_button,self.advance,self.use_credit):
   destinations.addWidget(button)
  body.addLayout(destinations)
  body.addWidget(self.account_total)
  self.advance.clicked.connect(lambda:ReceiptDestinationDialog(self,False).exec())
  self.use_credit.clicked.connect(lambda:ReceiptDestinationDialog(self,True).exec())
  self.person.currentIndexChanged.connect(self.select_person)
  self.instrument.currentIndexChanged.connect(self.select_scope)
  self.period.dateChanged.connect(self.select_scope)
  self.register.clicked.connect(self.open_preview)
  self.month_settlement.clicked.connect(self.settle_month)
  self.refresh()
  self._reflow_fields()
  chain=(self.instrument,self.period,self.person,self.amount,self.received_date,self.reference,self.register,self.history_button)
  for previous,following in zip(chain,chain[1:]):QWidget.setTabOrder(previous,following)

 def _reflow_fields(self):
  narrow=self.width()<620
  for label,field in zip(self.form_labels,(self.amount,self.received_date,self.reference)):
   self.form.removeWidget(label);self.form.removeWidget(field)
  for index,(label,field) in enumerate(zip(self.form_labels,(self.amount,self.received_date,self.reference))):
   row=index if narrow else index//2
   column=0 if narrow else (index%2)*2
   self.form.addWidget(label,row,column);self.form.addWidget(field,row,column+1,1,1 if narrow or index<2 else 3)
  self.form.setColumnStretch(1,1)
  self.form.setColumnStretch(3,0 if narrow else 1)

 def resizeEvent(self,event):
  super().resizeEvent(event)
  self._reflow_fields()

 def open_person(self,user):
  index=self.person.findData(user)
  if index<0:return
  self.person.setCurrentIndex(index)
  self.details.show()
  self.people_rows.hide()
  self.month_status.hide()
  self.month_settlement.hide()
  self.feedback.hide()
  self.error.clear()
  self.detail_toggled.emit(True)
  self.person.setFocus()

 def close_detail(self):
  self.details.hide()
  self.people_rows.show()
  self.month_status.show()
  self.month_settlement.show()
  self.detail_toggled.emit(False)
  self.instrument.setFocus()

 def sync_draft(self):
  key=(self.person.currentData(),self.instrument.currentData(),self.selected_period())
  if key==self._draft_key:return
  if self._draft_key:
   if self.amount.text().strip() or self.reference.text().strip():
    self._drafts[self._draft_key]=(self.amount.text(),self.received_date.text(),self.reference.text(),self.more_fields.isChecked())
   else:self._drafts.pop(self._draft_key,None)
  self._draft_key=key
  amount,day,reference,expanded=self._drafts.pop(key,('',date.today().isoformat(),'',False))
  for field,value in ((self.amount,amount),(self.received_date,day),(self.reference,reference)):
   with QSignalBlocker(field):field.setText(value)
  self.more_fields.setChecked(expanded)
  if not self.details.isHidden():self.detail_toggled.emit(True)

 def edit_current_note(self):
  user=self.person.currentData()
  self.people_rows.edit_note(user,self.person.currentText(),self.people_rows.notes.get(user,''),self.people_rows.scope)

 def refresh_note(self):
  note=self.people_rows.notes.get(self.person.currentData(),'')
  self.note_text.setText('Nota · '+note if note else 'Sin nota para este mes')
  self.note_button.setText('Editar nota' if note else 'Añadir nota')
  self.note_button.setEnabled(bool(self.person.currentData() and self.instrument.currentData()))

 def pay_current_person(self):
  self.people_rows.pay(self.person.currentData(),self.person.currentText(),self.month_total,self.people_rows.scope)

 def show_receipt_fields(self,visible):
  for label,field in zip(self.form_labels[1:],(self.received_date,self.reference)):
   label.setVisible(visible);field.setVisible(visible)
  self.more_fields.setText('Ocultar fecha y referencia' if visible else 'Fecha y referencia')

 def preview_balance(self):
  value=self.amount.text().strip()
  self.full_payment.setEnabled(bool(self.month_total) and not value and not self.reference.text().strip()
                               and self.received_date.text().strip()==date.today().isoformat())
  if not value:
   self.after_payment.setText('Escribe cuánto recibiste para ver cuánto quedaría pendiente.')
   return
  try:
   amount=cents(value)
   if amount<=0:raise ValueError()
  except (ValueError,ArithmeticError):
   self.after_payment.setText('Escribe un importe positivo en pesos, por ejemplo 150.50.')
   return
  difference=self.month_total-amount
  self.after_payment.setText('Quedaría a favor: '+format_money(-difference) if difference<0 else
   'Este abono saldaría el mes.' if not difference else 'Quedaría pendiente: '+format_money(difference))


 def select_person(self):
  self.future.setChecked(False);self.undated.setChecked(False);self.undistributed.setChecked(False);self.error.clear()
  self.feedback.clear();self.feedback.hide()
  self.refresh_summary()

 def selected_period(self):
  value=self.period.date()
  return date(value.year(),value.month(),1)

 def select_scope(self):
  self.error.clear()
  self.feedback.clear();self.feedback.hide()
  self.people_rows.refresh()
  self.refresh_summary()

 def refresh(self):
  selected=self.person.currentData();instrument=self.instrument.currentData()
  with QSignalBlocker(self.instrument):
   self.instrument.clear()
   for item in self.repository.list_all_instruments():
    if item['active'] and item['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE'):
     self.instrument.addItem(f"{item['alias']} · {item['institution_name']}",item['id'])
   index=self.instrument.findData(instrument)
   if index>=0:self.instrument.setCurrentIndex(index)
  with QSignalBlocker(self.person):
   self.person.clear()
   for person in self.repository.list_people():
    if person['active']:self.person.addItem(str(person['name'])+(' (Yo)' if person['is_owner'] and person['name']!='Yo' else ''),person['id'])
   index=self.person.findData(selected)
   if index>=0:self.person.setCurrentIndex(index)
  self.people_rows.refresh()
  self.refresh_summary()

 def _person_month_accounts(self,user):
  instrument=self.instrument.currentData()
  if not user or not instrument:return []
  period=self.selected_period();period_key=period.strftime('%Y-%m')
  shares=self.repository.list_collection_items()
  monthly=self.repository.collection_reconciliation(as_of=period)
  targets={}
  for obligation in self.repository.upcoming_obligations(participations=shares):
   if (obligation['kind']=='MSI' and obligation.get('instrument_id')==instrument
       and obligation.get('period_date') and obligation['period_date'][:7]==period_key
       and obligation.get('receivable_id')):
    account_targets=targets.setdefault(obligation['receivable_id'],{})
    installment=obligation['installment_id']
    account_targets[installment]=account_targets.get(installment,0)+obligation['amount_cents']
  available={a['receivable_id']:a for a in self.repository.person_receipt_accounts(user,include_future=True)}
  accounts=[]
  for share in shares:
   if share['user_id']!=user or share['participant_role'] not in ('PERSONAL','FAMILY'):
    continue
   bucket=monthly.get(share['receivable_id'])
   if not bucket or bucket.get('instrument_id')!=instrument:
    continue
   amount=bucket['current_cents']
   if amount<=0:
    continue
   if bucket['inconsistent']:
    raise ValueError('Hay una distribución inconsistente; corrige la cuenta antes de registrar el abono.')
   account=available.get(share['receivable_id'])
   if account is None:
    raise ValueError('La cuenta cambió; actualiza Cobros antes de registrar el abono.')
   month_targets=targets.get(share['receivable_id'],{})
   if bucket['is_msi'] and sum(month_targets.values())!=amount:
    raise ValueError('No se pudieron identificar las cuotas de ese mes; no se registró ningún abono.')
   if amount>account['eligible_cents']:
    raise ValueError('El saldo del mes supera el importe elegible; revisa la distribución de la cuenta.')
   accounts.append(dict(account,month_cents=amount,month_targets=month_targets))
  return sorted(accounts,key=lambda a:(a['priority_date'],a['receivable_id']))

 def _bank_month_row(self):
  instrument=self.instrument.currentData()
  if not instrument:return None
  from valenza.gui.bank_payment_summary import bank_payment_summary
  data=bank_payment_summary(self.repository,self.selected_period(),instrument)
  return next((row for row in data['rows'] if instrument in row['members']),None)

 def refresh_summary(self):
  self.sync_draft()
  user=self.person.currentData();summary=next((p for p in self.repository.people_debt_summary() if p['user_id']==user),None)
  self.history_button.setEnabled(bool(user))
  self.person_pdf.setEnabled(bool(user))
  self.refresh_note()
  self.accounts=self.repository.person_receipt_accounts(user)
  self.month_accounts=[];scope_error=None
  try:self.month_accounts=self._person_month_accounts(user)
  except ValueError as error:scope_error=str(error)
  period=self.selected_period();instrument=self.instrument.currentData()
  instrument_row=next((item for item in self.repository.list_all_instruments() if item['id']==instrument),None)
  month_total=sum(a['month_cents'] for a in self.month_accounts)
  self.register.setEnabled(bool(self.month_accounts))
  self.month_settlement.setEnabled(instrument is not None)
  try:
   bank_row=self._bank_month_row()
   self.balance=month_balance(self.people_rows.month_entries,[instrument])
   action=self.balance.action([instrument])
   self.month_settlement.setText(action.label)
   self.month_settlement.setToolTip(action.explanation)
   self.month_settlement.setEnabled(action.enabled)
   dates=cut_dates(bank_row,period.strftime('%Y-%m')) if bank_row else ''
   self.month_status.setText(f"{instrument_row['alias'] if instrument_row else 'Selecciona una tarjeta'} · {period:%m/%Y} · "
    f"Pendiente entre todos: {format_money(self.balance.pending)}\n{dates}\n{action.explanation}")
  except (ValueError,*DATABASE_ERRORS) as error:
   self.month_status.setText('No se pudo calcular el pendiente del mes: '+user_error(error))
   self.month_settlement.setText('Por revisar')
   self.month_settlement.setEnabled(False)
  self.month_total=month_total
  self.partial.setVisible(bool(self.month_accounts))
  self.full_payment.setVisible(bool(self.month_accounts))
  self.preview_balance()
  entries=self.people_rows.entries.get(user,[])
  items=[]
  for entry in entries:
   due=entry['monthly']['current_cents']
   if not due and not entry.get('month_assigned_cents'):continue
   name=entry['source_name'] or 'Compra'
   if entry['monthly']['is_msi']:name+=' · Cuota MSI'
   items.append(name+' · '+(format_money(due)+' pendiente' if due else 'Pagado'))
  self.month_lines.setText('\n'.join(items))
  self.month_lines.setVisible(bool(items))
  self.advance.setVisible(bool(user and any(item['kind']=='MSI' and item['user_id']==user
   and item['due_date'] and item['due_date'][:7]>date.today().strftime('%Y-%m')
   for item in self.repository.upcoming_obligations())))
  self.use_credit.hide()
  if not summary or not instrument:
   self.summary.setText('Selecciona una persona y una tarjeta.')
   self.account_total.clear()
   return
  alias=instrument_row['alias'] if instrument_row else 'Tarjeta'
  state='Pendiente · '+format_money(month_total) if month_total else 'Mes pagado' if items else 'Sin cargos este mes'
  if scope_error:state='Por revisar · '+scope_error
  self.summary.setText(f'{alias} · {period:%m/%Y}\n{state}')
  credit=sum(r['credit_cents'] for r in self.repository.person_unapplied_receipts(user))
  self.use_credit.setVisible(credit>0)
  self.use_credit.setEnabled(credit>0)
  self.use_credit.setText('Usar saldo a favor · '+format_money(credit))
  earlier=sum(r['monthly']['overdue_cents'] for r in entries)
  future=sum(r['monthly']['future_cents'] for r in entries)
  info=[]
  if earlier:info.append('Meses anteriores de esta tarjeta · '+format_money(earlier))
  if future:info.append('Próximos meses de esta tarjeta · '+format_money(future))
  info.append('Pendiente de todas las tarjetas y meses · '+format_money(summary['remaining_cents']))
  self.account_total.setText('\n'.join(info))
  if scope_error:self.register.setEnabled(False)

 def settle_month(self):
  instrument=self.instrument.currentData();period=self.selected_period()
  if not instrument:
   self.error.setText('Selecciona una tarjeta de crédito activa.');return
  from uuid import uuid4
  try:
   if self.people_rows.scope != (instrument,period) or not self.balance.action([instrument]).enabled:
    return
   result=self.repository.record_bank_month_settlement(settlement_id=str(uuid4()),instrument_id=instrument,
    period=period.strftime('%Y-%m'),bank_amount_cents=0,expected_people_cents=self.balance.pending,paid_at=date.today().isoformat())
  except (ValueError,*DATABASE_ERRORS) as error:
   self.error.setText(user_error(error));return
  self.error.clear();self.changed()
  self.feedback.setText(f"Mes {period:%m/%Y} saldado. No necesitas registrar otro pago en Tarjetas.")
  self.feedback.show()

 def open_preview(self):
  if self._preview_active:return
  self.feedback.clear();self.feedback.hide()
  try:
   total=cents(self.amount.text())
   if total<=0:raise ValueError('El abono debe ser mayor que cero.')
   if not self.instrument.currentData():raise ValueError('Selecciona una tarjeta de crédito activa.')
   accounts=self._person_month_accounts(self.person.currentData())
   if not accounts:raise ValueError('No hay saldo de esta persona en la tarjeta y mes seleccionados.')
   self.error.clear();self._preview_active=True
   self.preview=ReceiptPreview(self,accounts,total,month_scoped=True)
   self.preview.exec()
  except (ValueError,RuntimeError,*DATABASE_ERRORS) as error:self.error.setText(user_error(error))
  finally:self._preview_active=False


class ReceiptPreview(QDialog):
 def __init__(self,panel,accounts,total,month_scoped=False):
  super().__init__(panel);apply_warm_surface(self,'warmReceiptPreview')
  self.panel,self.accounts,self.total=panel,accounts,total;self.identity=str(uuid4());self._saving=False;self.month_scoped=month_scoped
  self.period=panel.selected_period()
  self.setWindowTitle('Revisar abono del mes' if month_scoped else 'Revisar abono global');body=QVBoxLayout(self)
  scope=f" · {panel.instrument.currentText()} · {self.period:%m/%Y}" if month_scoped else ''
  title=QLabel(f'{panel.person.currentText()}{scope} · Abono recibido: {format_money(total)}');title.setWordWrap(True);body.addWidget(title)
  title.setMinimumHeight(title.fontMetrics().height()+6)
  note_text=(f'Fecha del abono · {panel.received_date.text()}\n'
   'Puedes editar la columna Abono. Lo que no apliques quedará a favor.'
   if month_scoped else
   'Importes en MXN. Edita Abono para ajustar el reparto. Primero se cubren importes distribuidos elegibles; el resto, saldo sin distribución autorizado. Futuros: '
   +('autorizados' if panel.future.isChecked() else 'excluidos')+'; sin fecha: '+('autorizados' if panel.undated.isChecked() else 'excluidos')
   +'; pendiente sin vencimiento distribuido: '+('autorizado' if panel.undistributed.isChecked() else 'excluido')+'.')
  note=QLabel(note_text)
  note.setWordWrap(True);body.addWidget(note)
  note.setMinimumHeight(note.fontMetrics().height()*3+6)
  self.table=QTableWidget(len(accounts),5);self.table.setHorizontalHeaderLabels(['Pedido / fecha','Pendiente antes','Se puede cubrir','Abono a aplicar','Pendiente después'])
  self.table.setAccessibleName('Distribución del abono global: edita únicamente Abono a aplicar')
  self.table.setAlternatingRowColors(True);self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
  self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.ResizeToContents)
  if month_scoped:
   self.table.setColumnHidden(2,True)
   self.table.setHorizontalHeaderLabels(['Compra','Antes','Límite','Abono','Después'])
   self.table.setAccessibleName('Abono del mes en pesos. Puedes editar la columna Abono.')
   self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
  remaining=total
  for row,account in enumerate(accounts):
   limit=account['month_cents'] if month_scoped else account['eligible_cents']
   applied=min(remaining,limit);remaining-=applied
   before=account['month_cents'] if month_scoped else account['remaining_cents']
   detail=(f"Mes {self.period:%m/%Y} · solo este destino" if month_scoped else
    f"Pendiente sin vencimiento distribuido: {format_money(account['undistributed_cents'])}")
   values=[f"{account['source_name']} · {account['alias']} · {account['modality']} · {date_label(account['source_date']) or 'Sin fecha'}\n{detail}",format_money(before).removesuffix(' MXN'),format_money(limit).removesuffix(' MXN'),f'{Decimal(applied)/100:.2f}',format_money(before-applied).removesuffix(' MXN')]
   for column,value in enumerate(values):
    item=QTableWidgetItem(value)
    if column!=3:item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if column:item.setTextAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
    self.table.setItem(row,column,item)
   self.table.item(row,0).setToolTip(values[0]+'\n'+str(account.get('order_id') or account.get('purchase_id')))
   self._show_residual_application(row,applied)
  self.table.resizeRowsToContents()
  self.table.setFixedHeight(self.table.horizontalHeader().height()+4+sum(max(70,self.table.rowHeight(i)) for i in range(min(7,len(accounts))))+self.table.horizontalScrollBar().sizeHint().height());body.addWidget(self.table)
  self.error=QLabel();self.error.setWordWrap(True);body.addWidget(self.error)
  self.credit=QLabel();self.credit.setWordWrap(True);body.addWidget(self.credit)
  self.show_credit()
  self.table.itemChanged.connect(self.update_remaining)
  actions=QHBoxLayout();cancel=QPushButton('Volver sin registrar');cancel.clicked.connect(self.reject)
  self.confirm=QPushButton('Guardar abono' if month_scoped else 'Registrar abono global');self.confirm.setObjectName('primaryAction');self.confirm.clicked.connect(self.commit)
  actions.addStretch();actions.addWidget(cancel);actions.addWidget(self.confirm);body.addLayout(actions)
  self.resize(min(820,self.screen().availableGeometry().width()-40),self.table.height()+180)

 def update_remaining(self,item):
  if item.column()!=3:return
  try:
   value=cents(item.text());account=self.accounts[item.row()]
   limit=account['month_cents'] if self.month_scoped else account['eligible_cents']
   if value>limit:raise ValueError('El abono supera el pendiente permitido para este destino.')
   before=account['month_cents'] if self.month_scoped else account['remaining_cents']
   self.table.item(item.row(),4).setText(format_money(before-value).removesuffix(' MXN'))
   self._show_residual_application(item.row(),value)
   self.error.clear()
  except ValueError as error:
   self.table.item(item.row(),4).setText('Revisar importe')
   self.error.setText(str(error))
  self.show_credit()

 def show_credit(self):
  try:
   used=sum(cents(self.table.item(i,3).text()) for i in range(len(self.accounts)))
   if self.month_scoped and used<=self.total:
    pending=sum(account['month_cents'] for account in self.accounts)-used
    self.credit.setText('Quedaría pendiente · '+format_money(pending)+
     ('     A favor · '+format_money(self.total-used) if self.total>used else ''))
    return
   self.credit.setText('Quedará a favor, sin aplicar a otras compras: '+format_money(self.total-used) if used<=self.total else 'El reparto supera el dinero recibido.')
  except ValueError:self.credit.setText('Revisa los importes del reparto.')

 def _show_residual_application(self,row,value):
  account=self.accounts[row]
  if self.month_scoped:
   self.table.item(row,0).setText(f"{account['source_name']}\n{account['modality']} · {date_label(account['source_date']) or 'Sin fecha'}")
   return
  residual=max(0,value-(account['eligible_cents']-account['undistributed_cents'])) if self.panel.undistributed.isChecked() else 0
  self.table.item(row,0).setText(f"{account['source_name']} · {account['alias']} · {account['modality']} · {date_label(account['source_date'])}\n"
   f"Pendiente sin vencimiento distribuido: {format_money(account['undistributed_cents'])}\n"
   f"De este abono a ese saldo: {format_money(residual)}")

 def commit(self):
  if self._saving:return
  self._saving=True;self.confirm.setEnabled(False)
  try:
   applications={a['receivable_id']:cents(self.table.item(i,3).text()) for i,a in enumerate(self.accounts)}
   if sum(applications.values())>self.total:raise ValueError('El reparto supera el dinero recibido.')
   installment_targets={}
   if self.month_scoped:
    for account in self.accounts:
     applied=applications[account['receivable_id']]
     limit=account['month_cents']
     if applied>limit:raise ValueError('El abono supera el pendiente de ese mes.')
     remaining=applied
     for installment,available in account['month_targets'].items():
      amount=min(remaining,available)
      if amount:
       installment_targets.setdefault(account['receivable_id'],{})[installment]=amount
       remaining-=amount
     if remaining:raise ValueError('No se pudo asignar el abono a las cuotas de ese mes.')
   self.panel.repository.record_global_receipt(payment_id=self.identity,user_id=self.panel.person.currentData(),amount_cents=self.total,
    received_at=self.panel.received_date.text().strip(),reference=self.panel.reference.text().strip() or None,
    applications=applications,expected_balances={a['receivable_id']:a['remaining_cents'] for a in self.accounts},
    expected_reconciliation={a['receivable_id']:{key:a[key] for key in ('undistributed_cents','eligible_cents')} for a in self.accounts},
    include_future=True if self.month_scoped else self.panel.future.isChecked(),
    include_undated=False if self.month_scoped else self.panel.undated.isChecked(),
    include_undistributed=False if self.month_scoped else self.panel.undistributed.isChecked(),
    installment_targets=installment_targets,keep_credit=True)
   self.panel.amount.clear();self.panel.reference.clear()
   self.panel.received_date.setText(date.today().isoformat())
   self.panel.more_fields.setChecked(False)
   self.panel.changed();self.accept()
   self.panel.feedback.setText(f'Abono guardado · {format_money(self.total)}' if self.month_scoped else 'Abono global registrado.')
   self.panel.feedback.show()
  except (ValueError,RuntimeError,*DATABASE_ERRORS) as error:self.error.setText(user_error(error))
  finally:self._saving=False;self.confirm.setEnabled(True)


def review_individual_surplus(parent,share,total,received_at,reference):
 """An order selection does not authorize automatic future MSI payments."""
 repo=parent.repository
 bucket=repo.collection_reconciliation().get(share['receivable_id'])
 if bucket is None:raise ValueError('La participación cambió; vuelve a seleccionarla antes de registrar el abono.')
 order=repo.get_order(share['order_id']) if share.get('order_id') else None
 is_msi=bucket['is_msi'] or bool(order and order['purchase_mode']=='MSI')
 # A single-payment purchase was explicitly selected. For MSI, only overdue
 # and current amounts are proposed; later installments require their own choice.
 accounts=repo.person_receipt_accounts(share['user_id'],include_future=not is_msi,
  include_undated=not is_msi,include_undistributed=not is_msi)
 account=next((a for a in accounts if a['receivable_id']==share['receivable_id']),
  dict(share,**{k:bucket[k] for k in ('alias','modality','undistributed_cents')},eligible_cents=0))
 panel=PersonReceiptPanel(repo,lambda:parent.data_changed.emit('collections'),parent)
 panel.hide()
 try:
  index=panel.person.findData(share['user_id'])
  if index<0:raise ValueError('Reactiva a la persona antes de registrar un nuevo abono con saldo a favor.')
  panel.person.setCurrentIndex(index)
  panel.future.setChecked(not is_msi);panel.undated.setChecked(not is_msi);panel.undistributed.setChecked(not is_msi)
  panel.amount.setText(f'{Decimal(total)/100:.2f}');panel.received_date.setText(received_at);panel.reference.setText(reference or '')
  preview=ReceiptPreview(panel,[account],total)
  return preview.exec()==QDialog.DialogCode.Accepted
 finally:panel.deleteLater()


class ReceiptDestinationDialog(QDialog):
 def __init__(self,panel,use_credit):
  super().__init__(panel);apply_warm_surface(self,'warmReceiptDestination')
  self.panel=panel;self.use_credit=use_credit;self.identity=str(uuid4())
  self.setWindowTitle('Usar saldo a favor' if use_credit else 'Adelantar mensualidad específica')
  body=QVBoxLayout(self);body.addWidget(QLabel(panel.person.currentText()))
  self.source=QComboBox();self.target=QComboBox();self.amount=QLineEdit();self.amount.setPlaceholderText('Importe en MXN')
  for combo in (self.source,self.target):
   combo.setMinimumContentsLength(18);combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
   combo.currentTextChanged.connect(combo.setToolTip)
  self.amount.setAccessibleName('Importe que se aplicará al destino seleccionado')
  self.target.setAccessibleName('Compra o mensualidad de destino')
  if use_credit:
   for credit in panel.repository.person_unapplied_receipts(panel.person.currentData()):
    self.source.addItem(credit['received_at']+' · Disponible '+format_money(credit['credit_cents']),credit)
   body.addWidget(QLabel('Dinero ya recibido; esta operación no registra otro ingreso.'))
   body.addWidget(self.source)
   for account in panel.repository.person_receipt_accounts(panel.person.currentData(),include_future=True,include_undated=True,include_undistributed=True):
    if not account['inconsistent']:
     self.target.addItem(account['source_name']+' · Pendiente '+format_money(account['remaining_cents']),account)
   for item in panel.repository.upcoming_obligations():
    if item['kind']=='MSI' and item['user_id']==panel.person.currentData():
     self.target.addItem('Cuota específica · '+item['description']+' · '+str(item['due_date'] or 'Sin fecha')+' · '+format_money(item['amount_cents']),item)
  else:
   body.addWidget(QLabel('Solo se cubrirá la cuota elegida. Las anteriores conservarán su pendiente.'))
   for item in panel.repository.upcoming_obligations():
    if (item['kind']=='MSI' and item['user_id']==panel.person.currentData()
        and item['due_date'] and item['due_date'][:7]>date.today().strftime('%Y-%m')):
     self.target.addItem(item['description']+' · '+item['due_date']+' · '+format_money(item['amount_cents']),item)
  body.addWidget(self.target);body.addWidget(self.amount)
  self.error=QLabel();self.error.setWordWrap(True);body.addWidget(self.error)
  self.confirm=QPushButton('Aplicar saldo a la compra' if use_credit else 'Registrar abono a esta cuota')
  self.confirm.setEnabled(self.target.count()>0 and (not use_credit or self.source.count()>0))
  if not self.target.count():self.error.setText('No hay destinos pendientes para esta operación.')
  self.confirm.clicked.connect(self.commit);body.addWidget(self.confirm)
  cancel=QPushButton('Volver sin registrar');cancel.clicked.connect(self.reject);body.addWidget(cancel)
  self.resize(620,280)

 def commit(self):
  self.confirm.setEnabled(False)
  try:
   total=cents(self.amount.text());target=self.target.currentData()
   if not target or total<=0:raise ValueError('Elige un destino e introduce un importe positivo.')
   repo=self.panel.repository
   if self.use_credit:
    credit=self.source.currentData()
    repo.use_person_credit(payment_id=credit['id'],receivable_id=target['receivable_id'],
     amount_cents=total,expected_credit_cents=credit['credit_cents'],installment_id=target.get('installment_id'))
   else:
    if total>target['amount_cents']:raise ValueError('El importe supera el pendiente de la cuota elegida.')
    identity=target['receivable_id']
    account=next(a for a in repo.person_receipt_accounts(self.panel.person.currentData(),include_future=True) if a['receivable_id']==identity)
    repo.record_global_receipt(payment_id=self.identity,user_id=self.panel.person.currentData(),amount_cents=total,
     received_at=self.panel.received_date.text().strip(),reference=self.panel.reference.text().strip() or None,
     applications={identity:total},expected_balances={identity:account['remaining_cents']},include_future=True,
     installment_targets={identity:{target['installment_id']:total}})
   self.panel.changed();self.panel.refresh_summary();self.accept()
  except (ValueError,RuntimeError,StopIteration,*DATABASE_ERRORS) as error:self.error.setText(user_error(error))
  finally:self.confirm.setEnabled(True)
