"""Compare unchanged financial results and render Home with synthetic data only."""
from pathlib import Path
from datetime import date
import sys, json, hashlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))
from PySide6.QtCore import QDate, QTimer
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QLabel, QPushButton, QDialog, QTextBrowser
from valenza.gui.app import MainWindow, create_application
from valenza.persistence.database import LocalDatabase
from valenza.persistence.repository import FinanceRepository
from valenza.gui.bank_payment_summary import bank_payment_summary
from test_home_polish import seed

out = Path(sys.argv[1]).resolve(); out.mkdir(parents=True, exist_ok=True)
app = create_application([])
for name in ('segoeui.ttf','seguisb.ttf','georgia.ttf'):
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/' + name)
app.setFont(QFont('Segoe UI', 10))
db = LocalDatabase.open(out / 'synthetic.db', 'home-restore-synthetic'); db.migrate()
repo = FinanceRepository(db)
for key, name in [('owner','Yo'),('ana','Ana'),('luis','Luis'),('sofia','Sofía')]:
    repo.add_person(key, name, is_owner=key=='owner')
repo.add_institution('bank','Banco sintético')
for key, name in [('card1','Tarjeta principal'),('card2','Tarjeta familiar'),('card3','Reserva')]:
    repo.add_instrument(key,'bank',name,'CREDIT_CARD')
seed(repo)
when = date.today().replace(day=1)
def snapshot():
    return dict(summary=repo.dashboard_summary(), people=repo.people_debt_summary(),
                bank=bank_payment_summary(repo,when),
                collections=repo.collection_monthly_summaries(as_of=when))
before=snapshot(); changes=db.connection.total_changes
window=MainWindow(database=db,test_mode=True)
window.dashboard_period_picker.setDate(QDate(when.year,when.month,1)); window.show()
if hasattr(window.dashboard_bank_payments, 'picker'):
    picker=window.dashboard_bank_payments.picker
    picker.setCurrentIndex(picker.findData('card1'))
for width,height in [(680,600),(1366,768),(1920,1080)]:
    window.resize(width,height)
    for _ in range(5): app.processEvents()
    assert window.size().width()==width and window.size().height()==height
    assert not window.dashboard_scroll.horizontalScrollBar().isVisible()
    assert window.dashboard_scroll.widget().width() <= window.dashboard_scroll.viewport().width()
    window.dashboard_scroll.verticalScrollBar().setValue(0); app.processEvents()
    window.grab().save(str(out/f'inicio-{width}x{height}.png'))
    window.dashboard_scroll.widget().grab().save(str(out/f'completo-{width}x{height}.png'))
    window.dashboard_scroll.verticalScrollBar().setValue(window.dashboard_scroll.verticalScrollBar().maximum());app.processEvents()
    window.grab().save(str(out/f'inferior-{width}x{height}.png'))
for page in ('Pedidos','Cobros','Tarjetas'):
    button=next(b for b in window.dashboard_header_actions.findChildren(QPushButton) if b.text()==page)
    button.click(); assert window.pages.currentIndex()==window.PAGES.index(page)
    window._show_page(0)
window.dashboard_period_picker.setDate(QDate(when.year,when.month,1).addMonths(1));app.processEvents()
window.dashboard_period_picker.setDate(QDate(when.year,when.month,1));app.processEvents()
for i in range(window.dashboard_card_picker.count()):
    window.dashboard_card_picker.setCurrentIndex(i); app.processEvents()
view=window.dashboard_bank_payments
if hasattr(view,'picker'):
    for i in range(view.picker.count()): view.picker.setCurrentIndex(i);app.processEvents()
    details=next(b for b in view.findChildren(QPushButton) if b.text()=='Ver desglose' and b.isVisible())
    details.click();app.processEvents()
    assert any(b.text()=='Asignar pagos / origen del dinero' and b.isVisible() for b in view.findChildren(QPushButton))
    details.click()
    def close_dialog():
        dialog=app.activeModalWidget()
        assert dialog is not None
        browser=dialog.findChild(QTextBrowser)
        assert browser and 'Este mes' in browser.toPlainText()
        dialog.accept()
    QTimer.singleShot(0,close_dialog)
    view.show_details(view.data['rows'][0])
    window.dashboard_people_rows.select(0);app.processEvents()
    assert window.dashboard_person_details.isVisible()
    window.dashboard_person_toggle.setChecked(False)
window.dashboard_summary_toggle.click(); app.processEvents()
assert window.dashboard_summary_details.isVisible()
window.dashboard_summary_toggle.click()
window.dashboard_calendar_toggle.click();app.processEvents();window.dashboard_calendar_toggle.click()
window.dashboard_complete_toggle.setChecked(True);app.processEvents()
assert not window.dashboard_bar_chart.grab().isNull()
assert not window.dashboard_donut_chart.grab().isNull()
after=snapshot(); assert before==after; assert changes==db.connection.total_changes
payload=json.dumps(before,sort_keys=True,default=str,ensure_ascii=False,indent=2)
(out/'financial-snapshot.json').write_text(payload,encoding='utf-8')
(out/'checks.json').write_text(json.dumps(dict(period=when.isoformat(),unchanged=True,
    changes_during_ui=db.connection.total_changes-changes,sha256=hashlib.sha256(payload.encode()).hexdigest(),
    sizes=['680x600','1366x768','1920x1080'],actions='navigation, month, card filters, breakdowns, calendar, charts'),indent=2),encoding='utf-8')
window.database=None;window.close();app.processEvents();db.close()
print(out)
