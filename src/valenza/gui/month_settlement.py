"""Estado del cierre de una tarjeta, derivado de los saldos existentes."""
from dataclasses import dataclass


@dataclass(frozen=True)
class MonthAction:
    label: str
    explanation: str
    enabled: bool = False


@dataclass
class MonthBalance:
    assigned: int = 0
    pending: int = 0
    installments: int = 0
    review: bool = False

    @property
    def paid(self):
        return max(0, self.assigned - self.pending)

    def action(self, members):
        if self.review:
            return MonthAction('Por revisar', 'Revisa las cuentas sin fecha o sin distribuir en Cobros.')
        if not self.pending:
            if self.assigned:
                return MonthAction('Pagado', 'Todos pagaron su parte de este mes.')
            return MonthAction('Sin cargos', 'No hay cuentas de personas para este mes.')
        if len(members) != 1:
            return MonthAction('Cuenta compartida', 'Elige una tarjeta para marcar el mes.')
        return MonthAction('Marcar todo como pagado',
                           'Marca las partes pendientes de todos, incluida la tuya, solo en este mes.', True)


def month_balance(entries, members):
    balance = MonthBalance()
    for entry in entries:
        bucket = entry['monthly']
        if bucket['instrument_id'] not in members or entry['participant_role'] not in ('PERSONAL', 'FAMILY'):
            continue
        amount = max(0, bucket['current_cents'])
        balance.pending += amount
        balance.assigned += max(amount, entry.get('month_assigned_cents', 0))
        if bucket['is_msi']:
            balance.installments += amount
        if bucket['inconsistent'] or bucket['undated_cents'] or bucket['undistributed_cents']:
            balance.review = True
    return balance


def cut_dates(row, period):
    from valenza.gui.warm_finance import date_label
    if any(e['kind'] == 'MSI' and not e['confirmed'] and e.get('period_date') == e.get('due_date')
           and (e.get('period_date') or '')[:7] == period for e in row['forecast']['entries']):
        return 'Corte por confirmar. Las cuotas sin calendario se muestran en el mes de su fecha límite.'
    dates = {(e['period_date'], e.get('due_date')) for e in row['forecast']['entries']
             if (e.get('period_date') or '')[:7] == period}
    if not dates:
        return 'El corte agrupa las compras del mes. La fecha límite puede caer el mes siguiente.'
    return ' · '.join('Corte ' + date_label(cut) + ' → fecha límite ' +
                      (date_label(due) if due else 'por confirmar')
                      for cut, due in sorted(dates, key=str))
