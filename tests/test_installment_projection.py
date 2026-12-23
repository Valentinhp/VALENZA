import pytest

from valenza.finance.installment_projection import person_installment_amounts, split_cents


@pytest.mark.parametrize('principal,count,weights', [
    (219110,4,[245455]), (9001,3,[3333,6667]), (123457,6,[1000,2000,7000]),
    (1,12,[1,1,1]), (0,3,[0,100]), (6,4,[3,3]),
])
def test_each_month_preserves_exact_bank_cents_across_people(principal, count, weights):
    each, extra = divmod(principal,count)
    installments = [dict(principal_cents=each+(i<extra),interest_cents=0) for i in range(count)]
    allocations = [dict(user_id=str(i),amount_cents=value) for i,value in enumerate(weights)]
    schedules = [person_installment_amounts(installments,allocations,str(i),principal+sum(weights)) for i in range(len(weights))]
    for i, installment in enumerate(installments):
        assert sum(s[i] for s in schedules) == installment['principal_cents']
    assert [sum(s) for s in schedules] == split_cents(principal,weights)


def test_discount_is_included_once_in_saved_bank_installments():
    installments = [dict(principal_cents=v,interest_cents=0) for v in (54778,54778,54777,54777)]
    result = person_installment_amounts(installments,[dict(user_id='owner',amount_cents=245455)],'owner',245455)
    assert result == [54778,54778,54777,54777]
    assert sum(result) == 219110
    assert 245455-sum(result) == 26345


def test_credit_reduces_available_share_without_repeating_refund_difference():
    result = person_installment_amounts([dict(principal_cents=10000,interest_cents=0)]*3,
        [dict(user_id='owner',amount_cents=30000)],'owner',1427)
    assert result == [476,476,475]
    assert split_cents(0,[1,2]) == [0,0]
