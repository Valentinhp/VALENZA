"""Render all seven pages using an isolated synthetic encrypted database."""
from pathlib import Path
from datetime import datetime
import os,sys,tempfile

ROOT=Path(__file__).resolve().parents[1]
os.chdir(ROOT)
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen:configfile=tools/preview_screen.json')
sys.path.insert(0,str(ROOT/'src'))
from valenza.gui.app import MainWindow,create_application
from valenza.persistence.database import LocalDatabase
from valenza.persistence.repository import FinanceRepository
from PySide6.QtCore import QDate
from PySide6.QtGui import QFont,QFontDatabase

out=ROOT/'output/recorrido-simple';out.mkdir(parents=True,exist_ok=True)
app=create_application([])
for name in ('segoeui.ttf','seguisb.ttf','georgia.ttf'):QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+name)
app.setFont(QFont('Segoe UI',10))
db=LocalDatabase.open(Path(tempfile.mkdtemp(prefix='synthetic-',dir=out))/'preview.db','synthetic-preview')
db.migrate();repo=FinanceRepository(db)
repo.add_person('owner','Yo',is_owner=True);repo.add_person('ana','Ana');repo.add_person('luis','Luis')
repo.add_institution('bank','Nu');repo.add_instrument('card','bank','Nu · Principal','CREDIT_CARD')
repo.save_instrument_calendar(calendar_id='calendar',instrument_id='card',effective_from='2026-01-01',closing_day=20,due_day=10)
for key,name,gross,discount,owner,family,user,dates in [
 ('desk','Escritorio',120000,12000,0,120000,'ana',('2026-09-10','2026-10-10','2026-11-10')),
 ('home','Compra para casa',100000,10000,60000,40000,'luis',None),
 ('next','Nueva compra a MSI',60000,6000,0,60000,'luis',('2026-11-10','2026-12-10','2027-01-10'))]:
 repo.create_order(order_id=key,ordered_at='2026-09-10' if key!='next' else '2026-10-21',merchant=name,instrument_id='card',
  original_cents=gross,charged_cents=gross-discount,discount_cents=discount,
  allocations=({'user_id':'owner','amount_cents':owner},{'user_id':user,'amount_cents':family}),
  **(dict(purchase_mode='MSI',financing_specs=dates) if dates else {}))
repo.record_receipt(payment_id='ana-partial',receivable_id='order:desk:ana',amount_cents=10000,received_at='2026-10-15')
repo.record_global_receipt(payment_id='ana-credit',user_id='ana',amount_cents=50000,
 received_at='2026-10-23',applications={'order:desk:ana':40000},
 expected_balances={'order:desk:ana':110000},keep_credit=True)
repo.record_bank_balance('card',126000,datetime.now().astimezone().isoformat(),balance_type='NO_INTEREST',period='2026-10')
repo.save_subscription(subscription_id='sub',name='Cine en casa',amount_cents=19900,
 instrument_id='card',next_due='2027-01-10',
 allocations=[dict(user_id='owner',amount_cents=9900),dict(user_id='ana',amount_cents=10000)])
window=MainWindow(database=db,test_mode=True)
window.dashboard_period_picker.setDate(QDate(2026,10,1));window.show()

from PySide6.QtWidgets import QScrollArea
repo.record_receipt(payment_id='partial-next',receivable_id='order:next:luis',amount_cents=15000,received_at='2026-10-28')
window._refresh_dashboard()
for width,height in [(1366,860),(1100,740),(800,600)]:
 window.resize(width,height)
 for index,page in enumerate(window.PAGES):
  window.navigation.setCurrentRow(index)
  for _ in range(3):app.processEvents()
  current=window.pages.currentWidget()
  scrolls=([current] if isinstance(current,QScrollArea) else []) + current.findChildren(QScrollArea)
  print(page,width,[(w.horizontalScrollBar().maximum(),w.verticalScrollBar().maximum()) for w in scrolls if w.isVisible()])
  window.grab().save(str(out/f'{index}-{width}.png'))
  if page == 'Suscripciones':
   window.subscription_table.selectRow(0)
   for _ in range(3):app.processEvents()
   print('Tabla', width, window.subscription_table.horizontalScrollBar().maximum())
   window.grab().save(str(out/f'detalle-{width}.png'))
   window.subscription_table.clearSelection()
window._open_manual_expense()
for _ in range(3):app.processEvents()
window.manual_dialog.grab().save(str(out/'gasto-760.png'))
window.manual_dialog.close()
window.database=None
window.close()
db.close()
