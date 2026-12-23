"""Read-only family month breakdown, retaining original receipts."""
from valenza.finance.installment_projection import split_cents
from valenza.persistence.collection_periods import participation_cut
from valenza.persistence.bank_periods import installment_cut


def account_entries(repository, as_of, instrument_id=None):
    from valenza.persistence.collection_reconciliation import undistributed_applications
    residual_paid = undistributed_applications(repository)
    from valenza.gui.home_card_commitments import scoped_shares
    shares = scoped_shares(repository, instrument_id)
    buckets = repository.collection_reconciliation(as_of=as_of)
    obligations = repository.upcoming_obligations(participations=shares)
    period = as_of.strftime('%Y-%m')
    result = []
    for share in shares:
        row = dict(share, monthly=buckets[share['receivable_id']], month_period=period)
        previous = {}
        order = repository.get_order(share['order_id']) if share.get('order_id') else None
        installments = order.get('installments', []) if order else []
        if installments and share['participant_role'] in ('FAMILY','PERSONAL'):
            amount = max(0,share['sale_cents']-repository.refund_difference_cents(share['order_id'],share['user_id'])
                          -residual_paid.get(share['receivable_id'],0))
            scheduled = split_cents(amount,[1]*len(installments))
            row['month_assigned_cents'] = sum(v for i,v in zip(installments,scheduled)
                if i['due_date'] and installment_cut(repository.database.connection,share['order_id'],i['due_date'])[:7]==period)
            for item in obligations:
                if (item['kind']=='MSI' and item['source_id']==share['order_id']
                    and item['user_id']==share['user_id'] and item['period_date'] and item['period_date'][:7]<period):
                    key = item['period_date'][:7]
                    previous[key]=previous.get(key,0)+item['amount_cents']
        elif not installments:
            due=participation_cut(repository,share)
            row['month_assigned_cents'] = max(0,share['sale_cents']) if due and due[:7]==period else 0
            if due and due[:7]<period and row['monthly']['overdue_cents']:
                previous[due[:7]]=row['monthly']['overdue_cents']
        if 'month_assigned_cents' in row:
            row['month_paid_cents']=max(0,row['month_assigned_cents']-row['monthly']['current_cents'])
        row['previous_months']=previous
        result.append(row)
    return result
