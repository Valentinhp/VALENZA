from datetime import date
import pymupdf
from test_product_refunds import repository
from valenza.gui.spending import monthly_report, comparison
from valenza.gui.pdf_report import write_general
from valenza.gui.family_pdf import write_report


def test_spending_includes_paid_shares_and_separates_people(repository, tmp_path):
    repo = repository
    repo.save_instrument_calendar(calendar_id='c', instrument_id='card',
        effective_from='2025-01-01', closing_day=15, due_day=25)
    for key, day, owner, family in [('before','2025-12-10',0,12000),('now','2026-01-04',6000,9000)]:
        repo.create_order(order_id=key, ordered_at=day, merchant=key, instrument_id='card',
            original_cents=owner+family, charged_cents=owner+family, discount_cents=0,
            allocations=({'user_id':'owner','amount_cents':owner},{'user_id':'mama','amount_cents':family}))
    end = date(2026,1,1)
    initial = monthly_report(repo,end)
    repo.record_receipt(payment_id='p',receivable_id='order:now:mama',amount_cents=9000,received_at='2026-01-10')
    changes = repo.database.connection.total_changes
    report = monthly_report(repo,end,'card')
    assert report['totals'] == initial['totals'] == [0,0,0,0,12000,15000]
    assert report['details']['mama'][0][2:] == (9000,9000,0)
    assert comparison(report['totals']).startswith('Subió')
    assert monthly_report(repo,end,'wallet')['totals']==[0]*6
    assert '%' not in comparison([0,5000])
    write_general(report,tmp_path/'general.pdf')
    with pymupdf.open(tmp_path/'general.pdf') as doc:
        text = ''.join(p.get_text() for p in doc)
        assert '25.0 %' in text and 'Pagado' in text and 'Yo' in text
    write_report(repo.family_statement('mama'),tmp_path/'person.pdf',repository=repo,personal_as_of=end)
    with pymupdf.open(tmp_path/'person.pdf') as doc:
        text = ''.join(p.get_text() for p in doc)
        assert 'Gastos de MAMÁ' in text and 'Bajó' in text and '25.0 %' in text
        assert '$150.00 MXN' not in text and 'Gastos de Yo' not in text
    assert repo.database.connection.total_changes == changes


def test_pdf_picker_exports_every_person_and_general(repository, tmp_path, monkeypatch):
    from valenza.gui.app import MainWindow, create_application, QFileDialog
    app = create_application([])
    repository.add_person('other-user', 'Persona sin compras')
    window = MainWindow(database=repository.database, test_mode=True)
    window.resize(680, 600)
    window.show()
    app.processEvents()
    errors = []
    monkeypatch.setattr(window, '_show_information', lambda *_: None)
    monkeypatch.setattr(window, '_show_error', errors.append)
    paths = []
    def choose(parent, title, default, extension):
        paths.append(tmp_path / default)
        return str(paths[-1]), 'PDF'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', choose)
    try:
        changes = repository.database.connection.total_changes
        assert window.dashboard_scroll.horizontalScrollBar().maximum() == 0
        for uid in ('mama','owner','other-user'):
            window.pdf_person.setCurrentIndex(window.pdf_person.findData(uid))
            window._refresh_dashboard()
            assert window.pdf_person.currentData() == uid
            window.dashboard_person_pdf.click()
            assert not errors
            with pymupdf.open(paths[-1]) as doc:
                text = doc[0].get_text()
                assert repository.get_person(uid)['name'] in text
                assert 'Mis gastos por mes' in text if uid == 'owner' else 'Gastos de ' in text
                assert 'Sin gasto registrado' in text
        window.general_pdf.click()
        assert not errors and len(set(paths)) == 4
        with pymupdf.open(paths[-1]) as doc:
            assert 'Gasto entre todos' in doc[0].get_text()
        assert repository.database.connection.total_changes == changes
    finally:
        window.database = None
        window.close()
        app.processEvents()
