"""Shared visual components and layout adjustments for Inicio."""
from PySide6.QtCore import Qt, QEvent, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QLinearGradient, QPixmap
from PySide6.QtWidgets import QWidget, QLabel, QFrame, QHBoxLayout, QProgressBar, QSizePolicy
from valenza.gui.warm_finance import line_icon


class Contours(QWidget):
    """A clipped line pattern behind the primary balance."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        parent.installEventFilter(self)
        self.lower()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(obj.rect())
        return False

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h = self.width(),self.height()
        clip=QPainterPath()
        clip.addRoundedRect(QRectF(1,1,w-2,h-2),16,16)
        p.setClipPath(clip)
        fade=QLinearGradient(0,0,w,0)
        fade.setColorAt(0,QColor(251,207,154,0))
        fade.setColorAt(.56,QColor(251,207,154,18))
        fade.setColorAt(1,QColor(251,207,154,110))
        p.setPen(QPen(fade,1.0))
        for i in range(19):
            path=QPainterPath()
            path.moveTo(w*.18,h+10+i*5)
            path.cubicTo(w*.76,h*.6+i*4,w*.7,h*.98-i*4,w+10,12+i*5)
            p.drawPath(path)
        p.end()


def small_card():
    pix=QPixmap(88,60)
    pix.fill(Qt.GlobalColor.transparent)
    p=QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    gradient=QLinearGradient(0,0,88,60)
    gradient.setColorAt(0,QColor('#a65e3e'))
    gradient.setColorAt(1,QColor('#804728'))
    p.setBrush(gradient)
    p.drawRoundedRect(QRectF(0,0,88,60),10,10)
    p.setBrush(QColor('#efc18e'))
    p.drawRoundedRect(QRectF(12,14,18,13),3,3)
    for x in (12,21,30,39):
        p.drawEllipse(x,43,4,4)
    p.setBrush(QColor('#ce7351'))
    p.drawEllipse(55,34,16,16)
    p.setBrush(QColor(246,196,137,220))
    p.drawEllipse(65,34,16,16)
    p.end()
    pix.setDevicePixelRatio(2)
    return pix


def icon_badge(kind, ink, background):
    icon=QLabel()
    icon.setFixedSize(30,30)
    icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
    icon.setPixmap(line_icon(kind,ink).pixmap(19,19))
    icon.setStyleSheet(f'background:{background};border-radius:9px;')
    return icon


def style_home(w, content):
    content.setStyleSheet("""
    QWidget#organizedHome QLabel#pageTitle {font-family:"Georgia"; font-size:31px; color:#26343c;}
    QWidget#organizedHome QLabel#sectionTitle {font-size:17px;font-weight:600;color:#292724;}
    QWidget#organizedHome QLabel#secondaryText {color:#706f66;font-size:12px;}
    QWidget#organizedHome QFrame#summaryCard {background:#fffcf7; border:1px solid #e7dfd5; border-radius:15px; padding:3px;}
    QWidget#organizedHome QFrame#monthCommitments {
        background:qlineargradient(x1:0,y1:0,x2:1,y2:1, stop:0 #a85032,stop:1 #d68b5b);
        border:none; border-radius:16px;padding:3px;
    }
    QWidget#organizedHome QFrame#monthCommitments QLabel {color:#fffaf4;}
    QWidget#organizedHome QFrame#monthCommitments QLabel#secondaryText {color:#fff3e6;}
    QWidget#organizedHome QLabel#summaryAmount {color:#26343c; font-size:21px; font-weight:600;}
    QWidget#organizedHome QComboBox, QWidget#organizedHome QDateEdit {
        background:#fffcf7; color:#292724; border:1px solid #ddcfc0; border-radius:8px; padding:4px 8px;
    }
    QWidget#organizedHome QPushButton, QWidget#organizedHome QToolButton {
        color:#804728; border:1px solid #ead8c8; background:#f3e6d8; border-radius:8px;
        padding:5px 10px; min-height:21px; font-size:13px; font-weight:500;
    }
    QWidget#organizedHome QPushButton:hover, QWidget#organizedHome QToolButton:hover {background:#eed8c5;border-color:#b99b80;}
    QWidget#organizedHome QPushButton:checked {background:#e8c4aa; color:#804728;}
    QWidget#organizedHome QPushButton#primaryAction {background:#a65e3e;color:white;border:1px solid #a65e3e;font-weight:600;}
    QWidget#organizedHome QPushButton#primaryAction:hover {background:#914e33;}
    QWidget#organizedHome QPushButton:disabled {background:#eeeae4; border-color:#ddcfc0;color:#78736b;}
    QWidget#organizedHome QPushButton#homeLink {color:#963f26;background:transparent;border:none;padding:3px 2px;min-height:17px;}
    QWidget#organizedHome QPushButton#homeLink:hover {color:#642d20;text-decoration:underline;}
    QWidget#organizedHome QPushButton:focus, QWidget#organizedHome QToolButton:focus,
    QWidget#organizedHome QDateEdit:focus, QWidget#organizedHome QComboBox:focus {border:2px solid #b7613f;}
    QWidget#organizedHome QWidget#homeFamily {background:#fffcf7;border:1px solid #e7dfd5;border-radius:15px;}
    QWidget#organizedHome QLabel#familyPersonName {font-weight:600;color:#292724;}
    QWidget#organizedHome QLabel#familyMonthAmount {font-weight:600;color:#26343c;}
    """)
    w.dashboard_person_section.setObjectName('homeFamily')
    w.dashboard_person_section.setAttribute(Qt.WidgetAttribute.WA_StyledBackground,True)
    w.dashboard_person_section.layout().setContentsMargins(16,14,16,14)
    w.dashboard_person_header.itemAtPosition(0,0).widget().setText('Cuentas familiares')
    w.dashboard_distribution_toggle.setObjectName('homeLink')
    w.more_indicators.setObjectName('homeLink')
    w.dashboard_period_picker.parentWidget().findChild(QLabel,'secondaryText').hide()
    w.dashboard_period_picker.parentWidget().layout().itemAt(1).layout().setSpacing(4)
    w.dashboard_privacy.setMinimumHeight(32)
    w.dashboard_navigation_menu.setMinimumWidth(88)
    w.dashboard_period_picker.setMinimumHeight(32)
    w.dashboard_period_picker.setToolTip('Mes de corte · Las compras posteriores al corte pasan al siguiente mes. La fecha límite indica hasta cuándo puedes pagar.')
    w.dashboard_heading.layout().setSpacing(16)
    w.dashboard_tables_grid.setSpacing(16)
    w.dashboard_indicator_grid.setSpacing(12)
    w.dashboard_debt.contours=Contours(w.dashboard_debt)

def page_banner(title, kind):
    frame = QFrame()
    frame.setObjectName('pageBanner')
    frame.setStyleSheet("""
        QFrame#pageBanner {
            background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #a85032,stop:1 #d68b5b);
            border-radius:16px;
        }
        QFrame#pageBanner QLabel#pageTitle {color:#fffaf4; font-size:27px; font-family:Georgia;}
    """)
    frame.contours = Contours(frame)
    row = QHBoxLayout(frame)
    row.setContentsMargins(16, 10, 16, 10)
    row.setSpacing(12)
    row.addWidget(icon_badge(kind, '#f8d1a4', '#804728'))
    title.setWordWrap(True)
    row.addWidget(title, 1)
    frame.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
    return frame


def person_initial(name, index):
    initial = QLabel(name.strip()[:1].upper())
    initial.setFixedSize(30, 30)
    initial.setAlignment(Qt.AlignmentFlag.AlignCenter)
    palette = [('#804728','#f0d8c6'),('#914422','#f9e6da'),('#535b5d','#efe7dc'),('#786128','#f6edcf')]
    ink, bg = palette[index % len(palette)]
    initial.setStyleSheet(f'background:{bg};color:{ink};border-radius:15px;font-weight:600;')
    return initial


def card_heading(body, alias, balance):
    heading=body.takeAt(0).widget()
    heading.setTextFormat(Qt.TextFormat.PlainText)
    heading.setMinimumWidth(0)
    heading.setWordWrap(True)
    header=QHBoxLayout()
    icon=QLabel()
    icon.setPixmap(small_card())
    header.addWidget(icon)
    header.addSpacing(4)
    header.addWidget(heading,1)
    percent=balance.paid*100//balance.assigned if balance.assigned else 0
    state=('Por revisar' if balance.review else 'Sin cargos' if not balance.assigned else
           'Pagado' if not balance.pending else f'{percent}% pagado')
    badge=QLabel(state)
    palette=('#48705a','#e0efe4') if balance.paid and not balance.review else ('#974524','#f9eadf')
    badge.setStyleSheet(f'color:{palette[0]};background:{palette[1]};border-radius:10px;padding:4px 9px;font-size:12px;font-weight:600;')
    header.addWidget(badge)
    body.addLayout(header)
    progress=QProgressBar()
    progress.setAccessibleName('Porcentaje pagado de '+alias)
    progress.setRange(0,100)
    progress.setValue(percent)
    progress.setTextVisible(False)
    progress.setFixedHeight(6)
    progress.setStyleSheet('QProgressBar{min-height:6px;max-height:6px;border:0;background:#efe7dc;border-radius:3px;padding:0;} QProgressBar::chunk{background:#b86642;border-radius:3px;}')
    if balance.assigned:
        body.addWidget(progress)
    else:
        progress.deleteLater()
