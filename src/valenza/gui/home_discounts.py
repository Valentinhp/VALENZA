"""Recognize each purchase's full savings once, in its statement-cut month."""
from valenza.persistence.bank_periods import normal_cut


def home_discounts(repository, as_of, instrument_id=None):
    period = as_of.strftime('%Y-%m')
    entries = []
    for saved in repository.database.connection.execute(
        "SELECT o.id,o.ordered_at,o.instrument_id,o.discount_cents,i.instrument_type "
        "FROM order_record o JOIN payment_instrument i ON i.id=o.instrument_id "
        "WHERE o.order_status='ACTIVE' AND o.discount_cents>0 "
        "AND (? IS NULL OR o.instrument_id=?)", (instrument_id,instrument_id)):
        credit = saved['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE')
        cut = normal_cut(repository.database.connection,saved['instrument_id'],saved['ordered_at']) if credit else None
        # Savings are already earned on the purchase. Missing banking rules must
        # not hide them; retain the purchase month as an explicit provisional basis.
        when = cut or saved['ordered_at']
        if when and when[:7] == period:
            entries.append(dict(order_id=saved['id'],amount_cents=saved['discount_cents'],
                                period_date=when,provisional=credit and cut is None))
    return dict(period=period,current_cents=sum(e['amount_cents'] for e in entries),
                provisional_cents=sum(e['amount_cents'] for e in entries if e['provisional']),entries=entries)
