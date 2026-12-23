"""Home uses the same statement-cut forecast as Cards."""
from valenza.persistence.bank_periods import period_forecast
from valenza.gui.warm_finance import period_label
from valenza.gui.clarity_text import MONTHLY_BASES_EXPLANATION


def home_month_summary(repository, comparisons, as_of):
    cards = {c['instrument_id']:c for c in repository.list_card_summaries(include_inactive=True)
             if c['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE')}
    accounts, seen = [], set()
    fields = ('current_cents','debt_cents','future_cents','overdue_cents','undated_cents','msi_month_cents')
    for account in comparisons:
        row = dict(account_id=account['account_id'],alias=account['alias'])
        row.update({key:0 for key in fields})
        for member in account['members']:
            if member in seen or member not in cards:
                continue
            seen.add(member)
            card = cards[member]
            buckets = period_forecast(repository, [member], as_of)
            row['current_cents'] += buckets['pending_identified_cents']
            row['debt_cents'] += int(card['remaining_cents'])
            row['msi_month_cents'] += sum(e['remaining_cents'] for e in buckets['entries']
                if e['kind']=='MSI' and e['period_date'] and e['period_date'][:7]==as_of.strftime('%Y-%m'))
            row['future_cents'] += buckets['future_pending_cents']
            row['overdue_cents'] += buckets['overdue_cents']
            row['undated_cents'] += buckets['undated_cents']
            row['pending_complete'] = row.get('pending_complete', True) and buckets['pending_complete']
            row.setdefault('warnings', []).extend(buckets['warnings'])
        accounts.append(row)
    summary = {key:sum(a[key] for a in accounts) for key in fields}
    return dict(summary,period=as_of.strftime('%Y-%m'),basis='scheduled_cut_v1',accounts=accounts,
                pending_complete=all(a.get('pending_complete', True) for a in accounts))


def home_month_text(summary, money):
    return (f"{period_label(summary['period'])} · desglose del pendiente mensual.\n"
            f"Vencimientos futuros separados: {money(summary['future_cents'])} · Anteriores: {money(summary['overdue_cents'])} · Sin vencimiento: {money(summary['undated_cents'])}\n"
            'Solo cargos del corte del mes y pagos con aplicación identificada. '
            + ('Pendiente incompleto: revisa cargos sin fecha o pagos/créditos sin asignar. '
               if not summary.get('pending_complete', True) else '') +
            'Este indicador no sustituye el importe oficial informado por el banco.\n'
            + MONTHLY_BASES_EXPLANATION)
