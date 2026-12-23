from datetime import date
import pytest
from PySide6.QtWidgets import QDialog
from test_product_refunds import repository
from valenza.gui.app import MainWindow,create_application
from valenza.gui.person_receipts import ReceiptPreview


@pytest.mark.parametrize('mode,dates,total,expected_applied,expected_credit',[
 ('MSI',('2026-10-10','2026-11-10','2026-12-10'),50000,40000,10000),
 ('MSI',('2030-10-10','2030-11-10','2030-12-10'),50000,0,50000),
 ('CASH',None,125000,120000,5000),
])
def test_individual_receipt_surplus_never_silently_pays_future_msi(repository,monkeypatch,tmp_path,mode,dates,total,expected_applied,expected_credit):
 repo=repository
 repo.create_order(order_id='order',ordered_at='2026-09-01',merchant='Compra sintética',instrument_id='card',
  original_cents=120000,charged_cents=120000,discount_cents=0,
  allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':120000}),
  purchase_mode=mode,financing_specs=dates)
 app=create_application([]);window=MainWindow(database=repo.database,test_mode=True)
 window.person_receipt_panel.amount.setText('25.00')
 window.person_receipt_panel.reference.setText('Borrador global conservado')
 window.collection_filter.setCurrentIndex(window.collection_filter.findData('FAMILY'))
 window.collection_items.selectRow(0);window.collection_amount.setText(f'{total/100:.2f}')
 window.collection_received_date.setText('2026-10-23')
 before=repo.list_card_summaries()
 def confirm(dialog):
  assert isinstance(dialog,ReceiptPreview)
  assert dialog.total==total
  assert sum(int(round(float(dialog.table.item(i,3).text())*100)) for i in range(dialog.table.rowCount()))==expected_applied
  dialog.commit()
  assert not dialog.error.text()
  return dialog.result()
 monkeypatch.setattr(QDialog,'exec',confirm)
 window._record_collection()
 assert repo.count('user_payment')==1
 credit=repo.person_unapplied_receipts('mama')[0]
 assert credit['credit_cents']==expected_credit
 assert repo.list_card_summaries()==before
 assert window.person_receipt_panel.amount.text()=='25.00'
 assert window.person_receipt_panel.reference.text()=='Borrador global conservado'
 assert repo.family_statement('mama')['paid_cents']==expected_applied
 assert next(p for p in repo.people_debt_summary() if p['id']=='mama')['cash_credit_cents']==expected_credit
 statement=repo.family_statement('mama')
 from valenza.gui.pdf_statement import build_statement
 from valenza.gui.family_pdf import final_concepts
 model=build_statement(statement,repo,date(2026,10,23),final_concepts)
 assert model['receipts'][0]['amount_cents']==total
 assert model['receipts'][0]['credit_cents']==expected_credit
 from valenza.gui.app import write_family_pdf
 import pymupdf
 from valenza.gui.warm_finance import format_money
 path=tmp_path/'receipt-surplus.pdf'
 write_family_pdf(statement,path,repository=repo,issued_at='2026-10-23')
 with pymupdf.open(path) as pdf:
  text=''.join(p.get_text() for p in pdf)
  assert 'Saldo a favor disponible' in text
  assert format_money(total) in text and format_money(expected_credit) in text
 window.dashboard_person_toggle.setChecked(True)
 assert str(expected_credit//100) in window.dashboard_person_details.sections['mama'].cash_credit.text()
 if mode=='MSI' and dates[0].startswith('2026'):
  row=repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:order:mama']
  assert row['current_cents']==0 and row['future_cents']==80000
 window.database=None;window.close();app.processEvents()


def test_correcting_individual_receipt_keeps_surplus_instead_of_advancing_msi(repository):
 repo=repository
 repo.create_order(order_id='order',ordered_at='2026-09-01',merchant='Compra sintética',instrument_id='card',
  original_cents=120000,charged_cents=120000,discount_cents=0,
  allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':120000}),
  purchase_mode='MSI',financing_specs=('2026-10-10','2026-11-10','2026-12-10'))
 repo.record_receipt(payment_id='ordinary',receivable_id='order:order:mama',amount_cents=40000,received_at='2026-10-23')
 repo.update_user_payment('ordinary',amount_cents=50000,received_at='2026-10-23',keep_surplus=True)
 assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==10000
 assert repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:order:mama']['future_cents']==80000
 repo.update_user_payment('ordinary',amount_cents=50000,received_at='2026-10-22',keep_surplus=True)
 assert repo.person_unapplied_receipts('mama')[0]['credit_cents']==10000
 repo.update_user_payment('ordinary',amount_cents=35000,received_at='2026-10-23',keep_surplus=True)
 assert repo.person_unapplied_receipts('mama')==[]
 assert repo.family_statement('mama')['paid_cents']==35000
 assert repo.count('user_payment')==1


def test_canceling_individual_surplus_preview_preserves_input_and_data(repository,monkeypatch):
 repo=repository
 repo.create_order(order_id='order',ordered_at='2026-09-01',merchant='Compra sintética',instrument_id='card',
  original_cents=120000,charged_cents=120000,discount_cents=0,
  allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mama','amount_cents':120000}),
  purchase_mode='MSI',financing_specs=('2030-10-10','2030-11-10','2030-12-10'))
 app=create_application([]);window=MainWindow(database=repo.database,test_mode=True)
 window.collection_filter.setCurrentIndex(window.collection_filter.findData('FAMILY'))
 window.collection_items.selectRow(0);window.collection_amount.setText('500.00')
 monkeypatch.setattr(QDialog,'exec',lambda _:QDialog.DialogCode.Rejected)
 window._record_collection()
 assert repo.count('user_payment')==0 and window.collection_amount.text()=='500.00'
 window.database=None;window.close();app.processEvents()
