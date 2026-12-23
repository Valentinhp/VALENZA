"""Audited applications of bank payments to ordinary charges and movements."""
import json


def applications(repo):
    cleared={r['entity_id']:r['sequence'] for r in repo.database.connection.execute(
        "SELECT entity_id,MAX(rowid) sequence FROM audit_event WHERE action='BANK_CHARGE_APPLICATIONS_CLEARED' GROUP BY entity_id")}
    rows=[]
    for saved in repo.database.connection.execute(
        "SELECT a.rowid sequence,a.id,a.new_value,p.id payment_id,p.instrument_id FROM audit_event a "
        "JOIN institution_payment p ON p.id=a.entity_id WHERE a.action='BANK_CHARGE_PAYMENT_APPLIED' "
        "AND p.payment_status='ACTIVE' ORDER BY a.rowid"):
        if saved['sequence']>cleared.get(saved['payment_id'],0):
            rows.append(dict(json.loads(saved['new_value']),payment_id=saved['payment_id'],instrument_id=saved['instrument_id']))
    return rows


def payment_used(repo,payment_id):
    msi=repo.database.connection.execute(
        "SELECT COALESCE(SUM(amount_cents),0) FROM installment_payment_application WHERE payment_id=? AND application_status='ACTIVE'",
        (payment_id,)).fetchone()[0]
    return msi+sum(a['amount_cents'] for a in applications(repo) if a['payment_id']==payment_id)


def clear(repo,payment_id):
    from datetime import datetime,timezone
    with repo.database.transaction() as connection:
        if not connection.in_transaction:connection.execute('BEGIN IMMEDIATE')
        payment=connection.execute("SELECT id FROM institution_payment WHERE id=? AND payment_status='ACTIVE'",(payment_id,)).fetchone()
        if not payment:raise ValueError('El pago no está disponible.')
        previous=[dict(r) for r in connection.execute("SELECT * FROM installment_payment_application WHERE payment_id=? AND application_status='ACTIVE'",(payment_id,))]
        previous_charges=[a for a in applications(repo) if a['payment_id']==payment_id]
        ids=[r['installment_id'] for r in previous]
        connection.execute("UPDATE installment_payment_application SET application_status='REVERSED',reversed_at=?,reversed_by='desktop',reversal_reason='Corrección de destinos del pago' WHERE payment_id=? AND application_status='ACTIVE'",
                           (datetime.now(timezone.utc).isoformat(),payment_id))
        for identity in ids:repo._refresh_installment_payment_status(connection,identity)
        repo._insert_person_audit(connection,payment_id,'BANK_CHARGE_APPLICATIONS_CLEARED','desktop',dict(msi=previous,charges=previous_charges),
            dict(reason='Corrección de destinos; el pago real se conserva'),entity_type='institution_payment')


def apply(repo,*,payment_id,charge_key,amount_cents,expected_remaining=None,as_of=None):
    from datetime import date
    from .bank_periods import period_forecast
    if type(amount_cents) is not int or amount_cents<=0:
        raise ValueError('Introduce un importe positivo en centavos.')
    with repo.database.transaction() as connection:
        if not connection.in_transaction:connection.execute('BEGIN IMMEDIATE')
        payment=connection.execute("SELECT * FROM institution_payment WHERE id=? AND payment_status='ACTIVE'",(payment_id,)).fetchone()
        if not payment:raise ValueError('El pago no está disponible.')
        entry=next((e for e in period_forecast(repo,[payment['instrument_id']],as_of or date.today())['entries'] if e['charge_key']==charge_key),None)
        if not entry:raise ValueError('El cargo ya no está activo o pertenece a otra tarjeta.')
        if expected_remaining is not None and entry['remaining_cents']!=expected_remaining:
            raise ValueError('El pendiente cambió; revisa nuevamente.')
        if amount_cents>payment['amount_cents']-payment_used(repo,payment_id) or amount_cents>entry['remaining_cents']:
            raise ValueError('El importe supera el pago disponible o el pendiente del cargo.')
        if entry['kind']=='MSI':
            # Existing API owns the installment status/audit. No further writes
            # after this call, whose transaction commits the checked application.
            repo.apply_institution_payment_to_installment(payment_id=payment_id,installment_id=entry['installment_id'],amount_cents=amount_cents)
        else:
            repo._insert_person_audit(connection,payment_id,'BANK_CHARGE_PAYMENT_APPLIED','desktop',None,
                dict(charge_key=charge_key,amount_cents=amount_cents,due_date=entry['due_date']),entity_type='institution_payment')


def funding(repo):
    latest={}
    for row in repo.database.connection.execute(
        "SELECT a.entity_id,a.new_value FROM audit_event a JOIN institution_payment p ON p.id=a.entity_id "
        "WHERE a.action='BANK_PAYMENT_FUNDING' AND p.payment_status='ACTIVE' ORDER BY a.rowid"):
        latest[row['entity_id']]=json.loads(row['new_value'])['family_cents']
    return latest


def family_received(repo,members):
    connection=repo.database.connection
    return sum(connection.execute(
        "SELECT COALESCE(SUM(a.amount_cents),0) FROM receipt_application a JOIN user_payment p ON p.id=a.payment_id "
        "JOIN receivable r ON r.id=a.receivable_id LEFT JOIN order_record o ON o.id=r.order_id "
        "LEFT JOIN purchase u ON u.id=r.purchase_id WHERE p.payment_status='ACTIVE' AND a.application_status='ACTIVE' "
        "AND r.participant_role='FAMILY' AND COALESCE(o.instrument_id,u.instrument_id)=?",(member,)).fetchone()[0]
        for member in set(members))


def set_funding(repo,payment_id,family_cents):
    if type(family_cents) is not int or family_cents<0:raise ValueError('Revisa el dinero familiar utilizado.')
    with repo.database.transaction() as connection:
        if not connection.in_transaction:connection.execute('BEGIN IMMEDIATE')
        payment=connection.execute("SELECT * FROM institution_payment WHERE id=? AND payment_status='ACTIVE'",(payment_id,)).fetchone()
        if not payment or family_cents>payment['amount_cents']:raise ValueError('El dinero familiar no puede superar el pago.')
        # Determine current shared bank account through public comparisons.
        account=next(a for a in repo.list_bank_comparisons() if payment['instrument_id'] in a['members'])
        saved=funding(repo)
        used=sum(saved.get(p['id'],0) for member in account['members'] for p in repo.list_institution_payments(member) if p['id']!=payment_id)
        if family_cents+used>family_received(repo,account['members']):
            raise ValueError('El importe supera los abonos familiares disponibles para esta cuenta.')
        repo._insert_person_audit(connection,payment_id,'BANK_PAYMENT_FUNDING','desktop',None,
            dict(family_cents=family_cents),entity_type='institution_payment')
