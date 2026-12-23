"""Scheduled amounts grouped by cut month, retaining actual payment deadlines."""
from calendar import monthrange
from datetime import date

from valenza.finance.monthly import month_totals


def calendar_for_purchase(connection, instrument_id, purchased_at, *, allow_current_fallback=True):
    calendar = connection.execute(
        "SELECT closing_day,due_day FROM instrument_calendar WHERE instrument_id=? "
        "AND effective_from<=? AND (effective_to IS NULL OR effective_to>?) "
        "ORDER BY revision DESC LIMIT 1", (instrument_id, purchased_at, purchased_at)).fetchone()
    if not calendar and allow_current_fallback:
        # This is a forecast, not a reconstruction of a bank statement. If no
        # historical rule was recorded, use the configured current rule without
        # altering its effective date or the purchase. Never invent missing days.
        calendar = connection.execute(
            "SELECT closing_day,due_day FROM instrument_calendar WHERE instrument_id=? "
            "AND effective_to IS NULL AND effective_from<=? ORDER BY revision DESC LIMIT 1",
            (instrument_id,date.today().isoformat())).fetchone()
    return calendar


def month_date(value, offset, day):
    index = value.year * 12 + value.month - 1 + offset
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(day, monthrange(year, month)[1]))


def normal_cut(connection, instrument_id, purchased_at, *, allow_current_fallback=True):
    calendar = calendar_for_purchase(connection, instrument_id, purchased_at,
                                     allow_current_fallback=allow_current_fallback)
    if not calendar or not calendar['closing_day']:
        return None
    try:
        purchased = date.fromisoformat(purchased_at)
    except (TypeError, ValueError):
        return None
    closing = min(calendar['closing_day'], monthrange(purchased.year, purchased.month)[1])
    return month_date(purchased, int(purchased.day > closing), calendar['closing_day']).isoformat()


def normal_due(connection, instrument_id, purchased_at, *, allow_current_fallback=True):
    calendar = calendar_for_purchase(connection, instrument_id, purchased_at,
                                     allow_current_fallback=allow_current_fallback)
    cut = normal_cut(connection, instrument_id, purchased_at,
                     allow_current_fallback=allow_current_fallback)
    if not cut or not calendar['due_day']:
        return None
    return month_date(date.fromisoformat(cut), int(calendar['due_day'] <= calendar['closing_day']), calendar['due_day']).isoformat()


def installment_cut(connection, order_id, due_date):
    """Derive a display cut without changing the saved installment due date.

    Without a calendar, retain the explicit installment date as an unconfirmed
    period; ordinary purchases without a calendar remain undated.
    """
    if not due_date:
        return None
    order = connection.execute('SELECT instrument_id,ordered_at FROM order_record WHERE id=?', (order_id,)).fetchone()
    calendar = connection.execute(
        'SELECT c.closing_day,c.due_day FROM installment i JOIN financing_plan f ON f.id=i.plan_id '
        'JOIN installment_period_assignment a ON a.installment_id=i.id JOIN instrument_calendar c ON c.id=a.calendar_id '
        'WHERE f.order_id=? AND i.due_date=? ORDER BY c.revision DESC LIMIT 1', (order_id,due_date)).fetchone()
    if not calendar and order:
        calendar = calendar_for_purchase(connection, order['instrument_id'], order['ordered_at'],
                                         allow_current_fallback=False)
    if not calendar:
        return due_date
    return month_date(date.fromisoformat(due_date), -int(calendar['due_day'] <= calendar['closing_day']), calendar['closing_day']).isoformat()


