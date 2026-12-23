from __future__ import annotations

import json
from contextlib import nullcontext
from calendar import monthrange
from datetime import date, datetime, timezone
from uuid import uuid4

from valenza.finance.models import AllocationMethod, ProductLine, RefundEvent
from valenza.finance.rules import allocate_line_shares, validate_refund_event
from valenza.finance.installment_projection import person_installment_amounts

from .database import LocalDatabase


class FinanceRepository:
    def __init__(self, database: LocalDatabase):
        self.database = database

    def search_records(self, query, *, limit=5, budget_ms=180):
        from valenza.persistence.search import search_records
        return search_records(self, query, limit=limit, budget_ms=budget_ms)

    def add_person(self, person_id: str, name: str, *, is_owner: bool = False) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT INTO person(id, name, is_owner) VALUES (?, ?, ?)",
                (person_id, name, int(is_owner)),
            )

    def save_subscription(self, *, subscription_id, name, amount_cents, instrument_id,
                          next_due, allocations, expected_revision=None, actor='desktop',
                          reduce_posted_surcharges=False,expected_surcharge_state=None):
        next_due = self._required_iso_date(next_due, 'El próximo cobro')
        if not name.strip() or type(amount_cents) is not int or amount_cents <= 0:
            raise ValueError('Indica nombre e importe positivo de la suscripción.')
        if reduce_posted_surcharges and self.database.connection.in_transaction:
            raise ValueError('Finaliza la operación actual antes de actualizar recargos anteriores.')
        with self.database.transaction() as connection:
            if reduce_posted_surcharges:connection.execute('BEGIN IMMEDIATE')
            old = connection.execute('SELECT * FROM subscription WHERE id=?', (subscription_id,)).fetchone()
            if old and (old['status'] == 'CANCELLED' or expected_revision != old['revision']):
                raise ValueError('La suscripción cambió o está cancelada; vuelve a seleccionarla.')
            if not connection.execute('SELECT 1 FROM payment_instrument WHERE id=? AND active=1', (instrument_id,)).fetchone():
                raise ValueError('Selecciona una cuenta activa.')
            people = {p['id']: p for p in self.list_people()}
            seen = set()
            for item in allocations:
                person = people.get(item['user_id'])
                amount, fee = item['amount_cents'], item.get('surcharge_cents', 0)
                if not person or not person['active'] or item['user_id'] in seen:
                    raise ValueError('Selecciona personas activas sin repetirlas.')
                if type(amount) is not int or type(fee) is not int or min(amount, fee) < 0:
                    raise ValueError('Los repartos y recargos deben ser importes no negativos.')
                if person['is_owner'] and fee:
                    raise ValueError('Yo no puede tener un recargo familiar.')
                if not amount and fee:
                    raise ValueError('Un recargo requiere una participación positiva.')
                seen.add(item['user_id'])
            if sum(a['amount_cents'] for a in allocations) != amount_cents or not any(people[p]['is_owner'] for p in seen):
                raise ValueError('El reparto debe sumar el importe e incluir Yo, aunque sea con cero.')
            if reduce_posted_surcharges and old:
                from .subscription_fees import preview,apply
                plan=preview(self,subscription_id,{a['user_id']:a.get('surcharge_cents',0) for a in allocations})
                if expected_surcharge_state is not None and plan['token']!=expected_surcharge_state:
                    raise ValueError('Los cargos, abonos o el recuento cambiaron; revisa nuevamente el desglose antes de guardar.')
                apply(self,plan,actor)
            day = date.fromisoformat(next_due).day
            # Preserve a 29/30/31 anchor when a clamped February date is unchanged.
            if old and old['next_due'] == next_due:
                day = old['billing_day']
            if old:
                connection.execute('UPDATE subscription SET name=?,amount_cents=?,instrument_id=?,next_due=?,billing_day=?,revision=revision+1 WHERE id=?',
                                   (name.strip(), amount_cents, instrument_id, next_due, day, subscription_id))
                connection.execute('DELETE FROM subscription_allocation WHERE subscription_id=?', (subscription_id,))
            else:
                connection.execute('INSERT INTO subscription(id,name,amount_cents,instrument_id,next_due,billing_day) VALUES (?,?,?,?,?,?)',
                                   (subscription_id, name.strip(), amount_cents, instrument_id, next_due, day))
            connection.executemany('INSERT INTO subscription_allocation VALUES (?,?,?,?)',
                                  [(subscription_id,a['user_id'],a['amount_cents'],a.get('surcharge_cents',0)) for a in allocations])
            self._insert_person_audit(connection, subscription_id, 'SUBSCRIPTION_SAVED', actor,
                                      dict(old) if old else None, dict(name=name.strip(), amount_cents=amount_cents,
                                      instrument_id=instrument_id, next_due=next_due, allocations=allocations), entity_type='subscription')

    def list_subscriptions(self):
        result = []
        collections = self.list_collection_items()
        for row in self.database.connection.execute('SELECT s.*,p.alias FROM subscription s JOIN payment_instrument p ON p.id=s.instrument_id ORDER BY s.next_due,s.name'):
            item = dict(row)
            item['allocations'] = [dict(a) for a in self.database.connection.execute('SELECT a.*,p.name,p.is_owner FROM subscription_allocation a JOIN person p ON p.id=a.user_id WHERE subscription_id=? ORDER BY p.is_owner DESC,p.name', (row['id'],))]
            item['charges'] = [dict(c) for c in self.database.connection.execute('SELECT c.*,o.order_status,o.charged_cents FROM subscription_charge c JOIN order_record o ON o.id=c.order_id WHERE subscription_id=? ORDER BY cycle_date DESC', (row['id'],))]
            ids = {c['order_id'] for c in item['charges']}
            item['family_pending_cents'] = sum(c['remaining_cents'] for c in collections if c.get('order_id') in ids and c['participant_role'] == 'FAMILY')
            result.append(item)
        return result

    def set_subscription_status(self, subscription_id, status, *, actor='desktop'):
        if status not in {'ACTIVE','PAUSED','CANCELLED'}:
            raise ValueError('Estado de suscripción inválido.')
        with self.database.transaction() as connection:
            old = connection.execute('SELECT status FROM subscription WHERE id=?', (subscription_id,)).fetchone()
            if not old or old['status'] == 'CANCELLED':
                raise ValueError('La suscripción no existe o ya está cancelada.')
            connection.execute('UPDATE subscription SET status=?,revision=revision+1 WHERE id=?', (status,subscription_id))
            self._insert_person_audit(connection,subscription_id,'SUBSCRIPTION_STATUS',actor,dict(old),dict(status=status),entity_type='subscription')

    def record_subscription_charge(self, subscription_id, *, cycle_date, order_id=None,
                                   charged_at=None, actor='desktop'):
        cycle_date = self._required_iso_date(cycle_date, 'La fecha del ciclo')
        with self.database.transaction() as connection:
            subscription = connection.execute('SELECT * FROM subscription WHERE id=?', (subscription_id,)).fetchone()
            if not subscription or subscription['status'] != 'ACTIVE':
                raise ValueError('La suscripción debe estar activa.')
            if cycle_date != subscription['next_due']:
                raise ValueError('El ciclo ya fue registrado o cambió; revisa el próximo cobro.')
            if connection.execute('SELECT 1 FROM subscription_charge WHERE subscription_id=? AND cycle_date=?', (subscription_id,cycle_date)).fetchone():
                raise ValueError('Este ciclo ya tiene un cargo vinculado.')
            allocations = [dict(a) for a in connection.execute('SELECT * FROM subscription_allocation WHERE subscription_id=?', (subscription_id,))]
            expected = {a['user_id']: a['amount_cents'] for a in allocations if a['amount_cents']}
            if order_id:
                order = self.get_order(order_id)
                if not order or order['order_status'] != 'ACTIVE' or order['instrument_id'] != subscription['instrument_id']:
                    raise ValueError('El pedido debe estar activo y usar la cuenta de la suscripción.')
                if order['charged_cents'] != subscription['amount_cents'] or order['original_cents'] != subscription['amount_cents'] or order['discount_cents'] or order['purchase_mode'] != 'CASH' or self.list_product_refunds(order_id):
                    raise ValueError('El importe o modalidad no coincide; no se inventarán ajustes.')
                if connection.execute('SELECT 1 FROM subscription_charge WHERE order_id=?', (order_id,)).fetchone():
                    raise ValueError('El pedido ya está vinculado a una suscripción.')
                actual = {p['user_id']:p['sale_cents'] for p in self.list_collection_items() if p.get('order_id') == order_id and p['sale_cents']}
                if actual != expected:
                    raise ValueError('El reparto vigente del pedido no coincide con la suscripción; corrígelo explícitamente antes de vincular.')
            else:
                charged_at = self._required_iso_date(charged_at, 'La fecha del cargo real')
                order_id = str(uuid4())
                self.create_order(order_id=order_id, ordered_at=charged_at, merchant=subscription['name'],
                                  instrument_id=subscription['instrument_id'], original_cents=subscription['amount_cents'],
                                  discount_cents=0, charged_cents=subscription['amount_cents'], allocations=tuple(allocations),
                                  concepts=[dict(description=subscription['name'],amount_cents=subscription['amount_cents'],
                                  allocations={a['user_id']:a['amount_cents'] for a in allocations})], _connection=connection)
            connection.execute('INSERT INTO subscription_charge VALUES (?,?,?)', (subscription_id,cycle_date,order_id))
            for allocation in allocations:
                fee = allocation['surcharge_cents']
                if fee:
                    connection.execute('INSERT INTO subscription_surcharge VALUES (?,?,?)', (order_id,allocation['user_id'],fee))
                    connection.execute('UPDATE receivable SET sale_cents=sale_cents+? WHERE order_id=? AND user_id=?', (fee,order_id,allocation['user_id']))
            current = date.fromisoformat(cycle_date)
            month = current.month % 12 + 1
            year = current.year + (current.month == 12)
            following = date(year,month,min(subscription['billing_day'],monthrange(year,month)[1])).isoformat()
            connection.execute('UPDATE subscription SET next_due=?,revision=revision+1 WHERE id=?', (following,subscription_id))
            self._insert_person_audit(connection,subscription_id,'SUBSCRIPTION_CHARGE_LINKED',actor,None,
                                      dict(order_id=order_id,cycle_date=cycle_date,allocations=allocations),entity_type='subscription')
        return order_id

    def list_people(self) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            "SELECT id, name, is_owner, active FROM person ORDER BY lower(name), id"
        ).fetchall()
        return [dict(row) for row in rows]

    def create_person(
        self,
        name: str,
        *,
        is_owner: bool = False,
        actor: str = "desktop",
        person_id: str | None = None,
    ) -> str:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("El nombre es obligatorio.")
        identifier = person_id or str(uuid4())
        try:
            with self.database.transaction() as connection:
                connection.execute(
                    "INSERT INTO person(id, name, is_owner) VALUES (?, ?, ?)",
                    (identifier, normalized_name, int(is_owner)),
                )
                self._insert_person_audit(
                    connection,
                    identifier,
                    "CREATED",
                    actor,
                    None,
                    {"name": normalized_name, "is_owner": bool(is_owner), "active": True},
                )
        except Exception as error:
            if "UNIQUE constraint" in str(error):
                raise ValueError("Ya existe una persona con ese nombre.") from error
            raise
        return identifier

    def update_person(
        self,
        person_id: str,
        name: str,
        *,
        is_owner: bool = False,
        actor: str = "desktop",
    ) -> None:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("El nombre es obligatorio.")
        try:
            with self.database.transaction() as connection:
                row = connection.execute(
                    "SELECT name, is_owner, active FROM person WHERE id = ?",
                    (person_id,),
                ).fetchone()
                if row is None:
                    raise ValueError("La persona seleccionada ya no existe.")
                old_value = {
                    "name": row["name"],
                    "is_owner": bool(row["is_owner"]),
                    "active": bool(row["active"]),
                }
                connection.execute(
                    "UPDATE person SET name = ?, is_owner = ? WHERE id = ?",
                    (normalized_name, int(is_owner), person_id),
                )
                self._insert_person_audit(
                    connection,
                    person_id,
                    "UPDATED",
                    actor,
                    old_value,
                    {"name": normalized_name, "is_owner": bool(is_owner), "active": old_value["active"]},
                )
        except Exception as error:
            if "UNIQUE constraint" in str(error):
                raise ValueError("Ya existe una persona con ese nombre.") from error
            raise

    def deactivate_person(self, person_id: str, *, actor: str = "desktop") -> None:
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT name, is_owner, active FROM person WHERE id = ?",
                (person_id,),
            ).fetchone()
            if row is None:
                raise ValueError("La persona seleccionada ya no existe.")
            if not row["active"]:
                raise ValueError("La persona ya está desactivada.")
            connection.execute("UPDATE person SET active = 0 WHERE id = ?", (person_id,))
            self._insert_person_audit(
                connection,
                person_id,
                "DEACTIVATED",
                actor,
                {"name": row["name"], "is_owner": bool(row["is_owner"]), "active": True},
                {"name": row["name"], "is_owner": bool(row["is_owner"]), "active": False},
            )

    def reactivate_person(self, person_id: str, *, actor: str = "desktop") -> None:
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT name, is_owner, active FROM person WHERE id = ?",
                (person_id,),
            ).fetchone()
            if row is None:
                raise ValueError("La persona seleccionada ya no existe.")
            if row["active"]:
                raise ValueError("La persona ya está activa.")
            connection.execute("UPDATE person SET active = 1 WHERE id = ?", (person_id,))
            self._insert_person_audit(
                connection,
                person_id,
                "REACTIVATED",
                actor,
                {"name": row["name"], "is_owner": bool(row["is_owner"]), "active": False},
                {"name": row["name"], "is_owner": bool(row["is_owner"]), "active": True},
            )

    def configure_owner(
        self, person_id: str, *, actor: str = "desktop"
    ) -> dict[str, object]:
        """Set exactly one active owner without changing historical movements."""
        with self.database.transaction() as connection:
            selected = connection.execute(
                "SELECT id, name, is_owner, active FROM person WHERE id = ?",
                (person_id,),
            ).fetchone()
            if selected is None:
                raise ValueError("La persona seleccionada no existe.")
            if not selected["active"]:
                raise ValueError("El propietario debe ser una persona activa.")

            people = connection.execute(
                "SELECT id, name, is_owner, active FROM person"
            ).fetchall()
            changed: list[str] = []
            for person in people:
                should_be_owner = str(person["id"]) == str(person_id)
                if bool(person["is_owner"]) == should_be_owner:
                    continue
                connection.execute(
                    "UPDATE person SET is_owner = ? WHERE id = ?",
                    (int(should_be_owner), person["id"]),
                )
                changed.append(str(person["id"]))
                self._insert_person_audit(
                    connection,
                    str(person["id"]),
                    "OWNER_CONFIGURED",
                    actor,
                    {
                        "name": person["name"],
                        "is_owner": bool(person["is_owner"]),
                        "active": bool(person["active"]),
                    },
                    {
                        "name": person["name"],
                        "is_owner": should_be_owner,
                        "active": bool(person["active"]),
                        "selected_owner_id": str(person_id),
                    },
                )

            references = {
                "purchase_allocations": connection.execute(
                    "SELECT COUNT(*) FROM purchase_allocation WHERE user_id = ?",
                    (person_id,),
                ).fetchone()[0],
                "order_allocations": connection.execute(
                    "SELECT COUNT(*) FROM order_allocation WHERE user_id = ?",
                    (person_id,),
                ).fetchone()[0],
                "receivables": connection.execute(
                    "SELECT COUNT(*) FROM receivable WHERE user_id = ?",
                    (person_id,),
                ).fetchone()[0],
            }
            return {
                "owner_id": str(person_id),
                "changed_person_ids": tuple(changed),
                "historical_references": references,
            }

    @staticmethod
    def _insert_person_audit(
        connection,
        person_id: str,
        action: str,
        actor: str,
        old_value: object | None,
        new_value: object,
        entity_type: str = "person",
    ) -> None:
        connection.execute(
            """
            INSERT INTO audit_event
                (id, entity_type, entity_id, action, occurred_at, actor, reason,
                 old_value, new_value)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid4()),
                entity_type,
                person_id,
                action,
                datetime.now(timezone.utc).isoformat(),
                actor,
                f"Operación de {entity_type}: {action}",
                json.dumps(old_value, sort_keys=True) if old_value is not None else None,
                json.dumps(new_value, sort_keys=True),
            ),
        )

    def add_institution(
        self, institution_id: str, name: str, *, actor: str = "desktop"
    ) -> None:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("El nombre de la institución es obligatorio.")
        with self.database.transaction() as connection:
            existing = connection.execute(
                "SELECT id FROM institution WHERE lower(trim(name)) = lower(trim(?))",
                (normalized_name,),
            ).fetchone()
            if existing is not None:
                raise ValueError("Ya existe una institución con ese nombre.")
            try:
                connection.execute(
                    "INSERT INTO institution(id, name) VALUES (?, ?)",
                    (institution_id, normalized_name),
                )
            except Exception as error:
                if "UNIQUE constraint" in str(error):
                    raise ValueError("Ya existe una institución con ese nombre o ID.") from error
                raise
            self._insert_person_audit(
                connection,
                institution_id,
                "CREATED",
                actor,
                None,
                {"name": normalized_name, "active": True},
                entity_type="institution",
            )

    def add_instrument(
        self,
        instrument_id: str,
        institution_id: str,
        alias: str,
        instrument_type: str,
        *,
        last_four: str = '',
        description: str = '',
        actor: str = "desktop",
    ) -> None:
        normalized_alias = alias.strip()
        self._validate_instrument_profile(last_four, description)
        if not normalized_alias:
            raise ValueError("El nombre de la tarjeta es obligatorio.")
        if instrument_type not in {
            "CREDIT_LINE", "CREDIT_CARD", "WALLET_BALANCE", "OTHER"
        }:
            raise ValueError("El tipo de instrumento no es válido.")
        with self.database.transaction() as connection:
            institution = connection.execute(
                "SELECT active FROM institution WHERE id = ?",
                (institution_id,),
            ).fetchone()
            if institution is None:
                raise ValueError("La institución seleccionada no existe.")
            if not institution["active"]:
                raise ValueError("No puedes agregar una tarjeta a una institución inactiva.")
            try:
                connection.execute(
                    """
                    INSERT INTO payment_instrument
                        (id, institution_id, alias, instrument_type)
                    VALUES (?, ?, ?, ?)
                    """,
                    (instrument_id, institution_id, normalized_alias, instrument_type),
                )
            except Exception as error:
                if "UNIQUE constraint" in str(error):
                    raise ValueError("Ya existe una tarjeta con ese nombre en la institución.") from error
                raise
            self._insert_person_audit(
                connection,
                instrument_id,
                "CREATED",
                actor,
                None,
                {
                    "institution_id": institution_id,
                    "alias": normalized_alias,
                    "instrument_type": instrument_type,
                    "active": True,
                },
                entity_type="payment_instrument",
            )
            if last_four or description:
                self._insert_person_audit(connection, instrument_id, 'INSTRUMENT_PROFILE', actor, None,
                    dict(last_four=last_four, description=description.strip()), entity_type='payment_instrument')

    def update_institution(
        self, institution_id: str, name: str, *, actor: str = "desktop"
    ) -> None:
        normalized_name = name.strip()
        if not normalized_name:
            raise ValueError("El nombre de la institución es obligatorio.")
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT name, active FROM institution WHERE id = ?",
                (institution_id,),
            ).fetchone()
            if row is None:
                raise ValueError("La institución seleccionada no existe.")
            if connection.execute('SELECT 1 FROM institution WHERE id<>? AND lower(trim(name))=lower(trim(?))', (institution_id, normalized_name)).fetchone():
                raise ValueError('Ya existe una institución con ese nombre.')
            try:
                connection.execute(
                    "UPDATE institution SET name = ? WHERE id = ?",
                    (normalized_name, institution_id),
                )
            except Exception as error:
                if "UNIQUE constraint" in str(error):
                    raise ValueError("Ya existe una institución con ese nombre.") from error
                raise
            self._insert_person_audit(
                connection, institution_id, "UPDATED", actor,
                {"name": row["name"], "active": bool(row["active"])},
                {"name": normalized_name, "active": bool(row["active"])},
                entity_type="institution",
            )

    def set_institution_active(
        self,
        institution_id: str,
        active: bool,
        *,
        actor: str = "desktop",
    ) -> None:
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT name, active FROM institution WHERE id = ?",
                (institution_id,),
            ).fetchone()
            if row is None:
                raise ValueError("La institución seleccionada no existe.")
            if bool(row["active"]) == active:
                raise ValueError(
                    "La institución ya está " + ("activa." if active else "inactiva.")
                )
            connection.execute(
                "UPDATE institution SET active = ? WHERE id = ?",
                (int(active), institution_id),
            )
            self._insert_person_audit(
                connection, institution_id,
                "REACTIVATED" if active else "DEACTIVATED",
                actor,
                {"name": row["name"], "active": bool(row["active"])},
                {"name": row["name"], "active": active},
                entity_type="institution",
            )

    def update_instrument(
        self,
        instrument_id: str,
        alias: str,
        instrument_type: str,
        *,
        institution_id: str | None = None,
        last_four: str | None = None,
        description: str | None = None,
        actor: str = "desktop",
    ) -> None:
        normalized_alias = alias.strip()
        if not normalized_alias:
            raise ValueError("El nombre de la tarjeta es obligatorio.")
        if instrument_type not in {
            "CREDIT_LINE", "CREDIT_CARD", "WALLET_BALANCE", "OTHER"
        }:
            raise ValueError("El tipo de instrumento no es válido.")
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT institution_id, alias, instrument_type, active
                FROM payment_instrument WHERE id = ?
                """,
                (instrument_id,),
            ).fetchone()
            if row is None:
                raise ValueError("La tarjeta seleccionada no existe.")
            target = row['institution_id'] if institution_id is None else institution_id
            institution = connection.execute('SELECT active FROM institution WHERE id=?', (target,)).fetchone()
            if institution is None or (target != row['institution_id'] and not institution['active']):
                raise ValueError('Selecciona una institución activa existente.')
            if instrument_type != row['instrument_type']:
                history = connection.execute('SELECT 1 FROM institution_movement WHERE instrument_id=? UNION ALL SELECT 1 FROM order_record WHERE instrument_id=? LIMIT 1', (instrument_id, instrument_id)).fetchone()
                history = history or any(connection.execute(f'SELECT 1 FROM {table} WHERE instrument_id=? LIMIT 1', (instrument_id,)).fetchone() for table in ('initial_balance', 'institution_payment', 'purchase', 'financing_plan'))
                if row['instrument_type'] == 'WALLET_BALANCE' or history:
                    raise ValueError('No se puede cambiar la naturaleza de una billetera o instrumento con historial.')
            self._validate_instrument_profile(last_four if last_four is not None else '', description if description is not None else '')
            try:
                connection.execute(
                    """
                    UPDATE payment_instrument
                    SET alias = ?, instrument_type = ?, institution_id = ?
                    WHERE id = ?
                    """,
                    (normalized_alias, instrument_type, target, instrument_id),
                )
            except Exception as error:
                if "UNIQUE constraint" in str(error):
                    raise ValueError("Ya existe una tarjeta con ese nombre en la institución.") from error
                raise
            self._insert_person_audit(
                connection, instrument_id, "UPDATED", actor,
                {
                    "institution_id": row["institution_id"],
                    "alias": row["alias"],
                    "instrument_type": row["instrument_type"],
                    "active": bool(row["active"]),
                },
                {
                    "institution_id": target,
                    "alias": normalized_alias,
                    "instrument_type": instrument_type,
                    "active": bool(row["active"]),
                },
                entity_type="payment_instrument",
            )
            if last_four is not None or description is not None:
                old = self.instrument_profile(instrument_id)
                new = dict(last_four=old['last_four'] if last_four is None else last_four,
                           description=old['description'] if description is None else description.strip())
                self._insert_person_audit(connection, instrument_id, 'INSTRUMENT_PROFILE', actor, old, new,
                                          entity_type='payment_instrument')

    @staticmethod
    def _validate_instrument_profile(last_four, description):
        if not isinstance(last_four, str) or not isinstance(description, str):
            raise ValueError('La terminación y descripción deben ser texto.')
        if last_four and (len(last_four) != 4 or not last_four.isascii() or not last_four.isdigit()):
            raise ValueError('La terminación debe contener cuatro dígitos o quedar vacía.')

    def instrument_profile(self, instrument_id):
        row = self.database.connection.execute("SELECT new_value FROM audit_event WHERE entity_id=? AND action='INSTRUMENT_PROFILE' AND entity_type='payment_instrument' ORDER BY rowid DESC LIMIT 1", (instrument_id,)).fetchone()
        return json.loads(row[0]) if row else dict(last_four='', description='')

    def expected_result_breakdown(self):
        roots = self.database.connection.execute("SELECT id FROM order_record WHERE order_status='ACTIVE' AND id NOT IN (SELECT order_id FROM product_refund_repurchase)").fetchall()
        result = []
        participations = self.list_collection_items()
        for row in roots:
            order = self.get_order(row['id'])
            benefit = self.order_benefit_summary(row['id'], participations=participations)
            result.append(dict(order_id=row['id'], merchant=order['merchant'], date=order['ordered_at'],
                               family_cents=sum(int(p['sale_cents']) for p in benefit['participations'] if p['participant_role']=='FAMILY'),
                               cost_cents=benefit['effective_purchase_cost_cents'], result_cents=benefit['expected_result_cents']))
        return result

    def refund_difference_cents(self, order_id, user_id):
        row = self.database.connection.execute('''SELECT COALESCE(SUM(
            a.final_cents + COALESCE(x.delta_cents,0)),0)
            FROM imported_product_refund f JOIN product_refund_adjustment a ON a.refund_id=f.id
            JOIN person p ON p.id=a.user_id JOIN order_record o ON o.id=f.order_id
            LEFT JOIN product_refund_repurchase l ON l.refund_id=f.id
            LEFT JOIN product_repurchase_adjustment x ON x.refund_id=f.id AND x.order_id=f.order_id AND x.user_id=a.user_id
            WHERE f.order_id=? AND a.user_id=? AND f.status='ACCREDITED' AND o.order_status='ACTIVE'
            AND (l.refund_id IS NULL OR (p.is_owner=1 AND a.original_cents=0))''', (order_id, user_id)).fetchone()
        return int(row[0])

    def upcoming_obligations(self, *, participations=None):
        """Forecasts only. MSI family forecasts are a breakdown of existing debt."""
        shares = self.list_collection_items() if participations is None else participations
        from .collection_reconciliation import undistributed_applications
        residual_paid = undistributed_applications(self)
        from .receipt_destinations import installment_destinations
        destinations = installment_destinations(self)
        result = []
        for row in self.database.connection.execute('SELECT s.id,s.name,s.next_due,s.instrument_id,p.alias,a.user_id,a.amount_cents,a.surcharge_cents FROM subscription s JOIN subscription_allocation a ON a.subscription_id=s.id JOIN payment_instrument p ON p.id=s.instrument_id WHERE s.status=\'ACTIVE\''):
            amount = row['amount_cents'] + row['surcharge_cents']
            if amount:
                result.append(dict(kind='SUBSCRIPTION',source_id=row['id'],description=row['name'],
                    due_date=row['next_due'],instrument_id=row['instrument_id'],alias=row['alias'],user_id=row['user_id'],
                    amount_cents=amount,included_in_pending=False))
        plans = self.database.connection.execute('SELECT f.*,o.merchant,p.alias FROM financing_plan f JOIN order_record o ON o.id=f.order_id JOIN payment_instrument p ON p.id=f.instrument_id WHERE o.order_status=\'ACTIVE\'').fetchall()
        for plan in plans:
            installments = self.database.connection.execute('SELECT id,number,due_date,principal_cents,interest_cents FROM installment WHERE plan_id=? ORDER BY number', (plan['id'],)).fetchall()
            allocations = self.database.connection.execute('SELECT user_id,amount_cents FROM order_allocation WHERE order_id=? ORDER BY user_id', (plan['order_id'],)).fetchall()
            for share in shares:
                if share.get('order_id') != plan['order_id'] or share['sale_cents'] <= 0:
                    continue
                product_total = share['sale_cents'] - self.refund_difference_cents(plan['order_id'], share['user_id'])
                if share['participant_role'] in ('FAMILY','PERSONAL'):
                    # Purchases retain their gross responsibility. Owner
                    # discounts are shown once in the separate final summary.
                    from valenza.finance.installment_projection import split_cents
                    amounts = split_cents(max(0, product_total-residual_paid.get(share.get('receivable_id'),0)), [1] * len(installments))
                else:
                    amounts = person_installment_amounts(installments, allocations, share['user_id'], product_total)
                targets = destinations.get(share.get('receivable_id'), {})
                paid = max(0,share['paid_cents'] - residual_paid.get(share.get('receivable_id'),0)-sum(targets.values()))
                for index,item in enumerate(installments):
                    amount = max(0,amounts[index]-targets.get(item['id'],0))
                    used = min(paid,amount); paid -= used; amount -= used
                    if amount:
                        from .bank_periods import installment_cut
                        result.append(dict(kind='MSI',source_id=plan['order_id'],period_date=installment_cut(self.database.connection,plan['order_id'],item['due_date']),description=f"{plan['merchant']} · cuota {item['number']}/{len(installments)}",
                            due_date=item['due_date'],instrument_id=plan['instrument_id'],alias=plan['alias'],user_id=share['user_id'],
                            amount_cents=amount,included_in_pending=True,installment_id=item['id'],receivable_id=share['receivable_id']))
        return sorted(result,key=lambda r:(r['due_date'] is None,r['due_date'] or '',r['description'],r['user_id']))

    def people_debt_summary(self):
        shares = self.list_collection_items()
        forecast = self.upcoming_obligations(participations=shares)
        result = []
        for person in self.list_people():
            assigned = [s for s in shares if s['user_id']==person['id']]
            planned = [f for f in forecast if f['user_id']==person['id']]
            msi = [f for f in planned if f['kind']=='MSI']
            first_date = msi[0]['due_date'] if msi else None
            result.append(dict(person,user_id=person['id'],assigned_cents=sum(s['sale_cents'] for s in assigned),
                paid_cents=sum(s['paid_cents'] for s in assigned),remaining_cents=sum(s['remaining_cents'] for s in assigned),
                cash_credit_cents=sum(r['credit_cents'] for r in self.person_unapplied_receipts(person['id'])),
                received_cents=self.database.connection.execute("SELECT COALESCE(SUM(amount_cents),0) FROM user_payment WHERE user_id=? AND payment_status='ACTIVE'",(person['id'],)).fetchone()[0],
                subscription_forecast_cents=sum(f['amount_cents'] for f in planned if f['kind']=='SUBSCRIPTION'),
                next_msi_cents=sum(f['amount_cents'] for f in msi if f['due_date']==first_date),next_msi_date=first_date))
        return result

    def collection_monthly_summaries(self, *, as_of=None):
        """Monthly breakdown of existing participations; never creates a debt or payment."""
        from valenza.finance.monthly import month_totals
        today = as_of or date.today()
        shares = self.list_collection_items()
        planned = self.upcoming_obligations(participations=shares)
        msi_orders = {r[0] for r in self.database.connection.execute(
            "SELECT f.order_id FROM financing_plan f JOIN order_record o ON o.id=f.order_id WHERE o.order_status='ACTIVE'")}
        result = {}
        for share in shares:
            is_msi = share.get('order_id') in msi_orders
            entries = [f for f in planned if f['kind']=='MSI'
                       and f['source_id']==share.get('order_id') and f['user_id']==share['user_id']]
            totals = month_totals(entries, today)
            if not is_msi:
                from .collection_periods import participation_cut
                cut=participation_cut(self,share)
                totals = month_totals([dict(period_date=cut, amount_cents=max(0,share['remaining_cents']))], today)
            result[share['receivable_id']] = dict(totals, is_msi=is_msi, total_cents=share['remaining_cents'])
        return result

    def upcoming_bank_installments(self):
        result = []
        for instrument in self.list_all_instruments():
            for item in self.list_installments(instrument['id']):
                if item['remaining_cents']:
                    result.append(dict(item,alias=instrument['alias'],amount_cents=item['remaining_cents']))
        return sorted(result,key=lambda r:(r['due_date'] is None,r['due_date'] or '',r['number']))

    def family_statement(self, user_id):
        person = self.database.connection.execute('SELECT name,is_owner FROM person WHERE id=?', (user_id,)).fetchone()
        if person is None:
            raise ValueError('Selecciona una persona registrada.')
        rows = []
        for item in self.list_collection_items():
            if item['user_id'] != user_id:
                continue
            concepts = []
            order = self.get_order(item['order_id']) if item.get('order_id') else None
            if order:
                products = order['manual_concepts'] or (order['import_evidence'] or {}).get('products', [])
                for product in products:
                    shares = product.get('allocations', {})
                    if isinstance(shares, list):
                        shares = {p['user_id']: p['amount_cents'] for p in shares}
                    amount = shares.get(user_id, 0)
                    if amount:
                        concepts.append(dict(description=product['description'], amount_cents=amount))
                fee = self.database.connection.execute('SELECT amount_cents FROM subscription_surcharge WHERE order_id=? AND user_id=?', (order['id'],user_id)).fetchone()
                if fee:
                    concepts.append(dict(description='Recargo de suscripción acordado',amount_cents=fee['amount_cents']))
            elif item.get('purchase_id'):
                concepts = [dict(r) for r in self.database.connection.execute('SELECT p.description,SUM(a.share_cents) AS amount_cents FROM purchase_product p JOIN purchase_allocation a ON a.product_id=p.id WHERE p.purchase_id=? AND a.user_id=? GROUP BY p.id', (item['purchase_id'], user_id))]
            receipts = [dict(r) for r in self.database.connection.execute('SELECT u.id AS payment_id,u.received_at,a.amount_cents,u.amount_cents receipt_total_cents FROM receipt_application a JOIN user_payment u ON u.id=a.payment_id WHERE a.receivable_id=? AND a.application_status=\'ACTIVE\' AND u.payment_status=\'ACTIVE\' ORDER BY u.received_at', (item['receivable_id'],))]
            rows.append(dict(item, concepts=concepts, receipts=receipts,
                             concept_adjustment_cents=int(item['sale_cents'])-sum(c['amount_cents'] for c in concepts) if concepts else 0,
                             financial_detail=None if not order else dict(original_cents=order['original_cents'],discount_cents=order['discount_cents'],charged_cents=order['charged_cents'],
                             purchase_mode=order['purchase_mode'],refunds=self.list_product_refunds(order['id']),
                             subscription=self.database.connection.execute('SELECT s.name FROM subscription_charge c JOIN subscription s ON s.id=c.subscription_id WHERE c.order_id=?',(order['id'],)).fetchone())))
        return dict(user_id=user_id, person=person['name'], is_owner=bool(person['is_owner']), rows=rows, forecasts=[f for f in self.upcoming_obligations() if f['user_id']==user_id],
                    unapplied_receipts=self.person_unapplied_receipts(user_id),
                    assigned_cents=sum(int(r['sale_cents']) for r in rows),
                    paid_cents=sum(int(r['paid_cents']) for r in rows),
                    remaining_cents=sum(int(r['remaining_cents']) for r in rows))

    def set_instrument_active(
        self, instrument_id: str, active: bool, *, actor: str = "desktop"
    ) -> None:
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT alias, instrument_type, active FROM payment_instrument WHERE id = ?",
                (instrument_id,),
            ).fetchone()
            if row is None:
                raise ValueError("La tarjeta seleccionada no existe.")
            if bool(row["active"]) == active:
                return
            connection.execute(
                "UPDATE payment_instrument SET active = ? WHERE id = ?",
                (int(active), instrument_id),
            )
            self._insert_person_audit(
                connection, instrument_id,
                "REACTIVATED" if active else "DEACTIVATED",
                actor,
                {"alias": row["alias"], "instrument_type": row["instrument_type"],
                 "active": bool(row["active"])},
                {"alias": row["alias"], "instrument_type": row["instrument_type"],
                 "active": active},
                entity_type="payment_instrument",
            )

    def list_institutions(self) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            "SELECT id, name FROM institution WHERE active = 1 ORDER BY lower(name)"
        ).fetchall()
        return [dict(row) for row in rows]

    def list_all_institutions(self) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            "SELECT id, name, active FROM institution ORDER BY lower(name), id"
        ).fetchall()
        return [dict(row) for row in rows]

    def list_all_instruments(self) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            """
            SELECT i.id, i.institution_id, inst.name AS institution_name,
                   i.alias, i.instrument_type, i.active
            FROM payment_instrument i
            JOIN institution inst ON inst.id = i.institution_id
            ORDER BY lower(inst.name), lower(i.alias), i.id
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def list_instruments(self, institution_id: str | None = None) -> list[dict[str, object]]:
        query = """
            SELECT id, institution_id, alias, instrument_type
            FROM payment_instrument WHERE active = 1
        """
        parameters: tuple[object, ...] = ()
        if institution_id is not None:
            query += " AND institution_id = ?"
            parameters = (institution_id,)
        rows = self.database.connection.execute(
            query + " ORDER BY lower(alias)", parameters
        ).fetchall()
        return [dict(row) for row in rows]

    def ensure_demo_catalog(self) -> None:
        if self.list_institutions() and self.list_instruments():
            return
        with self.database.transaction() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO institution(id, name) VALUES (?, ?)",
                ("demo-institution", "Institución demostración"),
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO payment_instrument
                    (id, institution_id, alias, instrument_type)
                VALUES (?, ?, ?, ?)
                """,
                (
                    "demo-instrument",
                    "demo-institution",
                    "Instrumento demostración",
                    "CREDIT_LINE",
                ),
            )

    def create_purchase(
        self,
        *,
        purchase_id: str,
        purchased_at: str,
        merchant: str,
        instrument_id: str,
        products: tuple[dict[str, object], ...],
        allocations: tuple[dict[str, object], ...],
        actor: str = "desktop",
    ) -> None:
        if not products:
            raise ValueError("La compra requiere al menos un producto.")
        if not merchant.strip():
            raise ValueError("El comercio es obligatorio.")
        product_results: list[tuple[ProductLine, tuple[object, ...]]] = []
        purchased_at = self._required_iso_date(purchased_at, 'La fecha de la compra')
        total_cents = 0
        owner_cents = 0
        with self.database.transaction() as connection:
            instrument = connection.execute(
                "SELECT id FROM payment_instrument WHERE id = ? AND active = 1",
                (instrument_id,),
            ).fetchone()
            if instrument is None:
                raise ValueError("El instrumento seleccionado no existe o está inactivo.")
            people = {
                row["id"]: row
                for row in connection.execute(
                    "SELECT id, is_owner, active FROM person"
                ).fetchall()
            }
            connection.execute(
                """
                INSERT INTO purchase
                    (id, purchased_at, merchant, instrument_id, total_cents, owner_cents)
                VALUES (?, ?, ?, ?, 0, 0)
                """,
                (purchase_id, purchased_at, merchant.strip(), instrument_id),
            )
            for product in products:
                product_id = str(product["id"])
                line = ProductLine(
                    id=product_id,
                    description=str(product["description"]).strip(),
                    quantity=int(product["quantity"]),
                    unit_price_cents=int(product["unit_price_cents"]),
                )
                line_allocations = tuple(
                    (
                        str(item["user_id"]),
                        AllocationMethod(str(item["method"])),
                        int(item["basis"]),
                    )
                    for item in allocations
                    if str(item["product_id"]) == product_id
                )
                if any(user_id not in people or not people[user_id]["active"]
                       for user_id, _, _ in line_allocations):
                    raise ValueError("Todas las asignaciones deben pertenecer a personas activas.")
                calculated = allocate_line_shares(line, line_allocations)
                connection.execute(
                    """
                    INSERT INTO purchase_product
                        (id, purchase_id, description, quantity, unit_price_cents)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        line.id,
                        purchase_id,
                        line.description,
                        line.quantity,
                        line.unit_price_cents,
                    ),
                )
                for allocation in calculated:
                    connection.execute(
                        """
                        INSERT INTO purchase_allocation
                            (product_id, user_id, method, quantity, percentage_basis, share_cents)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            allocation.line_id,
                            allocation.user_id,
                            allocation.method.value,
                            allocation.quantity,
                            allocation.percentage_basis,
                            allocation.share_cents,
                        ),
                    )
                    total_cents += allocation.share_cents
                    if people[allocation.user_id]["is_owner"]:
                        owner_cents += allocation.share_cents
                product_results.append((line, calculated))
            connection.execute(
                "UPDATE purchase SET total_cents = ?, owner_cents = ? WHERE id = ?",
                (total_cents, owner_cents, purchase_id),
            )
            by_user: dict[str, int] = {}
            for _, calculated in product_results:
                for allocation in calculated:
                    if not people[allocation.user_id]["is_owner"]:
                        by_user[allocation.user_id] = (
                            by_user.get(allocation.user_id, 0) + allocation.share_cents
                        )
            for user_id, amount in by_user.items():
                connection.execute(
                    """
                    INSERT INTO receivable
                        (id, user_id, purchase_id, sale_cents, attributable_cost_cents)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (f"{purchase_id}:{user_id}", user_id, purchase_id, amount, amount),
                )
            self._insert_person_audit(
                connection,
                purchase_id,
                "PURCHASE_CREATED",
                actor,
                None,
                {"total_cents": total_cents, "owner_cents": owner_cents},
                entity_type="purchase",
            )

    def list_purchases(self) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            """
            SELECT id, purchased_at, merchant, instrument_id, total_cents, owner_cents
            FROM purchase ORDER BY purchased_at DESC, id DESC
            """
        ).fetchall()
        return [dict(row) for row in rows]

    def get_purchase(self, purchase_id: str) -> dict[str, object] | None:
        purchase = self.database.connection.execute(
            "SELECT * FROM purchase WHERE id = ?", (purchase_id,)
        ).fetchone()
        if purchase is None:
            return None
        products = self.database.connection.execute(
            "SELECT * FROM purchase_product WHERE purchase_id = ? ORDER BY id",
            (purchase_id,),
        ).fetchall()
        result = dict(purchase)
        result["products"] = []
        for product in products:
            item = dict(product)
            item["allocations"] = [
                dict(row)
                for row in self.database.connection.execute(
                    "SELECT * FROM purchase_allocation WHERE product_id = ? ORDER BY user_id",
                    (product["id"],),
                ).fetchall()
            ]
            result["products"].append(item)
        result["receivables"] = [
            dict(row)
            for row in self.database.connection.execute(
                "SELECT * FROM receivable WHERE purchase_id = ? ORDER BY user_id",
                (purchase_id,),
            ).fetchall()
        ]
        return result

    def create_order(
        self,
        *,
        order_id: str,
        ordered_at: str,
        merchant: str,
        instrument_id: str,
        original_cents: int,
        discount_cents: int,
        charged_cents: int,
        allocations: tuple[dict[str, object], ...],
        purchase_mode: str = "CASH",
        financing_specs: tuple[str | None, ...] | None = None,
        interest_cents: int = 0,
        plan_id: str | None = None,
        actor: str = "desktop",
        import_evidence: dict | None = None,
        allow_duplicate: bool = False,
        product_refunds: tuple[dict[str, object], ...] = (),
        concepts: list[dict] | None = None,
        _connection=None,
        review_calendar=False, calendar_exception_reason=None,
        title: str = "",
    ) -> None:
        if not merchant.strip():
            raise ValueError("El comercio es obligatorio.")
        ordered_at = self._required_iso_date(ordered_at, 'La fecha del pedido')
        if any(type(v) is not int for v in (original_cents, discount_cents, charged_cents, interest_cents)):
            raise ValueError('Los importes deben ser centavos enteros, sin redondeo.')
        if original_cents < 0 or discount_cents < 0 or charged_cents < 0:
            raise ValueError("Los importes no pueden ser negativos.")
        if discount_cents > original_cents:
            raise ValueError("El descuento no puede exceder el importe original.")
        if original_cents - discount_cents != charged_cents:
            raise ValueError('No cuadra: importe original − descuento debe ser igual al cargo real.')
        if purchase_mode == 'MSI' and charged_cents <= 0:
            raise ValueError('Un plan MSI requiere un cargo real positivo; cero no es una mensualidad pendiente.')
        if purchase_mode not in {"CASH", "MSI"}:
            raise ValueError("El tipo de compra no es válido.")
        if interest_cents < 0:
            raise ValueError("Los intereses no pueden ser negativos.")
        if purchase_mode == "MSI" and not financing_specs:
            raise ValueError("Una compra MSI requiere las fechas de sus cuotas.")
        if purchase_mode == "CASH" and financing_specs:
            raise ValueError("Una compra de contado no puede tener cuotas MSI.")
        # Participants cover the original assigned amounts; discounts belong
        # to the owner and only reduce the institution charge.
        total_to_recover = original_cents
        if not allocations:
            raise ValueError("El pedido requiere al menos una asignación, incluida Yo.")
        with (self.database.transaction() if _connection is None else nullcontext(_connection)) as connection:
            calendar_problems = []
            if review_calendar and purchase_mode == 'MSI':
                from .msi_date_review import validate_review
                calendar_problems = validate_review(self,instrument_id,ordered_at,financing_specs or (),calendar_exception_reason)
            if import_evidence is not None:
                from valenza.ocr.order_import import validate
                if validate(import_evidence) != original_cents or import_evidence['discount'] != discount_cents or import_evidence['charged'] != charged_cents:
                    raise ValueError('Los importes del pedido no coinciden con la vista previa.')
                if self.find_import_duplicates(import_evidence) and not allow_duplicate:
                    raise ValueError('Posible comprobante duplicado; confirma explícitamente.')
                if purchase_mode == 'MSI' and sum(r['amount_cents'] for r in product_refunds) != import_evidence['refund']:
                    raise ValueError('Asigna la devolución del PDF a sus productos y confirma si está pendiente o acreditada antes de guardar el MSI.')
            instrument = connection.execute(
                "SELECT id FROM payment_instrument WHERE id = ? AND active = 1",
                (instrument_id,),
            ).fetchone()
            if instrument is None:
                raise ValueError("El instrumento seleccionado no existe o está inactivo.")
            people = {
                row["id"]: row
                for row in connection.execute(
                    "SELECT id, is_owner, active FROM person"
                ).fetchall()
            }
            seen: set[str] = set()
            owner_cents = 0
            for allocation in allocations:
                user_id = str(allocation["user_id"])
                amount = allocation["amount_cents"]
                if type(amount) is not int:
                    raise ValueError('Las asignaciones deben ser centavos enteros.')
                if user_id in seen:
                    raise ValueError("Una persona no puede repetirse en el pedido.")
                if user_id not in people or not people[user_id]["active"]:
                    raise ValueError("Todas las asignaciones deben pertenecer a personas activas.")
                if amount < 0:
                    raise ValueError("Una asignación no puede ser negativa.")
                seen.add(user_id)
                if people[user_id]["is_owner"]:
                    owner_cents += amount
            if not any(people[user_id]["is_owner"] for user_id in seen):
                raise ValueError("El pedido debe incluir la asignación visible de Yo.")
            if concepts is not None:
                if import_evidence is not None:
                    raise ValueError('Los conceptos manuales no son evidencia PDF.')
                concept_totals = self._validate_manual_concepts(concepts, original_cents, people)
                if any(concept_totals.get(str(a['user_id']), 0) != int(a['amount_cents']) for a in allocations) or any(
                        amount and person not in seen for person, amount in concept_totals.items()):
                    raise ValueError('Los conceptos no coinciden con el reparto del pedido.')
            assigned = sum(int(item["amount_cents"]) for item in allocations)
            if assigned != total_to_recover:
                raise ValueError(
                    f"La distribución debe sumar {total_to_recover} centavos; "
                    f"actualmente suma {assigned}."
                )
            try:
                connection.execute(
                    """
                    INSERT INTO order_record
                        (id, ordered_at, merchant, instrument_id, original_cents,
                         discount_cents, charged_cents, total_to_recover_cents, owner_cents,
                         purchase_mode, order_status)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE')
                    """,
                    (
                        order_id,
                        ordered_at,
                        merchant.strip(),
                        instrument_id,
                        original_cents,
                        discount_cents,
                        charged_cents,
                        total_to_recover,
                        owner_cents,
                        purchase_mode,
                    ),
                )
                for allocation in allocations:
                    user_id = str(allocation["user_id"])
                    amount = int(allocation["amount_cents"])
                    connection.execute(
                        """
                        INSERT INTO order_allocation(order_id, user_id, amount_cents)
                        VALUES (?, ?, ?)
                        """,
                        (order_id, user_id, amount),
                    )
                    if amount:
                        connection.execute(
                            """
                            INSERT INTO receivable
                                (id, user_id, purchase_id, order_id, source_type,
                                 sale_cents, attributable_cost_cents, participant_role)
                            VALUES (?, ?, ?, ?, 'ORDER', ?, ?, ?)
                            """,
                            (
                                f"order:{order_id}:{user_id}",
                                user_id,
                                order_id,
                                order_id,
                                amount,
                                amount,
                                "PERSONAL" if people[user_id]["is_owner"] else "FAMILY",
                            ),
                        )
                if purchase_mode == "MSI":
                    self._insert_financing_plan(
                        connection,
                        plan_id=plan_id or f"plan:{order_id}",
                        order_id=order_id,
                        instrument_id=instrument_id,
                        principal_cents=charged_cents,
                        interest_cents=interest_cents,
                        due_dates=financing_specs or (),
                    )
            except Exception as error:
                if "UNIQUE constraint" in str(error):
                    raise ValueError("El pedido ya existe o tiene una asignación duplicada.") from error
                raise
            self._insert_person_audit(
                connection,
                order_id,
                "ORDER_CREATED",
                actor,
                None,
                {
                    "original_cents": original_cents,
                    "discount_cents": discount_cents,
                    "charged_cents": charged_cents,
                    "total_to_recover_cents": total_to_recover,
                    "owner_cents": owner_cents,
                    "purchase_mode": purchase_mode,
                },
                entity_type="order",
            )

            if title.strip():
                self._insert_person_audit(connection, order_id, 'ORDER_TITLE', actor,
                                          None, {'title': title.strip()}, entity_type='order')
            if import_evidence is not None:
                self._insert_person_audit(connection, order_id, 'PDF_IMPORTED', actor,
                                          None, import_evidence, entity_type='order')
            if concepts is not None:
                self._insert_person_audit(connection, order_id, 'MANUAL_CONCEPTS_SAVED', actor,
                                          None, concepts, entity_type='order')
            if calendar_problems:
                from .msi_date_review import audit_exception
                audit_exception(self,connection,order_id,instrument_id,financing_specs,calendar_exception_reason,calendar_problems,actor)
            if product_refunds:
                if import_evidence is None:
                    raise ValueError('Las devoluciones por producto requieren evidencia del pedido importado.')
                self._insert_product_refunds(connection, order_id, import_evidence, product_refunds, actor)

    def _insert_product_refunds(self, connection, order_id, evidence, refunds, actor, *, replacement_id=None):
        """Parte de create_order: no abre ni confirma otra transacción."""
        source_key = ('mercado_pago:' + str(evidence['number']).strip() if evidence.get('number')
                      else evidence.get('fingerprint'))
        if not source_key:
            raise ValueError('La devolución requiere la identidad del comprobante.')
        if any(type(item['amount_cents']) is not int or type(item['product_index']) is not int
               or any(type(value) is not int for value in item['final_allocations'].values()) for item in refunds):
            raise ValueError('Los importes de devolución y ajustes deben ser enteros en centavos.')
        if sum(int(item['amount_cents']) for item in refunds) > int(evidence['refund']):
            raise ValueError('Las devoluciones asignadas exceden la devolución incluida en el PDF.')
        products = {int(p.get('source_index', index)): p for index, p in enumerate(evidence['products'])}
        if len(products) != len(evidence['products']):
            raise ValueError('Los identificadores de productos importados no pueden repetirse.')
        people = {str(p['id']): p for p in self.list_people() if p['active']}
        assigned = {str(r['user_id']): int(r['amount_cents']) for r in connection.execute(
            'SELECT user_id, amount_cents FROM order_allocation WHERE order_id = ?', (order_id,))}
        for product in products.values():
            shares = product.get('allocations', {})
            if (sum(int(v) for v in shares.values()) != int(product['quantity']) * int(product['unit'])
                    or any(str(user) not in assigned or int(value) < 0 for user, value in shares.items())):
                raise ValueError('Revisa el reparto original de cada producto importado.')
        # La evidencia por producto debe explicar exactamente el reparto original del pedido.
        for user_id, amount in assigned.items():
            if sum(int(p.get('allocations', {}).get(user_id, 0)) for p in products.values()) != amount:
                raise ValueError('El reparto por producto no coincide con las participaciones originales.')
        for proposed in refunds:
            index = int(proposed['product_index'])
            if index not in products:
                raise ValueError('Selecciona un producto del comprobante importado.')
            product = products[index]
            gross = int(product['quantity']) * int(product['unit'])
            amount = int(proposed['amount_cents'])
            if not 0 < amount <= gross:
                raise ValueError('El reembolso debe ser positivo y no superar el valor original del producto.')
            before = {str(user): int(value) for user, value in product.get('allocations', {}).items()}
            after = {str(user): int(value) for user, value in proposed['final_allocations'].items()}
            repurchase = proposed.get('repurchase')
            if repurchase:
                # Baseline refund remains auditable. The linked purchase revises it
                # within this same transaction, rather than applying another refund.
                after = {user: 0 for user in before}
                remaining = gross - amount
                for user, share in before.items():
                    after[user] = min(share, remaining)
                    remaining -= after[user]
            if (sum(before.values()) != gross or sum(after.values()) != gross - amount
                    or any(v < 0 for v in (*before.values(), *after.values()))
                    or any(user not in people or user not in assigned for user in before.keys() | after.keys())):
                raise ValueError('Confirma el reparto del costo restante entre personas activas del pedido.')
            destination = connection.execute(
                'SELECT id FROM payment_instrument WHERE id = ? AND active = 1',
                (proposed['destination_id'],)).fetchone()
            if destination is None:
                raise ValueError('Selecciona el instrumento real de destino del reembolso.')
            status = proposed['status']
            if status not in ('PENDING', 'ACCREDITED'):
                raise ValueError('Confirma si el reembolso está acreditado o pendiente.')
            accredited = self._parse_iso_date(proposed.get('accredited_at'), 'La fecha de acreditación')
            if (status == 'ACCREDITED' and accredited is None) or (status == 'PENDING' and accredited is not None):
                raise ValueError('La acreditación requiere su fecha real; un reembolso pendiente no debe tenerla.')
            refund_id = replacement_id or str(uuid4())
            validate_refund_event(RefundEvent(refund_id, order_id, str(index), amount, amount,
                amount if status == 'ACCREDITED' else None, None, None, status,
                datetime.now(timezone.utc).isoformat(), source_key))
            if connection.execute('SELECT 1 FROM imported_product_refund WHERE source_key = ? AND product_index = ?',
                                  (source_key, index)).fetchone():
                raise ValueError('Esta devolución del comprobante ya está registrada; no se duplicará.')
            movement_id = None
            if status == 'ACCREDITED':
                movement_id = self._insert_refund_movement(connection, refund_id, proposed['destination_id'],
                    accredited.isoformat(), amount, f'Devolución: {product["description"]}')
            connection.execute('''INSERT INTO imported_product_refund
                (id, order_id, product_index, source_key, original_cents, amount_cents,
                 destination_id, status, accredited_at, created_at, movement_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (refund_id, order_id, index, source_key, gross, amount, proposed['destination_id'], status,
                 accredited.isoformat() if accredited else None, datetime.now(timezone.utc).isoformat(), movement_id))
            for user in before.keys() | after.keys():
                connection.execute('''INSERT INTO product_refund_adjustment
                    (refund_id, user_id, original_cents, final_cents, delta_cents) VALUES (?, ?, ?, ?, ?)''',
                    (refund_id, user, before.get(user, 0), after.get(user, 0), after.get(user, 0) - before.get(user, 0)))
            if status == 'ACCREDITED':
                self._materialize_refund_participations(connection, refund_id)
            self._insert_person_audit(connection, refund_id, 'PRODUCT_REFUND_REGISTERED', actor,
                {'allocations': before}, {**proposed, 'final_allocations': after, 'order_id': order_id},
                entity_type='refund')
            if repurchase:
                self._register_refund_repurchase(connection, refund_id,
                    {**repurchase, 'final_allocations': proposed['final_allocations']}, actor)

    def register_product_refund(self, order_id, proposal, *, actor='desktop'):
        """Register a later return without rewriting the original receipt or charge."""
        with self.database.transaction() as connection:
            order = self.get_order(order_id)
            if not order or order['order_status'] != 'ACTIVE':
                raise ValueError('Selecciona un pedido activo.')
            concepts = self.editable_order_concepts(order)
            evidence = order['import_evidence'] or {}
            sources = evidence.get('products', [])
            products = [dict(description=c['description'], quantity=1, unit=c['amount_cents'],
                             allocations=dict(c['allocations']),
                             source_index=sources[i].get('source_index', i) if i < len(sources) else i)
                        for i, c in enumerate(concepts)]
            existing = order['product_refunds']
            if any(r['product_index'] == proposal['product_index'] for r in existing):
                raise ValueError('Este producto ya tiene una devolución registrada.')
            if connection.execute('SELECT 1 FROM product_refund_repurchase WHERE order_id=?', (order_id,)).fetchone():
                raise ValueError('Registra la devolución desde la compra original vinculada.')
            snapshot = dict(evidence, products=products,
                            fingerprint=evidence.get('fingerprint') or 'saved-order:' + order_id,
                            refund=proposal['amount_cents'])
            self._insert_product_refunds(connection, order_id, snapshot, [proposal], actor)

    def register_refund_repurchase(self, refund_id, proposal, *, actor='desktop'):
        with self.database.transaction() as connection:
            return self._register_refund_repurchase(connection, refund_id, proposal, actor)

    def _register_refund_repurchase(self, connection, refund_id, proposal, actor):
        refund = connection.execute('''SELECT f.*, o.merchant, o.order_status FROM imported_product_refund f
            JOIN order_record o ON o.id = f.order_id WHERE f.id = ?''', (refund_id,)).fetchone()
        if refund is None or refund['status'] != 'ACCREDITED' or refund['order_status'] != 'ACTIVE':
            raise ValueError('La recompra con el reembolso requiere una devolución acreditada de un pedido activo.')
        if connection.execute('SELECT 1 FROM product_refund_repurchase WHERE refund_id = ?', (refund_id,)).fetchone():
            raise ValueError('Esta devolución ya tiene una recompra vinculada.')
        amount = proposal['amount_cents']
        if type(amount) is not int or not 0 < amount <= refund['amount_cents']:
            raise ValueError('La recompra debe ser positiva y no superar el reembolso disponible; revisa la diferencia.')
        purchased = self._parse_iso_date(proposal.get('ordered_at'), 'La fecha de recompra')
        if purchased is None or purchased.isoformat() < refund['accredited_at']:
            raise ValueError('Confirma la fecha real de recompra, posterior o igual a la acreditación.')
        instrument = connection.execute('SELECT * FROM payment_instrument WHERE id = ? AND active = 1',
                                        (proposal.get('instrument_id'),)).fetchone()
        if (instrument is None or instrument['id'] != refund['destination_id']
                or instrument['instrument_type'] not in ('WALLET_BALANCE', 'OTHER')):
            raise ValueError('Esta recompra se financia con el reembolso: selecciona su misma billetera u otro saldo, no una tarjeta.')
        available = next(i for i in self.list_card_summaries() if i['instrument_id'] == instrument['id'])
        if max(available['wallet_balance_cents'], available['cash_balance_cents']) < amount:
            raise ValueError('El saldo registrado no cubre la recompra; revisa los movimientos reales.')
        if type(proposal.get('apply_surplus', False)) is not bool:
            raise ValueError('Confirma explícitamente si se aplica el sobrante.')
        from valenza.finance.refund_repurchase import refund_repurchase_amounts
        calculation = refund_repurchase_amounts(refund['original_cents'], refund['amount_cents'],
                                                amount, proposal.get('apply_surplus', False))
        applied = calculation['applied']
        after = proposal['final_allocations']
        before = {r['user_id']: r['final_cents'] for r in connection.execute(
            'SELECT * FROM product_refund_adjustment WHERE refund_id = ?', (refund_id,))}
        people = {p['id']: p for p in self.list_people() if p['active']}
        allowed = {r['user_id'] for r in connection.execute('SELECT user_id FROM order_allocation WHERE order_id = ?',
                                                          (refund['order_id'],))}
        if (any(type(v) is not int or v < 0 for v in after.values())
                or sum(after.values()) != calculation['final_total']
                or any(user not in people or user not in allowed for user in before.keys() | after.keys())):
            raise ValueError('Reparte exactamente el pendiente del producto original entre las personas del pedido.')
        for user in before.keys() | after.keys():
            item = next((r for r in self.list_collection_items() if r['order_id'] == refund['order_id']
                         and r['user_id'] == user), None)
            if item and item['remaining_cents'] + after.get(user, 0) - before.get(user, 0) < 0:
                raise ValueError('Los abonos existentes exceden el nuevo reparto; revísalos antes de guardar.')
        owner = next(p['id'] for p in people.values() if p['is_owner'])
        order_id = str(uuid4())
        self.create_order(order_id=order_id, ordered_at=purchased.isoformat(), merchant=refund['merchant'] + ' · Recompra',
            instrument_id=instrument['id'], original_cents=amount, discount_cents=0, charged_cents=amount,
            allocations=({'user_id': owner, 'amount_cents': amount},), actor=actor, _connection=connection)
        connection.execute('INSERT INTO product_refund_repurchase VALUES (?, ?, ?)', (refund_id, order_id, applied))
        deltas = {user: after.get(user, 0) - before.get(user, 0) for user in before.keys() | after.keys()}
        for user, delta in deltas.items():
            connection.execute('INSERT INTO product_repurchase_adjustment VALUES (?, ?, ?, ?)',
                               (refund_id, refund['order_id'], user, delta))
            # Original allocation and any receivable remain untouched, including zero shares.
            allocation = connection.execute('SELECT amount_cents FROM order_allocation WHERE order_id = ? AND user_id = ?',
                                            (refund['order_id'], user)).fetchone()
            connection.execute('''INSERT OR IGNORE INTO receivable
                (id,user_id,purchase_id,order_id,source_type,sale_cents,attributable_cost_cents,participant_role)
                VALUES (?, ?, ?, ?, 'ORDER', ?, ?, ?)''',
                (f"order:{refund['order_id']}:{user}", user, refund['order_id'], refund['order_id'],
                 allocation['amount_cents'], allocation['amount_cents'], 'PERSONAL' if people[user]['is_owner'] else 'FAMILY'))
        connection.execute('INSERT INTO product_repurchase_adjustment VALUES (?, ?, ?, ?)',
                           (refund_id, order_id, owner, -amount))
        self._insert_person_audit(connection, refund_id, 'PRODUCT_REFUND_REPURCHASED', actor,
            {'final_allocations': before}, {**proposal, 'order_id': order_id, 'applied_cents': applied,
            'original_adjustment_revision': deltas, 'funded_cents': amount}, entity_type='refund')
        return order_id

    def update_refund_repurchase_allocations(self, refund_id, final_allocations, *,
                                            expected_allocations=None, actor='desktop'):
        """Revise family responsibility only; keep both orders and bank events."""
        if not isinstance(final_allocations, dict) or any(
                type(value) is not int or value < 0 for value in final_allocations.values()):
            raise ValueError('Introduce importes no negativos y exactos en centavos.')
        with self.database.transaction() as connection:
            source = connection.execute('''SELECT f.*, l.applied_cents, l.order_id AS repurchase_order_id,
                o.order_status, r.order_status AS repurchase_status
                FROM imported_product_refund f JOIN product_refund_repurchase l ON l.refund_id=f.id
                JOIN order_record o ON o.id=f.order_id JOIN order_record r ON r.id=l.order_id
                WHERE f.id=?''', (refund_id,)).fetchone()
            if (source is None or source['status'] != 'ACCREDITED'
                    or source['order_status'] != 'ACTIVE' or source['repurchase_status'] != 'ACTIVE'):
                raise ValueError('Selecciona una devolución acreditada con recompra activa ya registrada.')
            required = source['original_cents'] - source['applied_cents']
            if sum(final_allocations.values()) != required:
                raise ValueError('Las participaciones deben sumar exactamente el pendiente original después del sobrante.')
            allowed = {r['user_id']: int(r['amount_cents']) for r in connection.execute(
                'SELECT user_id, amount_cents FROM order_allocation WHERE order_id=?', (source['order_id'],))}
            active = {p['id'] for p in self.list_people() if p['active']}
            if any(user not in allowed or user not in active for user in final_allocations):
                raise ValueError('Reparte el pendiente entre personas activas del pedido original.')
            baseline = {r['user_id']: int(r['final_cents']) for r in connection.execute(
                'SELECT user_id, final_cents FROM product_refund_adjustment WHERE refund_id=?', (refund_id,))}
            revisions = {r['user_id']: int(r['delta_cents']) for r in connection.execute(
                'SELECT user_id, delta_cents FROM product_repurchase_adjustment WHERE refund_id=? AND order_id=?',
                (refund_id, source['order_id']))}
            users = baseline.keys() | revisions.keys() | final_allocations.keys()
            before = {user: baseline.get(user, 0) + revisions.get(user, 0) for user in users}
            after = {user: final_allocations.get(user, 0) for user in users}
            if expected_allocations is not None and any(
                    expected_allocations.get(user, 0) != before.get(user, 0)
                    for user in users | expected_allocations.keys()):
                raise ValueError('El reparto cambió mientras lo editabas; vuelve a abrirlo antes de guardar.')
            if sum(before.values()) != required:
                raise ValueError('El reparto registrado no concilia; revisa su historial antes de corregirlo.')
            if before == after:
                return  # Repeated save creates neither a second adjustment nor an audit event.
            deltas = {user: after[user] - before[user] for user in users}
            accounts = {r['user_id']: r for r in self.list_collection_items() if r['order_id'] == source['order_id']}
            for user, delta in deltas.items():
                if accounts.get(user) and accounts[user]['remaining_cents'] + delta < 0:
                    raise ValueError('Los abonos existentes excederían el nuevo reparto; revísalos antes de guardar.')
            for user in users:
                # This table stores the current cumulative revision. Each previous
                # value and the incremental correction are retained in the audit log.
                connection.execute('''INSERT INTO product_repurchase_adjustment
                    (refund_id, order_id, user_id, delta_cents) VALUES (?, ?, ?, ?)
                    ON CONFLICT(refund_id, order_id, user_id) DO UPDATE SET delta_cents=excluded.delta_cents''',
                    (refund_id, source['order_id'], user, after[user] - baseline.get(user, 0)))
                if after[user] and user not in accounts:
                    person = next(p for p in self.list_people() if p['id'] == user)
                    connection.execute('''INSERT INTO receivable
                        (id,user_id,purchase_id,order_id,source_type,sale_cents,attributable_cost_cents,participant_role)
                        VALUES (?, ?, ?, ?, 'ORDER', ?, ?, ?)''',
                        (f"order:{source['order_id']}:{user}", user, source['order_id'], source['order_id'],
                         allowed[user], allowed[user], 'PERSONAL' if person['is_owner'] else 'FAMILY'))
            self._insert_person_audit(connection, refund_id, 'PRODUCT_REFUND_REPARTITIONED', actor,
                {'final_allocations': before, 'revision_cents': revisions},
                {'final_allocations': after, 'correction_cents': deltas, 'order_id': source['order_id'],
                 'repurchase_order_id': source['repurchase_order_id'], 'pending_cents': required}, entity_type='refund')

    def _insert_refund_movement(self, connection, refund_id, destination_id, accredited_at, amount, description):
        movement_id = f'refund:{refund_id}:{uuid4()}'
        self._insert_institution_movement(connection, movement_id, destination_id, accredited_at,
                                          'REFUND', amount, description, movement_id)
        connection.execute("UPDATE institution_movement SET status = 'ACCEPTED' WHERE id = ?", (movement_id,))
        return movement_id

    @staticmethod
    def _materialize_refund_participations(connection, refund_id):
        rows = connection.execute('''SELECT f.order_id, a.user_id, p.is_owner, o.amount_cents
            FROM imported_product_refund f JOIN product_refund_adjustment a ON a.refund_id = f.id
            JOIN person p ON p.id = a.user_id
            JOIN order_allocation o ON o.order_id = f.order_id AND o.user_id = a.user_id
            WHERE f.id = ? AND a.delta_cents != 0''', (refund_id,)).fetchall()
        for row in rows:
            connection.execute('''INSERT INTO receivable
                (id, user_id, purchase_id, order_id, source_type, sale_cents, attributable_cost_cents, participant_role)
                SELECT ?, ?, ?, ?, 'ORDER', ?, ?, ?
                WHERE NOT EXISTS (SELECT 1 FROM receivable WHERE order_id = ? AND user_id = ?)''',
                (f'order:{row["order_id"]}:{row["user_id"]}', row['user_id'], row['order_id'], row['order_id'],
                 row['amount_cents'], row['amount_cents'], 'PERSONAL' if row['is_owner'] else 'FAMILY',
                 row['order_id'], row['user_id']))

    def list_product_refunds(self, order_id):
        result = []
        for row in self.database.connection.execute('''SELECT f.*, i.alias AS destination_name,
            i.instrument_type AS destination_type FROM imported_product_refund f
            JOIN payment_instrument i ON i.id = f.destination_id WHERE f.order_id = ? ORDER BY f.product_index''', (order_id,)):
            item = dict(row)
            item['adjustments'] = [dict(a) for a in self.database.connection.execute(
                'SELECT * FROM product_refund_adjustment WHERE refund_id = ? ORDER BY user_id', (row['id'],))]
            linked = self.database.connection.execute('''SELECT l.*, o.ordered_at, o.charged_cents, i.alias AS payment_name
                FROM product_refund_repurchase l JOIN order_record o ON o.id = l.order_id
                JOIN payment_instrument i ON i.id = o.instrument_id WHERE l.refund_id = ?''', (row['id'],)).fetchone()
            item['repurchase'] = dict(linked) if linked else None
            if linked:
                revisions = {r['user_id']: r['delta_cents'] for r in self.database.connection.execute(
                    'SELECT user_id, delta_cents FROM product_repurchase_adjustment WHERE refund_id=? AND order_id=?',
                    (row['id'], order_id))}
                known = {a['user_id'] for a in item['adjustments']}
                for user in revisions.keys() - known:
                    item['adjustments'].append(dict(refund_id=row['id'], user_id=user,
                        original_cents=0, final_cents=0, delta_cents=0))
                for adjustment in item['adjustments']:
                    adjustment['effective_final_cents'] = adjustment['final_cents'] + revisions.get(adjustment['user_id'], 0)
            result.append(item)
        return result

    def _remove_refund_effects(self, connection, refund_id, actor):
        refund = connection.execute('''SELECT f.*, o.order_status FROM imported_product_refund f
            JOIN order_record o ON o.id=f.order_id WHERE f.id=?''', (refund_id,)).fetchone()
        if not refund or refund['order_status'] != 'ACTIVE':
            raise ValueError('Selecciona una devolución de un pedido activo.')
        if connection.execute('''SELECT 1 FROM receipt_application a JOIN receivable r ON r.id=a.receivable_id
            JOIN user_payment p ON p.id=a.payment_id WHERE r.order_id=?
            AND a.application_status='ACTIVE' AND p.payment_status='ACTIVE' LIMIT 1''', (refund['order_id'],)).fetchone():
            raise ValueError('Revierte los abonos del pedido antes de modificar su devolución.')
        linked = connection.execute('SELECT order_id FROM product_refund_repurchase WHERE refund_id=?', (refund_id,)).fetchone()
        if linked:
            self._cancel_order_record(connection, linked['order_id'], 'Reversión de devolución vinculada', actor)
            connection.execute('DELETE FROM product_repurchase_adjustment WHERE refund_id=?', (refund_id,))
            connection.execute('DELETE FROM product_refund_repurchase WHERE refund_id=?', (refund_id,))
        if refund['movement_id']:
            connection.execute("UPDATE institution_movement SET status='REJECTED' WHERE id=?", (refund['movement_id'],))
        connection.execute('DELETE FROM product_refund_adjustment WHERE refund_id=?', (refund_id,))
        connection.execute('DELETE FROM imported_product_refund WHERE id=?', (refund_id,))
        return dict(refund)

    def delete_product_refund(self, refund_id, *, actor='desktop'):
        with self.database.transaction() as connection:
            before = self._remove_refund_effects(connection, refund_id, actor)
            self._insert_person_audit(connection, refund_id, 'PRODUCT_REFUND_DELETED', actor,
                before, {'reversed': True}, entity_type='refund')

    def update_product_refund(self, refund_id, proposal, *, actor='desktop'):
        with self.database.transaction() as connection:
            before = connection.execute('SELECT * FROM imported_product_refund WHERE id=?', (refund_id,)).fetchone()
            if before is None:
                raise ValueError('La devolución ya no existe.')
            if connection.execute('SELECT 1 FROM product_refund_repurchase WHERE refund_id=?', (refund_id,)).fetchone():
                raise ValueError('Esta devolución tiene una recompra. Elimina primero la devolución y su recompra vinculada, y vuelve a registrarla.')
            order = self.get_order(before['order_id'])
            concepts = self.editable_order_concepts(order)
            evidence = dict(order['import_evidence'] or {})
            sources = evidence.get('products', [])
            evidence['products'] = [dict(description=c['description'], quantity=1, unit=c['amount_cents'],
                allocations=dict(c['allocations']), source_index=sources[i].get('source_index', i) if i < len(sources) else i)
                for i, c in enumerate(concepts)]
            if proposal['product_index'] != before['product_index']:
                raise ValueError('Para cambiar de producto, elimina esta devolución y registra la correcta.')
            evidence['fingerprint'] = evidence.get('fingerprint') or 'saved-order:' + order['id']
            evidence['refund'] = proposal['amount_cents']
            snapshot = self._remove_refund_effects(connection, refund_id, actor)
            self._insert_product_refunds(connection, order['id'], evidence, [proposal], actor, replacement_id=refund_id)
            self._insert_person_audit(connection, refund_id, 'PRODUCT_REFUND_EDITED', actor,
                snapshot, proposal, entity_type='refund')

    def confirm_product_refund(self, refund_id, accredited_at, *, actor='desktop'):
        accredited = self._parse_iso_date(accredited_at, 'La fecha de acreditación')
        if accredited is None:
            raise ValueError('Indica la fecha real de acreditación.')
        with self.database.transaction() as connection:
            refund = connection.execute('''SELECT f.*, o.order_status FROM imported_product_refund f
                JOIN order_record o ON o.id = f.order_id WHERE f.id = ?''', (refund_id,)).fetchone()
            if refund is None or refund['order_status'] != 'ACTIVE':
                raise ValueError('La devolución no existe o el pedido está anulado.')
            if refund['status'] == 'ACCREDITED':
                if refund['accredited_at'] != accredited.isoformat():
                    raise ValueError('El reembolso ya fue acreditado con otra fecha.')
                return  # Confirmar de nuevo nunca genera un segundo movimiento.
            for adjustment in connection.execute('SELECT * FROM product_refund_adjustment WHERE refund_id = ?', (refund_id,)):
                item = next((i for i in self.list_collection_items() if i['order_id'] == refund['order_id']
                             and i['user_id'] == adjustment['user_id']), None)
                if item and int(item['remaining_cents']) + adjustment['delta_cents'] < 0:
                    raise ValueError('Hay abonos que excederían la participación ajustada; revisa esos abonos antes de acreditar.')
            movement_id = self._insert_refund_movement(connection, refund_id, refund['destination_id'],
                accredited.isoformat(), refund['amount_cents'], 'Devolución de producto importado')
            connection.execute("UPDATE imported_product_refund SET status = 'ACCREDITED', accredited_at = ?, movement_id = ? WHERE id = ?",
                               (accredited.isoformat(), movement_id, refund_id))
            self._materialize_refund_participations(connection, refund_id)
            self._insert_person_audit(connection, refund_id, 'PRODUCT_REFUND_ACCREDITED', actor,
                {'status': 'PENDING'}, {'status': 'ACCREDITED', 'accredited_at': accredited.isoformat(),
                'destination_id': refund['destination_id'], 'amount_cents': refund['amount_cents']}, entity_type='refund')

    def find_import_duplicates(self, evidence: dict) -> list[str]:
        matches = []
        for row in self.database.connection.execute(
            "SELECT entity_id, new_value FROM audit_event WHERE action = 'PDF_IMPORTED'"
        ):
            previous = json.loads(row['new_value'])
            if (previous.get('fingerprint') == evidence.get('fingerprint') and evidence.get('fingerprint')) or (
                evidence.get('number') and previous.get('number') == evidence['number']
            ) or (previous.get('date') == evidence.get('date') and previous.get('charged') == evidence.get('charged')):
                matches.append(row['entity_id'])
        return matches

    def list_orders(self, status: str = "ACTIVE") -> list[dict[str, object]]:
        if status not in {"ACTIVE", "CANCELLED", "ALL"}:
            raise ValueError("El filtro de pedidos no es válido.")
        condition = "" if status == "ALL" else "WHERE order_status = ?"
        parameters: tuple[object, ...] = () if status == "ALL" else (status,)
        rows = self.database.connection.execute(
            f"""
            SELECT id, ordered_at, merchant, instrument_id, original_cents,
                   discount_cents, charged_cents, total_to_recover_cents, owner_cents,
                   purchase_mode, order_status, cancelled_at, cancelled_by,
                   cancellation_reason, COALESCE(t.title, '') AS title
            FROM order_record LEFT JOIN (
                SELECT entity_id, json_extract(new_value, '$.title') title, MAX(rowid) latest
                FROM audit_event WHERE action='ORDER_TITLE' GROUP BY entity_id
            ) t ON t.entity_id=order_record.id {condition}
            ORDER BY ordered_at DESC, id DESC
            """,
            parameters,
        ).fetchall()
        return [dict(row) for row in rows]

    def update_order_date(self, order_id: str, ordered_at: str, *, actor: str = "desktop") -> None:
        try:
            ordered_at = date.fromisoformat(ordered_at).isoformat()
        except (TypeError, ValueError):
            raise ValueError("Indica una fecha de compra válida.") from None
        with self.database.transaction() as connection:
            order = connection.execute(
                "SELECT ordered_at, order_status FROM order_record WHERE id = ?", (order_id,)
            ).fetchone()
            if order is None or order["order_status"] != "ACTIVE":
                raise ValueError("Selecciona un pedido activo para editar la fecha.")
            if order["ordered_at"] == ordered_at:
                return
            connection.execute("UPDATE order_record SET ordered_at = ? WHERE id = ?", (ordered_at, order_id))
            self._insert_person_audit(connection, order_id, "ORDER_DATE_UPDATED", actor,
                                      {"ordered_at": order["ordered_at"]}, {"ordered_at": ordered_at},
                                      entity_type="order")

    @staticmethod
    def _order_title(connection, order_id):
        row = connection.execute(
            "SELECT new_value FROM audit_event WHERE entity_id=? AND action='ORDER_TITLE' ORDER BY rowid DESC LIMIT 1",
            (order_id,)).fetchone()
        return json.loads(row[0])['title'] if row else ''

    def update_order_title(self, order_id, title, *, actor='desktop'):
        title = title.strip()
        if not title:
            raise ValueError('Elige o escribe un título para el pedido.')
        with self.database.transaction() as connection:
            if not connection.execute("SELECT 1 FROM order_record WHERE id=? AND order_status='ACTIVE'",
                                      (order_id,)).fetchone():
                raise ValueError('Selecciona un pedido activo.')
            previous = self._order_title(connection, order_id)
            if title != previous:
                self._insert_person_audit(connection, order_id, 'ORDER_TITLE', actor,
                                          {'title': previous}, {'title': title}, entity_type='order')

    def update_order_merchant(self, order_id: str, merchant: str, *, actor: str = "desktop") -> None:
        merchant = merchant.strip()
        if not merchant:
            raise ValueError("El comercio es obligatorio.")
        with self.database.transaction() as connection:
            order = connection.execute("SELECT merchant, order_status FROM order_record WHERE id = ?",
                                       (order_id,)).fetchone()
            if order is None or order["order_status"] != "ACTIVE":
                raise ValueError("Selecciona un pedido activo para editar el comercio.")
            if order["merchant"] == merchant:
                return
            connection.execute("UPDATE order_record SET merchant = ? WHERE id = ?", (merchant, order_id))
            self._insert_person_audit(connection, order_id, "ORDER_MERCHANT_UPDATED", actor,
                                      {"merchant": order["merchant"]}, {"merchant": merchant},
                                      entity_type="order")

    def cancel_order(self, order_id: str, *, reason: str, actor: str = "desktop") -> None:
        reason = reason.strip()
        if not reason:
            raise ValueError("Indica el motivo de la anulación.")
        with self.database.transaction() as connection:
            parent = connection.execute(
                "SELECT f.order_id FROM product_refund_repurchase l JOIN imported_product_refund f ON f.id=l.refund_id WHERE l.order_id=?",
                (order_id,),
            ).fetchone()
            root = parent['order_id'] if parent else order_id
            linked = [r['order_id'] for r in connection.execute(
                "SELECT l.order_id FROM product_refund_repurchase l JOIN imported_product_refund f ON f.id=l.refund_id WHERE f.order_id=?",
                (root,),
            )]
            for target in [root, *linked]:
                self._cancel_order_record(connection, target, reason, actor)

    def delete_order(self, order_id: str) -> None:
        """Permanently remove an order group and every payment linked to it."""
        with self.database.transaction() as connection:
            if not connection.execute(
                "SELECT 1 FROM order_record WHERE id = ?", (order_id,)
            ).fetchone():
                raise ValueError("El pedido no existe.")

            order_ids: set[str] = set()
            pending_order_ids = [order_id]
            while pending_order_ids:
                current = pending_order_ids.pop()
                if current in order_ids:
                    continue
                order_ids.add(current)
                parent_orders = connection.execute(
                    """
                    SELECT f.order_id
                    FROM product_refund_repurchase l
                    JOIN imported_product_refund f ON f.id = l.refund_id
                    WHERE l.order_id = ?
                    """,
                    (current,),
                ).fetchall()
                child_orders = connection.execute(
                    """
                    SELECT l.order_id
                    FROM product_refund_repurchase l
                    JOIN imported_product_refund f ON f.id = l.refund_id
                    WHERE f.order_id = ?
                    """,
                    (current,),
                ).fetchall()
                pending_order_ids.extend(
                    str(row["order_id"]) for row in (*parent_orders, *child_orders)
                )

            def select_related_ids(query: str, identities: set[str]) -> set[str]:
                if not identities:
                    return set()
                placeholders = ",".join("?" for _ in identities)
                return {
                    str(row[0])
                    for row in connection.execute(
                        query.format(placeholders), tuple(identities)
                    )
                }

            def delete_related_rows(table: str, column: str, identities: set[str]) -> None:
                if identities:
                    placeholders = ",".join("?" for _ in identities)
                    connection.execute(
                        f"DELETE FROM {table} WHERE {column} IN ({placeholders})",
                        tuple(identities),
                    )

            plan_ids = select_related_ids(
                "SELECT id FROM financing_plan WHERE order_id IN ({})", order_ids
            )
            installment_ids = select_related_ids(
                "SELECT id FROM installment WHERE plan_id IN ({})", plan_ids
            )
            receivable_ids = select_related_ids(
                "SELECT id FROM receivable WHERE order_id IN ({})", order_ids
            )
            receipt_payment_ids = select_related_ids(
                "SELECT DISTINCT payment_id FROM receipt_application "
                "WHERE receivable_id IN ({})",
                receivable_ids,
            )
            bank_payment_ids = select_related_ids(
                "SELECT DISTINCT payment_id FROM installment_payment_application "
                "WHERE installment_id IN ({})",
                installment_ids,
            )

            refund_ids = select_related_ids(
                "SELECT id FROM imported_product_refund WHERE order_id IN ({})",
                order_ids,
            )
            refund_ids.update(
                select_related_ids(
                    "SELECT refund_id FROM product_refund_repurchase "
                    "WHERE order_id IN ({})",
                    order_ids,
                )
            )
            adjusted_refund_ids = select_related_ids(
                "SELECT DISTINCT refund_id FROM product_repurchase_adjustment "
                "WHERE order_id IN ({})",
                order_ids,
            )
            movement_ids = select_related_ids(
                "SELECT movement_id FROM imported_product_refund "
                "WHERE order_id IN ({}) AND movement_id IS NOT NULL",
                order_ids,
            )

            target_charge_keys = {
                f"NORMAL:{identity}" for identity in order_ids
            } | {f"MSI:{identity}" for identity in installment_ids}

            def nested_values(value: object, key: str) -> set[str]:
                found: set[str] = set()
                if isinstance(value, dict):
                    for item_key, item_value in value.items():
                        if item_key == key and isinstance(item_value, str):
                            found.add(item_value)
                        found.update(nested_values(item_value, key))
                elif isinstance(value, list):
                    for item in value:
                        found.update(nested_values(item, key))
                return found

            direct_references = (
                order_ids
                | plan_ids
                | installment_ids
                | receivable_ids
                | refund_ids
                | adjusted_refund_ids
                | movement_ids
            )
            direct_markers = {json.dumps(identity) for identity in direct_references}
            linked_payment_candidates: set[str] = set()
            for event in connection.execute(
                "SELECT entity_id, old_value, new_value FROM audit_event"
            ):
                values = (event["old_value"], event["new_value"])
                references_order = str(event["entity_id"]) in direct_references or any(
                    marker in (value or "")
                    for marker in direct_markers
                    for value in values
                )
                if references_order:
                    for value in values:
                        if value is not None:
                            try:
                                linked_payment_candidates.update(
                                    nested_values(json.loads(value), "payment_id")
                                )
                                linked_payment_candidates.update(
                                    nested_values(json.loads(value), "bank_payment_id")
                                )
                                linked_payment_candidates.update(
                                    nested_values(json.loads(value), "person_payment_id")
                                )
                            except (TypeError, ValueError) as error:
                                raise ValueError(
                                    "No se pudo verificar el historial relacionado; "
                                    "no se eliminó el pedido."
                                ) from error

            target_charge_markers = {
                json.dumps(charge_key) for charge_key in target_charge_keys
            }
            for event in connection.execute(
                """
                SELECT entity_id, old_value, new_value
                FROM audit_event
                WHERE action IN (
                    'BANK_CHARGE_PAYMENT_APPLIED',
                    'BANK_CHARGE_APPLICATIONS_CLEARED'
                )
                """
            ):
                values = (event["old_value"], event["new_value"])
                if not any(
                    marker in (value or "")
                    for marker in target_charge_markers
                    for value in values
                ):
                    continue
                event_charge_keys: set[str] = set()
                for value in values:
                    if value is not None:
                        try:
                            event_charge_keys.update(
                                nested_values(json.loads(value), "charge_key")
                            )
                        except (TypeError, ValueError) as error:
                            raise ValueError(
                                "No se pudo verificar el historial de pagos; "
                                "no se eliminó el pedido."
                            ) from error
                if target_charge_keys.intersection(event_charge_keys):
                    bank_payment_ids.add(str(event["entity_id"]))

            receipt_payment_ids.update(
                select_related_ids(
                    "SELECT id FROM user_payment WHERE id IN ({})",
                    linked_payment_candidates,
                )
            )
            bank_payment_ids.update(
                select_related_ids(
                    "SELECT id FROM institution_payment WHERE id IN ({})",
                    linked_payment_candidates,
                )
            )
            linked_payment_ids = receipt_payment_ids | bank_payment_ids
            audit_references = direct_references | linked_payment_ids
            audit_markers = {json.dumps(identity) for identity in audit_references}
            audit_event_ids: set[str] = set()
            for event in connection.execute(
                "SELECT id, entity_id, old_value, new_value FROM audit_event"
            ):
                if str(event["entity_id"]) in audit_references or any(
                    marker in (event[column] or "")
                    for marker in audit_markers
                    for column in ("old_value", "new_value")
                ):
                    audit_event_ids.add(str(event["id"]))

            suggestion_ids = audit_references
            if suggestion_ids:
                placeholders = ",".join("?" for _ in suggestion_ids)
                connection.execute(
                    "DELETE FROM match_suggestion "
                    f"WHERE source_a_id IN ({placeholders}) "
                    f"OR source_b_id IN ({placeholders})",
                    tuple(suggestion_ids) * 2,
                )

            affected_installments = installment_ids | select_related_ids(
                "SELECT DISTINCT installment_id FROM installment_payment_application "
                "WHERE payment_id IN ({})",
                bank_payment_ids,
            )
            receipt_filters = []
            receipt_parameters: tuple[str, ...] = ()
            if receivable_ids:
                receipt_filters.append(
                    "receivable_id IN (" + ",".join("?" for _ in receivable_ids) + ")"
                )
                receipt_parameters += tuple(receivable_ids)
            if receipt_payment_ids:
                receipt_filters.append(
                    "payment_id IN (" + ",".join("?" for _ in receipt_payment_ids) + ")"
                )
                receipt_parameters += tuple(receipt_payment_ids)
            if receipt_filters:
                connection.execute(
                    "DELETE FROM receipt_application WHERE "
                    + " OR ".join(receipt_filters),
                    receipt_parameters,
                )

            installment_filters = []
            installment_parameters: tuple[str, ...] = ()
            if installment_ids:
                installment_filters.append(
                    "installment_id IN (" + ",".join("?" for _ in installment_ids) + ")"
                )
                installment_parameters += tuple(installment_ids)
            if bank_payment_ids:
                installment_filters.append(
                    "payment_id IN (" + ",".join("?" for _ in bank_payment_ids) + ")"
                )
                installment_parameters += tuple(bank_payment_ids)
            if installment_filters:
                connection.execute(
                    "DELETE FROM installment_payment_application WHERE "
                    + " OR ".join(installment_filters),
                    installment_parameters,
                )
            for installment_id in affected_installments - installment_ids:
                self._refresh_installment_payment_status(connection, installment_id)

            delete_related_rows("product_repurchase_adjustment", "order_id", order_ids)
            delete_related_rows("product_repurchase_adjustment", "refund_id", refund_ids)
            delete_related_rows("product_refund_repurchase", "order_id", order_ids)
            delete_related_rows("product_refund_repurchase", "refund_id", refund_ids)
            delete_related_rows("product_refund_adjustment", "refund_id", refund_ids)
            delete_related_rows("subscription_surcharge", "order_id", order_ids)
            delete_related_rows("subscription_charge", "order_id", order_ids)
            delete_related_rows("imported_product_refund", "order_id", order_ids)
            delete_related_rows("institution_movement", "id", movement_ids)
            delete_related_rows("user_payment", "id", receipt_payment_ids)
            delete_related_rows("institution_payment", "id", bank_payment_ids)
            delete_related_rows("receivable", "id", receivable_ids)
            delete_related_rows("financing_plan", "id", plan_ids)
            delete_related_rows("order_record", "id", order_ids)
            delete_related_rows("audit_event", "id", audit_event_ids)

    def _cancel_order_record(self, connection, order_id, reason, actor):
        order = connection.execute(
            "SELECT * FROM order_record WHERE id = ?", (order_id,)
        ).fetchone()
        if order is None:
            raise ValueError("El pedido no existe.")
        if order["order_status"] == "CANCELLED":
            raise ValueError("El pedido ya está anulado.")
        applied_receipts = connection.execute(
            """
            SELECT COALESCE(SUM(ra.amount_cents), 0)
            FROM receipt_application ra
            JOIN receivable r ON r.id = ra.receivable_id
            JOIN user_payment up ON up.id = ra.payment_id
            WHERE r.order_id = ? AND ra.application_status = 'ACTIVE' AND up.payment_status = 'ACTIVE'
            """,
            (order_id,),
        ).fetchone()[0]
        applied_installments = connection.execute(
            """
            SELECT COUNT(*)
            FROM installment_payment_application ipa
            JOIN installment i ON i.id = ipa.installment_id
            JOIN financing_plan f ON f.id = i.plan_id
            WHERE f.order_id = ? AND ipa.application_status = 'ACTIVE'
            """,
            (order_id,),
        ).fetchone()[0]
        if int(applied_receipts) or int(applied_installments):
            raise ValueError(
                "No se puede anular: el pedido tiene abonos personales o familiares "
                "o pagos aplicados a cuotas. Revierte esas operaciones "
                "explícitamente antes de intentarlo."
            )
        now = datetime.now(timezone.utc).isoformat()
        connection.execute(
            """
            UPDATE order_record
            SET order_status = 'CANCELLED', cancelled_at = ?,
                cancelled_by = ?, cancellation_reason = ?
            WHERE id = ? AND order_status = 'ACTIVE'
            """,
            (now, actor, reason, order_id),
        )
        connection.execute(
            "UPDATE institution_movement SET status='REJECTED' WHERE id IN (SELECT movement_id FROM imported_product_refund WHERE order_id=?)",
            (order_id,),
        )
        for refund in connection.execute('SELECT * FROM imported_product_refund WHERE order_id=?', (order_id,)).fetchall():
            # Release the active receipt identity for a corrected re-import;
            # keep the original reference in the audit and the refund itself.
            archived_key = f"cancelled-order:{order_id}:{refund['source_key']}"
            connection.execute('UPDATE imported_product_refund SET source_key=? WHERE id=?',
                               (archived_key, refund['id']))
            self._insert_person_audit(connection, refund['id'], 'PRODUCT_REFUND_CANCELLED_WITH_ORDER', actor,
                dict(refund), {'source_key': archived_key, 'order_id': order_id,
                               'excluded_from_balances': True, 'reason': reason}, entity_type='refund')
        self._insert_person_audit(
            connection, order_id, "ORDER_CANCELLED", actor,
            {"order_status": "ACTIVE"},
            {"order_status": "CANCELLED", "reason": reason, "cancelled_at": now},
            entity_type="order",
        )

    def apply_institution_payment_to_installment(
        self,
        *,
        payment_id: str,
        installment_id: str,
        amount_cents: int,
        actor: str = "desktop",
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("El importe aplicado debe ser mayor que cero.")
        with self.database.transaction() as connection:
            payment = connection.execute(
                "SELECT instrument_id, amount_cents, payment_status "
                "FROM institution_payment WHERE id = ?",
                (payment_id,),
            ).fetchone()
            installment = connection.execute(
                """
                SELECT i.*, f.instrument_id, f.order_id, o.order_status
                FROM installment i
                JOIN financing_plan f ON f.id = i.plan_id
                JOIN order_record o ON o.id = f.order_id
                WHERE i.id = ?
                """,
                (installment_id,),
            ).fetchone()
            if payment is None or installment is None:
                raise ValueError("El pago o la cuota no existe.")
            if payment["payment_status"] == "CANCELLED":
                raise ValueError("No se puede usar un pago anulado.")
            if installment["order_status"] == "CANCELLED":
                raise ValueError("No se puede aplicar un pago a un pedido anulado.")
            if payment["instrument_id"] != installment["instrument_id"]:
                raise ValueError("El pago y la cuota pertenecen a tarjetas distintas.")
            used_payment = connection.execute(
                """
                SELECT COALESCE(SUM(amount_cents), 0)
                FROM installment_payment_application
                WHERE payment_id = ? AND application_status = 'ACTIVE'
                """,
                (payment_id,),
            ).fetchone()[0]
            from .bank_allocations import payment_used
            used_payment = payment_used(self,payment_id)
            used_installment = connection.execute(
                """
                SELECT COALESCE(SUM(amount_cents), 0)
                FROM installment_payment_application
                WHERE installment_id = ? AND application_status = 'ACTIVE'
                """,
                (installment_id,),
            ).fetchone()[0]
            installment_total = int(installment["principal_cents"]) + int(
                installment["interest_cents"]
            )
            if int(used_payment) + amount_cents > int(payment["amount_cents"]):
                raise ValueError("La aplicación excede el pago disponible.")
            effective = next(i for i in self.list_installments(installment['instrument_id']) if i['id'] == installment_id)
            if amount_cents > effective['remaining_cents']:
                raise ValueError("La aplicación excede el saldo de la cuota.")
            applied_at = datetime.now(timezone.utc).isoformat()
            connection.execute(
                """
                INSERT INTO installment_payment_application
                    (payment_id, installment_id, amount_cents, applied_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(payment_id,installment_id) DO UPDATE SET
                    amount_cents=CASE WHEN installment_payment_application.application_status='ACTIVE'
                        THEN installment_payment_application.amount_cents+excluded.amount_cents ELSE excluded.amount_cents END,
                    applied_at=excluded.applied_at,application_status='ACTIVE',reversed_at=NULL,reversed_by=NULL,reversal_reason=NULL
                """,
                (payment_id, installment_id, amount_cents, applied_at),
            )
            # The legacy status CHECK has no PARTIAL value.  Partial payment
            # is represented by the auditable application sum; only a fully
            # covered installment changes to PAID.
            new_status = (
                "PAID" if int(used_installment) + amount_cents == installment_total
                else str(installment["status"])
            )
            connection.execute(
                "UPDATE installment SET status = ? WHERE id = ?",
                (new_status, installment_id),
            )
            self._insert_person_audit(
                connection, installment_id, "INSTALLMENT_PAYMENT_APPLIED", actor,
                {"applied_cents": int(used_installment)},
                {"applied_cents": int(used_installment) + amount_cents,
                 "payment_id": payment_id},
                entity_type="installment",
            )

    def list_installment_payment_applications(
        self, installment_id: str, *, include_reversed: bool = False
    ) -> list[dict[str, object]]:
        condition = "" if include_reversed else "AND application_status = 'ACTIVE'"
        rows = self.database.connection.execute(
            f"""
            SELECT payment_id, installment_id, amount_cents, applied_at,
                   application_status, reversed_at, reversal_reason
            FROM installment_payment_application
            WHERE installment_id = ? {condition}
            ORDER BY applied_at, payment_id
            """,
            (installment_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _validate_manual_concepts(concepts, original_cents, people):
        if not concepts:
            raise ValueError('Agrega al menos un concepto.')
        totals = {}
        for concept in concepts:
            amount = concept.get('amount_cents')
            shares = concept.get('allocations', {})
            if not isinstance(concept.get('description'), str) or not concept['description'].strip() or type(amount) is not int or amount <= 0:
                raise ValueError('Cada concepto necesita descripción e importe positivo en centavos.')
            if not isinstance(shares, dict) or not shares or any(type(value) is not int or value < 0 for value in shares.values()) or sum(shares.values()) != amount:
                raise ValueError('El reparto de cada concepto debe sumar exactamente su importe.')
            for person, value in shares.items():
                if person not in people or (value and not people[person]['active']):
                    raise ValueError('El reparto debe pertenecer a personas existentes y activas.')
                totals[person] = totals.get(person, 0) + value
        if sum(totals.values()) != original_cents:
            raise ValueError('Los conceptos deben sumar el importe original del pedido.')
        return totals

    def editable_order_concepts(self, order):
        if order['manual_concepts'] is not None:
            return order['manual_concepts']
        products = (order['import_evidence'] or {}).get('products', [])
        if products:
            return [dict(description=p['description'], amount_cents=p['quantity'] * p['unit'],
                         allocations=dict(p['allocations'])) for p in products]
        return [dict(description=order['merchant'], amount_cents=order['original_cents'],
                     allocations={a['user_id']: a['amount_cents'] for a in order['allocations']})]

    def correct_order_charge(self, order_id, charged_cents, *, expected_charged_cents, reason, actor='desktop'):
        """Correct bank evidence without redistributing responsibility or rewriting events."""
        if type(charged_cents) is not int or not 0 < charged_cents <= 9223372036854775807:
            raise ValueError('El cargo real debe ser positivo y expresado en centavos enteros.')
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError('Indica el motivo de la corrección del cargo bancario.')
        with self.database.transaction() as connection:
            order = self.get_order(order_id)
            if not order or order['order_status'] != 'ACTIVE':
                raise ValueError('Solo se puede corregir un pedido activo.')
            old = order['charged_cents']
            if old != expected_charged_cents:
                raise ValueError('El cargo cambió; vuelve a abrir el pedido antes de corregirlo.')
            if old == charged_cents:
                return
            instrument = connection.execute('SELECT instrument_type FROM payment_instrument WHERE id=?',
                                            (order['instrument_id'],)).fetchone()
            if instrument['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                raise ValueError('Esta opción corrige cargos de tarjeta o línea de crédito, no movimientos de Wallet.')
            if order['purchase_mode'] == 'MSI' or connection.execute(
                    'SELECT 1 FROM financing_plan WHERE order_id=?', (order_id,)).fetchone():
                raise ValueError('Este pedido tiene un plan MSI. Corregir el cargo exigiría revisar sus cuotas; no se modificarán automáticamente.')
            if connection.execute('SELECT 1 FROM subscription_charge WHERE order_id=?', (order_id,)).fetchone():
                raise ValueError('Este cargo está vinculado a una suscripción; requiere revisar su importe contratado antes de corregirlo.')
            if order['product_refunds'] or connection.execute(
                    'SELECT 1 FROM product_refund_repurchase WHERE order_id=?', (order_id,)).fetchone():
                raise ValueError('Este pedido tiene devolución o recompra vinculada. La corrección requiere revisar reembolso y compensaciones; usa su reparto existente para editar responsabilidades.')
            if connection.execute('SELECT 1 FROM product_repurchase_adjustment WHERE order_id=?', (order_id,)).fetchone():
                raise ValueError('Este pedido tiene compensaciones vinculadas; no se puede corregir aisladamente su cargo.')
            if charged_cents < old and connection.execute(
                    "SELECT 1 FROM institution_payment WHERE instrument_id=? AND payment_status='ACTIVE'",
                    (order['instrument_id'],)).fetchone():
                raise ValueError('La tarjeta tiene pagos bancarios activos. No se permite reducir aisladamente el cargo sin revisar su conciliación; ningún pago será alterado.')
            connection.execute('UPDATE order_record SET charged_cents=? WHERE id=?', (charged_cents, order_id))
            self._insert_person_audit(connection, order_id, 'ORDER_BANK_CHARGE_CORRECTED', actor,
                {'charged_cents': old}, {'charged_cents': charged_cents, 'difference_cents': charged_cents-old,
                 'reason': reason.strip(), 'instrument_id': order['instrument_id']}, entity_type='order')

    def update_manual_concepts(self, order_id, concepts, *, expected_concepts=None, actor='desktop'):
        """Edit one manual order atomically; preserve its charge, plan and receipts."""
        with self.database.transaction() as connection:
            order = self.get_order(order_id)
            if not order or order['order_status'] != 'ACTIVE':
                raise ValueError('Selecciona un pedido activo.')
            previous = self.editable_order_concepts(order)
            if expected_concepts is not None and previous != expected_concepts:
                raise ValueError('Los conceptos cambiaron; vuelve a abrir el pedido.')
            people = {r['id']: dict(r) for r in connection.execute('SELECT id, active, is_owner FROM person')}
            for account in order['receivables']:
                expected_role = 'PERSONAL' if people[account['user_id']]['is_owner'] else 'FAMILY'
                if account['participant_role'] != expected_role:
                    raise ValueError('La configuración de Yo cambió; revisa las participaciones originales.')
            totals = self._validate_manual_concepts(concepts, order['original_cents'], people)
            if concepts == previous:
                return
            if order['product_refunds']:
                if len(concepts) != len(previous) or any(
                        a['amount_cents'] != b['amount_cents'] for a, b in zip(concepts, previous)):
                    raise ValueError('Con devoluciones conserva el orden y los importes de los productos; puedes editar sus nombres y repartos.')
                for refund in order['product_refunds']:
                    old = previous[refund['product_index']]['allocations']
                    shares = concepts[refund['product_index']]['allocations']
                    if shares == old:
                        continue
                    users = shares.keys() | {a['user_id'] for a in refund['adjustments']}
                    gross = refund['original_cents']
                    final_total = gross - refund['amount_cents']
                    final = {u: final_total * shares.get(u, 0) // gross for u in users}
                    remainder = final_total - sum(final.values())
                    for u in sorted(users, key=lambda u: (-(final_total * shares.get(u, 0) % gross), u))[:remainder]:
                        final[u] += 1
                    for u in users:
                        connection.execute('''INSERT INTO product_refund_adjustment
                            (refund_id,user_id,original_cents,final_cents,delta_cents) VALUES (?,?,?,?,?)
                            ON CONFLICT(refund_id,user_id) DO UPDATE SET original_cents=excluded.original_cents,
                            final_cents=excluded.final_cents,delta_cents=excluded.delta_cents''',
                            (refund['id'], u, shares.get(u, 0), final[u], final[u] - shares.get(u, 0)))
                    if refund['repurchase']:
                        net = gross - refund['repurchase']['applied_cents']
                        net_shares = {u: net * shares.get(u, 0) // gross for u in users}
                        remainder = net - sum(net_shares.values())
                        for u in sorted(users, key=lambda u: (-(net * shares.get(u, 0) % gross), u))[:remainder]:
                            net_shares[u] += 1
                        for u in users:
                            connection.execute('''INSERT INTO product_repurchase_adjustment VALUES (?,?,?,?)
                                ON CONFLICT(refund_id,order_id,user_id) DO UPDATE SET delta_cents=excluded.delta_cents''',
                                (refund['id'], order_id, u, net_shares[u] - final[u]))
            linked = connection.execute('SELECT refund_id FROM product_refund_repurchase WHERE order_id=?', (order_id,)).fetchone()
            if linked:
                connection.execute('DELETE FROM product_repurchase_adjustment WHERE refund_id=? AND order_id=?', (linked['refund_id'], order_id))
                for u, amount in totals.items():
                    connection.execute('INSERT INTO product_repurchase_adjustment VALUES (?,?,?,?)',
                                       (linked['refund_id'], order_id, u, -amount))
            surcharges = {r['user_id']:r['amount_cents'] for r in connection.execute('SELECT user_id,amount_cents FROM subscription_surcharge WHERE order_id=?',(order_id,))}
            for account in self.list_collection_items():
                adjustment = int(account['sale_cents']) - next((int(a['sale_cents']) for a in order['receivables'] if a['user_id'] == account['user_id']), 0)
                if account['order_id'] == order_id and totals.get(account['user_id'], 0)+surcharges.get(account['user_id'],0)+adjustment < int(account['paid_cents']):
                    raise ValueError('El nuevo reparto es menor que los abonos ya registrados.')
            existing = {a['user_id'] for a in order['allocations']}
            owner_id = next((key for key, p in people.items() if p['active'] and p['is_owner']), None)
            if owner_id is None:
                raise ValueError('Configura Yo antes de editar el reparto.')
            for person in existing | set(totals) | {owner_id}:
                amount = totals.get(person, 0)
                connection.execute('''INSERT INTO order_allocation VALUES (?, ?, ?)
                    ON CONFLICT(order_id, user_id) DO UPDATE SET amount_cents=excluded.amount_cents''', (order_id, person, amount))
                role = 'PERSONAL' if people[person]['is_owner'] else 'FAMILY'
                connection.execute('''UPDATE receivable SET sale_cents=?, attributable_cost_cents=?
                    WHERE order_id=? AND user_id=?''', (amount+surcharges.get(person,0), amount, order_id, person))
                if amount and not connection.execute('SELECT 1 FROM receivable WHERE order_id=? AND user_id=?', (order_id, person)).fetchone():
                    connection.execute('''INSERT INTO receivable
                        (id,user_id,purchase_id,order_id,source_type,sale_cents,attributable_cost_cents,participant_role)
                        VALUES (?, ?, ?, ?, 'ORDER', ?, ?, ?)''', (f'order:{order_id}:{person}', person, order_id, order_id, amount, amount, role))
            connection.execute('UPDATE order_record SET owner_cents=? WHERE id=?',
                               (sum(amount for key, amount in totals.items() if people[key]['is_owner']), order_id))
            self._insert_person_audit(connection, order_id, 'MANUAL_CONCEPTS_SAVED', actor,
                                      previous, concepts, entity_type='order')

    def get_order(self, order_id: str) -> dict[str, object] | None:
        row = self.database.connection.execute(
            "SELECT * FROM order_record WHERE id = ?", (order_id,)
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        result['title'] = self._order_title(self.database.connection, order_id)
        manual = self.database.connection.execute(
            "SELECT new_value FROM audit_event WHERE entity_id=? AND action='MANUAL_CONCEPTS_SAVED' ORDER BY rowid DESC LIMIT 1",
            (order_id,),
        ).fetchone()
        result['manual_concepts'] = json.loads(manual['new_value']) if manual else None
        evidence = self.database.connection.execute(
            "SELECT new_value FROM audit_event WHERE entity_id = ? AND action = 'PDF_IMPORTED' ORDER BY occurred_at DESC LIMIT 1",
            (order_id,),
        ).fetchone()
        result['import_evidence'] = json.loads(evidence['new_value']) if evidence else None
        result['product_refunds'] = self.list_product_refunds(order_id)
        result["allocations"] = [
            dict(item)
            for item in self.database.connection.execute(
                "SELECT * FROM order_allocation WHERE order_id = ? ORDER BY user_id",
                (order_id,),
            ).fetchall()
        ]
        result["receivables"] = [
            dict(item)
            for item in self.database.connection.execute(
                "SELECT * FROM receivable WHERE order_id = ? ORDER BY user_id",
                (order_id,),
            ).fetchall()
        ]
        plan = self.database.connection.execute(
            "SELECT * FROM financing_plan WHERE order_id = ?", (order_id,)
        ).fetchone()
        result["financing_plan"] = dict(plan) if plan else None
        if plan:
            result["installments"] = [
                dict(item) for item in self.database.connection.execute(
                    """
                    SELECT i.*, a.period_key, a.status AS assignment_status,
                           a.requires_review
                    FROM installment i
                    LEFT JOIN installment_period_assignment a
                        ON a.installment_id = i.id
                    WHERE i.plan_id = ? ORDER BY i.number
                    """,
                    (plan["id"],),
                ).fetchall()
            ]
        else:
            result["installments"] = []
        return result

    @staticmethod
    def _parse_iso_date(value: str | None, label: str) -> date | None:
        if value is None or not str(value).strip():
            return None
        try:
            return date.fromisoformat(str(value))
        except ValueError as error:
            raise ValueError(f"{label}: usa el formato AAAA-MM-DD.") from error

    @classmethod
    def _required_iso_date(cls, value, label):
        parsed = cls._parse_iso_date(value, label)
        if parsed is None:
            raise ValueError(f'{label} es obligatoria; usa AAAA-MM-DD.')
        return parsed.isoformat()

    @staticmethod
    def _next_month(value: date) -> date:
        year, month = value.year + (value.month == 12), 1 if value.month == 12 else value.month + 1
        return value.replace(year=year, month=month, day=1)

    @classmethod
    def _period_key(cls, due_date: date, closing_day: int) -> str:
        if due_date.day <= closing_day:
            return f"{due_date.year:04d}-{due_date.month:02d}"
        next_month = cls._next_month(due_date)
        return f"{next_month.year:04d}-{next_month.month:02d}"

    def _insert_financing_plan(
        self,
        connection,
        *,
        plan_id: str,
        order_id: str,
        instrument_id: str,
        principal_cents: int,
        interest_cents: int,
        due_dates: tuple[str | None, ...],
    ) -> None:
        if principal_cents <= 0 or interest_cents < 0:
            raise ValueError("El principal MSI debe ser positivo y los intereses no negativos.")
        if not due_dates:
            raise ValueError("El plan MSI requiere al menos una cuota.")
        instrument = connection.execute('SELECT instrument_type FROM payment_instrument WHERE id=?',(instrument_id,)).fetchone()
        if not instrument or instrument['instrument_type'] not in {'CREDIT_CARD','CREDIT_LINE'}:
            raise ValueError('MSI requiere tarjeta o línea de crédito; una billetera no genera cuotas de crédito.')
        if len(due_dates)>60:
            raise ValueError('El plan admite hasta 60 mensualidades.')
        order = connection.execute(
            "SELECT ordered_at, purchase_mode FROM order_record WHERE id = ?",
            (order_id,),
        ).fetchone()
        if order is None:
            raise ValueError("El pedido no existe.")
        if order["purchase_mode"] != "MSI":
            raise ValueError("Solo los pedidos MSI pueden tener un plan.")
        if connection.execute(
            "SELECT 1 FROM financing_plan WHERE order_id = ?", (order_id,)
        ).fetchone():
            raise ValueError("El pedido ya tiene un plan de financiamiento.")
        purchase_date = self._parse_iso_date(order["ordered_at"], "La fecha del pedido")
        parsed_dates = tuple(
            self._parse_iso_date(value, f"La fecha de la cuota {number}")
            for number, value in enumerate(due_dates, 1)
        )
        known_dates = [d for d in parsed_dates if d is not None]
        if any(a>=b for a,b in zip(known_dates,known_dates[1:])):
            raise ValueError('Las fechas de las mensualidades deben ser crecientes.')
        if any(value is None for value in parsed_dates):
            status = "PENDING_CONFIRMATION"
        else:
            status = "CONFIRMED"
        plan_calendar = None
        if purchase_date is not None:
            plan_calendar = connection.execute(
                """
                SELECT * FROM instrument_calendar
                WHERE instrument_id = ? AND effective_from <= ?
                  AND (effective_to IS NULL OR effective_to > ?)
                ORDER BY revision DESC LIMIT 1
                """,
                (instrument_id, purchase_date.isoformat(), purchase_date.isoformat()),
            ).fetchone()
        principal_each, principal_residual = divmod(principal_cents, len(due_dates))
        interest_each, interest_residual = divmod(interest_cents, len(due_dates))
        connection.execute(
            """
            INSERT INTO financing_plan
                (id, order_id, instrument_id, principal_cents, interest_cents,
                 installment_count, first_due_date, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                plan_id, order_id, instrument_id, principal_cents, interest_cents,
                len(due_dates), parsed_dates[0].isoformat() if parsed_dates[0] else None,
                status if plan_calendar or status == "PENDING_CONFIRMATION" else "PENDING_CONFIRMATION",
            ),
        )
        for number, due_date in enumerate(parsed_dates, 1):
            installment_id = f"{plan_id}-{number}"
            principal = principal_each + (1 if number <= principal_residual else 0)
            interest = interest_each + (1 if number <= interest_residual else 0)
            connection.execute(
                """
                INSERT INTO installment
                    (id, plan_id, number, due_date, principal_cents, interest_cents)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    installment_id, plan_id, number,
                    due_date.isoformat() if due_date else None,
                    principal, interest,
                ),
            )
            period_key = None
            requires_review = 1
            calendar_id = None
            revision = None
            assignment_status = "PROPOSED"
            if plan_calendar and due_date:
                period_key = self._period_key(due_date, int(plan_calendar["closing_day"]))
                requires_review = 0
                calendar_id = plan_calendar["id"]
                revision = plan_calendar["revision"]
                assignment_status = "ACCEPTED"
            connection.execute(
                """
                INSERT INTO installment_period_assignment
                    (id, installment_id, calendar_id, period_key, source,
                     calendar_revision, status, requires_review)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"period:{installment_id}", installment_id, calendar_id,
                    period_key, "purchase-date-calendar", revision,
                    assignment_status, requires_review,
                ),
            )

    def link_order_to_msi(self, order_id, due_dates, *, actor='desktop', review_calendar=False, calendar_exception_reason=None):
        """Classify the existing charge; never create a second order or receivable."""
        with self.database.transaction() as connection:
            order = self.get_order(order_id)
            if not order or order['order_status'] != 'ACTIVE':
                raise ValueError('Selecciona un pedido activo.')
            if order['financing_plan']:
                raise ValueError('El pedido ya tiene un plan; edita sus cuotas.')
            if connection.execute('SELECT 1 FROM subscription_charge WHERE order_id=?',(order_id,)).fetchone():
                raise ValueError('El cargo ya pertenece a una suscripción mensual.')
            if not 1 <= len(due_dates) <= 60 or any(not d for d in due_dates):
                raise ValueError('Indica entre 1 y 60 fechas de mensualidades.')
            dates = [self._required_iso_date(d,'La fecha de mensualidad') for d in due_dates]
            if dates[0] < order['ordered_at'] or any(a>=b for a,b in zip(dates,dates[1:])):
                raise ValueError('Las mensualidades deben tener fechas crecientes, posteriores a la compra.')
            problems = []
            if review_calendar:
                from .msi_date_review import validate_review
                problems = validate_review(self,order['instrument_id'],order['ordered_at'],dates,calendar_exception_reason)
            if problems:
                from .msi_date_review import audit_exception
                audit_exception(self,connection,order_id,order['instrument_id'],dates,calendar_exception_reason,problems,actor)
            connection.execute("UPDATE order_record SET purchase_mode='MSI' WHERE id=?",(order_id,))
            self._insert_financing_plan(connection,plan_id=f'plan:{order_id}',order_id=order_id,
                instrument_id=order['instrument_id'],principal_cents=order['charged_cents'],interest_cents=0,due_dates=tuple(dates))
            self._insert_person_audit(connection,order_id,'ORDER_LINKED_TO_MSI',actor,
                dict(purchase_mode=order['purchase_mode']),dict(purchase_mode='MSI',due_dates=dates),entity_type='order')

    def adjust_msi_remaining(self, order_id, remaining_cents, reason, *, actor='desktop'):
        """Audited forecast adjustment. Actual bank and family balances stay intact."""
        if type(remaining_cents) is not int or remaining_cents < 0 or not reason.strip():
            raise ValueError('Indica saldo previsto no negativo y motivo del ajuste.')
        with self.database.transaction() as connection:
            order = self.get_order(order_id)
            if not order or order['order_status'] != 'ACTIVE' or not order['financing_plan']:
                raise ValueError('El pedido no tiene un plan MSI activo.')
            plan = order['financing_plan']
            if plan['interest_cents']:
                raise ValueError('Este ajuste solo admite planes sin intereses.')
            installments = [i for i in self.list_installments(order['instrument_id']) if i['order_id']==order_id]
            applied = sum(i['applied_cents'] for i in installments)
            if remaining_cents+applied > order['charged_cents']:
                raise ValueError('El saldo previsto más pagos aplicados no puede superar el cargo original.')
            original_each,original_residual = divmod(order['charged_cents'],len(installments))
            pending = [i for i in installments if i['remaining_cents'] > 0 or
                       i['applied_cents'] < original_each+(i['number'] <= original_residual)]
            if not pending and remaining_cents:
                raise ValueError('No hay cuotas pendientes a las cuales aplicar el ajuste.')
            each,residual = divmod(remaining_cents,len(pending)) if pending else (0,0)
            for index,item in enumerate(pending):
                value = each+(index < residual)
                connection.execute('UPDATE installment SET principal_cents=?,status=? WHERE id=?',
                    (item['applied_cents']+value,'ADJUSTED' if value else 'PAID',item['id']))
            connection.execute('UPDATE financing_plan SET principal_cents=? WHERE id=?',(remaining_cents+applied,plan['id']))
            self._insert_person_audit(connection,plan['id'],'MSI_FORECAST_ADJUSTED',actor,
                dict(remaining_cents=sum(i['remaining_cents'] for i in installments),installments=installments),
                dict(remaining_cents=remaining_cents,reason=reason.strip(),bank_balance_unchanged=True,
                     installments=[dict(r) for r in connection.execute('SELECT * FROM installment WHERE plan_id=? ORDER BY number',(plan['id'],))]),entity_type='financing_plan')

    def create_financing_plan(
        self,
        *,
        plan_id: str,
        order_id: str,
        due_dates: tuple[str | None, ...],
        interest_cents: int = 0,
        actor: str = "desktop",
    ) -> None:
        with self.database.transaction() as connection:
            order = connection.execute(
                "SELECT instrument_id, charged_cents, purchase_mode FROM order_record WHERE id = ?",
                (order_id,),
            ).fetchone()
            if order is None:
                raise ValueError("El pedido no existe.")
            if order["purchase_mode"] != "MSI":
                raise ValueError("Primero clasifica el pedido como MSI.")
            self._insert_financing_plan(
                connection,
                plan_id=plan_id,
                order_id=order_id,
                instrument_id=order["instrument_id"],
                principal_cents=int(order["charged_cents"]),
                interest_cents=interest_cents,
                due_dates=due_dates,
            )
            self._insert_person_audit(
                connection, plan_id, "FINANCING_PLAN_CREATED", actor, None,
                {"order_id": order_id, "installments": len(due_dates),
                 "principal_cents": int(order["charged_cents"]),
                 "interest_cents": interest_cents},
                entity_type="financing_plan",
            )

    def list_installments(
        self, instrument_id: str, period_key: str | None = None
    ) -> list[dict[str, object]]:
        parameters: list[object] = [instrument_id]
        query = """
            SELECT i.id, i.number, i.due_date, i.principal_cents,
                   i.interest_cents, i.status, f.order_id, o.merchant,
                   a.period_key, a.requires_review, f.status AS plan_status
            FROM installment i
            JOIN financing_plan f ON f.id = i.plan_id
            JOIN order_record o ON o.id = f.order_id
            LEFT JOIN installment_period_assignment a ON a.installment_id = i.id
            WHERE f.instrument_id = ? AND o.order_status = 'ACTIVE'
        """
        # Compute the full plan before filtering so credits are never allocated
        # again independently for every requested month.
        query += " ORDER BY i.due_date IS NULL, i.due_date, i.number"
        result = []
        for row in self.database.connection.execute(query, parameters).fetchall():
            item = dict(row)
            item["applied_cents"] = sum(
                int(application["amount_cents"])
                for application in self.list_installment_payment_applications(
                    str(item["id"])
                )
            )
            total = int(item["principal_cents"]) + int(item["interest_cents"])
            item["remaining_cents"] = max(total - int(item["applied_cents"]), 0)
            item["payment_status"] = (
                "PAID" if item["remaining_cents"] == 0
                else "PARTIAL" if item["applied_cents"] else "PENDING"
            )
            result.append(item)
        from valenza.finance.installment_projection import split_cents
        for order_id in {item['order_id'] for item in result}:
            installments = sorted((i for i in result if i['order_id'] == order_id), key=lambda i: i['number'])
            credited = self.database.connection.execute(
                "SELECT COALESCE(SUM(amount_cents),0) FROM imported_product_refund "
                "WHERE order_id=? AND status='ACCREDITED' AND destination_id=?",
                (order_id, instrument_id)).fetchone()[0]
            charged = self.database.connection.execute(
                "SELECT charged_cents FROM order_record WHERE id=?", (order_id,)).fetchone()[0]
            applied = sum(i['applied_cents'] for i in installments)
            pending = sum(i['remaining_cents'] for i in installments)
            # A manually corrected forecast may already include the credit.
            # Cap against net original principal instead of subtracting twice.
            reduction = min(pending, max(0, pending - max(0, charged + sum(i['interest_cents'] for i in installments) - credited - applied))) if credited else 0
            principal_pending = [min(i['remaining_cents'], i['principal_cents']) for i in installments]
            portions = split_cents(min(reduction, sum(principal_pending)), principal_pending)
            for item, credit in zip(installments, portions):
                item['original_principal_cents'] = item['principal_cents']
                item['refund_cents'] = credit
                item['principal_cents'] -= credit
                item['remaining_cents'] -= credit
                item['payment_status'] = ('PAID' if not item['remaining_cents'] else
                                          'PARTIAL' if item['applied_cents'] else 'PENDING')
        return [item for item in result if period_key is None or item['period_key'] == period_key]

    def confirm_installment_period(
        self,
        *,
        assignment_id: str,
        period_key: str,
        actor: str = "desktop",
    ) -> None:
        try:
            year, month = (int(part) for part in period_key.split("-"))
            if not 1 <= month <= 12 or year < 1:
                raise ValueError
        except (ValueError, TypeError) as error:
            raise ValueError("El periodo debe tener formato AAAA-MM.") from error
        with self.database.transaction() as connection:
            row = connection.execute(
                """
                SELECT period_key, requires_review
                FROM installment_period_assignment WHERE id = ?
                """,
                (assignment_id,),
            ).fetchone()
            if row is None:
                raise ValueError("La asignación de periodo no existe.")
            connection.execute(
                """
                UPDATE installment_period_assignment
                SET period_key = ?, status = 'ACCEPTED', requires_review = 0,
                    source = 'manual-confirmation'
                WHERE id = ?
                """,
                (period_key, assignment_id),
            )
            self._insert_person_audit(
                connection, assignment_id, "INSTALLMENT_PERIOD_CONFIRMED",
                actor,
                {"period_key": row["period_key"], "requires_review": bool(row["requires_review"])},
                {"period_key": period_key, "requires_review": False},
                entity_type="installment_period_assignment",
            )

    def correct_installment_due_date(
        self,
        *,
        installment_id: str,
        due_date: str,
        actor: str = "desktop",
        review_calendar=False, calendar_exception_reason=None,
    ) -> None:
        parsed = self._parse_iso_date(due_date, "La fecha de la cuota")
        if parsed is None:
            raise ValueError("La fecha de la cuota es obligatoria.")
        with self.database.transaction() as connection:
            installment = connection.execute(
                """
                SELECT i.due_date, i.plan_id, i.number, f.instrument_id, f.order_id, o.ordered_at, o.order_status
                FROM installment i
                JOIN financing_plan f ON f.id = i.plan_id
                JOIN order_record o ON o.id = f.order_id
                WHERE i.id = ?
                """,
                (installment_id,),
            ).fetchone()
            if installment is None:
                raise ValueError("La cuota no existe.")
            if installment["order_status"] == "CANCELLED":
                raise ValueError("No se puede modificar una cuota de un pedido anulado.")
            other_dates = connection.execute('SELECT number,due_date FROM installment WHERE plan_id=? AND id<>? AND due_date IS NOT NULL',(installment['plan_id'],installment_id)).fetchall()
            if any((r['number'] < installment['number'] and r['due_date'] >= parsed.isoformat()) or
                   (r['number'] > installment['number'] and r['due_date'] <= parsed.isoformat()) for r in other_dates):
                raise ValueError('La fecha debe conservar el orden de las mensualidades.')
            if review_calendar:
                from .msi_date_review import validate_review, audit_exception
                problems = validate_review(self,installment['instrument_id'],installment['ordered_at'],
                    (parsed.isoformat(),),calendar_exception_reason)
                audit_exception(self,connection,installment['order_id'],installment['instrument_id'],
                    (parsed.isoformat(),),calendar_exception_reason,problems,actor)
            old_date = installment["due_date"]
            calendar = connection.execute(
                """
                SELECT * FROM instrument_calendar
                WHERE instrument_id = ? AND effective_from <= ?
                  AND (effective_to IS NULL OR effective_to > ?)
                ORDER BY revision DESC LIMIT 1
                """,
                (installment["instrument_id"], parsed.isoformat(), parsed.isoformat()),
            ).fetchone()
            period_key = None
            requires_review = 1
            calendar_id = None
            revision = None
            status = "PROPOSED"
            if calendar:
                period_key = self._period_key(parsed, int(calendar["closing_day"]))
                requires_review = 0
                calendar_id = calendar["id"]
                revision = calendar["revision"]
                status = "ACCEPTED"
            connection.execute(
                "UPDATE installment SET due_date = ? WHERE id = ?",
                (parsed.isoformat(), installment_id),
            )
            connection.execute(
                """
                UPDATE installment_period_assignment
                SET calendar_id = ?, period_key = ?, source = 'manual-correction',
                    calendar_revision = ?, status = ?, requires_review = ?
                WHERE installment_id = ?
                """,
                (
                    calendar_id, period_key, revision, status, requires_review,
                    installment_id,
                ),
            )
            self._insert_person_audit(
                connection, installment_id, "INSTALLMENT_DUE_DATE_CORRECTED",
                actor, {"due_date": old_date},
                {"due_date": parsed.isoformat(), "period_key": period_key,
                 "requires_review": bool(requires_review)},
                entity_type="installment",
            )

    def add_institution_movement(
        self,
        movement_id: str,
        instrument_id: str,
        posted_at: str,
        kind: str,
        amount_cents: int,
        description: str,
        external_ref: str | None = None,
    ) -> None:
        with self.database.transaction() as connection:
            self._insert_institution_movement(connection, movement_id, instrument_id, posted_at,
                                               kind, amount_cents, description, external_ref)

    @staticmethod
    def _insert_institution_movement(connection, movement_id, instrument_id, posted_at,
                                     kind, amount_cents, description, external_ref):
        connection.execute(
            """
            INSERT INTO institution_movement
                (id, instrument_id, posted_at, kind, amount_cents, description, external_ref)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (movement_id, instrument_id, posted_at, kind, amount_cents, description, external_ref),
        )

    def record_institution_payment(
        self,
        *,
        payment_id: str,
        instrument_id: str,
        paid_at: str,
        amount_cents: int,
        reference: str | None = None,
        actor: str = "desktop",
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("El pago a la tarjeta debe ser mayor que cero.")
        parsed_paid_at = self._parse_iso_date(paid_at, "La fecha del pago")
        if parsed_paid_at is None:
            raise ValueError("La fecha del pago es obligatoria.")
        with self.database.transaction() as connection:
            instrument = connection.execute(
                "SELECT id, instrument_type FROM payment_instrument WHERE id = ? AND active = 1",
                (instrument_id,),
            ).fetchone()
            if instrument is None:
                raise ValueError("La tarjeta seleccionada no existe o está inactiva.")
            if instrument['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                raise ValueError('Un pago a tarjeta requiere un instrumento de crédito; una billetera no tiene deuda de crédito.')
            connection.execute(
                """
                INSERT INTO institution_payment
                    (id, instrument_id, paid_at, amount_cents, reference)
                VALUES (?, ?, ?, ?, ?)
                """,
                (payment_id, instrument_id, parsed_paid_at.isoformat(), amount_cents, reference),
            )
            self._insert_person_audit(
                connection,
                payment_id,
                "INSTITUTION_PAYMENT_RECORDED",
                actor,
                None,
                {
                    "instrument_id": instrument_id,
                    "paid_at": paid_at,
                    "amount_cents": amount_cents,
                    "reference": reference,
                },
                entity_type="institution_payment",
            )

    def update_institution_payment(
        self,
        payment_id: str,
        *,
        paid_at: str,
        amount_cents: int,
        reference: str | None = None,
        actor: str = "desktop",
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("El pago a la tarjeta debe ser mayor que cero.")
        parsed_paid_at = self._parse_iso_date(paid_at, "La fecha del pago")
        if parsed_paid_at is None:
            raise ValueError("La fecha del pago es obligatoria.")
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM institution_payment WHERE id = ?", (payment_id,)
            ).fetchone()
            if row is None or row["payment_status"] == "CANCELLED":
                raise ValueError("El pago seleccionado no existe o está anulado.")
            applied = connection.execute(
                """
                SELECT COALESCE(SUM(amount_cents), 0)
                FROM installment_payment_application
                WHERE payment_id = ? AND application_status = 'ACTIVE'
                """,
                (payment_id,),
            ).fetchone()[0]
            if amount_cents < int(applied):
                raise ValueError(
                    "No puedes reducir el pago por debajo de lo ya aplicado a cuotas."
                )
            from .bank_allocations import payment_used, funding
            if amount_cents < payment_used(self,payment_id) or amount_cents < funding(self).get(payment_id,0):
                raise ValueError('No puedes reducir el pago por debajo de sus aplicaciones o dinero familiar utilizado.')
            try:
                connection.execute(
                    """
                    UPDATE institution_payment
                    SET paid_at = ?, amount_cents = ?, reference = ?
                    WHERE id = ?
                    """,
                    (parsed_paid_at.isoformat(), amount_cents, reference, payment_id),
                )
            except Exception as error:
                if "UNIQUE constraint" in str(error):
                    raise ValueError("Ya existe otro pago con esa referencia.") from error
                raise
            self._insert_person_audit(
                connection, payment_id, "INSTITUTION_PAYMENT_UPDATED", actor,
                {"paid_at": row["paid_at"], "amount_cents": row["amount_cents"],
                 "reference": row["reference"]},
                {"paid_at": paid_at, "amount_cents": amount_cents, "reference": reference},
                entity_type="institution_payment",
            )

    def cancel_institution_payment(
        self,
        payment_id: str,
        *,
        reason: str,
        actor: str = "desktop",
    ) -> None:
        reason = reason.strip()
        if not reason:
            raise ValueError("Indica el motivo de la anulación del pago.")
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM institution_payment WHERE id = ?", (payment_id,)
            ).fetchone()
            if row is None:
                raise ValueError("El pago seleccionado no existe.")
            if row["payment_status"] == "CANCELLED":
                raise ValueError("El pago ya está anulado.")
            applications = connection.execute(
                """
                SELECT installment_id FROM installment_payment_application
                WHERE payment_id = ? AND application_status = 'ACTIVE'
                """,
                (payment_id,),
            ).fetchall()
            now = datetime.now(timezone.utc).isoformat()
            connection.execute(
                """
                UPDATE institution_payment
                SET payment_status = 'CANCELLED', cancelled_at = ?,
                    cancelled_by = ?, cancellation_reason = ?
                WHERE id = ?
                """,
                (now, actor, reason, payment_id),
            )
            for application in applications:
                connection.execute(
                    """
                    UPDATE installment_payment_application
                    SET application_status = 'REVERSED', reversed_at = ?,
                        reversed_by = ?, reversal_reason = ?
                    WHERE payment_id = ? AND installment_id = ?
                      AND application_status = 'ACTIVE'
                    """,
                    (now, actor, reason, payment_id, application["installment_id"]),
                )
                self._refresh_installment_payment_status(
                    connection, str(application["installment_id"])
                )
            self._insert_person_audit(
                connection, payment_id, "INSTITUTION_PAYMENT_CANCELLED", actor,
                {"payment_status": "ACTIVE", "applications_reversed": len(applications)},
                {"payment_status": "CANCELLED", "reason": reason, "cancelled_at": now},
                entity_type="institution_payment",
            )

    @staticmethod
    def _refresh_installment_payment_status(connection, installment_id: str) -> None:
        row = connection.execute(
            """
            SELECT principal_cents, interest_cents, status
            FROM installment WHERE id = ?
            """,
            (installment_id,),
        ).fetchone()
        if row is None:
            return
        applied = connection.execute(
            """
            SELECT COALESCE(SUM(amount_cents), 0)
            FROM installment_payment_application
            WHERE installment_id = ? AND application_status = 'ACTIVE'
            """,
            (installment_id,),
        ).fetchone()[0]
        total = int(row["principal_cents"]) + int(row["interest_cents"])
        status = "PAID" if int(applied) >= total else (
            "SCHEDULED" if row["status"] == "PAID" else row["status"]
        )
        connection.execute(
            "UPDATE installment SET status = ? WHERE id = ?",
            (status, installment_id),
        )

    def save_instrument_calendar(
        self,
        *,
        calendar_id: str,
        instrument_id: str,
        effective_from: str,
        closing_day: int,
        due_day: int,
        closing_date: str | None = None,
        due_date: str | None = None,
        source: str = "manual",
        actor: str = "desktop",
    ) -> None:
        if not 1 <= closing_day <= 31 or not 1 <= due_day <= 31:
            raise ValueError("Los días de corte y pago deben estar entre 1 y 31.")
        effective_from = self._required_iso_date(effective_from, 'La fecha del calendario')
        if closing_date is not None or due_date is not None:
            cut = date.fromisoformat(self._required_iso_date(closing_date, 'La fecha de corte'))
            due = date.fromisoformat(self._required_iso_date(due_date, 'La fecha limite de pago'))
            if cut.day != closing_day or due.day != due_day:
                raise ValueError('Las fechas completas no coinciden con los dias del calendario.')
            month_gap = (due.year-cut.year)*12+due.month-cut.month
            if due <= cut or month_gap != int(due_day <= closing_day):
                raise ValueError('La fecha limite debe ser posterior al corte, en el mismo mes o el siguiente segun los dias elegidos.')

        with self.database.transaction() as connection:
            instrument = connection.execute(
                "SELECT id,instrument_type FROM payment_instrument WHERE id = ? AND active = 1",
                (instrument_id,),
            ).fetchone()
            if instrument is None:
                raise ValueError("La tarjeta seleccionada no existe o está inactiva.")
            if instrument['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                raise ValueError('Las fechas de corte y pago corresponden a crédito, no a una billetera u otro saldo.')
            current = connection.execute(
                """
                SELECT id, revision FROM instrument_calendar
                WHERE instrument_id = ? AND effective_to IS NULL
                """,
                (instrument_id,),
            ).fetchone()
            revision = int(current["revision"]) + 1 if current else 1
            if current:
                connection.execute(
                    "UPDATE instrument_calendar SET effective_to = ? WHERE id = ?",
                    (effective_from, current["id"]),
                )
            connection.execute(
                """
                INSERT INTO instrument_calendar
                    (id, instrument_id, effective_from, closing_day, due_day,
                     revision, source)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    calendar_id,
                    instrument_id,
                    effective_from,
                    closing_day,
                    due_day,
                    revision,
                    source,
                ),
            )
            self._insert_person_audit(
                connection,
                calendar_id,
                "INSTRUMENT_CALENDAR_SAVED",
                actor,
                {"previous_calendar_id": current["id"] if current else None},
                {
                    "instrument_id": instrument_id,
                    "effective_from": effective_from,
                    "closing_day": closing_day,
                    "due_day": due_day,
                    "revision": revision,
                    "closing_date": closing_date,
                    "due_date": due_date,
                },
                entity_type="instrument_calendar",
            )

    def list_card_summaries(
        self, *, include_inactive: bool = False
    ) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            """
            SELECT i.id AS instrument_id, i.alias, i.instrument_type, i.active,
                   inst.name AS institution_name,
                   c.effective_from, c.closing_day, c.due_day, c.revision,
                   COALESCE((
                       SELECT SUM(o.charged_cents)
                       FROM order_record o
                       WHERE o.instrument_id = i.id AND o.order_status = 'ACTIVE'
                   ), 0)
                   + COALESCE((
                       SELECT SUM(f.interest_cents)
                       FROM financing_plan f
                       JOIN order_record o ON o.id = f.order_id
                       WHERE f.instrument_id = i.id AND o.order_status = 'ACTIVE'
                   ), 0)
                   + COALESCE((
                       SELECT SUM(CASE
                           WHEN m.kind IN ('INTEREST', 'COMMISSION', 'ADJUSTMENT')
                               THEN m.amount_cents
                           WHEN m.kind IN ('REFUND', 'BONUS')
                               THEN -m.amount_cents
                           ELSE 0
                       END)
                       FROM institution_movement m
                       WHERE m.instrument_id = i.id AND m.status != 'REJECTED'
                   ), 0) AS charged_cents,
                   COALESCE((
                       SELECT SUM(p.amount_cents)
                       FROM institution_payment p
                       WHERE p.instrument_id = i.id
                         AND p.payment_status = 'ACTIVE'
                   ), 0) AS paid_cents
            FROM payment_instrument i
            JOIN institution inst ON inst.id = i.institution_id
            LEFT JOIN instrument_calendar c
                ON c.instrument_id = i.id AND c.effective_to IS NULL
            WHERE (? = 1 OR i.active = 1)
            ORDER BY lower(inst.name), lower(i.alias), i.id
            """,
            (int(include_inactive),),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            today = date.today()
            closing_day = int(item["closing_day"]) if item["closing_day"] else None
            due_day = int(item["due_day"]) if item["due_day"] else None
            item["next_cut"] = None
            item["next_due"] = None
            if closing_day and due_day:
                cut_year, cut_month = today.year, today.month
                if today.day > closing_day:
                    next_month = self._next_month(today)
                    cut_year, cut_month = next_month.year, next_month.month
                cut_day = min(closing_day, monthrange(cut_year, cut_month)[1])
                item["next_cut"] = date(cut_year, cut_month, cut_day).isoformat()
                due_year, due_month = cut_year, cut_month
                if due_day <= cut_day:
                    due_month_date = self._next_month(date(cut_year, cut_month, 1))
                    due_year, due_month = due_month_date.year, due_month_date.month
                item["next_due"] = date(
                    due_year, due_month, min(due_day, monthrange(due_year, due_month)[1])
                ).isoformat()
            installments = self.list_installments(str(item["instrument_id"]))
            # Cut-month projection is distinct from the total credit liability.
            from valenza.finance.monthly import month_totals
            from .bank_periods import installment_cut
            monthly=month_totals([dict(period_date=installment_cut(self.database.connection,i['order_id'],i['due_date']),
                                      amount_cents=i['remaining_cents']) for i in installments],today)
            item['scheduled_month_cents']=monthly['current_cents']
            item['scheduled_overdue_cents']=monthly['overdue_cents']
            item['scheduled_future_cents']=monthly['future_cents']
            item['scheduled_undated_cents']=monthly['undated_cents']
            current_period = (
                f"{today.year:04d}-{today.month:02d}"
                if closing_day
                else None
            )
            item["period_cents"] = sum(
                int(installment["remaining_cents"])
                for installment in installments
                if installment["period_key"] == current_period
                and not installment["requires_review"]
            )
            item["future_installments_cents"] = sum(
                int(installment["remaining_cents"])
                for installment in installments
                if current_period is not None
                and installment["period_key"] is not None
                and installment["period_key"] > current_period
                and installment["due_date"] is not None
                and installment["due_date"] > today.isoformat()
                and not installment["requires_review"]
            )
            item["pending_confirmation_cents"] = sum(
                int(installment["remaining_cents"])
                for installment in installments
                if installment["requires_review"]
            )
            item["remaining_cents"] = max(
                int(item["charged_cents"]) - int(item["paid_cents"]), 0
            )
            item["credit_cents"] = max(
                int(item["paid_cents"]) - int(item["charged_cents"]), 0
            )
            item['wallet_balance_cents'] = 0
            item['cash_balance_cents'] = 0
            if item['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                balance = int(item['paid_cents']) - int(item['charged_cents'])
                if item['instrument_type'] == 'WALLET_BALANCE':
                    item['wallet_balance_cents'] = balance
                else:
                    item['cash_balance_cents'] = balance
                item['remaining_cents'] = 0
                item['credit_cents'] = 0
            item["paid_to_installments_cents"] = sum(
                int(row["amount_cents"])
                for installment in installments
                for row in self.list_installment_payment_applications(
                    str(installment["id"])
                )
            )
            item["unassigned_payment_cents"] = max(
                int(item["paid_cents"]) - int(item["paid_to_installments_cents"]), 0
            )
            item["paid_installments_cents"] = sum(
                int(installment["principal_cents"]) + int(installment["interest_cents"])
                for installment in installments if installment["status"] == "PAID"
            )
            item["exigible_cents"] = sum(
                int(installment["remaining_cents"])
                for installment in installments
                if not installment["requires_review"]
                and installment["due_date"] is not None
                and installment["due_date"] <= today.isoformat()
            )
            result.append(item)
        return result

    def list_card_purchases(self, instrument_id: str, *, include_cancelled: bool = False) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            """
            SELECT id, ordered_at, merchant, charged_cents, discount_cents,
                   order_status
            FROM order_record
            WHERE instrument_id = ? AND (? = 1 OR order_status = 'ACTIVE')
            ORDER BY ordered_at DESC, id DESC
            """,
            (instrument_id, int(include_cancelled)),
        ).fetchall()
        return [dict(row) for row in rows]

    def list_institution_payments(self, instrument_id: str | None = None) -> list[dict[str, object]]:
        query = """
            SELECT p.id, p.instrument_id, i.alias, p.paid_at,
                   p.amount_cents, p.reference, p.payment_status,
                   p.cancelled_at, p.cancellation_reason
            FROM institution_payment p
            JOIN payment_instrument i ON i.id = p.instrument_id
        """
        parameters: tuple[object, ...] = ()
        if instrument_id is not None:
            query += " WHERE p.instrument_id = ?"
            parameters = (instrument_id,)
        rows = self.database.connection.execute(
            query + " ORDER BY p.paid_at DESC, p.id DESC", parameters
        ).fetchall()
        return [dict(row) for row in rows]

    def add_user_payment(
        self,
        payment_id: str,
        user_id: str,
        received_at: str,
        amount_cents: int,
        reference: str | None = None,
    ) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO user_payment(id, user_id, received_at, amount_cents, reference)
                VALUES (?, ?, ?, ?, ?)
                """,
                (payment_id, user_id, received_at, amount_cents, reference),
            )

    def add_receivable(
        self,
        receivable_id: str,
        user_id: str,
        purchase_id: str,
        sale_cents: int,
        attributable_cost_cents: int,
    ) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO receivable
                    (id, user_id, purchase_id, sale_cents, attributable_cost_cents)
                VALUES (?, ?, ?, ?, ?)
                """,
                (receivable_id, user_id, purchase_id, sale_cents, attributable_cost_cents),
            )

    def apply_receipt(
        self,
        payment_id: str,
        receivable_id: str,
        amount_cents: int,
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("El importe aplicado debe ser mayor que cero.")
        with self.database.transaction() as connection:
            payment = connection.execute(
                "SELECT user_id, amount_cents, payment_status, payment_kind FROM user_payment WHERE id = ?",
                (payment_id,),
            ).fetchone()
            if payment is None:
                raise ValueError("Cobro o cuenta por cobrar inexistente")
            if payment["payment_status"] != "ACTIVE":
                raise ValueError("No se puede usar un abono anulado.")
            receivable = self._ensure_participation(connection, receivable_id, "desktop")
            existing_kinds = {
                item["payment_kind"] for item in self.list_receipt_history()
                if item["id"] == payment_id and item["receivable_id"] is not None
            }
            if payment["payment_kind"]:
                existing_kinds.add(payment["payment_kind"])
            if existing_kinds and existing_kinds != {receivable["participant_role"]}:
                raise ValueError("Un abono no puede mezclar Mi parte con cobros familiares o de origen sin clasificar.")
            self._require_active_receivable(connection, receivable_id)
            if payment["user_id"] != receivable["user_id"]:
                raise ValueError("El cobro y la cuenta pertenecen a usuarios distintos")
            used = connection.execute(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM receipt_application "
                "WHERE payment_id = ? AND application_status = 'ACTIVE'",
                (payment_id,),
            ).fetchone()[0]
            if used + amount_cents > payment["amount_cents"]:
                raise ValueError("Las aplicaciones exceden el cobro")
            applied_to_receivable = self._active_receipts_total(connection, receivable_id)
            if applied_to_receivable + amount_cents > receivable["sale_cents"]:
                raise ValueError("La aplicacion excede la cuenta por cobrar")
            connection.execute(
                """
                INSERT INTO receipt_application(payment_id, receivable_id, amount_cents)
                VALUES (?, ?, ?)
                ON CONFLICT(payment_id, receivable_id) DO UPDATE SET
                    amount_cents=receipt_application.amount_cents+excluded.amount_cents
                """,
                (payment_id, receivable_id, amount_cents),
            )
            connection.execute("UPDATE user_payment SET payment_kind = ? WHERE id = ?",
                               (receivable["participant_role"], payment_id))
            self._insert_person_audit(
                connection, payment_id, "RECEIPT_APPLIED", "desktop", None,
                {"receivable_id": receivable_id, "amount_cents": amount_cents,
                 "payment_kind": receivable["participant_role"]}, entity_type="receipt",
            )

    @staticmethod
    def _active_receipts_total(connection, receivable_id, exclude_payment_id=None):
        """One definition for receipt validation, including inconsistent legacy data."""
        return int(connection.execute(
            """SELECT COALESCE(SUM(ra.amount_cents),0) FROM receipt_application ra
               JOIN user_payment up ON up.id=ra.payment_id
               WHERE ra.receivable_id=? AND ra.application_status='ACTIVE'
                 AND up.payment_status='ACTIVE' AND (? IS NULL OR up.id<>?)""",
            (receivable_id,exclude_payment_id,exclude_payment_id)).fetchone()[0])

    def list_collection_items(self) -> list[dict[str, object]]:
        rows = self.database.connection.execute(
            """
            SELECT r.id AS receivable_id, r.user_id, p.name AS user_name,
                   r.participant_role, r.order_id, r.purchase_id,
                   COALESCE(r.order_id, r.purchase_id) AS source_id,
                   COALESCE(o.merchant, pu.merchant) AS source_name,
                   CASE WHEN o.id IS NOT NULL THEN 'Pedido'
                        WHEN pu.id IS NOT NULL THEN 'Compra histórica'
                        ELSE 'Origen por verificar' END AS source_kind,
                   COALESCE(o.ordered_at, pu.purchased_at) AS source_date,
                   r.sale_cents,
                   COALESCE((SELECT SUM(a.delta_cents) FROM product_refund_adjustment a
                       JOIN imported_product_refund f ON f.id = a.refund_id
                       WHERE f.order_id = r.order_id AND a.user_id = r.user_id
                         AND f.status = 'ACCREDITED'), 0)
                   + COALESCE((SELECT SUM(a.delta_cents) FROM product_repurchase_adjustment a
                       WHERE a.order_id = r.order_id AND a.user_id = r.user_id), 0) AS adjustment_cents,
                   COALESCE(SUM(ra.amount_cents), 0) AS paid_cents
            FROM receivable r
            JOIN person p ON p.id = r.user_id
            LEFT JOIN order_record o ON o.id = r.order_id
            LEFT JOIN purchase pu ON pu.id = r.purchase_id
            LEFT JOIN receipt_application ra
                ON ra.receivable_id = r.id AND ra.application_status = 'ACTIVE'
                AND EXISTS (SELECT 1 FROM user_payment up
                            WHERE up.id = ra.payment_id AND up.payment_status = 'ACTIVE')
            WHERE r.order_id IS NULL OR o.order_status = 'ACTIVE'
            GROUP BY r.id, r.user_id, p.name, r.order_id, r.purchase_id,
                     o.merchant, pu.merchant, o.ordered_at, pu.purchased_at, r.sale_cents
            ORDER BY p.name, source_name, source_id
            """
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            canonical = (
                f"order:{item['order_id']}:{item['user_id']}" if item["order_id"] is not None
                else f"{item['purchase_id']}:{item['user_id']}"
            )
            item["participant_role"] = item["participant_role"] or (
                "FAMILY" if item["source_kind"] != "Origen por verificar"
                and item["receivable_id"] == canonical else "UNKNOWN"
            )
            item["virtual"] = False
            item['original_sale_cents'] = int(item['sale_cents'])
            item['sale_cents'] = int(item['sale_cents']) + int(item['adjustment_cents'])
            item["remaining_cents"] = int(item["sale_cents"]) - int(item["paid_cents"])
            item["status"] = (
                "Pagado"
                if item["remaining_cents"] == 0
                else "Pago parcial"
                if item["paid_cents"]
                else "Pendiente"
            )
            result.append(item)
        result.extend(self._historical_personal_participations(result))
        result.sort(key=lambda item: (str(item["user_name"]).casefold(),
                                     str(item["source_name"] or ""), str(item["source_id"])))
        return result

    def receipt_inconsistencies(self) -> list[dict[str, object]]:
        """Read-only diagnostic. Never repair historical payment/application states."""
        return [dict(row) for row in self.database.connection.execute(
            """SELECT ra.payment_id, ra.receivable_id, ra.amount_cents,
                      up.payment_status, up.received_at
               FROM receipt_application ra JOIN user_payment up ON up.id = ra.payment_id
               WHERE ra.application_status = 'ACTIVE' AND up.payment_status <> 'ACTIVE'
               ORDER BY ra.payment_id, ra.receivable_id"""
        )]

    def _historical_personal_participations(self, existing: list[dict[str, object]]) -> list[dict[str, object]]:
        """Proyección de repartos conservados; consultar no crea cuentas ni abonos."""
        allocations = self.database.connection.execute(
            """
            SELECT a.order_id AS source_id, a.user_id, p.name AS user_name,
                   a.amount_cents, o.owner_cents, o.total_to_recover_cents AS total_cents,
                   o.merchant AS source_name, o.ordered_at AS source_date, 'Pedido' AS source_kind
            FROM order_allocation a JOIN order_record o ON o.id = a.order_id
            JOIN person p ON p.id = a.user_id WHERE o.order_status = 'ACTIVE'
            UNION ALL
            SELECT pu.id, a.user_id, p.name, SUM(a.share_cents), pu.owner_cents,
                   pu.total_cents, pu.merchant, pu.purchased_at, 'Compra histórica'
            FROM purchase_allocation a JOIN purchase_product pr ON pr.id = a.product_id
            JOIN purchase pu ON pu.id = pr.purchase_id JOIN person p ON p.id = a.user_id
            GROUP BY pu.id, a.user_id
            """
        ).fetchall()
        groups: dict[tuple[str, str], list[dict[str, object]]] = {}
        for row in allocations:
            item = dict(row)
            groups.setdefault((str(item["source_kind"]), str(item["source_id"])), []).append(item)
        result = []
        for (kind, source_id), shares in groups.items():
            recorded = {str(i["user_id"]): i for i in existing
                        if i["source_id"] == source_id and i["source_kind"] == kind}
            missing = [a for a in shares if a["amount_cents"] > 0 and a["user_id"] not in recorded]
            tracked_personal = sum(int(a["amount_cents"]) for a in shares
                                   if a["user_id"] in recorded
                                   and recorded[a["user_id"]]["participant_role"] == "PERSONAL")
            if (len(missing) > 1
                    or sum(int(a["amount_cents"]) for a in shares) != int(shares[0]["total_cents"])
                    or sum(int(a["amount_cents"]) for a in missing) + tracked_personal != int(shares[0]["owner_cents"])):
                continue
            for share in missing:
                user_id = str(share["user_id"])
                receivable_id = f"order:{source_id}:{user_id}" if kind == "Pedido" else f"{source_id}:{user_id}"
                conflict = self.database.connection.execute(
                    "SELECT 1 FROM receivable WHERE id = ? OR "
                    "(user_id = ? AND (order_id = ? OR purchase_id = ?))",
                    (receivable_id, user_id, source_id, source_id),
                ).fetchone()
                if conflict is not None:
                    continue
                amount = int(share["amount_cents"])
                result.append({**share, "receivable_id": receivable_id, "sale_cents": amount,
                               "paid_cents": 0, "remaining_cents": amount, "status": "Pendiente",
                               "participant_role": "PERSONAL", "virtual": True,
                               "order_id": source_id if kind == "Pedido" else None,
                               "purchase_id": source_id})
        return result

    def _ensure_participation(self, connection, receivable_id: str, actor: str) -> dict[str, object]:
        item = next((i for i in self.list_collection_items() if i["receivable_id"] == receivable_id), None)
        if item is None:
            raise ValueError("La participación no existe o pertenece a un pedido anulado.")
        if item["virtual"]:
            connection.execute(
                """
                INSERT INTO receivable(id, user_id, purchase_id, order_id, source_type,
                                       sale_cents, attributable_cost_cents, participant_role)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'PERSONAL')
                """,
                (receivable_id, item["user_id"], item["purchase_id"], item["order_id"],
                 "ORDER" if item["order_id"] is not None else "PURCHASE", item["sale_cents"], item["sale_cents"]),
            )
            self._insert_person_audit(connection, receivable_id, "PARTICIPATION_TRACKING_STARTED", actor,
                                      None, {"source_id": item["source_id"], "user_id": item["user_id"],
                                             "amount_cents": item["sale_cents"], "participant_role": "PERSONAL"},
                                      entity_type="participation")
        return item

    def collection_reconciliation(self, *, as_of=None):
        from .collection_reconciliation import reconcile_collections
        return reconcile_collections(self, as_of=as_of)

    def person_receipt_accounts(self, user_id, *, include_future=False, include_undated=False, include_undistributed=False):
        """Existing adjusted balances; future buckets are subsets, never extra debt."""
        monthly = self.collection_reconciliation()
        forecast = self.upcoming_obligations()
        accounts = []
        for item in self.list_collection_items():
            if item['user_id'] != user_id or item['remaining_cents'] <= 0:
                continue
            if item['participant_role'] not in ('PERSONAL', 'FAMILY'):
                continue
            buckets = monthly[item['receivable_id']]
            current = buckets['current_cents'] + buckets['overdue_cents']
            limit = current + (buckets['future_cents'] if include_future else 0) + (buckets['undated_cents'] if include_undated else 0)
            limit += buckets['undistributed_cents'] if include_undistributed else 0
            dates = [f['due_date'] for f in forecast if f['kind']=='MSI' and f['source_id']==item.get('order_id')
                     and f['user_id']==user_id and f['due_date'] and
                     (include_future or f['due_date'][:7] <= date.today().strftime('%Y-%m'))]
            priority_date = min(dates) if dates else item['source_date'] or '9999-12-31'
            accounts.append(dict(item, current_cents=current, future_cents=buckets['future_cents'],
                undated_cents=buckets['undated_cents'],
                undistributed_cents=buckets['undistributed_cents'], inconsistent=buckets['inconsistent'],
                alias=buckets['alias'], instrument_id=buckets['instrument_id'], modality=buckets['modality'],
                eligible_cents=0 if buckets['inconsistent'] else min(limit,item['remaining_cents']),
                priority_date=priority_date))
        return sorted(accounts, key=lambda a:(a['current_cents']==0, a['priority_date'], a['receivable_id']))

    def record_global_receipt(self, *, payment_id, user_id, amount_cents, received_at,
                              applications, expected_balances, include_future=False,
                              include_undated=False, include_undistributed=False, expected_reconciliation=None, reference=None, actor='desktop', keep_credit=False, installment_targets=None):
        """One transfer, N applications and one audit, committed together."""
        if type(amount_cents) is not int or not 0 < amount_cents <= 9223372036854775807:
            raise ValueError('El abono debe ser positivo y expresado en centavos enteros.')
        if any(type(flag) is not bool for flag in (include_future,include_undated,include_undistributed)):
            raise ValueError('Confirma explícitamente las mensualidades incluidas.')
        received = self._parse_iso_date(received_at, 'La fecha del abono')
        if received is None:
            raise ValueError('La fecha del abono es obligatoria.')
        if not isinstance(applications, dict) or any(type(v) is not int or v < 0 for v in applications.values()):
            raise ValueError('Revisa los importes de la distribución.')
        applications = {k:v for k,v in applications.items() if v}
        installment_targets = installment_targets or {}
        if not isinstance(installment_targets,dict):
            raise ValueError('Revisa las mensualidades seleccionadas.')
        if type(keep_credit) is not bool or sum(applications.values()) > amount_cents:
            raise ValueError('La distribución no puede superar el abono recibido.')
        if sum(applications.values()) != amount_cents and not keep_credit:
            raise ValueError('La distribución debe sumar exactamente el abono recibido.')
        if not isinstance(expected_balances, dict):
            raise ValueError('Revisa nuevamente los saldos de la vista previa.')
        if expected_reconciliation is not None and not isinstance(expected_reconciliation,dict):
            raise ValueError('Revisa nuevamente la distribución de la vista previa.')
        with self.database.transaction() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            existing = connection.execute('SELECT * FROM user_payment WHERE id=?',(payment_id,)).fetchone()
            if existing:
                actual = {r['receivable_id']:r['amount_cents'] for r in connection.execute(
                    "SELECT * FROM receipt_application WHERE payment_id=? AND application_status='ACTIVE'",(payment_id,))}
                audit = connection.execute("SELECT new_value FROM audit_event WHERE entity_id=? AND action='GLOBAL_RECEIPT_RECORDED'",(payment_id,)).fetchone()
                if (existing['payment_status']=='ACTIVE' and existing['user_id']==user_id and
                    existing['amount_cents']==amount_cents and existing['received_at']==received.isoformat() and
                    existing['reference']==reference and actual==applications and
                    audit and json.loads(audit[0]).get('installment_targets',{})==installment_targets):
                    return False
                raise ValueError('Esta operación ya fue registrada; no se puede reutilizar su identificador.')
            person = connection.execute('SELECT active,is_owner FROM person WHERE id=?',(user_id,)).fetchone()
            if not person or not person['active']:
                raise ValueError('Selecciona una persona activa.')
            role = 'PERSONAL' if person['is_owner'] else 'FAMILY'
            eligible = {i['receivable_id']:i for i in self.person_receipt_accounts(user_id,
                include_future=include_future,include_undated=include_undated,include_undistributed=include_undistributed)}
            tracked = []
            available_installments = {(i['receivable_id'],i['installment_id']): i for i in self.upcoming_obligations()
                                      if i['kind']=='MSI'}
            for identity, targets in installment_targets.items():
                if not isinstance(targets,dict) or not targets or identity not in applications:
                    raise ValueError('Revisa el destino del abono.')
                if any(type(v) is not int or v<=0 for v in targets.values()) or sum(targets.values())!=applications[identity]:
                    raise ValueError('El destino debe coincidir con el abono de la compra.')
                for key, value in targets.items():
                    target = available_installments.get((identity,key))
                    if (not target or target['receivable_id']!=identity or target['user_id']!=user_id
                        or value>target['amount_cents'] or not include_future):
                        raise ValueError('La mensualidad cambió o el importe supera su pendiente; revisa nuevamente.')
            for identity, amount in applications.items():
                item = eligible.get(identity)
                if not item or item['participant_role'] != role:
                    raise ValueError('No se pueden mezclar personas, participaciones personales y familiares o pedidos anulados.')
                if item['inconsistent']:
                    raise ValueError('Inconsistencia: la distribución no coincide con la deuda. No se ajustará automáticamente.')
                if expected_reconciliation is not None and expected_reconciliation.get(identity) != {
                        key:item[key] for key in ('undistributed_cents','eligible_cents')}:
                    raise ValueError('La distribución cambió desde la vista previa. Revisa nuevamente el abono.')
                if expected_balances.get(identity) != item['remaining_cents']:
                    raise ValueError('Los saldos cambiaron desde la vista previa. Revisa nuevamente la distribución.')
                if amount > item['eligible_cents']:
                    raise ValueError('Un importe supera el pendiente elegible; confirma futuros o cuotas sin fecha cuando corresponda.')
                if item['virtual']:
                    connection.execute('''INSERT INTO receivable
                        (id,user_id,purchase_id,order_id,source_type,sale_cents,attributable_cost_cents,participant_role)
                        VALUES (?,?,?,?, 'ORDER',?,?,?)''', (identity,user_id,item['purchase_id'],item['order_id'],
                        item['sale_cents'],item['sale_cents'],role))
                    tracked.append(identity)
                self._require_active_receivable(connection, identity)
            connection.execute('''INSERT INTO user_payment(id,user_id,received_at,amount_cents,reference,payment_kind)
                VALUES (?,?,?,?,?,?)''',(payment_id,user_id,received.isoformat(),amount_cents,reference,role))
            for identity, amount in applications.items():
                connection.execute('INSERT INTO receipt_application(payment_id,receivable_id,amount_cents) VALUES (?,?,?)',
                                   (payment_id,identity,amount))
            self._insert_person_audit(connection,payment_id,'GLOBAL_RECEIPT_RECORDED',actor,None,
                dict(user_id=user_id,amount_cents=amount_cents,applications=applications,expected_balances=expected_balances,
                     include_future=include_future,include_undated=include_undated,include_undistributed=include_undistributed,
                     credit_cents=amount_cents-sum(applications.values()),
                     installment_targets=installment_targets,
                     reconciliation={identity:dict(undistributed_cents=eligible[identity]['undistributed_cents'],
                         included_undistributed_cents=max(0,amount-(eligible[identity]['eligible_cents']-eligible[identity]['undistributed_cents'])) if include_undistributed else 0,
                         instrument_id=eligible[identity]['instrument_id']) for identity,amount in applications.items()},payment_kind=role,
                     received_at=received.isoformat(),reference=reference,tracking_started=tracked,
                     eligibility_as_of=date.today().isoformat()),entity_type='receipt')
        return True

    def record_order_period_settlement(self, *, settlement_id, order_id, user_id, period,
                                       bank_amount_cents, paid_at, expected_people_cents=None):
        """Settle a share. An explicit expected_people_cents selects receipts only."""
        if not isinstance(settlement_id, str) or not settlement_id.strip():
            raise ValueError('Falta el identificador de la liquidación.')
        if type(bank_amount_cents) is not int or bank_amount_cents < 0:
            raise ValueError('El pago bancario debe expresarse en centavos enteros.')
        try:
            period_start = date.fromisoformat(period + '-01')
        except (TypeError, ValueError):
            raise ValueError('Selecciona un mes válido.')
        if period_start.strftime('%Y-%m') != period:
            raise ValueError('Selecciona un mes válido.')
        paid = self._parse_iso_date(paid_at, 'La fecha del pago')
        if paid is None:
            raise ValueError('La fecha del pago es obligatoria.')

        from .bank_periods import period_forecast
        from .bank_allocations import apply as apply_bank_payment

        with self.database.transaction() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            previous = connection.execute(
                "SELECT new_value FROM audit_event WHERE entity_id=? AND action='ORDER_PERIOD_SETTLEMENT_RECORDED'",
                (settlement_id,)).fetchone()
            if previous:
                saved = json.loads(previous['new_value'])
                if (saved.get('order_id') == order_id and saved.get('user_id') == user_id
                        and saved.get('period') == period
                        and saved.get('bank_amount_cents') == bank_amount_cents
                        and (expected_people_cents is None or saved.get('person_amount_cents') == expected_people_cents)
                        and saved.get('paid_at') == paid.isoformat()):
                    return dict(saved, already_recorded=True)
                raise ValueError('La liquidación ya existe con otros datos.')

            order = connection.execute(
                "SELECT id,instrument_id FROM order_record WHERE id=? AND order_status='ACTIVE'",
                (order_id,)).fetchone()
            if not order:
                raise ValueError('Selecciona un pedido activo.')
            instrument = connection.execute(
                "SELECT id,instrument_type FROM payment_instrument WHERE id=? AND active=1",
                (order['instrument_id'],)).fetchone()
            if not instrument or instrument['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                raise ValueError('El pedido no tiene una tarjeta de crédito activa.')

            if expected_people_cents is not None:
                if type(expected_people_cents) is not int or expected_people_cents <= 0 or bank_amount_cents:
                    raise ValueError('Elige un saldo pendiente de personas sin pago bancario.')
            else:
                forecast = period_forecast(self, [order['instrument_id']], period_start)
                bank_entries = [entry for entry in forecast['entries']
                                if entry.get('source_id') == order_id
                                and entry.get('period_date') and entry['period_date'][:7] == period
                                and entry['remaining_cents'] > 0]
                expected_bank = sum(entry['remaining_cents'] for entry in bank_entries)
                if expected_bank != bank_amount_cents:
                    raise ValueError('El pendiente bancario del pedido cambió. Actualiza Cobros antes de liquidar.')
                if expected_bank and not bank_entries:
                    raise ValueError('No se pudieron identificar los cargos bancarios del pedido y periodo.')

            shares = self.list_collection_items()
            share = next((item for item in shares if item.get('order_id') == order_id
                          and item['user_id'] == user_id
                          and item['participant_role'] in ('PERSONAL', 'FAMILY')), None)
            if not share:
                raise ValueError('La persona no tiene una cuenta activa para este pedido.')
            bucket = self.collection_reconciliation(as_of=period_start).get(share['receivable_id'])
            if not bucket or bucket.get('instrument_id') != order['instrument_id']:
                raise ValueError('No se encontró el saldo del pedido para la tarjeta y periodo elegidos.')
            person_amount = bucket['current_cents']
            if expected_people_cents is not None and person_amount != expected_people_cents:
                raise ValueError('El pendiente cambió. Actualiza las cuentas antes de marcar el pago.')
            if person_amount <= 0:
                raise ValueError('La cuenta de esta persona ya está saldada en el periodo elegido.')

            obligations = self.upcoming_obligations(participations=shares)
            targets = {}
            for obligation in obligations:
                if (obligation['kind'] == 'MSI' and obligation.get('source_id') == order_id
                        and obligation.get('user_id') == user_id and obligation.get('period_date')
                        and obligation['period_date'][:7] == period):
                    targets[obligation['installment_id']] = targets.get(
                        obligation['installment_id'], 0) + obligation['amount_cents']
            if bucket['is_msi'] and sum(targets.values()) != person_amount:
                raise ValueError('No se pudieron identificar las cuotas de este pedido y periodo.')

            accounts = {item['receivable_id']: item for item in self.person_receipt_accounts(
                user_id, include_future=True)}
            account = accounts.get(share['receivable_id'])
            if not account or account['inconsistent'] or person_amount > account['eligible_cents']:
                raise ValueError('La cuenta cambió o tiene una distribución inconsistente; revisa Cobros.')

            bank_payment_id = None
            if bank_amount_cents:
                bank_payment_id = settlement_id + ':bank'
                self.record_institution_payment(payment_id=bank_payment_id,
                    instrument_id=order['instrument_id'], paid_at=paid.isoformat(),
                    amount_cents=bank_amount_cents, reference='Liquidación de pedido ' + order_id)
                for entry in sorted(bank_entries, key=lambda item:(item.get('due_date') or '9999',item['charge_key'])):
                    apply_bank_payment(self, payment_id=bank_payment_id, charge_key=entry['charge_key'],
                        amount_cents=entry['remaining_cents'], expected_remaining=entry['remaining_cents'],
                        as_of=period_start)

            receipt_id = settlement_id + ':person'
            self.record_global_receipt(payment_id=receipt_id, user_id=user_id,
                amount_cents=person_amount, received_at=paid.isoformat(),
                reference=f'Liquidación de pedido {order_id} · {period}',
                applications={share['receivable_id']: person_amount},
                expected_balances={share['receivable_id']: account['remaining_cents']},
                expected_reconciliation={share['receivable_id']: {
                    key: account[key] for key in ('undistributed_cents', 'eligible_cents')}},
                include_future=True,
                installment_targets={share['receivable_id']: targets} if targets else {})

            result = dict(settlement_id=settlement_id, order_id=order_id, user_id=user_id,
                instrument_id=order['instrument_id'], period=period,
                bank_payment_id=bank_payment_id, bank_amount_cents=bank_amount_cents,
                person_payment_id=receipt_id, person_amount_cents=person_amount,
                paid_at=paid.isoformat())
            self._insert_person_audit(connection, settlement_id, 'ORDER_PERIOD_SETTLEMENT_RECORDED',
                'desktop', None, result, entity_type='order_period_settlement')
            return result

    def record_person_month_settlement(self, *, settlement_id, instrument_id, user_id,
                                       period, expected_bank_amount_cents,
                                       expected_person_amount_cents, paid_at):
        """Settle one person's selected card-month accounts and matching bank charges atomically."""
        if not isinstance(settlement_id, str) or not settlement_id.strip():
            raise ValueError('Falta el identificador de la liquidación.')
        if (type(expected_bank_amount_cents) is not int or expected_bank_amount_cents < 0
                or type(expected_person_amount_cents) is not int or expected_person_amount_cents <= 0):
            raise ValueError('Los importes esperados deben expresarse en centavos enteros.')
        try:
            period_start = date.fromisoformat(period + '-01')
        except (TypeError, ValueError):
            raise ValueError('Selecciona un mes válido.')
        if period_start.strftime('%Y-%m') != period:
            raise ValueError('Selecciona un mes válido.')
        paid = self._parse_iso_date(paid_at, 'La fecha del pago')
        if paid is None:
            raise ValueError('La fecha del pago es obligatoria.')

        from .bank_periods import period_forecast
        from .bank_allocations import apply as apply_bank_payment

        with self.database.transaction() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            previous = connection.execute(
                "SELECT new_value FROM audit_event WHERE entity_id=? AND action='PERSON_MONTH_SETTLEMENT_RECORDED'",
                (settlement_id,)).fetchone()
            if previous:
                saved = json.loads(previous['new_value'])
                if (saved.get('instrument_id') == instrument_id and saved.get('user_id') == user_id
                        and saved.get('period') == period
                        and saved.get('bank_amount_cents') == expected_bank_amount_cents
                        and saved.get('person_amount_cents') == expected_person_amount_cents
                        and saved.get('paid_at') == paid.isoformat()):
                    return dict(saved, already_recorded=True)
                raise ValueError('La liquidación ya existe con otros datos.')

            instrument = connection.execute(
                "SELECT id,instrument_type FROM payment_instrument WHERE id=? AND active=1",
                (instrument_id,)).fetchone()
            if not instrument or instrument['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                raise ValueError('Selecciona una tarjeta de crédito activa.')
            person = connection.execute(
                'SELECT active FROM person WHERE id=?', (user_id,)).fetchone()
            if not person or not person['active']:
                raise ValueError('Selecciona una persona activa.')

            shares = self.list_collection_items()
            monthly = self.collection_reconciliation(as_of=period_start)
            obligations = self.upcoming_obligations(participations=shares)
            accounts = {item['receivable_id']: item for item in self.person_receipt_accounts(
                user_id, include_future=True)}
            applications = {}
            installment_targets = {}
            order_ids = set()
            for share in shares:
                if (share['user_id'] != user_id
                        or share['participant_role'] not in ('PERSONAL', 'FAMILY')):
                    continue
                bucket = monthly.get(share['receivable_id'])
                if not bucket or bucket.get('instrument_id') != instrument_id:
                    continue
                amount = bucket['current_cents']
                if amount <= 0:
                    continue
                if bucket['inconsistent']:
                    raise ValueError('Hay una distribución inconsistente; corrige la cuenta antes de saldar.')
                if not share.get('order_id'):
                    raise ValueError('No se pudo vincular una cuenta del mes con un pedido y su cargo bancario.')
                account = accounts.get(share['receivable_id'])
                if (not account or account['inconsistent'] or amount > account['eligible_cents']):
                    raise ValueError('La cuenta cambió o tiene una distribución inconsistente; revisa Cobros.')
                targets = {}
                for obligation in obligations:
                    if (obligation['kind'] == 'MSI'
                            and obligation.get('source_id') == share['order_id']
                            and obligation.get('user_id') == user_id
                            and obligation.get('period_date')
                            and obligation['period_date'][:7] == period):
                        installment = obligation['installment_id']
                        targets[installment] = targets.get(installment, 0) + obligation['amount_cents']
                if bucket['is_msi'] and sum(targets.values()) != amount:
                    raise ValueError('No se pudieron identificar las cuotas de esta persona y mes.')
                applications[share['receivable_id']] = amount
                if targets:
                    installment_targets[share['receivable_id']] = targets
                order_ids.add(share['order_id'])

            if not applications:
                raise ValueError('La persona ya no tiene pedidos pendientes en esa tarjeta y mes.')
            person_amount_cents = sum(applications.values())
            if person_amount_cents != expected_person_amount_cents:
                raise ValueError('El pendiente de la persona cambió; actualiza Cobros antes de saldar.')

            forecast = period_forecast(self, [instrument_id], period_start)
            bank_entries = [entry for entry in forecast['entries']
                            if entry.get('source_id') in order_ids
                            and entry.get('period_date')
                            and entry['period_date'][:7] == period]
            identified_orders = {entry['source_id'] for entry in bank_entries}
            if identified_orders != order_ids:
                raise ValueError('No se pudieron identificar todos los cargos bancarios de sus pedidos en ese mes.')
            pending_bank_entries = [entry for entry in bank_entries if entry['remaining_cents'] > 0]
            bank_amount_cents = sum(entry['remaining_cents'] for entry in pending_bank_entries)
            if bank_amount_cents != expected_bank_amount_cents:
                raise ValueError('El pendiente bancario de sus pedidos cambió; actualiza Cobros antes de saldar.')

            expected_balances = {identity: accounts[identity]['remaining_cents'] for identity in applications}
            expected_reconciliation = {identity: {
                key: accounts[identity][key] for key in ('undistributed_cents', 'eligible_cents')
            } for identity in applications}
            bank_payment_id = None
            if bank_amount_cents:
                bank_payment_id = settlement_id + ':bank'
                self.record_institution_payment(payment_id=bank_payment_id, instrument_id=instrument_id,
                    paid_at=paid.isoformat(), amount_cents=bank_amount_cents,
                    reference=f'Liquidación individual · {user_id} · {period}')
                for entry in sorted(pending_bank_entries,
                                    key=lambda item:(item.get('due_date') or '9999', item['charge_key'])):
                    apply_bank_payment(self, payment_id=bank_payment_id, charge_key=entry['charge_key'],
                        amount_cents=entry['remaining_cents'], expected_remaining=entry['remaining_cents'],
                        as_of=period_start)

            receipt_id = settlement_id + ':person'
            self.record_global_receipt(payment_id=receipt_id, user_id=user_id,
                amount_cents=person_amount_cents, received_at=paid.isoformat(),
                reference=f'Liquidación individual · {period}',
                applications=applications, expected_balances=expected_balances,
                expected_reconciliation=expected_reconciliation, include_future=True,
                installment_targets=installment_targets)

            result = dict(settlement_id=settlement_id, instrument_id=instrument_id, user_id=user_id,
                period=period, bank_payment_id=bank_payment_id, bank_amount_cents=bank_amount_cents,
                person_payment_id=receipt_id, person_amount_cents=person_amount_cents,
                paid_at=paid.isoformat())
            self._insert_person_audit(connection, settlement_id, 'PERSON_MONTH_SETTLEMENT_RECORDED',
                'desktop', None, result, entity_type='person_month_settlement')
            return result

    def record_bank_month_settlement(self, *, settlement_id, instrument_id, period,
                                     bank_amount_cents, paid_at, expected_people_cents=None):
        """Settle monthly balances atomically. An explicit expected_people_cents selects receipts only."""
        if not isinstance(settlement_id, str) or not settlement_id.strip():
            raise ValueError('Falta el identificador de la liquidación.')
        if type(bank_amount_cents) is not int or bank_amount_cents < 0:
            raise ValueError('El pago bancario debe expresarse en centavos enteros.')
        try:
            period_start = date.fromisoformat(period + '-01')
        except (TypeError, ValueError):
            raise ValueError('Selecciona un mes válido.')
        if period_start.strftime('%Y-%m') != period:
            raise ValueError('Selecciona un mes válido.')
        paid = self._parse_iso_date(paid_at, 'La fecha del pago')
        if paid is None:
            raise ValueError('La fecha del pago es obligatoria.')

        from .bank_periods import period_forecast
        from .bank_allocations import apply as apply_bank_payment

        with self.database.transaction() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            previous = connection.execute(
                "SELECT new_value FROM audit_event WHERE entity_id=? AND action='BANK_MONTH_SETTLEMENT_RECORDED'",
                (settlement_id,)).fetchone()
            if previous:
                saved = json.loads(previous['new_value'])
                if (saved.get('instrument_id') == instrument_id and saved.get('period') == period
                        and saved.get('bank_amount_cents') == bank_amount_cents
                        and (expected_people_cents is None or saved.get('family_amount_cents') == expected_people_cents)
                        and saved.get('paid_at') == paid.isoformat()):
                    return dict(saved, already_recorded=True)
                raise ValueError('La liquidación ya existe con otros datos.')

            instrument = connection.execute(
                "SELECT id,instrument_type FROM payment_instrument WHERE id=? AND active=1",
                (instrument_id,)).fetchone()
            if not instrument or instrument['instrument_type'] not in ('CREDIT_CARD', 'CREDIT_LINE'):
                raise ValueError('Selecciona una tarjeta de crédito activa.')

            if expected_people_cents is not None:
                if type(expected_people_cents) is not int or expected_people_cents <= 0 or bank_amount_cents:
                    raise ValueError('Elige un saldo pendiente de personas sin pago bancario.')
            else:
                forecast = period_forecast(self, [instrument_id], period_start)
                if not forecast['pending_complete']:
                    raise ValueError('No se puede confirmar el mes: faltan cargos, fechas o aplicaciones bancarias por identificar.')
                bank_entries = [entry for entry in forecast['entries']
                                if entry.get('period_date') and entry['period_date'][:7] == period
                                and entry['remaining_cents'] > 0]
                expected_bank = sum(entry['remaining_cents'] for entry in bank_entries)
                if expected_bank != bank_amount_cents:
                    raise ValueError('El pendiente del banco no coincide con los cargos registrados de ese mes. Revisa Tarjetas antes de liquidar.')

            shares = self.list_collection_items()
            monthly = self.collection_reconciliation(as_of=period_start)
            obligations = self.upcoming_obligations(participations=shares)
            month_targets = {}
            for obligation in obligations:
                if (obligation['kind'] == 'MSI' and obligation.get('instrument_id') == instrument_id
                        and obligation.get('period_date') and obligation['period_date'][:7] == period):
                    target = month_targets.setdefault(obligation['receivable_id'], {})
                    target[obligation['installment_id']] = target.get(obligation['installment_id'], 0) + obligation['amount_cents']

            people = {}
            for share in shares:
                if share['participant_role'] not in ('PERSONAL', 'FAMILY'):
                    continue
                bucket = monthly.get(share['receivable_id'])
                if not bucket or bucket.get('instrument_id') != instrument_id:
                    continue
                amount = bucket['current_cents']
                if amount <= 0:
                    continue
                targets = month_targets.get(share['receivable_id'], {})
                if bucket['is_msi'] and sum(targets.values()) != amount:
                    raise ValueError('No se pudieron identificar las cuotas de ese mes; no se registró ningún pago.')
                person = people.setdefault(share['user_id'], dict(applications={}, targets={}))
                person['applications'][share['receivable_id']] = amount
                if targets:
                    person['targets'][share['receivable_id']] = targets

            if expected_people_cents is not None and sum(sum(plan['applications'].values()) for plan in people.values()) != expected_people_cents:
                raise ValueError('El pendiente cambió. Actualiza las cuentas antes de marcar el pago.')
            if bank_amount_cents == 0 and not people:
                raise ValueError('La tarjeta y las cuentas de ese mes ya están saldadas.')

            bank_payment_id = None
            if bank_amount_cents:
                bank_payment_id = settlement_id + ':bank'
                self.record_institution_payment(payment_id=bank_payment_id, instrument_id=instrument_id,
                    paid_at=paid.isoformat(), amount_cents=bank_amount_cents,
                    reference='Liquidación mensual ' + period)
                for entry in sorted(bank_entries, key=lambda item:(item.get('due_date') or '9999',item['charge_key'])):
                    apply_bank_payment(self, payment_id=bank_payment_id, charge_key=entry['charge_key'],
                        amount_cents=entry['remaining_cents'], expected_remaining=entry['remaining_cents'],
                        as_of=period_start)

            family_payment_ids = []
            family_amount_cents = 0
            for user_id, plan in sorted(people.items()):
                accounts = {item['receivable_id']: item for item in self.person_receipt_accounts(
                    user_id, include_future=True)}
                identities = set(plan['applications'])
                if not identities.issubset(accounts):
                    raise ValueError('Las cuentas familiares cambiaron; revisa nuevamente el mes.')
                expected_balances = {identity: accounts[identity]['remaining_cents'] for identity in identities}
                expected_reconciliation = {identity: {
                    key: accounts[identity][key] for key in ('undistributed_cents', 'eligible_cents')
                } for identity in identities}
                amount = sum(plan['applications'].values())
                receipt_id = settlement_id + ':person:' + user_id
                self.record_global_receipt(payment_id=receipt_id, user_id=user_id,
                    amount_cents=amount, received_at=paid.isoformat(),
                    reference='Liquidación mensual ' + period,
                    applications=plan['applications'], expected_balances=expected_balances,
                    expected_reconciliation=expected_reconciliation, include_future=True,
                    installment_targets=plan['targets'])
                family_payment_ids.append(receipt_id)
                family_amount_cents += amount

            result = dict(settlement_id=settlement_id, instrument_id=instrument_id, period=period,
                bank_payment_id=bank_payment_id, bank_amount_cents=bank_amount_cents,
                family_payment_ids=family_payment_ids, family_amount_cents=family_amount_cents,
                family_people=len(family_payment_ids), paid_at=paid.isoformat())
            self._insert_person_audit(connection, settlement_id, 'BANK_MONTH_SETTLEMENT_RECORDED',
                'desktop', None, result, entity_type='bank_month_settlement')
            return result

    def is_global_receipt(self, payment_id):
        return bool(self.database.connection.execute(
            "SELECT 1 FROM audit_event WHERE entity_id=? AND action IN ('GLOBAL_RECEIPT_RECORDED','RECEIPT_DESTINATION_ASSIGNED')", (payment_id,)).fetchone())

    def person_unapplied_receipts(self, user_id):
        """Available money from active receipts, never a discount or new income."""
        return [dict(row) for row in self.database.connection.execute(
            "SELECT p.id,p.received_at,p.reference,p.amount_cents, "
            "p.amount_cents-COALESCE(SUM(CASE WHEN a.application_status='ACTIVE' THEN a.amount_cents ELSE 0 END),0) credit_cents "
            "FROM user_payment p LEFT JOIN receipt_application a ON a.payment_id=p.id "
            "WHERE p.user_id=? AND p.payment_status='ACTIVE' GROUP BY p.id HAVING credit_cents>0 "
            "ORDER BY p.received_at,p.id", (user_id,))]

    def use_person_credit(self, *, payment_id, receivable_id, amount_cents, expected_credit_cents, installment_id=None):
        if type(amount_cents) is not int or amount_cents<=0:
            raise ValueError('El importe debe ser positivo y expresado en centavos.')
        with self.database.transaction() as connection:
            if not connection.in_transaction:
                connection.execute('BEGIN IMMEDIATE')
            payment = connection.execute('SELECT user_id FROM user_payment WHERE id=?',(payment_id,)).fetchone()
            credit = next((r for r in self.person_unapplied_receipts(payment['user_id']) if r['id']==payment_id),None) if payment else None
            if not credit or credit['credit_cents']!=expected_credit_cents:
                raise ValueError('El saldo a favor cambió; revisa nuevamente.')
            if amount_cents>credit['credit_cents']:
                raise ValueError('El importe supera el saldo a favor.')
            if installment_id:
                target=next((i for i in self.upcoming_obligations() if i['kind']=='MSI' and i['installment_id']==installment_id
                             and i['receivable_id']==receivable_id and i['user_id']==payment['user_id']),None)
                if not target or amount_cents>target['amount_cents']:
                    raise ValueError('La mensualidad cambió o el importe supera su pendiente.')
            self.apply_receipt(payment_id,receivable_id,amount_cents)
            if installment_id:
                self._insert_person_audit(connection,payment_id,'RECEIPT_DESTINATION_ASSIGNED','desktop',None,
                    dict(installment_targets={receivable_id:{installment_id:amount_cents}}),entity_type='receipt')

    def record_receipt(
        self,
        *,
        payment_id: str,
        receivable_id: str,
        amount_cents: int,
        received_at: str,
        reference: str | None = None,
        actor: str = "desktop",
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("El abono debe ser mayor que cero.")
        parsed_received_at = self._parse_iso_date(received_at, "La fecha del abono")
        if parsed_received_at is None:
            raise ValueError("La fecha del abono es obligatoria.")
        with self.database.transaction() as connection:
            receivable = self._ensure_participation(connection, receivable_id, actor)
            self._require_active_receivable(connection, receivable_id)
            paid = self._active_receipts_total(connection, receivable_id)
            if int(paid) + amount_cents > int(receivable["sale_cents"]):
                raise ValueError("El abono excede el saldo pendiente.")
            connection.execute(
                """
                INSERT INTO user_payment(id, user_id, received_at, amount_cents, reference, payment_kind)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    payment_id, receivable["user_id"], parsed_received_at.isoformat(),
                    amount_cents, reference, receivable["participant_role"],
                ),
            )
            connection.execute(
                """
                INSERT INTO receipt_application(payment_id, receivable_id, amount_cents)
                VALUES (?, ?, ?)
                """,
                (payment_id, receivable_id, amount_cents),
            )
            self._insert_person_audit(
                connection,
                payment_id,
                "RECEIPT_RECORDED",
                actor,
                None,
                {
                    "receivable_id": receivable_id,
                    "user_id": receivable["user_id"],
                    "amount_cents": amount_cents,
                    "payment_kind": receivable["participant_role"],
                },
                entity_type="receipt",
            )

    def update_user_payment(
        self,
        payment_id: str,
        *,
        received_at: str,
        amount_cents: int,
        reference: str | None = None,
        actor: str = "desktop",
        keep_surplus: bool = False,
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("El abono debe ser mayor que cero.")
        parsed_received_at = self._parse_iso_date(received_at, "La fecha del abono")
        if parsed_received_at is None:
            raise ValueError("La fecha del abono es obligatoria.")
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM user_payment WHERE id = ?", (payment_id,)
            ).fetchone()
            if row is None or row["payment_status"] == "CANCELLED":
                raise ValueError("El abono seleccionado no existe o está anulado.")
            global_receipt=self.is_global_receipt(payment_id)
            if global_receipt and amount_cents != row['amount_cents']:
                raise ValueError('En un abono global puedes editar fecha y referencia. Para cambiar el importe o distribución, anula el abono completo y registra el correcto; se conserva la auditoría.')
            applications = connection.execute(
                """
                SELECT receivable_id, amount_cents
                FROM receipt_application
                WHERE payment_id = ? AND application_status = 'ACTIVE'
                """,
                (payment_id,),
            ).fetchall()
            application_change = None
            if not global_receipt and len(applications) == 1 and amount_cents!=row['amount_cents'] and (keep_surplus or int(row["amount_cents"]) == int(applications[0]["amount_cents"])):
                application = applications[0]
                self._require_active_receivable(connection, application["receivable_id"])
                account = next(i for i in self.list_collection_items()
                               if i['receivable_id'] == application['receivable_id'])
                others = self._active_receipts_total(connection, application['receivable_id'], payment_id)
                applied=amount_cents
                if keep_surplus:
                    applied=min(amount_cents,max(0,int(account['sale_cents'])-int(others)))
                    scope=self.collection_reconciliation()[application['receivable_id']]
                    order=self.get_order(account['order_id']) if account.get('order_id') else None
                    if scope['is_msi'] or (order and order['purchase_mode']=='MSI'):
                        applied=min(applied,max(0,scope['current_cents']+scope['overdue_cents']+application['amount_cents']))
                    if row['amount_cents']>application['amount_cents']:
                        applied=min(applied,application['amount_cents']+max(0,amount_cents-row['amount_cents']))
                if applied + int(others) > int(account["sale_cents"]):
                    raise ValueError("El abono excede la participación pendiente.")
                connection.execute("UPDATE receipt_application SET amount_cents = ? "
                                   "WHERE payment_id = ? AND receivable_id = ? AND application_status = 'ACTIVE'",
                                   (applied, payment_id, application["receivable_id"]))
                application_change = {"receivable_id": application["receivable_id"],
                                      "old_amount_cents": application["amount_cents"], "new_amount_cents": applied}
            elif amount_cents < sum(int(a["amount_cents"]) for a in applications):
                raise ValueError(
                    "No puedes reducir el abono por debajo de lo ya aplicado."
                )
            connection.execute(
                """
                UPDATE user_payment
                SET received_at = ?, amount_cents = ?, reference = ?
                WHERE id = ?
                """,
                (parsed_received_at.isoformat(), amount_cents, reference, payment_id),
            )
            self._insert_person_audit(
                connection, payment_id, "RECEIPT_UPDATED", actor,
                {"received_at": row["received_at"], "amount_cents": row["amount_cents"],
                 "reference": row["reference"], "payment_kind": row["payment_kind"]},
                {"received_at": received_at, "amount_cents": amount_cents,
                 "reference": reference, "payment_kind": row["payment_kind"],
                 "application_change": application_change},
                entity_type="receipt",
            )

    def cancel_user_payment(
        self,
        payment_id: str,
        *,
        reason: str,
        actor: str = "desktop",
    ) -> None:
        reason = reason.strip()
        if not reason:
            raise ValueError("Indica el motivo de la anulación del abono.")
        with self.database.transaction() as connection:
            row = connection.execute(
                "SELECT * FROM user_payment WHERE id = ?", (payment_id,)
            ).fetchone()
            if row is None:
                raise ValueError("El abono seleccionado no existe.")
            if row["payment_status"] == "CANCELLED":
                raise ValueError("El abono ya está anulado.")
            now = datetime.now(timezone.utc).isoformat()
            applications = connection.execute(
                """
                SELECT receivable_id FROM receipt_application
                WHERE payment_id = ? AND application_status = 'ACTIVE'
                """,
                (payment_id,),
            ).fetchall()
            connection.execute(
                """
                UPDATE user_payment
                SET payment_status = 'CANCELLED', cancelled_at = ?,
                    cancelled_by = ?, cancellation_reason = ?
                WHERE id = ?
                """,
                (now, actor, reason, payment_id),
            )
            for application in applications:
                connection.execute(
                    """
                    UPDATE receipt_application
                    SET application_status = 'REVERSED', reversed_at = ?,
                        reversed_by = ?, reversal_reason = ?
                    WHERE payment_id = ? AND receivable_id = ?
                      AND application_status = 'ACTIVE'
                    """,
                    (now, actor, reason, payment_id, application["receivable_id"]),
                )
            self._insert_person_audit(
                connection, payment_id, "RECEIPT_CANCELLED", actor,
                {"payment_status": "ACTIVE", "applications_reversed": len(applications)},
                {"payment_status": "CANCELLED", "reason": reason, "cancelled_at": now},
                entity_type="receipt",
            )

    def list_receipt_history(self) -> list[dict[str, object]]:
        roles = {i["receivable_id"]: i["participant_role"] for i in self.list_collection_items()}
        rows = self.database.connection.execute(
            """
            SELECT up.id, up.received_at, up.amount_cents, up.reference,
                   up.payment_status, up.cancelled_at, up.cancellation_reason, up.payment_kind,
                   p.name AS user_name, p.id AS user_id, ra.receivable_id,
                   ra.amount_cents AS application_cents, ra.application_status,
                   r.participant_role, r.order_id, r.purchase_id,
                   COALESCE(o.merchant, pu.merchant, 'Sin pedido asignado') AS source_name
            FROM user_payment up
            JOIN person p ON p.id = up.user_id
            LEFT JOIN receipt_application ra
                ON ra.payment_id = up.id
            LEFT JOIN receivable r ON r.id = ra.receivable_id
            LEFT JOIN order_record o ON o.id = r.order_id
            LEFT JOIN purchase pu ON pu.id = r.purchase_id
            ORDER BY up.received_at DESC, up.id DESC
            """
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            historical_family = (
                item["receivable_id"] == f"order:{item['order_id']}:{item['user_id']}" if item["order_id"] is not None
                else item["receivable_id"] == f"{item['purchase_id']}:{item['user_id']}" and item["purchase_id"] is not None
            )
            item["payment_kind"] = item["payment_kind"] or roles.get(item["receivable_id"]) or item["participant_role"] or (
                "FAMILY" if historical_family else "UNKNOWN"
            )
            result.append(item)
        return result

    @staticmethod
    def _require_active_receivable(connection, receivable_id: str) -> None:
        row = connection.execute(
            """
            SELECT r.order_id, o.order_status
            FROM receivable r LEFT JOIN order_record o ON o.id = r.order_id
            WHERE r.id = ?
            """,
            (receivable_id,),
        ).fetchone()
        if row is not None and row["order_id"] is not None and row["order_status"] != "ACTIVE":
            raise ValueError("La cuenta pertenece a un pedido anulado o inexistente.")

    def order_benefit_summary(self, order_id: str, *, participations=None) -> dict[str, object]:
        """Read-only comparison of an original purchase and its linked replacements.

        Receipt applications settle participations; they do not change this
        comparison or turn a discount into cash income.
        """
        connection = self.database.connection
        parent = connection.execute(
            """SELECT r.order_id FROM product_refund_repurchase l
               JOIN imported_product_refund r ON r.id = l.refund_id
               WHERE l.order_id = ?""", (order_id,),
        ).fetchone()
        root_id = parent['order_id'] if parent else order_id
        original = self.get_order(root_id)
        if original is None:
            raise ValueError("Pedido inexistente.")
        orders = {root_id: original}
        for refund in original['product_refunds']:
            if refund.get('repurchase'):
                linked_id = refund['repurchase']['order_id']
                orders[linked_id] = self.get_order(linked_id)
        active = {key: item for key, item in orders.items() if item['order_status'] == 'ACTIVE'}
        refunds = [refund for item in active.values() for refund in item['product_refunds']]
        credited = sum(int(r['amount_cents']) for r in refunds if r['status'] == 'ACCREDITED')
        cost = sum(int(item['charged_cents']) for item in active.values()) - credited
        participations = [item for item in (self.list_collection_items() if participations is None else participations) if item['order_id'] in active]
        assigned = sum(int(item['sale_cents']) for item in participations)
        family = sum(int(item['sale_cents']) for item in participations if item['participant_role'] == 'FAMILY')
        return {
            'original_order_id': root_id,
            'discount_benefit_cents': sum(int(item['discount_cents']) for item in active.values()),
            'effective_purchase_cost_cents': cost,
            'assigned_cents': assigned,
            'expected_result_cents': family - cost,
            'unclassified_cents': sum(int(item['sale_cents']) for item in participations if item['participant_role'] == 'UNKNOWN'),
            'family_received_cents': sum(int(item['paid_cents']) for item in participations if item['participant_role'] == 'FAMILY'),
            'participations': participations,
        }

    def record_bank_balance(self, instrument_id, amount_cents, consulted_at, *, balance_type='TOTAL', actor='desktop', period=None, balance_label='', closing_date=None, due_date=None, total_confirmed=True):
        from .bank_reconciliation import BankReconciliation
        BankReconciliation(self).record(instrument_id, amount_cents, consulted_at, balance_type, actor, period=period, balance_label=balance_label, closing_date=closing_date, due_date=due_date, total_confirmed=total_confirmed)

    def list_bank_comparisons(self, *, as_of=None):
        from .bank_reconciliation import BankReconciliation
        return BankReconciliation(self).comparisons(as_of or date.today())

    def list_bank_reconciliation_history(self, account_id=None):
        from .bank_reconciliation import BankReconciliation
        return BankReconciliation(self).history(account_id)

    def set_bank_reconciliation_scope(self, instrument_id, account_id, *, actor='desktop'):
        from .bank_reconciliation import BankReconciliation
        BankReconciliation(self).set_scope(instrument_id, account_id, actor)

    def dashboard_summary(self) -> dict[str, object]:
        """Resumen de operaciones registradas; no sustituye un estado bancario."""
        cards = self.list_card_summaries(include_inactive=True)
        participations = self.list_collection_items()
        discount = int(self.database.connection.execute(
            "SELECT COALESCE(SUM(discount_cents),0) FROM order_record WHERE order_status='ACTIVE'"
        ).fetchone()[0])
        personal_pending = sum(int(i['remaining_cents']) for i in participations if i['participant_role'] == 'PERSONAL')
        roots = self.database.connection.execute("""SELECT id FROM order_record WHERE order_status='ACTIVE'
            AND id NOT IN (SELECT order_id FROM product_refund_repurchase)""").fetchall()
        expected = sum(int(self.order_benefit_summary(row['id'], participations=participations)['expected_result_cents']) for row in roots)
        family_received = int(self.database.connection.execute("""SELECT COALESCE(SUM(amount_cents),0)
            FROM user_payment WHERE payment_status='ACTIVE' AND payment_kind='FAMILY'""").fetchone()[0])
        payment_roles: dict[str, set[str]] = {}
        for receipt in self.list_receipt_history():
            payment_roles.setdefault(str(receipt["id"]), set()).add(str(receipt["payment_kind"]))
        recent = self.database.connection.execute(
            """
            SELECT * FROM (
                SELECT id, ordered_at AS occurred_at, 'Pedido' AS kind,
                       merchant AS description, charged_cents AS amount_cents,
                       order_status AS status FROM order_record
                UNION ALL
                SELECT up.id, up.received_at, 'Abono', p.name,
                       up.amount_cents, up.payment_status
                FROM user_payment up JOIN person p ON p.id = up.user_id
                UNION ALL
                SELECT ip.id, ip.paid_at, 'Pago a tarjeta', i.alias,
                       ip.amount_cents, ip.payment_status
                FROM institution_payment ip JOIN payment_instrument i ON i.id = ip.instrument_id
                UNION ALL
                SELECT e.id, e.received_at, 'Extra', e.description, e.amount_cents, 'ACTIVE'
                FROM cash_extra e
                UNION ALL
                SELECT f.id, f.incurred_at, 'Comisión de depósito', f.description,
                       f.amount_cents, 'ACTIVE' FROM deposit_fee f
            ) ORDER BY occurred_at DESC, kind, id LIMIT 10
            """
        ).fetchall()
        movements = [dict(row) for row in recent]
        for movement in movements:
            if movement["kind"] == "Abono":
                roles = payment_roles.get(str(movement["id"]), set())
                movement["kind"] = ("Abono personal" if roles == {"PERSONAL"} else
                                    "Abono familiar" if roles == {"FAMILY"} else "Abono histórico sin clasificar")
        return {
            'discount_benefit_cents': discount,
            'personal_pending_less_discounts_cents': personal_pending - discount,
            'personal_expected_result_cents': expected,
            'family_received_cents': family_received,
            'bank_comparisons': self.list_bank_comparisons(),
            "receivables_cents": sum(int(i["remaining_cents"]) for i in participations if i["participant_role"] == "FAMILY"),
            "personal_pending_cents": sum(int(i["remaining_cents"]) for i in participations if i["participant_role"] == "PERSONAL"),
            "unclassified_pending_cents": sum(int(i["remaining_cents"]) for i in participations if i["participant_role"] == "UNKNOWN"),
            "institutional_balance_cents": sum(int(item["remaining_cents"]) for item in cards),
            'scheduled_month_cents': sum(int(item['scheduled_month_cents']) for item in cards),
            'scheduled_overdue_cents': sum(int(item['scheduled_overdue_cents']) for item in cards),
            'scheduled_future_cents': sum(int(item['scheduled_future_cents']) for item in cards),
            'scheduled_undated_cents': sum(int(item['scheduled_undated_cents']) for item in cards),
            "credit_cents": sum(int(item["credit_cents"]) for item in cards),
            "recent_movements": movements,
        }

    def record_extra(
        self, *, extra_id: str, user_id: str, received_at: str,
        amount_cents: int, description: str, actor: str = "desktop"
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("El extra debe ser mayor que cero.")
        if not description.strip():
            raise ValueError("El motivo del extra es obligatorio.")
        received_at = self._required_iso_date(received_at, 'La fecha del extra')
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO cash_extra(id, user_id, received_at, amount_cents, description)
                VALUES (?, ?, ?, ?, ?)
                """,
                (extra_id, user_id, received_at, amount_cents, description.strip()),
            )
            self._insert_person_audit(
                connection, extra_id, "EXTRA_RECORDED", actor, None,
                {"user_id": user_id, "amount_cents": amount_cents},
                entity_type="extra",
            )

    def record_deposit_fee(
        self, *, fee_id: str, incurred_at: str, amount_cents: int,
        description: str, actor: str = "desktop"
    ) -> None:
        if amount_cents <= 0:
            raise ValueError("La comisión debe ser mayor que cero.")
        if not description.strip():
            raise ValueError("La descripción de la comisión es obligatoria.")
        incurred_at = self._required_iso_date(incurred_at, 'La fecha de la comisión')
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO deposit_fee(id, incurred_at, amount_cents, description)
                VALUES (?, ?, ?, ?)
                """,
                (fee_id, incurred_at, amount_cents, description.strip()),
            )
            self._insert_person_audit(
                connection, fee_id, "DEPOSIT_FEE_RECORDED", actor, None,
                {"amount_cents": amount_cents, "description": description},
                entity_type="deposit_fee",
            )

    def add_audit_event(
        self,
        event_id: str,
        entity_type: str,
        entity_id: str,
        action: str,
        occurred_at: str,
        actor: str,
        reason: str,
        old_value: object | None = None,
        new_value: object | None = None,
    ) -> None:
        with self.database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO audit_event
                    (id, entity_type, entity_id, action, occurred_at, actor, reason,
                     old_value, new_value)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    entity_type,
                    entity_id,
                    action,
                    occurred_at,
                    actor,
                    reason,
                    json.dumps(old_value, sort_keys=True) if old_value is not None else None,
                    json.dumps(new_value, sort_keys=True) if new_value is not None else None,
                ),
            )

    def get_person(self, person_id: str) -> dict[str, object] | None:
        row = self.database.connection.execute(
            "SELECT id, name, is_owner, active FROM person WHERE id = ?",
            (person_id,),
        ).fetchone()
        return dict(row) if row else None

    def count(self, table: str) -> int:
        allowed = {
            "person",
            "institution",
            "payment_instrument",
            "institution_movement",
            "user_payment",
            "receivable",
            "receipt_application",
            "audit_event",
            "purchase",
            "purchase_product",
            "purchase_allocation",
            "receivable",
            "cash_extra",
            "deposit_fee",
            "institution_payment",
            "instrument_calendar",
            "order_record",
            "order_allocation",
            "financing_plan",
            "installment",
            "installment_period_assignment",
        }
        if table not in allowed:
            raise ValueError("Tabla no permitida")
        return int(self.database.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
