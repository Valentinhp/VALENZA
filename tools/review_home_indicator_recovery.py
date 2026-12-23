import sys,json,hashlib
from pathlib import Path
root=Path(__file__).resolve().parents[1]
source=Path(sys.argv[1]);tag=sys.argv[2]
sys.path.insert(0,str(source/'src'))
from valenza.persistence.database import LocalDatabase
from valenza.persistence.repository import FinanceRepository
from valenza.gui.app import MainWindow,create_application
from valenza.gui.bank_payment_summary import bank_payment_summary
from valenza.gui.personal_payment import personal_payment
from valenza.gui.family_month_account import account_entries
from valenza.gui.home_people_month import people_month_breakdown
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QLabel
from datetime import date
out=root/'artifacts/home-indicator-recovery';out.mkdir(parents=True,exist_ok=True)
path=root/'.home-reorganization/review-synthetic.db';new=not path.exists()
db=LocalDatabase.open(path,'synthetic-home-only');db.migrate();repo=FinanceRepository(db)
if new:
    repo.add_person('owner','Yo',is_owner=True);repo.add_person('ana','Ana Maria con apellidos completos');repo.add_person('luis','Luis')
    repo.add_institution('bank','Banco de prueba')
    for key,name in [('card','Tarjeta principal'),('second','Tarjeta adicional')]:
        repo.add_instrument(key,'bank',name,'CREDIT_CARD')
        repo.save_instrument_calendar(calendar_id='calendar-'+key,instrument_id=key,effective_from='2026-01-01',closing_day=15,due_day=25)
    for identity,card,gross,discount,mode,dates in [('normal','card',20000,2000,'CASH',None),('msi','card',30000,3000,'MSI',('2026-09-25','2026-10-25','2026-11-25')),('unknown','card',9000,0,'MSI',(None,)),('other','second',12000,1000,'MSI',('2026-10-25','2026-11-25','2026-12-25'))]:
        repo.create_order(order_id=identity,ordered_at='2026-09-01',merchant='Compra '+identity,instrument_id=card,
            original_cents=gross,discount_cents=discount,charged_cents=gross-discount,
            allocations=({'user_id':'owner','amount_cents':gross//2},{'user_id':'ana','amount_cents':gross-gross//2}),
            purchase_mode=mode,financing_specs=dates)
    repo.record_receipt(payment_id='family',receivable_id='order:msi:ana',amount_cents=1000,received_at='2026-10-01')
    repo.record_institution_payment(payment_id='bank',instrument_id='card',amount_cents=2000,paid_at='2026-10-01')
    repo.apply_institution_payment_to_installment(payment_id='bank',installment_id='plan:msi-2',amount_cents=2000)
def fingerprint():
    tables=[r[0] for r in db.connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
    return hashlib.sha256(json.dumps({t:[tuple(r) for r in db.connection.execute('SELECT * FROM "'+t+'" ORDER BY rowid')] for t in tables},sort_keys=True,default=str).encode()).hexdigest()
before=fingerprint();app=create_application([]);w=MainWindow(database=db,test_mode=True)
w.dashboard_period_picker.setDate(QDate(2026,10,1));w.dashboard_privacy.setChecked(True)
states=[]
for month in [9,10,11]:
    w.dashboard_period_picker.setDate(QDate(2026,month,1))
    for card in [None,'card','second']:
        w.dashboard_card_picker.setCurrentIndex(w.dashboard_card_picker.findData(card));app.processEvents()
        when=date(2026,month,1)
        states.append(dict(month=month,card=card,bank=bank_payment_summary(repo,when,card),personal=personal_payment(repo,when,card),family=account_entries(repo,when,card),chart=people_month_breakdown(repo,when,card),people=[[w.dashboard_people.item(r,c).text() for c in range(6)] for r in range(w.dashboard_people.rowCount())]))
w.dashboard_period_picker.setDate(QDate(2026,10,1));w.dashboard_card_picker.setCurrentIndex(w.dashboard_card_picker.findData('card'))
for width,height in [(680,600),(1366,768),(1920,1080)]:
    w.resize(width,height);w.show()
    for _ in range(5):app.processEvents()
    w.dashboard_scroll.verticalScrollBar().setValue(0);app.processEvents()
    assert w.dashboard_scroll.widget().width()<=w.dashboard_scroll.viewport().width()
    w.grab().save(str(out/f'{tag}-{width}x{height}.png'))
    w.dashboard_scroll.widget().grab().save(str(out/f'{tag}-{width}x{height}-full.png'))
    states.append(dict(size=[width,height],content_height=w.dashboard_scroll.widget().height(),scroll_max=w.dashboard_scroll.verticalScrollBar().maximum()))
    if hasattr(w,'dashboard_distribution_toggle'):
        for control in (w.dashboard_distribution_toggle,w.dashboard_complete_toggle,w.dashboard_calendar_toggle,w.dashboard_summary_toggle):control.setChecked(True)
        for _ in range(5):app.processEvents()
        assert w.dashboard_scroll.widget().width()<=w.dashboard_scroll.viewport().width()
        w.dashboard_scroll.verticalScrollBar().setValue(w.dashboard_scroll.verticalScrollBar().maximum());app.processEvents()
        w.grab().save(str(out/f'{tag}-{width}x{height}-details.png'))
        for control in (w.dashboard_distribution_toggle,w.dashboard_complete_toggle,w.dashboard_calendar_toggle,w.dashboard_summary_toggle):control.setChecked(False)

assert fingerprint()==before,'La UI modifico datos financieros'
(out/f'{tag}-validation.json').write_text(json.dumps(dict(fingerprint=before,states=states),indent=2,ensure_ascii=False,default=str),encoding='utf-8')
w.database=None;w.close();app.processEvents();db.close()
