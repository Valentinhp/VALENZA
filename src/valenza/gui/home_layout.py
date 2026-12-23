"""Visual organization of Home. Reuses existing widgets, values and services."""
from PySide6.QtCore import Qt,QSize
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSizePolicy,QToolButton,QMenu,QGridLayout
from valenza.gui.warm_finance import warm_section,format_money,line_icon
from valenza.gui.home_style import icon_badge,style_home


def _detach(layout,target):
    for index in range(layout.count()):
        item=layout.itemAt(index)
        if item.layout() is target:
            layout.takeAt(index);target.setParent(None);return True
        if item.layout() and _detach(item.layout(),target):return True
        if item.widget() and item.widget().layout() and _detach(item.widget().layout(),target):return True
    return False


class HomeContent(QWidget):
    """Use actual wrapped text height instead of an unrelated minimum width."""
    def minimumSizeHint(self):
        layout=self.layout()
        if layout is not None:
            height=layout.minimumHeightForWidth(max(1,self.width()))
            if height>=0:return QSize(0,height)
        return super().minimumSizeHint()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.updateGeometry()


def organize_home(w):
    old=w.dashboard_scroll.takeWidget();old_layout=old.layout()
    content=HomeContent();content.setObjectName('organizedHome')
    root=QVBoxLayout(content);root.setContentsMargins(12,12,14,18);root.setSpacing(10)
    root.setAlignment(Qt.AlignmentFlag.AlignTop)
    for layout in (w.dashboard_header_grid,w.dashboard_tables_grid,w.dashboard_indicator_grid,w.dashboard_calendar_grid,w.dashboard_charts_grid):
        _detach(old_layout,layout)
    root.addLayout(w.dashboard_header_grid)
    w.setup_frame,setup=warm_section('Para empezar')
    w.setup_hint=QLabel()
    w.setup_hint.setWordWrap(True)
    setup.addWidget(w.setup_hint)
    w.setup_action=QPushButton()
    w.setup_action.setObjectName('primaryAction')
    w.setup_action.clicked.connect(lambda: open_setup_step(w))
    setup.addWidget(w.setup_action,0,Qt.AlignmentFlag.AlignLeft)
    root.addWidget(w.setup_frame)
    w.setup_frame.hide()
    root.addLayout(w.dashboard_indicator_grid)
    w.more_indicators=QPushButton('Ver cuotas, descuentos y mi parte antes de descuentos')
    w.more_indicators.setCheckable(True)
    w.more_indicators.toggled.connect(lambda _:reflow_home(w))
    root.addWidget(w.more_indicators,0,Qt.AlignmentFlag.AlignLeft)
    w.dashboard_indicator_notes=QWidget();notes=QGridLayout(w.dashboard_indicator_notes)
    notes.setContentsMargins(0,0,0,0);notes.setHorizontalSpacing(14);notes.setVerticalSpacing(4)
    for index,label in enumerate((w.dashboard_expected,w.dashboard_received,w.dashboard_net_pending,w.dashboard_credit,w.dashboard_unclassified)):
        label.setWordWrap(True);label.setObjectName('secondaryText')
        notes.addWidget(label,index//2,index%2)
    # Income and projections belong to the optional personal breakdown.

    # Keep the card choice with the quick actions; the action flow wraps on small screens.
    selector=QWidget();row=QHBoxLayout(selector);row.setContentsMargins(0,0,0,0);row.setSpacing(5)
    row.addWidget(w.dashboard_card_picker)
    w.dashboard_card_picker.setFixedHeight(33)
    actions=w.dashboard_header_actions.layout()
    previous=[]
    while actions.count():
        item=actions.takeAt(0)
        if item.widget():previous.append(item.widget());item.widget().hide()
    nav=QToolButton();nav.setText('Acciones');nav.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    menu=QMenu(nav)
    for button in previous:
        if button is not w.prepare_payment_button:
            action=menu.addAction(button.text());action.triggered.connect(button.click)
    nav.setMenu(menu);nav.setAccessibleName('Accesos a Pedidos, Cobros y Tarjetas')
    w.dashboard_navigation_menu=nav
    for widget in (selector,w.prepare_payment_button,w.dashboard_privacy,nav):
        widget.show();actions.addWidget(widget)
    root.addLayout(w.dashboard_tables_grid)
    w.dashboard_card_section.hide()
    # Distribution is available beside the people list, without duplicating it by default.
    w.dashboard_family_scope_notice=QLabel();w.dashboard_family_scope_notice.setWordWrap(True)
    w.dashboard_family_scope_notice.setObjectName('secondaryText')
    family=w.dashboard_person_section.layout()
    family.addWidget(w.dashboard_family_scope_notice)
    w.dashboard_distribution_toggle=QPushButton('Ir a la gráfica del mes');w.dashboard_distribution_toggle.setCheckable(False)
    family.addWidget(w.dashboard_distribution_toggle,0,Qt.AlignmentFlag.AlignLeft)
    charts,chart_body=warm_section('Distribución y próximos pagos')
    chart_body.addLayout(w.dashboard_charts_grid)
    root.addWidget(charts)
    w._home_charts_section=charts
    w.dashboard_distribution_toggle.clicked.connect(lambda:w.dashboard_scroll.ensureWidgetVisible(w.dashboard_donut_chart))
    w.dashboard_donut_chart.show();w.dashboard_bar_chart.show()
    months,monthly=warm_section('Mensualidades')
    monthly.addWidget(w.dashboard_calendar_toggle,0,Qt.AlignmentFlag.AlignLeft)
    monthly.addLayout(w.dashboard_calendar_grid)
    w.dashboard_timing_note=QLabel();w.dashboard_timing_note.setWordWrap(True);w.dashboard_timing_note.setObjectName('secondaryText')
    monthly.addWidget(w.dashboard_timing_note)
    monthly.addWidget(w.dashboard_calendar_total)
    monthly.addWidget(w.dashboard_upcoming)
    months.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Maximum)
    root.addWidget(months)
    w._home_months_section=months
    w._home_bank_column=QWidget();stack=QVBoxLayout(w._home_bank_column)
    stack.setContentsMargins(0,0,0,0);stack.setSpacing(10);stack.setAlignment(Qt.AlignmentFlag.AlignTop)
    stack.addWidget(w.dashboard_bank_payments)
    movements,body=warm_section('Movimientos recientes')
    body.addWidget(w.dashboard_movements)
    w.dashboard_movements_toggle.setText('Ver todos los recientes')
    body.addWidget(w.dashboard_movements_toggle,0,Qt.AlignmentFlag.AlignLeft)
    movements.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Maximum)
    body.setAlignment(Qt.AlignmentFlag.AlignTop)
    root.addWidget(movements)
    w._home_movements_section=movements
    # Every existing secondary function remains reachable in one expandable area.
    w.dashboard_complete_toggle.toggled.disconnect()
    w.dashboard_complete_toggle.setText('Ver ingresos, saldos bancarios y detalles personales')
    root.addWidget(w.dashboard_complete_toggle,0,Qt.AlignmentFlag.AlignLeft)
    w.dashboard_secondary=QWidget();secondary=QVBoxLayout(w.dashboard_secondary)
    secondary.setContentsMargins(0,0,0,0);secondary.setSpacing(10)
    for card in (w.dashboard_personal,w.dashboard_receivables,w.dashboard_discount):card.show()
    secondary.addWidget(w.dashboard_indicator_notes)
    secondary.addWidget(w.dashboard_balance_scope);w.dashboard_balance_scope.show()
    secondary.addWidget(w.dashboard_personal_account)
    secondary.addWidget(w.dashboard_result_toggle,0,Qt.AlignmentFlag.AlignLeft)
    secondary.addWidget(w.dashboard_result_details)
    secondary.addWidget(w.dashboard_card_section);w.dashboard_card_section.show()
    secondary.addWidget(w.dashboard_bank_notes)
    secondary.addWidget(w.dashboard_overdue_people)
    secondary.addWidget(w.dashboard_summary_toggle,0,Qt.AlignmentFlag.AlignLeft)
    secondary.addWidget(w.dashboard_summary_details)
    w.dashboard_secondary.hide();root.addWidget(w.dashboard_secondary)
    w.dashboard_complete_toggle.toggled.connect(w.dashboard_secondary.setVisible)
    w.dashboard_privacy.toggled.disconnect(w.dashboard_expected.setVisible)
    w.dashboard_privacy.toggled.connect(lambda _:w.dashboard_expected.show())
    w.dashboard_complete_toggle.toggled.connect(w.dashboard_result_toggle.setVisible)
    w._home_summary_cards=(w.dashboard_personal,w.dashboard_receivables,w.dashboard_discount,w.dashboard_msi,w.dashboard_debt,w.dashboard_personal_account.month_frame)
    captions=('Antes de descuentos','Por cobrar a familiares','Descuentos personales','Cuotas MSI','Pendiente entre todos','Mi parte del mes')
    w._home_summary_subtitles=[]
    for card,title in zip(w._home_summary_cards,captions):
        first=card.layout().itemAt(0)
        caption=first.widget() if first.widget() else first.layout().itemAt(1).widget() if card is not w.dashboard_debt else first.layout().itemAt(0).widget()
        caption.setText(title);caption.setStyleSheet('font-size:14px; font-weight:600;')
        card.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Minimum)
        card.layout().setContentsMargins(13,11,13,11);card.layout().setSpacing(7)
        if card is w.dashboard_personal_account.month_frame:card.setObjectName('summaryCard')
        if card is w.dashboard_debt:
            card.setStyleSheet('QFrame#monthCommitments QLabel#summaryAmount {font-size:25px; font-weight:600; color:white;}')
        subtitle=QLabel();subtitle.setObjectName('secondaryText');subtitle.setWordWrap(True)
        card.layout().addWidget(subtitle);w._home_summary_subtitles.append(subtitle)
        card.show()
    # Restore the monthly card icon, keeping its existing amount and service.
    header=w.dashboard_debt.layout().itemAt(0).layout()
    header.insertWidget(0,icon_badge('calendar','#ffdfa9','#804728'))
    for card, kind, ink, bg in [(w.dashboard_receivables,'people','#a65334','#fbe7da'),
                                (w.dashboard_discount,'receipt','#926432','#f9eedb'),
                                (w.dashboard_personal,'people','#804728','#f3e6d8'),
                                (w.dashboard_msi,'card','#805b27','#efe7dc')]:
        row=card.layout().itemAt(0).layout()
        row.takeAt(0).widget().hide()
        row.insertWidget(0,icon_badge(kind,ink,bg))
    own_month=w.dashboard_personal_account.month_frame
    caption=own_month.layout().itemAt(0).widget();own_month.layout().removeWidget(caption)
    header=QHBoxLayout();icon=icon_badge('people','#804728','#f0d8c6')
    header.addWidget(icon);header.addWidget(caption,1);own_month.layout().insertLayout(0,header)
    w.dashboard_discount_month.hide()
    w.dashboard_receivables.setToolTip('Pendiente familiar del mes seleccionado para la tarjeta elegida. Excluye meses anteriores y futuros.')
    w.dashboard_personal.setToolTip('Mi parte pendiente del mes seleccionado después de abonos y antes de restar descuentos personales.')
    w.dashboard_personal_account.month_frame.setToolTip('Mi parte pendiente del mes seleccionado después de restar descuentos personales y abonos.')
    w.dashboard_family_scope_notice.setToolTip('La gráfica incluye las participaciones identificadas del mes, incluida Yo. La lista usa la conciliación por persona y avisa si falta distribuir importes. La fila Yo usa el pago personal neto; sus descuentos no se convierten en pagos familiares.')
    w.dashboard_distribution_toggle.setAccessibleName('Abrir gráfica de importes identificados por persona en el mes seleccionado')
    # Retain compatibility controls and their signals, without allocating visible space.
    old.setParent(content);old.hide();w._home_legacy_content=old
    style_home(w,content)
    w.dashboard_scroll.setWidget(content)
    root.addStretch(1)
    w._home_root=root
    w._organized_home=True


