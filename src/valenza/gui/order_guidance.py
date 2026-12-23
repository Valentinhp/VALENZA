"""Shared next-step controls for the two order editors."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QLineEdit


class OrderHint(QWidget):
    def __init__(self, scroll):
        super().__init__()
        self.scroll = scroll
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 2, 0, 2)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.go = QPushButton('Ir al campo')
        self.go.setAutoDefault(False)
        self.go.clicked.connect(self.navigate)
        row.addWidget(self.label, 1)
        row.addWidget(self.go)
        self.set_hint('')

    def set_hint(self, text, target=None, cell=None, reveal=None):
        self.label.setText(text)
        self.target, self.cell, self.reveal = target, cell, reveal
        self.go.setVisible(target is not None)
        self.go.setAccessibleName('Ir al campo. ' + text)
        self.label.setStyleSheet('font-weight:600;color:' + ('#87472f' if target is not None else '#48705a'))

    def navigate(self):
        widget = self.target
        if widget is None:
            return
        if self.reveal is not None:
            self.reveal.setChecked(True)
            self.scroll.widget().layout().activate()
        self.scroll.ensureWidgetVisible(widget)
        widget.setFocus()
        if self.cell is not None:
            row, col = self.cell
            widget.setCurrentCell(row, col)
            item = widget.item(row, col)
            if item is not None:
                widget.scrollToItem(item)
                widget.editItem(item)
            else:
                control = widget.cellWidget(row, col)
                if control:
                    if control.divide.isChecked():
                        fields = control._participants()
                        field = fields[0] if fields else control.add_person
                        field.setFocus()
                        if isinstance(field, QLineEdit):
                            field.selectAll()
                    else:
                        control.person.setFocus()
        elif isinstance(widget, QLineEdit):
            widget.selectAll()


def split_issue(total, shares):
    diff = total - sum(shares.values())
    if diff:
        action = 'Faltan' if diff > 0 else 'Sobran'
        return f'{action} ${abs(diff)//100:,}.{abs(diff)%100:02d} en el reparto.'
    return ''
