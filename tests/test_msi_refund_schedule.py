from test_product_refunds import repository, purchase_args
from test_msi_integration import DATES


def test_accreditation_reduces_every_month_and_reversal_restores(repository):
    args = purchase_args(status='PENDING')
    repository.create_order(**args)
    repository.link_order_to_msi('order', DATES)
    before = repository.list_installments('card')
    refund = repository.list_product_refunds('order')[0]['id']
    repository.confirm_product_refund(refund, '2026-10-11')
    after = repository.list_installments('card')
    assert sum(i['remaining_cents'] for i in after) == 35601
    assert all(a['remaining_cents'] < b['remaining_cents'] for a,b in zip(after,before))
    assert sum(i['refund_cents'] for i in after) == 18657
    repository.confirm_product_refund(refund, '2026-10-11')
    assert repository.list_installments('card') == after
    proposal = dict(args['product_refunds'][0])
    repository.update_product_refund(refund, proposal)
    assert [i['remaining_cents'] for i in repository.list_installments('card')] == [i['remaining_cents'] for i in before]


def test_wallet_credit_does_not_reduce_bank_schedule(repository):
    repository.create_order(**purchase_args(destination='wallet'))
    repository.link_order_to_msi('order', DATES)
    assert sum(i['remaining_cents'] for i in repository.list_installments('card')) == 54258


def test_paid_installment_is_preserved_and_month_filter_is_consistent(repository):
    repository.create_order(**purchase_args(status='PENDING'))
    repository.link_order_to_msi('order', DATES)
    first = repository.list_installments('card')[0]
    repository.record_institution_payment(payment_id='paid', instrument_id='card', paid_at='2026-11-30', amount_cents=first['remaining_cents'])
    repository.apply_institution_payment_to_installment(payment_id='paid', installment_id=first['id'], amount_cents=first['remaining_cents'])
    repository.confirm_product_refund(repository.list_product_refunds('order')[0]['id'], '2026-12-01')
    rows = repository.list_installments('card')
    assert rows[0]['remaining_cents'] == rows[0]['refund_cents'] == 0
    assert sum(i['remaining_cents'] for i in rows) == 35601-first['remaining_cents']
    assert sum(i['applied_cents'] for i in rows) == first['remaining_cents']
    for row in rows:
        assert row in repository.list_installments('card', row['period_key'])