def reflow_home(w):
    width=w.dashboard_scroll.viewport().width()
    w._reflow_dashboard_header(width)
    grid=w.dashboard_tables_grid
    for widget in (w.dashboard_bank_payments,w.dashboard_person_section,w.dashboard_card_section,w._home_bank_column):grid.removeWidget(widget)
    grid.addWidget(w._home_bank_column,0,0)
    if width>=920:
        w._home_root.removeWidget(w._home_months_section)
        if w._home_bank_column.layout().indexOf(w._home_months_section)<0:
            w._home_bank_column.layout().addWidget(w._home_months_section)
        grid.addWidget(w.dashboard_person_section,0,1,Qt.AlignmentFlag.AlignTop)
    else:
        w._home_bank_column.layout().removeWidget(w._home_months_section)
        if w._home_root.indexOf(w._home_months_section)<0:w._home_root.insertWidget(w._home_root.indexOf(w._home_charts_section),w._home_months_section)
        grid.addWidget(w.dashboard_person_section,1,0)
    grid.setColumnStretch(0,1);grid.setColumnStretch(1,1 if width>=920 else 0)
    month_width=max(220,(width-32)//2 if width>=920 else width-24)
    month_columns=3 if month_width>=510 else 2 if month_width>=480 else 1
    month_units=6 if month_columns==3 else month_columns
    for column in range(6):
        w.dashboard_calendar_grid.setColumnStretch(column,1 if column<month_units else 0)
        w.dashboard_calendar_grid.setColumnMinimumWidth(column,0)
    for index,card in enumerate(w.dashboard_calendar_cards):
        w.dashboard_calendar_grid.removeWidget(card)
        row=index//month_columns;count=min(month_columns,len(w.dashboard_calendar_cards)-row*month_columns)
        span=month_units//count
        w.dashboard_calendar_grid.addWidget(card,row,(index%month_columns)*span,1,span)
        card.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Minimum)
        card.show()
        for label in card.findChildren(QLabel):
            label.setMinimumWidth(0);label.setWordWrap(True)
            label.ensurePolished()
            cell_width=max(100, month_width//month_columns - 40)
            label.setMinimumHeight(max(0,label.heightForWidth(cell_width)))
            policy=QSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Minimum);policy.setHeightForWidth(True);label.setSizePolicy(policy)
    columns=6 if width>=1500 else 3 if width>=730 else 2 if width>=380 else 1
    units=6 if columns==3 else columns
    for column in range(6):
        w.dashboard_indicator_grid.setColumnStretch(column,1 if column<units else 0)
        w.dashboard_indicator_grid.setColumnMinimumWidth(column,0)
    expanded = w.more_indicators.isChecked()
    w.more_indicators.setText('−  Ocultar desglose' if expanded else '+  Cuotas y descuentos')
    ordered = [w._home_summary_cards[i] for i in ((4,1,5,3,0,2) if expanded else (4,1,5))]
    for card in w._home_summary_cards:
        card.setVisible(card in ordered)
        w.dashboard_indicator_grid.removeWidget(card)
    for index,card in enumerate(ordered):
        row=index//columns;count=min(columns,len(ordered)-row*columns)
        span=units//count
        w.dashboard_indicator_grid.addWidget(card,row,(index%columns)*span,1,span)
        for label in card.findChildren(QLabel):
            pixmap=label.pixmap()
            if pixmap is not None and not pixmap.isNull():
                label.setFixedSize(30,30)
                label.setSizePolicy(QSizePolicy.Policy.Fixed,QSizePolicy.Policy.Fixed)
                continue
            label.ensurePolished()
            label.setMinimumHeight(max(0,label.heightForWidth(max(100, width//min(columns,len(ordered)) - 88))))
            policy=QSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Minimum);policy.setHeightForWidth(True);label.setSizePolicy(policy)
        card.show()
    for widget in (w.dashboard_bar_chart,w.dashboard_donut_chart):w.dashboard_charts_grid.removeWidget(widget)
    w.dashboard_charts_grid.addWidget(w.dashboard_bar_chart,0,0,Qt.AlignmentFlag.AlignTop)
    w.dashboard_charts_grid.addWidget(w.dashboard_donut_chart,0 if width>=920 else 1,1 if width>=920 else 0,Qt.AlignmentFlag.AlignTop)
    w.dashboard_calendar_total.setVisible(w.dashboard_calendar_toggle.isChecked())
    w.dashboard_donut_chart.show();w.dashboard_bar_chart.show();w.dashboard_expected.show()


def open_setup_step(w):
    if w.setup_step=='card':
        w._open_card_setup('new')
    elif w.setup_step=='dates':
        w._open_card_setup('dates')
    elif w.setup_step=='expense':
        w._show_page(w.PAGES.index('Pedidos'))
        w._open_manual_expense()
    else:
        w._show_page(w.PAGES.index(w.setup_step))


def refresh_setup(w):
    if not w.repository:
        return
    people = [p for p in w.repository.list_people() if p['active']]
    cards = [c for c in w.repository.list_card_summaries()
             if c['instrument_type'] in ('CREDIT_CARD','CREDIT_LINE')]
    has_orders = w.repository.database.connection.execute("SELECT 1 FROM order_record WHERE order_status='ACTIVE' LIMIT 1").fetchone()
    if not people:
        step, hint, action = 'Usuarios', 'Agrega tu nombre y marca «Soy yo». Luego podrás agregar a quienes comparten tus gastos.', 'Agregar mi nombre'
    elif not any(p['is_owner'] for p in people):
        step, hint, action = 'Configuración', 'Elige cuál de las personas eres tú para identificar tu parte.', 'Elegir mi nombre'
    elif not cards and not w.repository.list_all_instruments():
        step, hint, action = 'card', 'Registra el banco y el nombre de tu tarjeta para asociar tus compras.', 'Agregar tarjeta'
    elif len(cards)==1 and not cards[0]['closing_day'] and not has_orders:
        step, hint, action = 'dates', 'Indica las fechas de tu tarjeta para que cada compra aparezca en su mes.', 'Configurar fechas'
    elif not has_orders:
        step, hint, action = 'expense', 'Registra una compra y reparte el importe entre quienes participaron.', 'Registrar mi primer gasto'
    else:
        w.setup_frame.hide()
        return
    w.setup_step=step
    w.setup_hint.setText(hint)
    w.setup_action.setText(action)
    w.setup_frame.show()


def refresh_home_context(w):
    refresh_setup(w)
    period=w._forecast_date().strftime('%m/%Y')
    all_index=w.dashboard_card_picker.findData(None)
    if all_index>=0:w.dashboard_card_picker.setItemText(all_index,'Todas las tarjetas · suma')
    w.dashboard_card_picker.setMaximumWidth(300)
    w.dashboard_card_picker.setMinimumWidth(min(300,max(163,w.dashboard_card_picker.fontMetrics().horizontalAdvance(w.dashboard_card_picker.currentText())+42)))
    w.dashboard_card_picker.setAccessibleName('Alcance de Inicio: una tarjeta o la suma de todas')
    w.dashboard_card_picker.setToolTip('Una tarjeta filtra todos los indicadores. Todas las tarjetas: suma consolida sus saldos actuales; los importes mensuales corresponden al mes seleccionado.')
    month_amount=w.dashboard_debt.findChild(QLabel,'summaryAmount')
    incomplete=month_amount.text().startswith('Por revisar')
    if incomplete:month_amount.setText(format_money(w.dashboard_month_commitments))
    balance=getattr(w,'dashboard_month_balance',None)
    status='Tu parte y la familiar'
    if incomplete:
        status='Por revisar · faltan datos'
    elif balance and not balance.pending:
        status='Pagado' if balance.assigned else 'Sin cargos'
    subtitles=('Después de abonos','Incluido en el total',
               'Corte de '+period+'; ahorro, no ingreso','Ya incluidas en el total · '+period,
               status,
               'Con descuentos y abonos')
    for label,text in zip(w._home_summary_subtitles,subtitles):label.setText(text)
    if getattr(w,'_dashboard_discount_summary',{}).get('provisional_cents'):
        w._home_summary_subtitles[2].setText('Sin calendario: ahorro provisional por fecha de compra')
    if not w.dashboard_privacy.isChecked():
        w.dashboard_personal.findChild(QLabel,'summaryAmount').setText('\u2022\u2022\u2022\u2022')
        w.dashboard_personal_account.month.setText('\u2022\u2022\u2022\u2022')
    elif w.repository:
        from valenza.gui.personal_payment import personal_payment, payment_text
        payment=personal_payment(w.repository,w._forecast_date(),w.dashboard_card_picker.currentData())
        gross=None if payment['month_cents'] is None else payment['month_cents']+payment['period_discount_cents']
        w.dashboard_personal.findChild(QLabel,'summaryAmount').setText(payment_text(gross))
    w.dashboard_expected.show();w.dashboard_received.show();w.dashboard_net_pending.show()
    w.dashboard_received.setToolTip('Abonos familiares activos recibidos de todos los meses, para el alcance seleccionado. No es solo lo cobrado en el mes elegido.')

    unresolved=any(w.dashboard_people.item(row,1).text().startswith('Por') for row in range(w.dashboard_people.rowCount()))
    if unresolved:
        w.dashboard_family_scope_notice.setText('Hay importes sin fecha o sin distribuir. La gráfica muestra la parte identificada; Por revisar indica un total mensual incompleto.')
    else:
        w.dashboard_family_scope_notice.setText('Pendiente y abonos del mes seleccionado. Los atrasos se muestran por separado.')
    entries=getattr(w,'_people_calendar_entries',[])
    period=w._forecast_date().strftime('%Y-%m')
    previous=sum(e['remaining_cents'] for e in entries if e['period_date'] and e['period_date'][:7]<period)
    undated=sum(e['remaining_cents'] for e in entries if not e['period_date'])
    w.dashboard_timing_note.setText('MSI anteriores: '+format_money(previous)+' | Sin fecha: '+format_money(undated)+'. Los meses futuros quedan separados del pago actual. Importes según el calendario registrado.')
