"""Owner-only payment comparison; discounts belong to the owner, once per order."""
from datetime import date
from valenza.finance.installment_projection import split_cents
from valenza.persistence.bank_periods import normal_due, normal_cut, installment_cut


def payment_text(value):
    from decimal import Decimal
    if value is None:return 'Por confirmar'
    return f'${Decimal(abs(value))/100:,.2f} MXN'+(' a favor' if value<0 else '')


def personal_payment(repository,as_of,instrument_id=None):
    period=as_of.strftime('%Y-%m');connection=repository.database.connection
    instruments={i['id']:i for i in repository.list_all_instruments()
        if i['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE')}
    groups={key:dict(id=key,alias=i['alias'],rows=[]) for key,i in instruments.items()
        if instrument_id is None or key==instrument_id}
    shares=repository.list_collection_items()
    from valenza.persistence.receipt_destinations import installment_destinations
    destinations=installment_destinations(repository)
    personal={s['order_id']:s for s in shares if s['participant_role']=='PERSONAL' and s.get('order_id')}
    for saved in connection.execute("SELECT id,instrument_id FROM order_record WHERE order_status='ACTIVE' ORDER BY ordered_at,id"):
        if saved['instrument_id'] not in groups:continue
        order=repository.get_order(saved['id']);share=personal.get(saved['id'],{})
        assigned=int(share.get('sale_cents',0));paid=int(share.get('paid_cents',0));discount=order['discount_cents']
        if not (assigned or paid or discount):continue
        plan=order.get('installments',[])
        if plan:
            # Spread this owner's adjusted responsibility and owner discount over
            # the saved dates; do not proportionally give owner discounts to family.
            amounts=split_cents(assigned,[1]*len(plan));discounts=split_cents(discount,[1]*len(plan))
            specs=[(p['due_date'],amounts[i],discounts[i]) for i,p in enumerate(plan)]
        else:
            due=None if order['purchase_mode']=='MSI' else normal_due(
                connection,saved['instrument_id'],order['ordered_at'],allow_current_fallback=False)
            specs=[(due,assigned,discount)]
        targets=destinations.get(share.get('receivable_id'),{})
        payment=max(0,paid-sum(targets.values()));entries=[]
        for index,(due,amount,reduction) in enumerate(specs):
            cut = (installment_cut(connection,saved['id'],due) if plan else
                   normal_cut(connection,saved['instrument_id'],order['ordered_at'],
                              allow_current_fallback=False) if due else None)
            net=amount-reduction
            targeted=targets.get(plan[index]['id'],0) if plan else 0
            used=min(payment,max(0,net-targeted));payment-=used
            used+=targeted
            bucket='undated' if not cut else 'current' if cut[:7]==period else 'future' if cut[:7]>period else 'overdue'
            entries.append(dict(due_date=due,period_date=cut,assigned_cents=amount,discount_cents=reduction,
                paid_cents=used,net_cents=net-used,bucket=bucket))
        # Preserve overpayments as a credit instead of silently dropping cents.
        if payment:entries[0]['net_cents']-=payment;entries[0]['paid_cents']+=payment
        groups[saved['instrument_id']]['rows'].append(dict(order_id=saved['id'],name=order['merchant'],
            assigned_cents=assigned,discount_cents=discount,paid_cents=paid,
            total_cents=assigned-discount-paid,entries=entries))
    for share in shares:
        if share['participant_role']!='PERSONAL' or share.get('order_id') or not share.get('purchase_id'):continue
        purchase=connection.execute('SELECT instrument_id FROM purchase WHERE id=?',(share['purchase_id'],)).fetchone()
        if not purchase or purchase['instrument_id'] not in groups:continue
        due=normal_due(connection,purchase['instrument_id'],share.get('source_date'))
        cut=normal_cut(connection,purchase['instrument_id'],share.get('source_date'),
                       allow_current_fallback=False)
        bucket='undated' if not cut else 'current' if cut[:7]==period else 'future' if cut[:7]>period else 'overdue'
        amount=share['sale_cents']-share['paid_cents']
        groups[purchase['instrument_id']]['rows'].append(dict(order_id=None,name=share['source_name'],
            assigned_cents=share['sale_cents'],discount_cents=0,paid_cents=share['paid_cents'],total_cents=amount,
            entries=[dict(due_date=due,period_date=cut,assigned_cents=share['sale_cents'],discount_cents=0,
                paid_cents=share['paid_cents'],net_cents=amount,bucket=bucket)]))
    for group in groups.values():
        rows=group['rows'];entries=[e for r in rows for e in r['entries']]
        for key in ('assigned_cents','discount_cents','paid_cents','total_cents'):
            group[key]=sum(r[key] for r in rows)
        for bucket in ('current','future','overdue','undated'):
            group[bucket+'_cents']=sum(e['net_cents'] for e in entries if e['bucket']==bucket)
        group['period_discount_cents']=sum(e['discount_cents'] for e in entries if e['bucket']=='current')
        group['undated_discount_cents']=sum(e['discount_cents'] for e in entries if e['bucket']=='undated')
        group['month_cents']=None if group['undated_cents'] else group['current_cents']
    selected=list(groups.values())
    return dict(period=period,groups=selected,**{key:sum(g[key] for g in selected) for key in
        ('assigned_cents','discount_cents','paid_cents','total_cents','current_cents','future_cents','overdue_cents','undated_cents','period_discount_cents','undated_discount_cents')},
        month_cents=None if any(g['month_cents'] is None for g in selected) else sum(g['month_cents'] for g in selected))
