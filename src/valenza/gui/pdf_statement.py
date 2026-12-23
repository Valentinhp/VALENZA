"""Read-only payment projection used by every section of a person PDF."""
from calendar import monthrange
from datetime import date, timedelta
from valenza.finance.installment_projection import person_installment_amounts, split_cents


def month_date(value, offset, day):
    serial = value.year * 12 + value.month - 1 + offset
    year, month = divmod(serial, 12)
    return date(year, month + 1, min(day, monthrange(year, month + 1)[1]))


def cycle(cut, calendar):
    start = month_date(cut, -1, calendar['closing_day']) + timedelta(days=1)
    due = month_date(cut, int(calendar['due_day'] <= calendar['closing_day']), calendar['due_day'])
    return start, cut, due


def period_for_due(due, calendar):
    if not calendar or not due:
        return None
    end = month_date(due, -int(calendar['due_day'] <= calendar['closing_day']), calendar['closing_day'])
    start, end, expected = cycle(end, calendar)
    return (start, end) if expected == due else None


def purchase_key(record):
    return (record['purchase_date'] is None, record['purchase_date'] or '', str(record['id']))


def build_statement(statement, repository, as_of, concepts_for):
    connection = repository.database.connection if repository and hasattr(repository, 'database') else None
    instruments = {i['id']: i for i in repository.list_all_instruments()} if repository and hasattr(repository, 'list_all_instruments') else {}
    calendars = [dict(c) for c in connection.execute('SELECT * FROM instrument_calendar ORDER BY revision DESC')] if connection else []
    residual_applications = {}
    destinations = {}
    if connection:
        from valenza.persistence.collection_reconciliation import undistributed_applications
        residual_applications = undistributed_applications(repository)
        from valenza.persistence.receipt_destinations import installment_destinations
        destinations = installment_destinations(repository)

    def calendar_for(instrument, when):
        return next((c for c in calendars if c['instrument_id'] == instrument and when and c['effective_from'] <= when
                     and (not c['effective_to'] or when < c['effective_to'])), None)

    groups, receipts = {}, {}
    for index, row in enumerate(statement['rows']):
        order = repository.get_order(row['order_id']) if repository and row.get('order_id') else None
        forecast = [f for f in statement.get('forecasts', []) if f['kind'] == 'MSI' and f['source_id'] == row.get('order_id')]
        instrument = (order or {}).get('instrument_id') or (forecast[0]['instrument_id'] if forecast else None)
        if not instrument and connection and row.get('purchase_id'):
            purchase = connection.execute('SELECT instrument_id FROM purchase WHERE id=?', (row['purchase_id'],)).fetchone()
            instrument = purchase['instrument_id'] if purchase else None
        alias = instruments.get(instrument, {}).get('alias') or (forecast[0].get('alias') if forecast else None) or 'Medio de pago no identificado'
        group = groups.setdefault(instrument, dict(id=instrument, alias=alias, records=[], entries=[], subscriptions=[]))
        source = row.get('order_id') or row.get('purchase_id') or str(index+1)
        purchase_date = (order or {}).get('ordered_at') or row.get('source_date')
        try:
            purchase_date = date.fromisoformat(str(purchase_date)[:10]).isoformat()
        except ValueError:
            purchase_date = None
        record = dict(id=source, name=row.get('source_name') or 'Compra registrada', row=row,
                      purchase_date=purchase_date, concepts=concepts_for(row, repository), entries=[])
        kind = instruments.get(instrument,{}).get('instrument_type')
        record['cut_not_applicable'] = bool(kind and kind not in ('CREDIT_CARD','CREDIT_LINE'))
        if record['cut_not_applicable']:
            record['cut_note'] = 'No aplica a este medio de pago.'
        elif not purchase_date:
            record['cut_note'] = 'Falta registrar la fecha de compra.'
        elif any(c['instrument_id']==instrument for c in calendars) and not calendar_for(instrument,purchase_date):
            record['cut_note'] = 'El calendario de la tarjeta no cubre la fecha de esta compra.'
        elif not calendar_for(instrument,purchase_date):
            record['cut_note'] = 'La tarjeta no tiene un calendario de corte registrado para esta compra.'
        else:
            record['cut_note'] = 'Falta confirmar el corte de las mensualidades registradas.'
        record['concepts'] = [dict(c,description=str(c.get('description') or '').strip() or 'Producto sin nombre registrado') for c in (record['concepts'] or [])]
        if not record['concepts'] and row['sale_cents']:
            record['concepts'] = [dict(description='Detalle de productos no registrado',amount_cents=row['sale_cents'])]
        group['records'].append(record)
        if sum(c['amount_cents'] for c in record['concepts']) != row['sale_cents']:
            raise ValueError('Los conceptos finales no coinciden con la participación.')
        record['adjustments'] = [c for c in record['concepts'] if c.get('kind') == 'REFUND_DIFFERENCE']
        record['concepts'] = [c for c in record['concepts'] if c.get('kind') != 'REFUND_DIFFERENCE']
        adjustment_total = sum(c['amount_cents'] for c in record['adjustments'])
        product_total = row['sale_cents'] - adjustment_total
        plan = [dict(r) for r in connection.execute('''SELECT i.id installment_id,i.number,i.due_date,i.principal_cents,i.interest_cents,c.* FROM installment i
            JOIN financing_plan f ON f.id=i.plan_id
            LEFT JOIN installment_period_assignment a ON a.installment_id=i.id
            LEFT JOIN instrument_calendar c ON c.id=a.calendar_id
            WHERE f.order_id=? ORDER BY i.number''', (row.get('order_id'),))] if connection and row.get('order_id') else []
        paid_residual = residual_applications.get(row.get('receivable_id'),0)
        paid = row.get('paid_cents', 0) - paid_residual
        targets=destinations.get(row.get('receivable_id'),{})
        paid=max(0,paid-sum(targets.values()))
        targeted_labels={}
        record['unfinanced_cents'] = 0
        if plan:
            amounts = person_installment_amounts(plan, order['allocations'], row['user_id'], product_total)
            if row.get('participant_role') in ('FAMILY','PERSONAL') or not statement.get('is_owner'):
                amounts=split_cents(max(0,product_total-paid_residual),[1]*len(plan))
            targeted_labels={f"Mensualidad {p['number']} de {len(plan)}":targets.get(p['installment_id'],0) for p in plan}
            allocations = sorted(order['allocations'], key=lambda a: str(a['user_id']))
            position = next(i for i, a in enumerate(allocations) if a['user_id'] == row['user_id'])
            original_share = allocations[position]['amount_cents']
            charged_share = split_cents(order['charged_cents'], [a['amount_cents'] for a in allocations])[position]
            if row.get('participant_role') in ('FAMILY','PERSONAL') or not statement.get('is_owner'):charged_share=original_share
            record['msi_breakdown'] = dict(original_cents=original_share,
                discount_cents=original_share-charged_share, charged_cents=charged_share,
                scheduled_cents=sum(amounts), count=len(plan))
            record['family_schedule']=row.get('participant_role')=='FAMILY' or not statement.get('is_owner')
            record['unfinanced_cents'] = product_total - sum(amounts)
            specs = [(p['due_date'], amounts[i], f"Mensualidad {p['number']} de {len(plan)}",
                      p if p.get('closing_day') else calendar_for(instrument,purchase_date), False) for i, p in enumerate(plan)]
            if record['unfinanced_cents']:
                specs.append((None, record['unfinanced_cents'], 'Parte del reparto fuera del financiamiento MSI', None, False))
        elif forecast and not adjustment_total:
            # Exported statements can carry a schedule without an attached database.
            specs = [(f.get('due_date'), f['amount_cents'], f['description'], None, False) for f in forecast]
            paid = 0  # Forecast amounts already have receipts deducted.
            record['unfinanced_cents'] = row.get('remaining_cents', row['sale_cents'] - row.get('paid_cents', 0)) - sum(f['amount_cents'] for f in forecast)
            if record['unfinanced_cents'] > 0:
                specs.append((None, record['unfinanced_cents'], 'Parte del reparto fuera del financiamiento MSI', None, False))
        else:
            calendar = calendar_for(instrument, purchase_date)
            due = None
            if connection:
                if record['cut_not_applicable'] or calendar:
                    from valenza.persistence.collection_periods import participation_due
                    due=participation_due(repository,dict(row,source_date=purchase_date))
            elif calendar and purchase_date:
                bought = date.fromisoformat(str(purchase_date)[:10])
                cut = month_date(bought, int(bought.day > calendar['closing_day']), calendar['closing_day'])
                due = cycle(cut, calendar)[2].isoformat()
            specs = [(due, product_total, 'Compra de un pago', calendar, bool(due))]
        if adjustment_total:
            specs.append((None, adjustment_total, 'Diferencia asumida por devolución (importe único)', None, False))
        limit = month_date(as_of, 0, 31)
        closed_cycles = []
        for candidate in calendars:
            if candidate['instrument_id'] != instrument:
                continue
            for offset in (0, -1, -2):
                cut = month_date(as_of, offset, candidate['closing_day'])
                if cut <= as_of and candidate['effective_from'] <= cut.isoformat() and (not candidate['effective_to'] or cut.isoformat() < candidate['effective_to']):
                    closed_cycles.append((cut, cycle(cut, candidate)[2]))
        if closed_cycles:
            limit = max(closed_cycles)[1]
        for due, full, label, calendar, estimated in specs:
            reserved = min(paid_residual, full) if label in (
                'Parte del reparto fuera del financiamiento MSI', 'Diferencia asumida por devolución (importe único)') else 0
            targeted=min(targeted_labels.get(label,0),full-reserved)
            applied = min(paid, full-reserved-targeted)
            paid -= applied
            applied += reserved+targeted
            paid_residual -= reserved
            remaining = full-applied
            due_date = date.fromisoformat(due) if due else None
            period = period_for_due(due_date, calendar)
            cut_date = period[1] if period else due_date
            if connection and plan and due:
                from valenza.persistence.bank_periods import installment_cut
                cut_date = date.fromisoformat(installment_cut(connection,row['order_id'],due))
            bucket = ('undated' if not cut_date else 'overdue' if cut_date.strftime('%Y-%m') < as_of.strftime('%Y-%m') else
                      'current' if cut_date.strftime('%Y-%m') == as_of.strftime('%Y-%m') else 'future')
            entry = dict(record=record, due_date=due, full_cents=full, paid_cents=applied,
                         amount_cents=remaining, label=label, bucket=bucket,
                         is_adjustment=label == 'Diferencia asumida por devolución (importe único)',
                         outside_msi=label in ('Parte del reparto fuera del financiamiento MSI', 'Diferencia asumida por devolución (importe único)'),
                         period=period, cut_date=period[1].isoformat() if period else None, estimated=estimated)
            record['entries'].append(entry)
            group['entries'].append(entry)
        if sum(e['amount_cents'] for e in record['entries']) != row.get('remaining_cents', row['sale_cents']-row.get('paid_cents', 0)):
            raise ValueError('El calendario no coincide con el saldo de la persona.')
        for receipt in row.get('receipts', []):
            identity = receipt.get('payment_id') or ('legacy', index, len(receipts))
            item = receipts.setdefault(identity, dict(date=receipt['received_at'], amount_cents=0, applications=[]))
            if 'receipt_total_cents' in receipt:item['amount_cents']=receipt['receipt_total_cents']
            else:item['amount_cents'] += receipt['amount_cents']
            item['applications'].append(dict(alias=alias, source=source, record=record, amount_cents=receipt['amount_cents']))
    for credit in statement.get('unapplied_receipts',[]):
        item=receipts.setdefault(credit['id'],dict(date=credit['received_at'],amount_cents=credit['amount_cents'],applications=[]))
        item['credit_cents']=credit['credit_cents']
    for forecast in statement.get('forecasts', []):
        if forecast['kind'] == 'SUBSCRIPTION':
            key = forecast['instrument_id']
            group = groups.setdefault(key, dict(id=key, alias=instruments.get(key, {}).get('alias') or forecast.get('alias') or 'Medio de pago no identificado', records=[], entries=[], subscriptions=[]))
            group['subscriptions'].append(dict(forecast))
    groups = list(groups.values())
    ordered_records = sorted((r for g in groups for r in g['records']), key=purchase_key)
    for number,record in enumerate(ordered_records,1):
        record['display_name'] = f'Pedido {number}'
    for group in groups:
        group['records'].sort(key=purchase_key)
        group['entries'].sort(key=lambda e:(purchase_key(e['record']), e['due_date'] or '9999', e['label']))
        group['totals'] = {key: sum(e['amount_cents'] for e in group['entries'] if e['bucket'] == key) for key in ('current', 'overdue', 'future', 'undated')}
    def priority(group):
        due = [e['due_date'] for e in group['entries'] if e['amount_cents'] and e['bucket'] in ('current', 'overdue')]
        return min(due, default='9999'), group['alias'].casefold(), str(group['id'])
    groups.sort(key=priority)
    totals = {key: sum(g['totals'][key] for g in groups) for key in ('current', 'overdue', 'future', 'undated')}
    if sum(totals.values()) != statement['remaining_cents']:
        raise ValueError('El desglose no coincide con el saldo total.')
    return dict(groups=groups, totals=totals, receipts=sorted(receipts.values(), key=lambda r:r['date'], reverse=True))
