from datetime import date,datetime
import pytest
from PySide6.QtCore import QDate
from test_product_refunds import repository
from test_bank_period_experience import calendar,purchase
from valenza.persistence.bank_allocations import apply,payment_used,set_funding
from valenza.gui.bank_payment_summary import bank_payment_summary


def seed(repo):
    calendar(repo);purchase(repo,key='normal',amount=100000,purchased='2026-09-25')
    repo.record_institution_payment(payment_id='payment',instrument_id='card',amount_cents=40000,paid_at='2026-10-20')


def test_settle_people_after_manual_payment_does_not_repeat_bank_payment(repository):
    from valenza.gui.app import MainWindow, create_application
    repo = repository
    seed(repo)
    repo.update_institution_payment('payment', paid_at='2026-10-20', amount_cents=100000)
    apply(repo, payment_id='payment', charge_key='NORMAL:normal', amount_cents=100000)
    app = create_application([])
    window = MainWindow(database=repo.database, test_mode=True)
    try:
        panel = window.person_receipt_panel
        panel.instrument.setCurrentIndex(panel.instrument.findData('card'))
        panel.period.setDate(QDate(2026, 10, 1))
        assert panel.month_settlement.text() == 'Marcar todo como pagado'
        panel.month_settlement.click()
        assert repo.count('institution_payment') == 1
        assert repo.count('user_payment') == 1
        assert panel.month_settlement.text() == 'Pagado'
        assert not panel.month_settlement.isEnabled()
    finally:
        window.database = None
        window.close()
        app.processEvents()


@pytest.mark.parametrize('assigned,pending,review,label,enabled', [
    (500, 0, True, 'Por revisar', False),
    (0, 0, False, 'Sin cargos', False),
    (500, 0, False, 'Pagado', False),
    (500, 300, False, 'Marcar todo como pagado', True),
])
def test_month_action_states(assigned, pending, review, label, enabled):
    from valenza.gui.month_settlement import MonthBalance
    action = MonthBalance(assigned, pending, review=review).action(['card'])
    assert (action.label, action.enabled) == (label, enabled)


def test_normal_applications_reduce_only_cut_month_and_reverse(repository):
    repo=repository;seed(repo)
    apply(repo,payment_id='payment',charge_key='NORMAL:normal',amount_cents=40000,expected_remaining=100000)
    row=bank_payment_summary(repo,date(2026,10,1))['rows'][0]
    assert row['calculated_cents']==60000 and row['paid_cents']==40000
    assert payment_used(repo,'payment')==40000
    assert bank_payment_summary(repo,date(2026,11,1))['rows'][0]['calculated_cents']==0
    with pytest.raises(ValueError):apply(repo,payment_id='payment',charge_key='NORMAL:normal',amount_cents=1)
    with pytest.raises(ValueError):repo.update_institution_payment('payment',paid_at='2026-10-20',amount_cents=30000)
    repo.cancel_institution_payment('payment',reason='Prueba')
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['calculated_cents']==100000


def test_msi_cannot_reuse_money_already_applied_to_normal_charge(repository):
    repo=repository;seed(repo)
    purchase(repo,key='msi',amount=120000,dates=('2026-10-10','2026-11-10'))
    apply(repo,payment_id='payment',charge_key='NORMAL:normal',amount_cents=40000)
    with pytest.raises(ValueError):repo.apply_institution_payment_to_installment(payment_id='payment',installment_id='plan:msi-1',amount_cents=1)


def test_payment_destinations_can_be_corrected_without_deleting_real_payment(repository):
    from valenza.persistence.bank_allocations import clear
    repo=repository;seed(repo)
    apply(repo,payment_id='payment',charge_key='NORMAL:normal',amount_cents=40000)
    clear(repo,'payment')
    assert payment_used(repo,'payment')==0
    assert repo.count('institution_payment')==1
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['forecast']['pending_identified_cents']==100000
    apply(repo,payment_id='payment',charge_key='NORMAL:normal',amount_cents=30000)
    assert payment_used(repo,'payment')==30000


def test_msi_destination_can_be_cleared_and_reapplied(repository):
    from valenza.persistence.bank_allocations import clear
    repo=repository;seed(repo)
    purchase(repo,key='msi',amount=120000,dates=('2026-10-10','2026-11-10'))
    apply(repo,payment_id='payment',charge_key='MSI:plan:msi-1',amount_cents=20000)
    clear(repo,'payment')
    apply(repo,payment_id='payment',charge_key='MSI:plan:msi-1',amount_cents=10000)
    assert payment_used(repo,'payment')==10000
    assert next(i for i in repo.list_installments('card') if i['id']=='plan:msi-1')['remaining_cents']==50000


