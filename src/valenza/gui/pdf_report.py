"""Paginated presentation of the approved Valenza person statement."""
from datetime import date
from decimal import Decimal
from pathlib import Path

import pymupdf

from valenza.gui import pdf_theme as theme
from valenza.gui.pdf_statement import build_statement
from valenza.gui.personal_result import personal_result, result_label, EXPLANATION


def money(cents):
    return f'${Decimal(cents)/100:,.2f} MXN'


def dated(value):
    return date.fromisoformat(str(value)[:10]).strftime('%d/%m/%Y') if value else 'Por confirmar'


class Layout:
    def __init__(self, issued, title='ESTADO DE CUENTA'):
        self.title = title
        self.document = pymupdf.open()
        self.issued = issued
        self.context = ''
        self.page = None
        self.y = 108

    def text(self, x, y, value, size=10, bold=False, color=theme.INK):
        self.page.insert_text((x, y), str(value), fontsize=size, fontname='hebo' if bold else 'helv', color=color)

    def wrap(self, value, width, size=10, bold=False):
        font = 'hebo' if bold else 'helv'
        lines, line = [], ''
        for word in str(value).split():
            while pymupdf.get_text_length(word, fontsize=size, fontname=font) > width:
                if line:
                    lines.append(line); line = ''
                cut = 1
                while cut < len(word) and pymupdf.get_text_length(word[:cut+1], fontsize=size, fontname=font) <= width:
                    cut += 1
                lines.append(word[:cut]); word = word[cut:]
            candidate = (line+' '+word).strip()
            if line and pymupdf.get_text_length(candidate, fontsize=size, fontname=font) > width:
                lines.append(line); line = word
            else:
                line = candidate
        if line:
            lines.append(line)
        return lines or ['']

    def new_page(self):
        self.page = self.document.new_page(width=612, height=792)
        theme.page_header(self.page, self.title, 'Emisión: '+self.issued.strftime('%m/%Y'), dated(self.issued))
        self.y = 108
        if self.context:
            self.paragraph(self.context[:140]+' / continuación', size=9, color=theme.MUTED)
            self.y += 8

    def room(self, height):
        if self.y + height > theme.BOTTOM:
            self.new_page()

    def paragraph(self, value, size=9, bold=False, color=theme.MUTED):
        for line in self.wrap(value, 528, size, bold):
            self.room(size+5)
            self.text(42, self.y, line, size, bold, color)
            self.y += size+5

    def heading(self, label, size=13):
        self.room(80)
        self.paragraph(label, size, True, theme.INK)
        self.y += 8

    def card(self, alias):
        self.context = alias
        lines = self.wrap(alias, 504, 12, True)
        height = len(lines)*16+16
        self.room(height+85)
        self.page.draw_rect(pymupdf.Rect(42,self.y,570,self.y+height), color=None, fill=theme.ORDER_BAND)
        for i, line in enumerate(lines):
            self.text(54,self.y+20+i*16,line,12,True,(1,1,1))
        self.y += height+12

    def keep_block(self, draw):
        probe = Layout(self.issued)
        try:
            probe.new_page()
            draw(probe)
            single_page = len(probe.document)==1
            height = probe.y-108 if single_page else theme.BOTTOM-108
            if (single_page and self.y+height>theme.BOTTOM) or (not single_page and self.y>108):
                self.context = ''
                self.new_page()
            # Reuse the content already rendered while measuring. Calling draw again
            # could consume an iterator or change its state, leaving only a heading.
            for index in range(len(probe.document)):
                if index:
                    self.context = ''
                    self.new_page()
                end = probe.y if index==len(probe.document)-1 else theme.BOTTOM
                height = end-108
                if height>0:
                    source = pymupdf.Rect(42,83,570,end)
                    target = pymupdf.Rect(42,self.y-25,570,self.y+height)
                    self.page.show_pdf_page(target,probe.document,index,clip=source)
                self.y += height
            self.context = probe.context
        finally:
            probe.document.close()

    def table(self, headers, widths, rows, *, right_columns=(), keep_together=True, tail=0):
        rows = list(rows)
        header_height = max(len(self.wrap(h,w-20,9,True)) for h,w in zip(headers,widths))*12+13
        row_heights = [max(28,max(len(self.wrap(v,w-20,10)) for v,w in zip(values,widths))*14+12) for values in rows]
        fresh_y = 108+(len(self.wrap(self.context[:140]+' / continuación',528,9))*14+8 if self.context else 0)
        whole_height = header_height+sum(row_heights)+10+tail
        if keep_together and whole_height<=theme.BOTTOM-fresh_y:
            self.room(whole_height)
        def header():
            height = max(len(self.wrap(h,w-20,9,True)) for h,w in zip(headers,widths))*12+13
            self.page.draw_rect(pymupdf.Rect(42,self.y,570,self.y+height), color=None, fill=theme.CREAM)
            x = 42
            for h,w in zip(headers,widths):
                for i,line in enumerate(self.wrap(h,w-20,9,True)):
                    self.text(x+10,self.y+16+i*12,line,9,True)
                x += w
            self.y += height
        self.room(80)
        header()
        for row_number,values in enumerate(rows):
            columns = [self.wrap(v,w-20,10) for v,w in zip(values,widths)]
            height = max(28,max(len(c) for c in columns)*14+12)
            reserved = tail+10 if row_number==len(rows)-1 else 0
            if height <= 540 and self.y+height+reserved > theme.BOTTOM:
                self.new_page(); header()
            # Oversized descriptions continue at line boundaries with repeated labels.
            while any(columns):
                if self.y+30 > theme.BOTTOM:
                    self.new_page(); header()
                count = max(1,int((theme.BOTTOM-self.y-12)//14))
                count = min(count,max(len(c) for c in columns))
                chunk = [c[:count] for c in columns]
                columns = [c[count:] for c in columns]
                x = 42
                for column,(lines,width) in enumerate(zip(chunk,widths)):
                    for i,line in enumerate(lines):
                        tx = x+width-10-pymupdf.get_text_length(line,fontsize=10) if column in right_columns else x+10
                        self.text(tx,self.y+19+i*14,line)
                    x += width
                self.y += max(28,count*14+12)
                self.page.draw_line((42,self.y),(570,self.y),color=theme.RULE,width=.5)
        self.y += 10


def dashboard_summary(statement, groups):
    records = [r for g in groups for r in g['records'] if r['concepts'] or r.get('adjustments')]
    concepts = [c for r in records for c in r['concepts']]
    quantities = [c.get('quantity') for c in concepts]
    known = [q for q in quantities if type(q) is int and q>0]
    states = dict(paid=0,partial=0,unpaid=0)
    for record in records:
        remaining = record.get('period_remaining_cents',
                               sum(e['amount_cents'] for e in record['entries']))
        key = ('paid' if remaining==0 else 'partial'
               if record.get('period_paid_cents', record['row'].get('paid_cents',0)) else 'unpaid')
        states[key] += 1
    return dict(records=records,orders=len(records),products=len(concepts),pieces=sum(known),
                unknown_quantities=len(quantities)-len(known),known_quantities=len(known),states=states,
                total_cents=sum(r.get('period_total_cents',r['row']['sale_cents']) for r in records),
                paid_cents=sum(r.get('period_paid_cents',r['row'].get('paid_cents',0)) for r in records),
                remaining_cents=sum(r.get('period_remaining_cents',
                                          sum(e['amount_cents'] for e in r['entries'])) for r in records))


def _select_period(groups, period):
    period_key = period.strftime('%Y-%m')
    visible_groups = []
    for group in groups:
        records = []
        for record in group['records']:
            entries = []
            for entry in record['entries']:
                cycle = entry.get('period')
                if cycle:
                    cycle_month = cycle[1].strftime('%Y-%m')
                elif record['cut_not_applicable'] and record.get('purchase_date'):
                    cycle_month = record['purchase_date'][:7]
                elif str(record.get('cut_note', '')).startswith(
                        'La tarjeta no tiene un calendario de corte registrado para esta compra'):
                    cycle_month = entry['cut_date'][:7] if entry.get('cut_date') else record.get('purchase_date', '')[:7]
                else:
                    cycle_month = None
                if cycle_month == period_key and entry['full_cents'] > 0:
                    entries.append(entry)
            if not entries:
                continue
            record['entries'] = entries
            record['period_total_cents'] = sum(entry['full_cents'] for entry in entries)
            record['period_paid_cents'] = sum(entry['paid_cents'] for entry in entries)
            record['period_remaining_cents'] = sum(entry['amount_cents'] for entry in entries)
            records.append(record)
        visible = dict(group, records=records)
        visible_records = {id(record) for record in records}
        visible['entries'] = [entry for entry in group['entries']
                              if id(entry['record']) in visible_records]
        visible['totals'] = {
            key: sum(entry['amount_cents'] for entry in visible['entries'] if entry['bucket'] == key)
            for key in ('current', 'overdue', 'future', 'undated')
        }
        visible['subscriptions'] = [subscription for subscription in group['subscriptions']
                                    if subscription.get('due_date')
                                    and str(subscription['due_date'])[:7] == period_key]
        visible_groups.append(visible)
    return visible_groups


def render_dashboard(p, statement, groups):
    data = dashboard_summary(statement,groups)
    p.context = ''
    p.new_page()
    p.heading('Resumen general',23)
    p.paragraph(statement['person'],12,True,theme.INK)
    if statement.get('period_limited'):
        p.paragraph('Periodo del PDF: '+statement['period'],10,True,theme.INK)
    if statement.get('period_limited'):
        p.paragraph('Solo se incluyen compras y cuotas del periodo de corte seleccionado, usando el calendario de cada tarjeta.',8)
    if statement.get('is_owner'):
        p.paragraph('Participaciones registradas antes de descuentos personales. Consulta Mi pago despues de descuentos al inicio para el importe neto.')
    p.y += 8

    def tiles(items, *, financial=False):
        p.room(69)
        for index,(label,value) in enumerate(items):
            x = 42+index*180
            p.page.draw_rect(pymupdf.Rect(x,p.y,x+168,p.y+57),color=None,fill=theme.CREAM)
            p.text(x+12,p.y+19,label,9,color=theme.MUTED)
            size = 17 if financial else 24
            while pymupdf.get_text_length(value,fontsize=size,fontname='hebo')>144:
                size -= .5
            p.text(x+12,p.y+45,value,size,True,theme.TERRACOTTA if financial and index==2 else theme.INK)
        p.y += 69

    pieces = str(data['pieces']) if data['known_quantities'] else 'Sin dato'
    tiles([('Pedidos',str(data['orders'])),('Productos y conceptos',str(data['products'])),('Piezas registradas',pieces)])
    if data['unknown_quantities']:
        subject = '1 producto o concepto sin cantidad de piezas registrada.' if data['unknown_quantities']==1 else f"{data['unknown_quantities']} productos o conceptos sin cantidad de piezas registrada."
        p.paragraph('Hay '+subject,8)
    tiles([('Total de compras',money(data['total_cents'])),('Ya pagaste',money(data['paid_cents'])),('Te falta pagar',money(data['remaining_cents']))],financial=True)
    ratio = data['paid_cents']/data['total_cents'] if data['total_cents'] else 0
    ratio = max(0,min(1,ratio))
    p.room(60)
    p.paragraph(f'Has pagado el {ratio:.0%} del total de tus compras.',10,True,theme.INK)
    p.page.draw_rect(pymupdf.Rect(42,p.y,570,p.y+10),color=None,fill=theme.CREAM)
    if ratio:
        p.page.draw_rect(pymupdf.Rect(42,p.y,42+528*ratio,p.y+10),color=None,fill=theme.TERRACOTTA)
    p.y += 29
    states = data['states']
    p.paragraph(f"Pagados: {states['paid']}  /  Con abonos: {states['partial']}  /  Sin pagos: {states['unpaid']}",10)
    p.y += 6
    p.paragraph('Las mensualidades ya están incluidas; estos totales no duplican compras.',8)
    p.y += 8
    p.context = 'Resumen general / Pedidos'
    def order_table(layout):
        layout.heading('Totales por pedido')
        rows = [(r['display_name'],str(len(r['concepts'])),money(r['period_total_cents']),
                 money(r['period_paid_cents']),money(r['period_remaining_cents'])) for r in data['records']]
        rows.append(('TOTAL',str(data['products']),money(data['total_cents']),money(data['paid_cents']),money(data['remaining_cents'])))
        layout.table(['Pedido','Productos','Total','Pagado','Pendiente'],[70,66,130,130,132],rows,right_columns=(2,3,4),keep_together=False)
    p.keep_block(order_table)
    p.y += 8
    p.context = 'Resumen general / Tarjetas'
    def card_table(layout):
        layout.heading('Totales por tarjeta')
        rows = []
        for group in groups:
            if not group['records']:
                continue
            total = sum(r['period_total_cents'] for r in group['records'])
            paid = sum(r['period_paid_cents'] for r in group['records'])
            if not total and not paid:
                continue
            pending = sum(r['period_remaining_cents'] for r in group['records'])
            rows.append((group['alias'],money(total),money(paid),money(pending)))
        layout.table(['Tarjeta','Total','Pagado','Pendiente'],[150,126,126,126],rows,right_columns=(1,2,3),keep_together=False)
    p.keep_block(card_table)


def write(statement, path, *, issued_at=None, repository=None, concepts_for, personal_as_of=None):
    issued = date.fromisoformat(str(issued_at or date.today())[:10])
    model = build_statement(statement, repository, issued, concepts_for)
    period_limited = personal_as_of is not None
    report_period = date.fromisoformat(str(personal_as_of or issued)[:10])
    groups = _select_period(model['groups'], report_period) if period_limited else model['groups']
    if period_limited:
        period_records = [record for group in groups for record in group['records']]
        period_statement = dict(statement,
            assigned_cents=sum(record['period_total_cents'] for record in period_records),
            paid_cents=sum(record['period_paid_cents'] for record in period_records),
            remaining_cents=sum(record['period_remaining_cents'] for record in period_records))
    else:
        for group in groups:
            for record in group['records']:
                record['period_total_cents'] = record['row']['sale_cents']
                record['period_paid_cents'] = record['row'].get('paid_cents',0)
                record['period_remaining_cents'] = sum(entry['amount_cents'] for entry in record['entries'])
        period_statement = dict(statement)
    period_statement.update(period=report_period.strftime('%m/%Y'),period_limited=period_limited)
    layout = Layout(issued)
    def first_cut(group):
        return min((e['cut_date'] for e in group['entries'] if e['amount_cents'] and e['cut_date']), default='9999')
    groups = sorted(groups,key=lambda g:(first_cut(g),g['alias'].casefold(),str(g['id'])))
    records = [r for g in groups for r in g['records']]
    for number,record in enumerate([r for r in records if r['concepts']]+[r for r in records if not r['concepts']],1):
        record['display_name'] = f'Pedido {number}'

    def render_period_order(p, group, record):
        p.context = group['alias']+' / '+record['display_name']
        p.card(p.context)
        pending = record['period_remaining_cents']
        entries = [e for e in record['entries'] if e['amount_cents']]
        cuts = sorted({e['cut_date'] for e in record['entries'] if e['cut_date']})
        monthly = any('Mensualidad' in e['label'] or 'cuota' in e['label'] for e in record['entries'] if not e.get('is_adjustment'))
        meta = 'Fecha de compra: '+dated(record['purchase_date'])
        meta += ' / Periodo de corte: '+report_period.strftime('%m/%Y')
        p.paragraph(meta)
        if any(c['description'] in ('Compra registrada','Detalle de productos no registrado','Producto sin nombre registrado') for c in record['concepts']) and record['name']!='Compra registrada':
            p.paragraph(record['name'])
        p.y += 5
        paid = record['period_paid_cents']
        if pending==0:
            state = 'Pagado en este periodo'
        elif paid:
            state = 'Pago parcial en este periodo'
        else:
            state = 'Pendiente en este periodo'
        summary = [('Importe de este periodo: '+money(record['period_total_cents']),10,True,theme.INK),
                   ('Estado: '+state,9,False,theme.MUTED)]
        if paid:
            summary.append(('Abonado a este periodo: '+money(paid),9,False,theme.MUTED))
        if pending:
            summary.append(('Pendiente de este periodo: '+money(pending),11,True,theme.TERRACOTTA))
        summary_height = sum(len(p.wrap(text,528,size,bold))*(size+5) for text,size,bold,_ in summary)
        period_concepts = record['concepts'] + record.get('adjustments', [])
        if period_concepts:
            from valenza.finance.installment_projection import split_cents
            amounts = split_cents(record['period_total_cents'], [c['amount_cents'] for c in period_concepts])
            p.table(['Producto / concepto','Importe del periodo'],[382,146],
                [(concept['description'],money(amount)) for concept,amount in zip(period_concepts,amounts)],
                right_columns=(1,),keep_together=False,tail=summary_height)
        for text,size,bold,color in summary:
            p.paragraph(text,size,bold,color)
        installment_entries = [e for e in entries if not e.get('outside_msi')]
        for entry in installment_entries:
            p.paragraph(entry['label']+' · vencimiento '+dated(entry['due_date']),8)
        p.y += 12

    def render_full_order(p, group, record):
        p.context = group['alias']+' / '+record['display_name']
        p.card(p.context)
        pending = sum(e['amount_cents'] for e in record['entries'])
        entries = [e for e in record['entries'] if e['amount_cents']]
        cuts = sorted({e['cut_date'] for e in record['entries'] if e['cut_date']})
        monthly = any('Mensualidad' in e['label'] or 'cuota' in e['label']
                      for e in record['entries'] if not e.get('is_adjustment'))
        meta = 'Fecha de compra: '+dated(record['purchase_date'])
        if not monthly and record['concepts']:
            meta += ' / Fecha de corte: '+(dated(cuts[0]) if cuts else
                'No aplica' if record['cut_not_applicable'] else 'Por confirmar')
        p.paragraph(meta)
        if record['concepts'] and not cuts and not record['cut_not_applicable']:
            p.paragraph(record['cut_note'],8)
        if any(c['description'] in ('Compra registrada','Detalle de productos no registrado',
                                    'Producto sin nombre registrado') for c in record['concepts']) \
                and record['name']!='Compra registrada':
            p.paragraph(record['name'])
        p.y += 5
        paid = record['row'].get('paid_cents',0)
        payments = {}
        for receipt in record['row'].get('receipts',[]):
            day = str(receipt['received_at'])[:10]
            payments[day] = payments.get(day,0)+receipt['amount_cents']
        if pending==0:
            state = 'Pagado'+(' el '+dated(max(payments)) if payments else '')
        elif paid:
            state = 'Pago parcial'
        else:
            state = 'Pendiente de pago'
        summary = [('Total de este pedido: '+money(record['row']['sale_cents']),10,True,theme.INK),
                   ('Estado: '+state,9,False,theme.MUTED)]
        if paid:
            summary.append(('Pagaste: '+money(paid),9,False,theme.MUTED))
        if pending:
            summary.append(('Te falta pagar de este pedido: '+money(pending),11,True,theme.TERRACOTTA))
        if payments:
            summary.extend(('Pago del '+dated(day)+': '+money(value),9,False,theme.MUTED)
                           for day,value in sorted(payments.items()))
        elif not paid:
            summary.append(('Sin pagos registrados.',9,False,theme.MUTED))
        else:
            summary.append(('Fecha de pago: no registrada.',9,False,theme.MUTED))
        summary_height = sum(len(p.wrap(text,528,size,bold))*(size+5)
                             for text,size,bold,_ in summary)
        if record['concepts']:
            p.table(['Producto','Piezas','Importe total'],[322,60,146],
                [(c['description'],str(c.get('quantity')) if c.get('quantity') is not None else '-',
                  money(c['amount_cents'])) for c in record['concepts']],
                right_columns=(2,),keep_together=False,tail=summary_height)
        if record.get('adjustments'):
            p.paragraph('Diferencias asumidas / Fuera de productos y mensualidades',10,True,theme.INK)
            for adjustment in record['adjustments']:
                p.paragraph(adjustment['description']+' por '+
                    adjustment.get('source_description','producto devuelto')+': '+
                    money(adjustment['amount_cents']),9)
            p.paragraph('Incluidas una sola vez en el saldo del pedido; no son productos ni se reparten entre las cuotas.',8)
            adjustment_pending = sum(e['amount_cents'] for e in record['entries'] if e.get('is_adjustment'))
            p.paragraph('Pendiente de diferencias asumidas (fuera de MSI): '+money(adjustment_pending),9,True,theme.INK)
        if record.get('unfinanced_cents'):
            unfinanced_pending = sum(e['amount_cents'] for e in record['entries']
                                    if e['label']=='Parte del reparto fuera del financiamiento MSI')
            p.paragraph('Parte del reparto fuera de MSI: '+money(record['unfinanced_cents']),9,True,theme.INK)
            p.paragraph('Pendiente fuera del calendario: '+money(unfinanced_pending)+
                        '. Este importe se conserva separado y no se suma otra vez a las cuotas.',8)
        for text,size,bold,color in summary:
            p.paragraph(text,size,bold,color)
        installment_entries = [e for e in entries if not e.get('outside_msi')]
        if monthly and installment_entries:
            p.room(85)
            p.paragraph('Mensualidades pendientes (incluyen meses futuros)',9,True,theme.INK)
            breakdown = record.get('msi_breakdown')
            if breakdown:
                if record.get('family_schedule'):
                    p.paragraph('Tu compra acordada: '+money(breakdown['original_cents'])+
                                '. Sus cuotas conservan el importe acordado.',9)
                elif breakdown['discount_cents']:
                    p.paragraph('Tu parte original '+money(breakdown['original_cents'])+' − descuento '+
                                money(breakdown['discount_cents'])+' = cargo '+money(breakdown['charged_cents']),9)
                else:
                    p.paragraph('Cargo de tu parte: '+money(breakdown['charged_cents']),9)
                p.paragraph(str(breakdown['count'])+' mensualidades · Total del plan de tu parte: '+
                            money(breakdown['scheduled_cents']),8)
            else:
                p.paragraph('Cuotas del plan registrado, ya incluidas en el pendiente del pedido.',8)
            p.y += 5
            p.table(['Mensualidad','Fecha de corte','Pendiente'],[250,132,146],
                [(e['label'],dated(e['cut_date']),money(e['amount_cents']))
                 for e in sorted(installment_entries,key=lambda e:(e['cut_date'] or '9999',
                                                                     e['due_date'] or '9999',e['label']))],
                right_columns=(2,))
        p.y += 12

    history = None
    if repository is not None:
        from valenza.gui.spending import monthly_report
        uid = statement.get('user_id')
        if uid is None and statement.get('rows'):
            uid = statement['rows'][0].get('user_id')
        if uid is not None:
            history = monthly_report(repository, report_period, person=uid)
    owner_period = period_limited and statement.get('is_owner') and repository is not None
    try:
        if statement.get('is_owner') and repository:
            from valenza.gui.personal_payment import personal_payment, payment_text
            personal=personal_payment(repository,personal_as_of or issued)
            if period_limited:
                period_key=report_period.strftime('%Y-%m')
                for group in personal['groups']:
                    group['has_undated_cents']=bool(group['undated_cents'])
                    rows=[]
                    for row in group['rows']:
                        entries=[entry for entry in row['entries']
                                 if entry.get('period_date') and entry['period_date'][:7]==period_key]
                        if not entries:continue
                        rows.append(dict(row,entries=entries,
                            assigned_cents=sum(entry['assigned_cents'] for entry in entries),
                            discount_cents=sum(entry['discount_cents'] for entry in entries),
                            paid_cents=sum(entry['paid_cents'] for entry in entries),
                            total_cents=sum(entry['net_cents'] for entry in entries)))
                    group['rows']=rows
                    group['assigned_cents']=sum(row['assigned_cents'] for row in rows)
                    group['discount_cents']=sum(row['discount_cents'] for row in rows)
                    group['paid_cents']=sum(row['paid_cents'] for row in rows)
                    group['period_pending_cents']=sum(row['total_cents'] for row in rows)
                    group['month_cents']=None if group['has_undated_cents'] else group['period_pending_cents']
                    group['current_cents']=group['period_pending_cents']
                    group['future_cents']=group['overdue_cents']=0
                    group['period_discount_cents']=group['discount_cents']
                personal['groups']=[group for group in personal['groups'] if group['rows'] or group['has_undated_cents']]
                for key in ('assigned_cents','discount_cents','paid_cents','total_cents',
                            'current_cents','future_cents','overdue_cents','undated_cents',
                            'period_discount_cents','undated_discount_cents'):
                    personal[key]=sum(group[key] for group in personal['groups'])
                personal['month_cents']=None if any(group['month_cents'] is None
                    for group in personal['groups']) else sum(group['month_cents'] for group in personal['groups'])
            layout.new_page()
            layout.paragraph(statement['person'],24,True,theme.INK)
            if period_limited:
                layout.paragraph('Periodo del PDF: '+period_statement['period']+'   /   Todas mis tarjetas',10,True)
                layout.y += 6
                draw_totals(layout, [('Mi parte', money(personal['assigned_cents'])),
                                     ('Descuentos', money(personal['discount_cents'])),
                                     ('Mi pago del mes', payment_text(personal['month_cents']))])
                if history:
                    draw_spending(layout, history, 'Mis gastos por mes')
                layout.paragraph('La gráfica muestra mi parte antes de descuentos personales.')
                layout.y += 10
                layout.heading('Mi pago después de descuentos', 15)
                layout.paragraph('Los descuentos y abonos ya se aplicaron. El saldo de todos los meses se muestra solo como referencia.')
            else:
                layout.heading('Mi pago despues de descuentos',18)
                layout.paragraph('Periodo: '+personal['period']+' / Solo mi parte, separada por tarjeta.')
                layout.paragraph('Descuentos a mi favor aplicados una vez y abonos personales registrados descontados. '
                    'El importe del mes ya esta incluido en el total; no es el saldo completo del banco.')
            for group in personal['groups']:
                if period_limited:
                    layout.y += 8
                    layout.room(112)
                    layout.card(group['alias'])
                    layout.table(['Mi parte', 'Descuentos', 'Abonos', 'Pago del corte'],
                                 [117, 117, 117, 177],
                                 [(money(group['assigned_cents']), money(group['discount_cents']),
                                   money(group['paid_cents']), payment_text(group['month_cents']))],
                                 right_columns=(0, 1, 2, 3))
                    layout.y += 4
                    layout.paragraph('Saldo de todos los meses: '+payment_text(group['total_cents']))
                    if group['undated_cents']:
                        layout.paragraph('Sin fecha: '+payment_text(group['undated_cents']))
                    for row in group['rows']:
                        if row['discount_cents']:
                            layout.paragraph(row['name']+' / Descuento aplicado: '+money(row['discount_cents']))
                else:
                    layout.heading(group['alias'])
                    layout.table(['Mi pago del mes','Mi total pendiente'],[264,264],
                        [(payment_text(group['month_cents']),payment_text(group['total_cents']))],right_columns=(0,1))
                    for row in group['rows']:
                        layout.paragraph(row['name'],10,True,theme.INK)
                        layout.paragraph('Mi compra sin descuento: '+money(row['assigned_cents']))
                    layout.heading('Resumen completo de mis compras')
                    layout.paragraph('Total de compras sin descuentos: '+money(group['assigned_cents']))
                    layout.paragraph('Menos: total de descuentos: -'+money(group['discount_cents']))
                    layout.paragraph('Total real a pagar: '+payment_text(group['assigned_cents']-group['discount_cents']),11,True,theme.INK)
                    layout.paragraph('Mis abonos: '+money(group['paid_cents'])+' / Pendiente: '+payment_text(group['total_cents']))
                    for row in group['rows']:
                        if row['discount_cents']:
                            layout.paragraph('Descuento de '+row['name']+': '+money(row['discount_cents']),9)
                    layout.paragraph('Meses futuros: '+payment_text(group['future_cents'])+' / Anteriores: '+
                                     payment_text(group['overdue_cents'])+' / Sin fecha: '+payment_text(group['undated_cents']))
            if period_limited:
                layout.y += 10
                month_text='Mi pago del mes: Por confirmar' if personal['month_cents'] is None else 'Mi pago del periodo: '+payment_text(personal['month_cents'])
                layout.paragraph(month_text,11,True,theme.INK)
            else:
                layout.heading('Suma de mis tarjetas')
                layout.paragraph('Mi pago del mes: '+payment_text(personal['month_cents'])+
                                 ' / Mi total: '+payment_text(personal['total_cents']),11,True,theme.INK)
                layout.context='Participaciones registradas antes de descuentos personales'
        layout.context = ''
        if not owner_period:
            layout.new_page()
            layout.paragraph(statement['person'],24,True,theme.INK)
        if period_limited:
            if not owner_period:
                layout.paragraph('Periodo del PDF: '+period_statement['period']+'   /   Todas las tarjetas',10,True)
                layout.y += 6
                draw_totals(layout, [('Gasto del corte',money(period_statement['assigned_cents'])),
                                     ('Pagado',money(period_statement['paid_cents'])),
                                     ('Pendiente del periodo',money(period_statement['remaining_cents']))])
                if history:
                    draw_spending(layout,history,'Gastos de '+statement['person'])
            elif any(group['records'] for group in groups):
                layout.heading('Mis compras antes de descuentos')
        else:
            layout.y += 4
            layout.room(90)
            layout.page.draw_rect(pymupdf.Rect(42,layout.y,570,layout.y+74),color=None,fill=theme.CREAM)
            label = 'Saldo antes de descuentos personales' if statement.get('is_owner') else 'Saldo total pendiente'
            layout.text(56,layout.y+22,label,11,True,theme.TERRACOTTA)
            layout.text(56,layout.y+55,money(period_statement['remaining_cents']),27,True,theme.TERRACOTTA)
            layout.y += 95
            layout.paragraph('Total a tu cargo: '+money(period_statement['assigned_cents'])+
                                 ' / Ya pagaste: '+money(period_statement['paid_cents']))
            layout.y += 12
        for group in groups:
            for record in group['records']:
                if not record['concepts'] and not record.get('adjustments'):
                    continue
                layout.context = group['alias']+' / '+record['display_name']
                renderer = render_period_order if period_limited else render_full_order
                layout.keep_block(lambda p,g=group,r=record,draw=renderer:draw(p,g,r))
        if not any(g['records'] for g in groups) and not owner_period:
            layout.paragraph('Sin pedidos registrados en este corte.' if period_limited else 'Sin pedidos registrados.')
        if not period_limited and model['receipts']:
            layout.context = 'Pagos registrados'
            def render_receipts(p):
                p.heading('Pagos registrados')
                rows = []
                for receipt in model['receipts']:
                    for index,a in enumerate(receipt['applications']):
                        rows.append((dated(receipt['date']) if index==0 else '',
                            money(receipt['amount_cents']) if index==0 else '',
                            a['alias']+' / '+a['record']['display_name'],money(a['amount_cents'])))
                    if receipt.get('credit_cents'):
                        rows.append((dated(receipt['date']) if not receipt['applications'] else '',
                            money(receipt['amount_cents']) if not receipt['applications'] else '',
                            'Saldo a favor sin aplicar',money(receipt['credit_cents'])))
                p.table(['Fecha','Pago recibido','Tarjeta y pedido','Usado en el pedido'],
                    [80,126,196,126],rows,right_columns=(1,3),keep_together=False)
                available=sum(r.get('credit_cents',0) for r in model['receipts'])
                if available:
                    p.paragraph('Saldo a favor disponible: '+money(available)+
                                '. No se ha restado automaticamente del pendiente.',10,True,theme.INK)
            layout.keep_block(render_receipts)
        subscriptions = [(g,s) for g in groups for s in g['subscriptions']]
        if subscriptions:
            layout.context = 'Suscripciones previstas'
            def render_subscriptions(p):
                p.heading('Suscripciones previstas')
                p.paragraph('Todavía no se suman al saldo pendiente.')
                p.table(['Tarjeta','Servicio','Próximo cargo','Importe'],[108,194,100,126],
                    [(g['alias'],s['description'],dated(s.get('due_date')),money(s['amount_cents'])) for g,s in sorted(subscriptions,key=lambda pair:pair[1].get('due_date') or '9999')],right_columns=(3,),keep_together=False)
            layout.keep_block(render_subscriptions)

        if not period_limited and statement.get('is_owner') and repository:
            projection = personal_result(repository)
            layout.context = ''
            layout.new_page()
            layout.heading('Anexo / Tu resultado personal previsto',18)
            layout.paragraph(EXPLANATION)
            result = projection['result_cents']
            layout.table(['Concepto','Importe'],[382,146],[('Descuentos personales (información)',money(projection['discount_cents'])),
                ('Resultado personal previsto '+result_label(result),money(abs(result)))],right_columns=(1,))
            layout.context = 'Resultado personal previsto'
            names = {r['id']:r['display_name'] for g in groups for r in g['records']}
            for row in sorted(projection['rows'],key=lambda r:(r['date'] or '9999',r['order_id'])):
                if row['order_id'] not in names:
                    names[row['order_id']] = 'Pedido '+str(len(names)+1)
                layout.heading(names[row['order_id']]+' / '+row['merchant']+' / '+dated(row['date']),11)
                layout.table(['Concepto','Importe'],[382,146],[('Costo efectivo',money(row['cost_cents'])),
                    ('Asignado a familiares',money(row['family_cents'])),
                    ('Resultado previsto '+result_label(row['result_cents']),money(abs(row['result_cents'])))],right_columns=(1,))
            layout.heading('Totales del desglose')
            layout.table(['Concepto','Importe'],[382,146],[('Costo efectivo total',money(sum(r['cost_cents'] for r in projection['rows']))),
                ('Total asignado a familiares',money(sum(r['family_cents'] for r in projection['rows']))),
                ('Resultado personal previsto '+result_label(result),money(abs(result)))],right_columns=(1,))

        if history and not period_limited:
            layout.context = ''
            draw_spending(layout, history, 'Gastos de ' + statement['person'])
        if not period_limited or len(records) > 1:
            render_dashboard(layout,period_statement,groups)
        for number,page in enumerate(layout.document,1):
            theme.page_footer(page,number,len(layout.document))
        layout.document.set_metadata({'title':'Estado de cuenta - '+statement['person'],'creator':'Valenza - PDF familiar 2'})
        Path(path).write_bytes(layout.document.tobytes(deflate=True))
    finally:
        layout.document.close()


def draw_totals(layout, items):
    layout.room(72)
    for index, (label, value) in enumerate(items):
        x, y = 42 + index * 179, layout.y
        main = index == 2
        layout.page.draw_rect((x, y, x+170, y+60), color=None,
                              fill=theme.ORDER_BAND if main else theme.CREAM)
        layout.text(x+11, y+19, label, 9, True, (1,1,1) if main else theme.MUTED)
        size = min(17, 148 / pymupdf.get_text_length(value, fontname='hebo', fontsize=1))
        layout.text(x+11, y+44, value, size, True, (1,1,1) if main else theme.INK)
    layout.y += 70


def draw_spending(layout, report, title):
    from valenza.gui.spending import comparison
    values = report['totals']
    layout.room(216 + 20*(len(layout.wrap(title, 528, 15, True))-1))
    layout.y += 12
    layout.heading(title, 15)
    layout.paragraph(comparison(values), 11, True, theme.ORDER_BAND)
    layout.y += 8
    peak = max(values) or 1
    for i, (label, value) in enumerate(zip(report['labels'], values)):
        y = layout.y
        layout.text(42, y + 10, label, 10, i == 5)
        layout.page.draw_rect((114, y, 405, y+12), color=None, fill=theme.CREAM)
        if value:
            layout.page.draw_rect((114, y, 114+291*value/peak, y+12), color=None,
                                  fill=theme.ORDER_BAND if i == 5 else (0.88, 0.63, 0.46))
        text = money(value)
        size = min(10, 150 / pymupdf.get_text_length(text, fontname='hebo', fontsize=1))
        layout.text(570-pymupdf.get_text_length(text, fontname='hebo', fontsize=size),
                    y+10, text, size, True)
        layout.y += 18
    layout.y += 8
    layout.paragraph('Incluye las cuotas ya pagadas. Los meses sin gastos registrados aparecen en cero.', 9)
    layout.y += 5


def write_general(report, path, issued_at=None):
    layout = Layout(issued_at or date.today(), 'REPARTO DEL MES')
    try:
        layout.new_page()
        layout.heading('Pagos de ' + report['labels'][-1], 22)
        layout.paragraph(report['scope'], 12, True, theme.ORDER_BAND)
        layout.paragraph('Importes del corte antes de descuentos personales. No incluyen atrasos ni mensualidades futuras.')
        layout.y += 6
        rows = []
        totals = [0, 0, 0]
        for uid, name in report['people'].items():
            entries = report['details'].get(uid, [])
            amounts = [sum(row[i] for row in entries) for i in (2, 3, 4)]
            totals = [a+b for a,b in zip(totals, amounts)]
            state = ('Por revisar' if uid in report['reviews'] else 'Sin cargos' if not amounts[0]
                     else 'Pagado' if not amounts[2] else 'Parcial' if amounts[1] else 'Pendiente')
            rows.append((name, *map(money, amounts), state))
        if not rows:
            rows.append(('Sin personas', '', '', '', ''))
        draw_totals(layout, list(zip(('Gasto del corte', 'Pagado', 'Falta pagar'), map(money, totals))))
        draw_spending(layout, report, 'Gasto entre todos')
        layout.table(['Persona','Le toca','Pagado','Falta pagar','Estado'], [122,108,108,108,82],
                     rows, right_columns=(1,2,3), keep_together=False)
        if report['reviews']:
            layout.paragraph('Por revisar indica que hay importes sin fecha, sin distribuir o inconsistentes. Confirma esos movimientos en Cobros.', 9, True, theme.ORDER_BAND)
        detail = [(name, alias+' / '+source, *map(money, amounts))
                  for uid, name in report['people'].items()
                  for alias, source, *amounts in report['details'].get(uid, [])]
        if detail:
            layout.room(118)
            layout.y += 8
            layout.heading('Detalle por persona y tarjeta')
            layout.context = 'Detalle del corte'
            layout.table(['Persona','Tarjeta y compra','Le toca','Pagado','Falta pagar'],
                         [84,150,98,98,98], detail, right_columns=(2,3,4), keep_together=False)
        for number, page in enumerate(layout.document, 1):
            theme.page_footer(page, number, len(layout.document))
        layout.document.set_metadata({'title':'Reparto del mes - '+report['labels'][-1], 'creator':'Valenza'})
        Path(path).write_bytes(layout.document.tobytes(deflate=True))
    finally:
        layout.document.close()
