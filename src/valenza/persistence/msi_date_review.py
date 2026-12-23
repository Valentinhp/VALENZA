"""Explicit manual-date review; no calendar, installment or balance mutations."""
from calendar import monthrange
from datetime import date


def calendar_conflicts(repository, instrument_id, purchased_at, due_dates):
    problems = []
    purchase = date.fromisoformat(purchased_at)
    connection = repository.database.connection
    for value in due_dates:
        if not value:
            continue
        due = date.fromisoformat(value)
        if due < purchase:
            problems.append(dict(date=value,reason='Vencimiento anterior a la compra'))
        calendar = connection.execute('SELECT id,due_day,revision FROM instrument_calendar '
            'WHERE instrument_id=? AND effective_from<=? AND (effective_to IS NULL OR effective_to>?) '
            'ORDER BY revision DESC LIMIT 1',(instrument_id,value,value)).fetchone()
        if calendar and calendar['due_day']:
            expected = min(calendar['due_day'],monthrange(due.year,due.month)[1])
            if due.day != expected:
                problems.append(dict(date=value,reason=f"El calendario indica día {expected}",
                    calendar_id=calendar['id'],calendar_revision=calendar['revision'],expected_day=expected))
    return problems


def validate_review(repository, instrument_id, purchased_at, due_dates, reason):
    problems = calendar_conflicts(repository,instrument_id,purchased_at,due_dates)
    if problems and (not isinstance(reason,str) or not reason.strip()):
        raise ValueError('La fecha no corresponde al calendario. Confirma la excepción e indica su motivo.')
    return problems


def audit_exception(repository, connection, order_id, instrument_id, due_dates, reason, problems, actor):
    if problems:
        repository._insert_person_audit(connection,order_id,'MSI_CALENDAR_EXCEPTION',actor,None,
            dict(instrument_id=instrument_id,due_dates=list(due_dates),reason=reason.strip(),
                 explicitly_confirmed=True,conflicts=problems),entity_type='order')