def test_official_snapshot_does_not_double_subtract_payments(repository):
    repo=repository;seed(repo)
    apply(repo,payment_id='payment',charge_key='NORMAL:normal',amount_cents=10000)
    repo.record_bank_balance('card',90000,datetime.now().astimezone().isoformat(),balance_type='NO_INTEREST',period='2026-10')
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['bank_cents']==90000
    apply(repo,payment_id='payment',charge_key='NORMAL:normal',amount_cents=30000)
    # Assigning money that was already paid before the query must not subtract it again.
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['bank_cents']==90000
    repo.record_institution_payment(payment_id='new',instrument_id='card',amount_cents=30000,paid_at='2026-10-23')
    apply(repo,payment_id='new',charge_key='NORMAL:normal',amount_cents=30000)
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['bank_cents']==60000


def test_family_money_already_used_is_not_available_twice(repository):
    repo=repository;calendar(repo)
    repo.create_order(order_id='family',ordered_at='2026-09-25',merchant='Familia',instrument_id='card',
        original_cents=100000,charged_cents=100000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':50000},{'user_id':'mama','amount_cents':50000}))
    repo.record_receipt(payment_id='family-cash',receivable_id='order:family:mama',amount_cents=40000,received_at='2026-10-19')
    repo.record_institution_payment(payment_id='payment',instrument_id='card',amount_cents=30000,paid_at='2026-10-20')
    apply(repo,payment_id='payment',charge_key='NORMAL:family',amount_cents=30000)
    set_funding(repo,'payment',30000)
    row=bank_payment_summary(repo,date(2026,10,1))['rows'][0]
    assert row['family_available_cents']==10000
    assert row['own_needed_cents']==60000
    with pytest.raises(ValueError):set_funding(repo,'payment',40000)


def test_legacy_query_keeps_reference_but_requests_updated_payment_snapshot(repository):
    import json
    repo=repository;seed(repo)
    repo.record_bank_balance('card',90000,datetime.now().astimezone().isoformat(),balance_type='NO_INTEREST',period='2026-10')
    audit=repo.database.connection.execute("SELECT id,new_value FROM audit_event WHERE action='BANK_BALANCE_QUERIED'").fetchone()
    value=json.loads(audit['new_value']);value.pop('payment_snapshot')
    repo.database.connection.execute('UPDATE audit_event SET new_value=? WHERE id=?',(json.dumps(value),audit['id']))
    repo.database.connection.commit()
    row=bank_payment_summary(repo,date(2026,10,1))['rows'][0]
    assert row['bank_cents']==90000 and row['month_cents'] is None
    assert row['difference_cents'] is None


def test_home_and_cards_use_same_month_view(repository):
    from valenza.gui.app import MainWindow,create_application
    repo=repository;seed(repo);app=create_application([])
    window=MainWindow(database=repo.database,test_mode=True)
    window._forecast_period='2026-10';window._refresh_dashboard();window._refresh_cards()
    assert window.dashboard_bank_payments.data==window.cards_month_bank.data
    window.show();app.processEvents()
    assert window.dashboard_debt.isVisible()
    window.database=None;window.close();app.processEvents()


def test_one_click_settles_only_the_selected_bank_and_person_months(repository):
    repo=repository
    repo.save_instrument_calendar(calendar_id='month-calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=15,due_day=25)
    repo.create_order(order_id='selected',ordered_at='2026-10-01',merchant='Mes seleccionado',instrument_id='card',
        original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}))
    repo.create_order(order_id='next',ordered_at='2026-10-16',merchant='Mes siguiente',instrument_id='card',
        original_cents=8000,discount_cents=0,charged_cents=8000,
        allocations=({'user_id':'owner','amount_cents':3000},{'user_id':'mama','amount_cents':5000}))

    before_bank=repo.count('institution_payment')
    before_receipts=repo.count('user_payment')
    result=repo.record_bank_month_settlement(settlement_id='month-operation',instrument_id='card',
        period='2026-10',bank_amount_cents=10000,paid_at='2026-10-20')

    assert result['bank_amount_cents']==10000
    assert result['family_amount_cents']==10000 and result['family_people']==2
    assert repo.count('institution_payment')==before_bank+1
    assert repo.count('user_payment')==before_receipts+2
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['month_cents']==0
    monthly=repo.collection_monthly_summaries(as_of=date(2026,10,1))
    assert monthly['order:selected:owner']['current_cents']==0
    assert monthly['order:selected:mama']['current_cents']==0
    assert monthly['order:next:mama']['future_cents']==5000

    repeated=repo.record_bank_month_settlement(settlement_id='month-operation',instrument_id='card',
        period='2026-10',bank_amount_cents=10000,paid_at='2026-10-20')
    assert repeated['already_recorded']
    assert repo.count('institution_payment')==before_bank+1
    assert repo.count('user_payment')==before_receipts+2