def period_forecast(repository, members, as_of):
    from .bank_allocations import applications
    saved_applications=applications(repository)
    entries, warnings = [], []
    connection = repository.database.connection
    unapplied = 0
    has_credits = False
    for member in sorted(set(members)):
        installments = repository.list_installments(member)
        for item in installments:
            entries.append(dict(due_date=item['due_date'], period_date=installment_cut(connection,item['order_id'],item['due_date']), amount_cents=item['principal_cents']+item['interest_cents'],
                                applied_cents=item['applied_cents'], remaining_cents=item['remaining_cents'],
                                kind='MSI', source_id=item['order_id'], number=item['number'], merchant=item['merchant'],
                                charge_key='MSI:'+item['id'],installment_id=item['id'],instrument_id=member,
                                confirmed=not item['requires_review']))
        normal = connection.execute(
            "SELECT id,merchant,ordered_at,charged_cents,purchase_mode FROM order_record o WHERE instrument_id=? "
            "AND order_status='ACTIVE' AND NOT EXISTS (SELECT 1 FROM financing_plan f WHERE f.order_id=o.id)",
            (member,)).fetchall()
        for item in normal:
            due = normal_due(connection, member, item['ordered_at']) if item['purchase_mode'] != 'MSI' else None
            applied=sum(a['amount_cents'] for a in saved_applications if a['charge_key']=='NORMAL:'+item['id'])
            entries.append(dict(due_date=due, period_date=normal_cut(connection,member,item['ordered_at']) if item['purchase_mode']!='MSI' else None, amount_cents=item['charged_cents'],
                                applied_cents=applied, remaining_cents=max(0,item['charged_cents']-applied),
                                charge_key='NORMAL:'+item['id'],instrument_id=member,merchant=item['merchant'],
                                kind='NORMAL' if item['purchase_mode']!='MSI' else 'UNPLANNED',
                                source_id=item['id'], confirmed=False))
        for movement in connection.execute("SELECT id,kind,posted_at,amount_cents,description FROM institution_movement WHERE status!='REJECTED' AND instrument_id=?", (member,)):
            if movement['kind'] in ('INTEREST','COMMISSION','ADJUSTMENT'):
                # Financing interest is already inside installments.
                applied=sum(a['amount_cents'] for a in saved_applications if a['charge_key']=='OTHER:'+movement['id'])
                entries.append(dict(due_date=normal_due(connection, member, movement['posted_at'][:10]),
                                    period_date=normal_cut(connection,member,movement['posted_at'][:10]),
                                    amount_cents=movement['amount_cents'], applied_cents=applied,
                                    remaining_cents=max(0,movement['amount_cents']-applied), kind='OTHER',
                                    charge_key='OTHER:'+movement['id'],instrument_id=member,merchant=movement['description'],
                                    source_id=movement['id'], confirmed=False))
            elif movement['kind'] in ('REFUND','BONUS'):
                has_credits = True
        paid = connection.execute(
            "SELECT COALESCE(SUM(amount_cents),0) FROM institution_payment "
            "WHERE instrument_id=? AND payment_status='ACTIVE'", (member,)).fetchone()[0]
        applied = sum(i['applied_cents'] for i in installments)+sum(a['amount_cents'] for a in saved_applications if a['instrument_id']==member)
        unapplied += max(0, paid-applied)
        if normal:
            warnings.append('Compras normales: agrupadas por el corte estimado con el calendario de la compra o, si falta historial, con las reglas actuales. La fecha límite se conserva por separado. Sin reglas quedan sin periodo. No reconstruye un estado de cuenta.')
        if any(item['purchase_mode']=='MSI' for item in normal):
            warnings.append('Hay MSI sin cuotas capturadas: su principal queda sin periodo, no se adelanta al mes actual.')
    if has_credits:
        warnings.append('Hay devoluciones o bonificaciones acreditadas: reducen la deuda total, pero no tienen aplicación mensual verificada. El pendiente identificado es incompleto.')
    if unapplied:
        warnings.append('Hay pagos bancarios sin asignar a cuotas. Reducen la deuda total, pero no sabemos qué meses cubren; el pendiente identificado es incompleto.')
    if any(not e['confirmed'] and e['kind']=='MSI' and e['amount_cents'] for e in entries):
        warnings.append('Fechas MSI capturadas: calendario bancario por confirmar. Los meses anteriores no se declaran vencidos confirmados.')
    totals = month_totals(entries, as_of)
    remaining = month_totals([dict(period_date=e['period_date'],amount_cents=e['remaining_cents']) for e in entries],as_of)
    key = as_of.strftime('%Y-%m')
    current = [e for e in entries if e['period_date'] and e['period_date'][:7]==key]
    confirmed_previous = sum(e['remaining_cents'] for e in entries if e['confirmed'] and e['due_date']
                             and e['due_date'] < as_of.isoformat() and e['period_date'][:7] < key)
    if totals['undated_cents']:
        warnings.append('Vencimiento pendiente de configurar o confirmar: los importes sin fecha no se adelantan al mes seleccionado.')
    breakdown = {kind:sum(e['amount_cents'] for e in current if e['kind']==kind) for kind in ('NORMAL','MSI','OTHER')}
    return dict(totals, period=key, entries=entries, basis='scheduled_cut_v1',
                scheduled_cents=totals['current_cents'], breakdown=breakdown,
                payments_applied_cents=sum(e['applied_cents'] for e in current), credits_applied_cents=0,
                pending_identified_cents=remaining['current_cents'],
                pending_complete=not (unapplied or has_credits or totals['undated_cents']),
                msi_future_cents=sum(e['amount_cents'] for e in entries if e['kind']=='MSI' and e['period_date'] and e['period_date'][:7]>key),
                future_pending_cents=remaining['future_cents'], scheduled_previous_cents=totals['overdue_cents'],
                overdue_cents=remaining['overdue_cents'],
                confirmed_overdue_cents=confirmed_previous,
                previous_unconfirmed_cents=remaining['overdue_cents']-confirmed_previous,
                unassigned_payments_cents=unapplied, warnings=list(dict.fromkeys(warnings)))
