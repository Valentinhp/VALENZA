"""One due-date rule for ordinary current and historical participations."""
from datetime import date
from .bank_periods import normal_due


def participation_cut(repository, share):
    from .bank_periods import normal_cut
    source = repository.database.connection.execute(
        'SELECT o.instrument_id,i.instrument_type FROM order_record o JOIN payment_instrument i ON i.id=o.instrument_id WHERE o.id=?',
        (share.get('order_id'),)).fetchone()
    if source is None:
        source = repository.database.connection.execute(
            'SELECT p.instrument_id,i.instrument_type FROM purchase p JOIN payment_instrument i ON i.id=p.instrument_id WHERE p.id=?',
            (share.get('purchase_id'),)).fetchone()
    if source and source['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE'):
        return normal_cut(repository.database.connection,source['instrument_id'],share.get('source_date'))
    return participation_due(repository,share)


def participation_due(repository,share):
    connection=repository.database.connection
    source=connection.execute(
        'SELECT o.instrument_id,o.purchase_mode,i.instrument_type FROM order_record o '
        'JOIN payment_instrument i ON i.id=o.instrument_id WHERE o.id=?',(share.get('order_id'),)).fetchone()
    if source is None:
        source=connection.execute(
            "SELECT p.instrument_id,'CASH' purchase_mode,i.instrument_type FROM purchase p "
            'JOIN payment_instrument i ON i.id=p.instrument_id WHERE p.id=?',(share.get('purchase_id'),)).fetchone()
    due=share.get('source_date')
    if source and source['purchase_mode']=='MSI':return None
    if source and source['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE'):
        return normal_due(connection,source['instrument_id'],due)
    try:return date.fromisoformat(str(due)[:10]).isoformat()
    except (ValueError,TypeError):return None