def test_collections_button_registers_only_people_for_selected_month(repository):
    repo=repository
    repo.save_instrument_calendar(calendar_id='month-calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=15,due_day=25)
    repo.create_order(order_id='selected',ordered_at='2026-10-01',merchant='Mes seleccionado',instrument_id='card',
        original_cents=10000,discount_cents=0,charged_cents=10000,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}))
    repo.create_order(order_id='next',ordered_at='2026-10-16',merchant='Mes siguiente',instrument_id='card',
        original_cents=8000,discount_cents=0,charged_cents=8000,
        allocations=({'user_id':'owner','amount_cents':3000},{'user_id':'mama','amount_cents':5000}))

    from valenza.gui.app import MainWindow,create_application
    app=create_application([])
    window=MainWindow(database=repo.database,test_mode=True)
    panel=window.person_receipt_panel
    panel.instrument.setCurrentIndex(panel.instrument.findData('card'))
    panel.period.setDate(QDate(2026,10,1))
    before_bank=repo.count('institution_payment')
    before_receipts=repo.count('user_payment')
    panel.month_settlement.click()

    assert repo.count('institution_payment')==before_bank
    assert repo.count('user_payment')==before_receipts+2
    assert '10/2026 saldado' in panel.feedback.text()
    assert panel.month_settlement.text() == 'Pagado'
    assert not panel.month_settlement.isEnabled()
    assert repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:selected:mama']['current_cents']==0
    assert repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:next:mama']['future_cents']==5000
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['month_cents']==10000
    window.database=None
    window.close();app.processEvents()


