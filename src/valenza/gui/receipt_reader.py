"""Read one local document without blocking the Qt event loop."""
from concurrent.futures import ThreadPoolExecutor
from queue import SimpleQueue
from threading import Event

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QProgressDialog


_READS = ThreadPoolExecutor(max_workers=1, thread_name_prefix='receipt')
_IDLE_MS = 90000


def read_with_progress(parent, path, reader):
    # Serialise PyMuPDF jobs, including a cancelled read finishing its current page.
    if getattr(parent, '_reading_pdf', False):
        return None
    parent._reading_pdf = True
    progress = QProgressDialog('Leyendo comprobante…', 'Cancelar', 0, 0, parent)
    progress.setWindowTitle('Importar PDF')
    progress.setWindowModality(Qt.WindowModality.ApplicationModal)
    progress.setMinimumDuration(350)
    progress.setAutoClose(False)
    progress.setAutoReset(False)
    messages = SimpleQueue()
    cancelled = Event()
    loop = QEventLoop()
    timer = QTimer()
    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(loop.quit)

    def report(page, total):
        if cancelled.is_set():
            raise InterruptedError()
        messages.put((page, total))

    def cancel():
        cancelled.set()
        loop.quit()

    def read():
        if not cancelled.is_set():
            return reader(path, report)

    def poll():
        if future.done():
            loop.quit()
        elif not cancelled.is_set():
            while not messages.empty():
                page, total = messages.get()
                watchdog.start(_IDLE_MS)
                progress.setLabelText(f'Leyendo página {page} de {total}…')
                progress.setRange(0, total)
                progress.setValue(page - 1)

    progress.canceled.connect(cancel)
    timer.timeout.connect(poll)
    future = None
    try:
        future = _READS.submit(read)
        timer.start(50)
        watchdog.start(_IDLE_MS)
        progress.setValue(0)
        loop.exec()
        if cancelled.is_set():
            return None
        if not future.done():
            raise RuntimeError('La lectura tardó demasiado sin avanzar. Prueba con un PDF más pequeño o usa Nuevo gasto.')
        return future.result()
    finally:
        timer.stop()
        cancelled.set()
        watchdog.stop()
        if future is not None:
            future.cancel()
        # The preview starts another modal event loop before deferred deletion.
        # Remove the modal barrier now and stop Qt's delayed auto-show timer.
        progress.hide()
        progress.reset()
        progress.deleteLater()
        parent._reading_pdf = False
