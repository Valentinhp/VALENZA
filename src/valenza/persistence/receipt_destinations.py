"""Explicit destinations from active audited receipts; legacy receipts remain FIFO."""
import json


def installment_destinations(repository):
    result = {}
    for row in repository.database.connection.execute(
        "SELECT a.new_value FROM audit_event a JOIN user_payment p ON p.id=a.entity_id "
        "WHERE a.action IN ('GLOBAL_RECEIPT_RECORDED','RECEIPT_DESTINATION_ASSIGNED') AND p.payment_status='ACTIVE'"):
        for receivable, targets in json.loads(row[0]).get('installment_targets', {}).items():
            for identity, amount in targets.items():
                result.setdefault(receivable, {})[identity] = result.get(receivable, {}).get(identity,0)+amount
    return result
