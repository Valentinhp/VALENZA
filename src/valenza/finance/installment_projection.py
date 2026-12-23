"""Exact cents for proportional bank estimates; gross schedules stay separate."""


def split_cents(total, weights):
    denominator = sum(weights)
    if not denominator:
        return [0 for _ in weights]
    values = [total * weight // denominator for weight in weights]
    remainder = total - sum(values)
    priority = sorted(range(len(weights)), key=lambda i: (-(total * weights[i] % denominator), i))
    for index in priority[:remainder]:
        values[index] += 1
    return values


def person_installment_amounts(installments, allocations, user_id, available_cents):
    """Use saved bank amounts, including discounts and explicit plan corrections.

    Original shares allocate the bank schedule. Refund differences and family
    responsibility outside financing never inflate the scheduled installments.
    """
    people = sorted(allocations, key=lambda a: str(a['user_id']))
    weights = [a['amount_cents'] for a in people]
    position = next((i for i, a in enumerate(people) if a['user_id'] == user_id), None)
    if position is None:
        return [0 for _ in installments]
    bank_amounts = [i['principal_cents'] + i['interest_cents'] for i in installments]
    remaining = split_cents(sum(bank_amounts), weights)
    values = []
    for bank_amount in bank_amounts:
        portions = split_cents(bank_amount, remaining)
        values.append(portions[position])
        remaining = [budget - used for budget, used in zip(remaining, portions)]
    if sum(values) > available_cents:
        values = split_cents(available_cents, values)
    return values