def test_one_click_msi_payment_targets_the_selected_cut_only(repository):
    repo=repository
    repo.save_instrument_calendar(calendar_id='msi-calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=20,due_day=10)
    repo.create_order(order_id='selected-msi',ordered_at='2026-09-05',merchant='MSI seleccionado',instrument_id='card',
        original_cents=100000,discount_cents=0,charged_cents=100000,
        allocations=({'user_id':'owner','amount_cents':40000},{'user_id':'mama','amount_cents':60000}),
        purchase_mode='MSI',financing_specs=('2026-10-10','2026-11-10'))

    before=repo.collection_monthly_summaries(as_of=date(2026,10,1))
    assert before['order:selected-msi:owner']['current_cents']==20000
    assert before['order:selected-msi:mama']['current_cents']==30000
    repo.record_bank_month_settlement(settlement_id='msi-month',instrument_id='card',
        period='2026-10',bank_amount_cents=50000,paid_at='2026-10-20')

    after=repo.collection_monthly_summaries(as_of=date(2026,10,1))
    assert after['order:selected-msi:owner']['current_cents']==0
    assert after['order:selected-msi:mama']['current_cents']==0
    assert after['order:selected-msi:owner']['overdue_cents']==20000
    assert after['order:selected-msi:mama']['overdue_cents']==30000
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['month_cents']==0


def test_person_month_settlement_pays_only_selected_person_orders_and_is_idempotent(repository):
    repo=repository
    repo.save_instrument_calendar(calendar_id='person-month-calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=15,due_day=25)
    repo.create_order(order_id='selected',ordered_at='2026-10-01',merchant='Pedido elegido',instrument_id='card',
        original_cents=10000,charged_cents=10000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}))
    repo.create_order(order_id='owner-only',ordered_at='2026-10-02',merchant='Otro pedido',instrument_id='card',
        original_cents=3000,charged_cents=3000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':3000},))
    repo.create_order(order_id='next',ordered_at='2026-10-16',merchant='Mes siguiente',instrument_id='card',
        original_cents=8000,charged_cents=8000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':3000},{'user_id':'mama','amount_cents':5000}))

    before_bank=repo.count('institution_payment')
    before_receipts=repo.count('user_payment')
    result=repo.record_person_month_settlement(settlement_id='person-month',instrument_id='card',
        user_id='mama',period='2026-10',expected_bank_amount_cents=10000,
        expected_person_amount_cents=6000,paid_at='2026-10-20')

    assert result['bank_amount_cents']==10000
    assert result['person_amount_cents']==6000
    assert repo.count('institution_payment')==before_bank+1
    assert repo.count('user_payment')==before_receipts+1
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['month_cents']==3000
    monthly=repo.collection_monthly_summaries(as_of=date(2026,10,1))
    assert monthly['order:selected:mama']['current_cents']==0
    assert monthly['order:selected:owner']['current_cents']==4000
    assert monthly['order:owner-only:owner']['current_cents']==3000
    assert monthly['order:next:mama']['future_cents']==5000

    repeated=repo.record_person_month_settlement(settlement_id='person-month',instrument_id='card',
        user_id='mama',period='2026-10',expected_bank_amount_cents=10000,
        expected_person_amount_cents=6000,paid_at='2026-10-20')
    assert repeated['already_recorded']
    assert repo.count('institution_payment')==before_bank+1
    assert repo.count('user_payment')==before_receipts+1


def test_person_month_button_settles_only_selected_person(repository,monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    from valenza.gui.app import MainWindow,create_application

    repo=repository
    repo.save_instrument_calendar(calendar_id='person-month-calendar',instrument_id='card',
        effective_from='2026-01-01',closing_day=15,due_day=25)
    repo.create_order(order_id='selected',ordered_at='2026-10-01',merchant='Pedido elegido',instrument_id='card',
        original_cents=10000,charged_cents=10000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}))
    repo.create_order(order_id='owner-only',ordered_at='2026-10-02',merchant='Otro pedido',instrument_id='card',
        original_cents=3000,charged_cents=3000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':3000},))
    app=create_application([])
    window=MainWindow(database=repo.database,test_mode=True)
    panel=window.person_receipt_panel
    panel.instrument.setCurrentIndex(panel.instrument.findData('card'))
    panel.person.setCurrentIndex(panel.person.findData('mama'))
    panel.period.setDate(QDate(2026,10,1))
    monkeypatch.setattr(QMessageBox,'question',lambda *args,**kwargs:QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(window,'_show_information',lambda *_:None)

    panel.full_payment.click()

    assert repo.count('institution_payment')==0
    assert repo.count('user_payment')==1
    assert repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:selected:mama']['current_cents']==0
    assert repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:selected:owner']['current_cents']==4000
    assert repo.collection_monthly_summaries(as_of=date(2026,10,1))['order:owner-only:owner']['current_cents']==3000
    window.database=None
    window.close();app.processEvents()


def test_person_month_settlement_rolls_back_bank_payment_if_person_receipt_fails(repository):
    repo=repository
    calendar(repo)
    repo.create_order(order_id='selected',ordered_at='2026-09-25',merchant='Pedido elegido',instrument_id='card',
        original_cents=10000,charged_cents=10000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':4000},{'user_id':'mama','amount_cents':6000}))
    before=(repo.count('institution_payment'),repo.count('user_payment'),repo.count('audit_event'))
    repo.database.connection.execute(
        "CREATE TRIGGER person_settlement_failure BEFORE INSERT ON receipt_application "
        "WHEN NEW.receivable_id='order:selected:mama' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")

    with pytest.raises(Exception):
        repo.record_person_month_settlement(settlement_id='person-month-rollback',instrument_id='card',
            user_id='mama',period='2026-10',expected_bank_amount_cents=10000,
            expected_person_amount_cents=6000,paid_at='2026-10-20')

    assert (repo.count('institution_payment'),repo.count('user_payment'),repo.count('audit_event'))==before
    assert bank_payment_summary(repo,date(2026,10,1))['rows'][0]['month_cents']==10000


def test_month_settlement_mismatch_and_receipt_failure_roll_back_everything(repository):
    repo=repository
    calendar(repo)
    repo.create_order(order_id='family-month',ordered_at='2026-09-25',merchant='Familia',instrument_id='card',
        original_cents=100000,charged_cents=100000,discount_cents=0,
        allocations=({'user_id':'owner','amount_cents':50000},{'user_id':'mama','amount_cents':50000}))
    before=(repo.count('institution_payment'),repo.count('user_payment'),repo.count('audit_event'))
    with pytest.raises(ValueError,match='no coincide'):
        repo.record_bank_month_settlement(settlement_id='wrong-amount',instrument_id='card',
            period='2026-10',bank_amount_cents=99999,paid_at='2026-10-20')
    assert (repo.count('institution_payment'),repo.count('user_payment'),repo.count('audit_event'))==before

    repo.database.connection.execute(
        "CREATE TRIGGER settlement_failure BEFORE INSERT ON receipt_application "
        "WHEN NEW.receivable_id='order:family-month:mama' BEGIN SELECT RAISE(ABORT,'synthetic failure'); END")
    with pytest.raises(Exception):
        repo.record_bank_month_settlement(settlement_id='rollback',instrument_id='card',
            period='2026-10',bank_amount_cents=100000,paid_at='2026-10-20')
    assert (repo.count('institution_payment'),repo.count('user_payment'),repo.count('audit_event'))==before
