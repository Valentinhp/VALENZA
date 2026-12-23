"""Home-only selection and read-only trace of the existing monthly calculation."""
from valenza.gui.home_month_summary import home_month_summary
from valenza.gui.warm_finance import format_money


def selected_accounts(repository, comparisons, instrument_id=None):
    if instrument_id is None:
        return comparisons
    aliases = {i['id']: i['alias'] for i in repository.list_all_instruments()}
    # Keep account identity for official queries; filter sources to the instrument.
    return [dict(a, alias=aliases[instrument_id], members=[instrument_id])
            for a in comparisons if instrument_id in a['members']]


def card_commitments(repository, comparisons, as_of, instrument_id=None):
    return home_month_summary(repository, selected_accounts(repository, comparisons, instrument_id), as_of)


def commitment_trace(repository, comparisons, as_of, instrument_id=None):
    accounts = selected_accounts(repository, comparisons, instrument_id)
    seen = set()
    cards = {c['instrument_id']: c for c in repository.list_card_summaries(include_inactive=True)}
    lines = ['Movimientos de la base mensual (no se suman otra vez):']
    for account in accounts:
        for member in account['members']:
            if member in seen or member not in cards:
                continue
            seen.add(member)
            card = cards[member]
            if card['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                continue
            monthly = card_commitments(repository, comparisons, as_of, member)
            lines.append(f"{card['alias']}: pendiente identificado del mes {format_money(monthly['current_cents'])}. "
                         f"Futuro separado: {format_money(monthly['future_cents'])} · "
                         f"Anterior separado: {format_money(monthly['overdue_cents'])} · "
                         f"Sin vencimiento: {format_money(monthly['undated_cents'])}.")
            for purchase in repository.list_card_purchases(member):
                lines.append(f"  Compra {purchase['ordered_at']} · {purchase['merchant']} · "
                             f"cargo {format_money(purchase['charged_cents'])} · {purchase['id']}")
            for movement in repository.database.connection.execute(
                    "SELECT id,posted_at,kind,amount_cents,description FROM institution_movement "
                    "WHERE instrument_id=? AND status!='REJECTED' "
                    "AND kind IN ('INTEREST','COMMISSION','ADJUSTMENT','REFUND','BONUS') ORDER BY posted_at,id", (member,)):
                lines.append(f"  Movimiento {movement['posted_at']} · {movement['kind']} · {movement['description']} · "
                             f"{format_money(movement['amount_cents'])} · {movement['id']}")
            for payment in repository.list_institution_payments(member):
                if payment['payment_status'] == 'ACTIVE':
                    lines.append(f"  Pago bancario {payment['paid_at']} · {format_money(payment['amount_cents'])} "
                                 f"(ya descontado de deuda) · {payment['id']}")
            for installment in repository.list_installments(member):
                from valenza.persistence.bank_periods import installment_cut
                due = installment_cut(repository.database.connection,installment['order_id'],installment['due_date'])
                bucket = ('sin fecha' if not due else 'del mes' if due[:7] == as_of.strftime('%Y-%m')
                          else 'futura' if due[:7] > as_of.strftime('%Y-%m') else 'anterior')
                lines.append(f"  Cuota {installment['number']} · {installment['merchant']} · {due or 'sin fecha'} "
                             f"· {bucket} · pendiente {format_money(installment['remaining_cents'])} "
                             f"· aplicado {format_money(installment['applied_cents'])} · {installment['id']}")
    return '\n'.join(lines)


def scoped_shares(repository, instrument_id=None):
    shares = repository.list_collection_items()
    if instrument_id is None:
        return shares
    orders = {r[0] for r in repository.database.connection.execute(
        'SELECT id FROM order_record WHERE instrument_id=?', (instrument_id,))}
    purchases = {r[0] for r in repository.database.connection.execute(
        'SELECT id FROM purchase WHERE instrument_id=?', (instrument_id,))}
    return [s for s in shares if s.get('order_id') in orders or s.get('purchase_id') in purchases]


def dashboard_scope(repository, instrument_id=None):
    summary = repository.dashboard_summary()
    if instrument_id is None:
        return summary
    connection = repository.database.connection
    shares = scoped_shares(repository, instrument_id)
    for role, key in [('PERSONAL','personal_pending_cents'), ('FAMILY','receivables_cents'),
                      ('UNKNOWN','unclassified_pending_cents')]:
        summary[key] = sum(s['remaining_cents'] for s in shares if s['participant_role'] == role)
    discount = connection.execute("SELECT COALESCE(SUM(discount_cents),0) FROM order_record "
        "WHERE order_status='ACTIVE' AND instrument_id=?", (instrument_id,)).fetchone()[0]
    roots = {r[0] for r in connection.execute('SELECT id FROM order_record WHERE instrument_id=?', (instrument_id,))}
    summary['discount_benefit_cents'] = discount
    summary['personal_pending_less_discounts_cents'] = summary['personal_pending_cents'] - discount
    summary['personal_expected_result_cents'] = sum(r['result_cents'] for r in repository.expected_result_breakdown() if r['order_id'] in roots)
    cards = [c for c in repository.list_card_summaries(include_inactive=True) if c['instrument_id'] == instrument_id]
    summary['credit_cents'] = sum(c['credit_cents'] for c in cards)
    summary['bank_comparisons'] = scoped_comparisons(repository, repository.list_bank_comparisons(), instrument_id)
    # Attribute shared receipts only by their active applications, never count
    # the entire receipt once for each card it paid.
    receipts = {}
    for row in connection.execute(
        "SELECT p.id,p.received_at,p.payment_status,p.payment_kind,person.name,SUM(a.amount_cents) amount "
        "FROM user_payment p JOIN receipt_application a ON a.payment_id=p.id "
        "JOIN receivable r ON r.id=a.receivable_id JOIN person ON person.id=p.user_id "
        "LEFT JOIN order_record o ON o.id=r.order_id LEFT JOIN purchase u ON u.id=r.purchase_id "
        "WHERE a.application_status='ACTIVE' AND COALESCE(o.instrument_id,u.instrument_id)=? GROUP BY p.id", (instrument_id,)):
        receipts[row['id']] = dict(row)
    summary['family_received_cents'] = sum(r['amount'] for r in receipts.values() if r['payment_status']=='ACTIVE' and r['payment_kind']=='FAMILY')
    movements = [dict(id=r['id'],occurred_at=r['ordered_at'],kind='Pedido',description=r['merchant'],amount_cents=r['charged_cents'],status=r['order_status'])
                 for r in connection.execute('SELECT * FROM order_record WHERE instrument_id=?',(instrument_id,))]
    movements += [dict(id=r['id'],occurred_at=r['paid_at'],kind='Pago a tarjeta',description=cards[0]['alias'] if cards else '',amount_cents=r['amount_cents'],status=r['payment_status'])
                  for r in repository.list_institution_payments(instrument_id)]
    movements += [dict(id=r['id'],occurred_at=r['received_at'],kind='Abono familiar' if r['payment_kind']=='FAMILY' else 'Abono personal',description=r['name'],amount_cents=r['amount'],status=r['payment_status']) for r in receipts.values()]
    summary['recent_movements'] = sorted(movements,key=lambda r:(r['occurred_at'],r['kind'],r['id']),reverse=True)[:10]
    return summary


def scoped_comparisons(repository, comparisons, instrument_id=None, as_of=None):
    if instrument_id is None:
        return comparisons
    from datetime import date
    from valenza.persistence.bank_periods import period_forecast
    cards = {c['instrument_id']: c for c in repository.list_card_summaries(include_inactive=True)}
    result = []
    for account in comparisons:
        if instrument_id not in account['members']:
            continue
        card = cards[instrument_id]
        shared = len(account['members']) > 1
        result.append(dict(account, members=[instrument_id], alias=card['alias'],
            calculated_cents=card['remaining_cents'],
            monthly_forecast=period_forecast(repository,[instrument_id],as_of or date.today()),
            last_query=None if shared else account['last_query'],
            difference_cents=None if shared else account['difference_cents'],
            consulted_at=None if shared else account['consulted_at']))
    return result
