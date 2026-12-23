# Mes de corte — 29 de octubre de 2026

Por indicación del usuario, el calendario mensual se agrupa por la fecha de corte.
Este criterio sustituye la agrupación por vencimiento descrita en
PREVISION_MENSUAL_POR_VENCIMIENTO.md y GUIA_MENSUAL.md.

Una compra del 26 de octubre, con corte el 23 de noviembre y límite el 3 de
diciembre, aparece en noviembre. Su límite sigue siendo el 3 de diciembre.

Las compras normales se asignan al primer corte que incluye su fecha de compra.
Las cuotas MSI conservan sus fechas límite guardadas y se relacionan con su corte
usando el calendario asociado al plan; si no existe, se consulta el calendario de
la compra. Sin calendario, se conserva la fecha explícita MSI como periodo por
confirmar; una compra normal sin calendario queda sin periodo.

Inicio, Tarjetas, filtros de Pedidos, cuentas familiares y desglose personal
usan el mismo criterio. El detalle bancario muestra corte y límite por separado.
Los pagos aplicados siguen a su cargo o cuota, aunque se hayan realizado en otro
mes. Seleccionar un corte anterior no certifica que su pago ya esté vencido.

Las consultas bancarias anteriores conservan su fotografía original. Solo se
utilizan como referencia del corte cuando registran una fecha de corte explícita
o fueron guardadas con la nueva base mensual. No se traslada automáticamente una
consulta antigua sin corte desde su antiguo mes de vencimiento.

El cambio es una proyección de lectura: no migra la base ni modifica compras,
cuotas, vencimientos, pagos, participaciones o importes. El ahorro completo por
descuentos se reconoce una sola vez en el corte de la compra, también en MSI.
No se reparte entre las cuotas ni vuelve a descontarse del saldo bancario.
Sin calendario, el ahorro ya obtenido se conserva provisionalmente en el mes de
compra y se indica esa base en Inicio. Los medios sin corte usan la fecha de compra.

Pruebas: test_cut_month_workflow.py reproduce el ejemplo, límites del corte,
cambio de año, normales y MSI, coincidencia entre pantallas, aplicaciones de pagos,
referencias anteriores y conservación de los registros financieros.
