"""Private, read-only family reports. No financial records are changed here."""


def final_concepts(row, repository=None):
    if repository is None or not row.get('order_id'):
        if row.get('concept_adjustment_cents'):
            return [dict(description='Compra registrada', amount_cents=row['sale_cents'])] if row['sale_cents'] else []
        return row['concepts'] or ([dict(description='Compra registrada',amount_cents=row['sale_cents'])] if row['sale_cents'] else [])
    order = repository.get_order(row['order_id'])
    if not order:
        raise ValueError('No se encontró el pedido del reporte.')
    # Funded replacement participation is zero; it must not appear as another debt.
    if row['sale_cents'] == 0:
        return []
    products = order['manual_concepts'] or (order['import_evidence'] or {}).get('products', [])
    source_products = (order['import_evidence'] or {}).get('products', [])
    if not products:
        return [dict(description='Compra registrada', amount_cents=row['sale_cents'])]
    user = row['user_id']
    refunds = {r['product_index']: r for r in order['product_refunds'] if r['status']=='ACCREDITED'}
    result = []
    for index, product in enumerate(products):
        allocations = product.get('allocations', {})
        if isinstance(allocations, list):
            allocations = {a['user_id']:a['amount_cents'] for a in allocations}
        amount = allocations.get(user, 0)
        description = product['description']
        source_index = product.get('source_index', index)
        refund = refunds.get(source_index)
        difference = False
        if refund:
            adjustment = next((a for a in refund['adjustments'] if a['user_id']==user), None)
            if adjustment:
                amount = adjustment.get('effective_final_cents', adjustment['final_cents'])
                if not refund.get('repurchase') or row['participant_role']=='PERSONAL' and not allocations.get(user, 0):
                    description = 'Diferencia asumida'
                    difference = True
        if amount:
            quantity = product.get('quantity')
            if quantity is None and index < len(source_products):
                source = source_products[index]
                if source['description'] == product['description']:
                    quantity = source.get('quantity')
            if description == 'Diferencia asumida':
                quantity = None
            result.append(dict(description=description, amount_cents=amount, quantity=quantity,
                               kind='REFUND_DIFFERENCE' if difference else 'PRODUCT',
                               source_description=product['description']))
    fee = (row.get('financial_detail') or {}).get('subscription')
    if fee:
        result.extend(c for c in row['concepts'] if c['description']=='Recargo de suscripción acordado')
    if sum(c['amount_cents'] for c in result) != row['sale_cents']:
        # Unknown historical projection: retain the exact final amount, never guess a product.
        return [dict(description='Compra registrada', amount_cents=row['sale_cents'])]
    return result


def payment_groups(statement, repository=None):
    """Person-specific balances and schedules, grouped by instrument identity."""
    instruments = {i['id']: i for i in repository.list_all_instruments()} if repository and hasattr(repository, 'list_all_instruments') else {}
    groups = {}
    forecasts = statement.get('forecasts', [])
    for row in statement['rows']:
        order = repository.get_order(row['order_id']) if repository and row.get('order_id') else None
        planned = [f for f in forecasts if f['kind'] == 'MSI' and f['source_id'] == row.get('order_id')]
        instrument = (order or {}).get('instrument_id') or (planned[0]['instrument_id'] if planned else None)
        if instrument is None and repository and hasattr(repository, 'database') and row.get('purchase_id'):
            purchase = repository.database.connection.execute('SELECT instrument_id FROM purchase WHERE id=?', (row['purchase_id'],)).fetchone()
            instrument = purchase['instrument_id'] if purchase else None
        alias = instruments.get(instrument, {}).get('alias') or (planned[0].get('alias') if planned else None) or 'Medio de pago no identificado'
        group = groups.setdefault(instrument, dict(alias=alias, rows=[], payments=[], subscriptions=[]))
        group['rows'].append(row)
        group['payments'].extend(planned)
        remaining = row.get('remaining_cents', row['sale_cents'] - row.get('paid_cents', 0))
        # A missing date is never silently charged to the month of PDF emission.
        outside = remaining - sum(f['amount_cents'] for f in planned)
        if outside > 0:
            group['payments'].append(dict(due_date=None, amount_cents=outside,
                description='Parte pendiente fuera de MSI' if planned else row.get('source_name') or 'Compra registrada'))
    for forecast in forecasts:
        if forecast['kind'] == 'SUBSCRIPTION':
            key = forecast['instrument_id']
            group = groups.setdefault(key, dict(alias=instruments.get(key, {}).get('alias') or forecast.get('alias') or 'Medio de pago no identificado', rows=[], payments=[], subscriptions=[]))
            group['subscriptions'].append(forecast)
    return list(groups.values())


def write_report(statement, path, *, issued_at=None, repository=None, personal_as_of=None):
    from valenza.gui.pdf_report import write
    return write(statement, path, issued_at=issued_at, repository=repository, concepts_for=final_concepts,personal_as_of=personal_as_of)
