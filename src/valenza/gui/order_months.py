"""Filter data for orders, based on their actual payment schedule."""
from valenza.persistence.bank_periods import normal_cut, installment_cut


def payment_months(repository,order):
    installments=repository.database.connection.execute(
        'SELECT i.due_date FROM installment i JOIN financing_plan f ON f.id=i.plan_id WHERE f.order_id=?',
        (order['id'],)).fetchall()
    if installments:return {installment_cut(repository.database.connection,order['id'],i['due_date'])[:7] for i in installments if i['due_date']}
    if order['purchase_mode']=='MSI':return set()
    instrument=next((i for i in repository.list_all_instruments() if i['id']==order['instrument_id']),None)
    due=normal_cut(repository.database.connection,order['instrument_id'],order['ordered_at']) if instrument and instrument['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE') else order['ordered_at']
    return {due[:7]} if due else set()
