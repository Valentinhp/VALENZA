"""Render the implemented exporter against a disposable synthetic database."""
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf

from valenza.gui.family_pdf import write_report
from valenza.persistence.database import LocalDatabase
from valenza.persistence.repository import FinanceRepository


def generate():
    output = Path('output/pdf')
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='valenza-pdf-layout-') as temporary:
        db = LocalDatabase.open(Path(temporary)/'synthetic.db', 'synthetic-only')
        try:
            db.migrate()
            repo = FinanceRepository(db)
            repo.add_person('owner','Yo',is_owner=True)
            repo.add_person('mariana','Mariana (ejemplo)')
            repo.add_institution('example','Institución de ejemplo')
            for key,alias,cut,due in [('a','Tarjeta A',15,25),('b','Tarjeta B',5,20)]:
                repo.add_instrument(key,'example',alias,'CREDIT_CARD')
                repo.save_instrument_calendar(calendar_id=key,instrument_id=key,effective_from='2026-01-01',closing_day=cut,due_day=due)
            repo.add_instrument('unknown','example','Medio sin calendario','OTHER')
            for key,instrument,amount,description,quantity,dates in [
                ('A-001','a',120000,'Organizadores de cocina',2,('2026-09-25','2026-10-25','2026-11-25')),
                ('B-001','b',90000,'Audífonos inalámbricos',1,('2026-09-20','2026-10-20','2026-11-20')),
                ('C-001','unknown',18000,'Papelería',3,()),
            ]:
                repo.create_order(order_id=key,ordered_at='2026-09-01',merchant='Tienda de ejemplo',instrument_id=instrument,
                    original_cents=amount,charged_cents=amount,discount_cents=0,
                    allocations=({'user_id':'owner','amount_cents':0},{'user_id':'mariana','amount_cents':amount}),
                    concepts=[dict(description=description,quantity=quantity,amount_cents=amount,allocations={'mariana':amount})])
                if dates:
                    repo.link_order_to_msi(key,dates)
            for identity,order,amount,when in [('previous-a','A-001',40000,'2026-09-20'),('previous-b','B-001',30000,'2026-09-18'),
                                                ('current-a','A-001',5000,'2026-10-18'),('current-b','B-001',10000,'2026-10-18')]:
                repo.record_receipt(payment_id=identity,receivable_id='order:'+order+':mariana',amount_cents=amount,received_at=when)
            before = db.connection.total_changes
            path = output/'valenza-organizacion-aplicada.pdf'
            write_report(repo.family_statement('mariana'),path,issued_at='2026-10-19',repository=repo)
            assert db.connection.total_changes == before
        finally:
            db.close()
    with pymupdf.open(path) as document:
        for index,page in enumerate(document,1):
            for x0,y0,x1,y1,*_ in page.get_text('blocks'):
                assert 30<=x0<x1<=582 and 20<=y0<y1<=782
            page.get_pixmap(matrix=pymupdf.Matrix(1.3,1.3)).save(output/f'valenza-aplicada-{index}.png')
        print(f'{path.resolve()} ({len(document)} páginas)')


if __name__ == '__main__':
    generate()
