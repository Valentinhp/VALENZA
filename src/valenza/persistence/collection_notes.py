"""Private collection notes in the encrypted local event log."""
import json
from datetime import date


def _key(card, period):
    if not card or date.fromisoformat(period + '-01').strftime('%Y-%m') != period:
        raise ValueError('Selecciona una tarjeta y un mes.')
    return json.dumps([card, period])


def notes_for_month(repo, card, period):
    rows = repo.database.connection.execute(
        "SELECT new_value FROM audit_event WHERE entity_type='collection_note' "
        "AND entity_id=? AND action='COLLECTION_NOTE_SAVED' ORDER BY rowid",
        (_key(card, period),))
    notes = {}
    for row in rows:
        value = json.loads(row['new_value'])
        notes[value['user_id']] = value['text']
    return notes


def save_note(repo, card, period, user, text, *, previous):
    key = _key(card, period)
    text = text.strip()
    with repo.database.transaction() as connection:
        if not connection.in_transaction:
            connection.execute('BEGIN IMMEDIATE')
        if not connection.execute('SELECT 1 FROM person WHERE id=?', (user,)).fetchone():
            raise ValueError('No se encontró la persona.')
        if not connection.execute('SELECT 1 FROM payment_instrument WHERE id=?', (card,)).fetchone():
            raise ValueError('No se encontró la tarjeta.')
        current = notes_for_month(repo, card, period).get(user, '')
        if previous != current:
            raise ValueError('La nota cambió. Vuelve a abrir Cobros para revisarla.')
        if current != text:
            repo._insert_person_audit(connection, key, 'COLLECTION_NOTE_SAVED', 'desktop',
                                      None, dict(user_id=user, text=text), entity_type='collection_note')
