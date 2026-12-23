from threading import Event
from time import sleep

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget, QProgressDialog, QDialog, QPushButton
from valenza.gui.app import create_application
from valenza.gui import receipt_reader


@pytest.mark.parametrize('error', [False, True])
def test_reader_hidden_before_next_modal(error):
    app = create_application([])
    parent = QWidget()
    parent.show()
    seen = []
    def read(path, report):
        report(1, 2)
        sleep(.55)
        if error:
            raise ValueError('ilegible')
        return {'ok': True}
    QTimer.singleShot(450, lambda: seen.append(parent.findChild(QProgressDialog).isVisible()))
    if error:
        with pytest.raises(ValueError, match='ilegible'):
            receipt_reader.read_with_progress(parent, None, read)
    else:
        assert receipt_reader.read_with_progress(parent, None, read)['ok']
    assert seen == [True]
    assert not parent.findChild(QProgressDialog).isVisible()
    assert not parent._reading_pdf
    preview = QDialog(parent)
    QTimer.singleShot(450, lambda: seen.append(any(p.isVisible() for p in parent.findChildren(QProgressDialog))))
    QTimer.singleShot(500, preview.accept)
    preview.exec()
    assert seen[-1] is False
    parent.close()


@pytest.mark.parametrize('cancel', [True, False])
def test_stalled_read_releases_ui(monkeypatch, cancel):
    app = create_application([])
    parent = QWidget()
    release = Event()
    monkeypatch.setattr(receipt_reader, '_IDLE_MS', 900 if cancel else 150)
    def read(path, report):
        release.wait(3)
        return 'late'
    try:
        if cancel:
            QTimer.singleShot(480, lambda: parent.findChild(QProgressDialog).findChild(QPushButton).click())
            assert receipt_reader.read_with_progress(parent, None, read) is None
        else:
            with pytest.raises(RuntimeError, match='sin avanzar'):
                receipt_reader.read_with_progress(parent, None, read)
        assert not parent._reading_pdf
        assert not parent.findChild(QProgressDialog).isVisible()
    finally:
        release.set()
    assert receipt_reader.read_with_progress(parent, None, lambda *_: 'ok') == 'ok'
    parent.close()
