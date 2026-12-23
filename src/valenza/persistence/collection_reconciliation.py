"""Read-only reconciliation of existing participations, never new debt/quotas."""
import json


def undistributed_applications(repository):
    """Only new, explicitly audited residual applications; reversed cash is excluded."""
    amounts = {}
    for row in repository.database.connection.execute(
            "SELECT a.entity_id,a.new_value FROM audit_event a JOIN user_payment p ON p.id=a.entity_id "
            "WHERE a.action='GLOBAL_RECEIPT_RECORDED' AND p.payment_status='ACTIVE'"):
        value = json.loads(row['new_value'])
        if not value.get('include_undistributed'):
            continue
        # Audit identifies the same receipt and canonical participation, not new debt.
        for identity, detail in value.get('reconciliation', {}).items():
            payment = repository.database.connection.execute(
                "SELECT ra.amount_cents FROM receipt_application ra JOIN user_payment p ON p.id=ra.payment_id "
                "WHERE ra.receivable_id=? AND p.id=? AND ra.application_status='ACTIVE' AND p.payment_status='ACTIVE'",
                (identity,row['entity_id'])).fetchone()
            amount = detail.get('included_undistributed_cents',0)
            if payment and isinstance(amount,int) and 0 <= amount <= payment['amount_cents']:
                amounts[identity] = amounts.get(identity,0)+amount
    return amounts


def reconcile_collections(repository, *, as_of=None):
    monthly = repository.collection_monthly_summaries(as_of=as_of)
    identities = {r['id']: dict(r) for r in repository.database.connection.execute(
        'SELECT o.id,o.instrument_id,o.purchase_mode,i.alias FROM order_record o '
        'JOIN payment_instrument i ON i.id=o.instrument_id')}
    historical = {r['id']: dict(r) for r in repository.database.connection.execute(
        "SELECT p.id,p.instrument_id,'CASH' purchase_mode,i.alias FROM purchase p "
        'JOIN payment_instrument i ON i.id=p.instrument_id')}
    result = {}
    for share in repository.list_collection_items():
        bucket = monthly[share['receivable_id']]
        remaining = int(share['remaining_cents'])
        distributed = sum(bucket[k] for k in ('current_cents','overdue_cents','future_cents','undated_cents'))
        inconsistent = remaining < 0 or distributed < 0 or distributed > remaining or any(
            bucket[k] < 0 for k in ('current_cents','overdue_cents','future_cents','undated_cents'))
        identity = identities.get(share.get('order_id')) or historical.get(share.get('purchase_id')) or {}
        result[share['receivable_id']] = dict(bucket, distributed_cents=distributed,
            undistributed_cents=remaining-distributed if not inconsistent else 0,
            reconciliation_difference_cents=remaining-distributed, inconsistent=inconsistent,
            instrument_id=identity.get('instrument_id'), alias=identity.get('alias','Medio por identificar'),
            modality='MSI' if bucket['is_msi'] else 'Compra normal')
    return result
