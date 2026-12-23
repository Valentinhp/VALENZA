> La prioridad posterior recupera los indicadores principales y las graficas sin desplegables. Ver HOME_INDICATOR_RECOVERY.md para el estado vigente. Este documento conserva la reorganizacion anterior como historial.

# Reorganizacion visual de Inicio

Se trabajo primero en `.home-reorganization`, copia aislada de src y tests. Antes de aplicar se generaron capturas de la version anterior y la propuesta a 680x600, 1366x768 y 1920x1080, incluidas vistas completas y detalles desplegados. La aplicacion recibio solo los tres archivos GUI validados: app.py, home_compact.py y home_layout.py.

## Organizacion

Encabezado con mes y tarjeta, Revisar efectivo y menu de accesos a Pedidos, Cobros y Tarjetas. Banco y familiares son los bloques principales. Las tarjetas conservan Programado este mes, Pagado y aplicado, Falta pagar y su desglose. Los datos desconocidos siguen siendo desconocidos.

Las mensualidades muestran el mes seleccionado y los dos siguientes. El calendario completo conserva anteriores, futuros y sin fecha; una nota separa anteriores y sin fecha del pago actual. La grafica de distribucion se abre junto a los familiares; no se duplica por defecto. Los movimientos muestran tres registros con acceso a todos los recientes, conservando la marca de anulacion.

Mi parte pendiente (todos los meses), saldo familiar total, descuentos del mes de compra, conciliacion, resultado previsto, grafica de evolucion y detalles tecnicos se conservan en la seccion secundaria expandible. Los descuentos no se convierten en pagos.

## Diferencia de alcance entre familiares y grafica

`people_month_breakdown` usa `collection_monthly_summaries`: grafica los importes con vencimiento identificado en el mes. Los pendientes sin fecha no se incorporan a ese mes.

La lista familiar usa `account_entries` y `collection_reconciliation`. Marca Por revisar cuando existen importes sin fecha o sin distribuir para la persona, aunque una parte de su mes si este identificada y aparezca en la grafica. El total identificado puede tener valor sin representar un total mensual completo.

Ademas, la grafica incluye Yo y sus participaciones registradas; la fila Yo usa `personal_payment`, con descuentos personales. Sus alcances no deben presentarse como importes identicos. Se anadio una explicacion visible y un tooltip; ninguna formula fue ajustada para hacer coincidir los valores.

## Validacion

19 pruebas pasaron en la copia aislada: navegacion, desplegables, tres movimientos, calendario completo, importes bancarios, alcance familiar, descuentos, devoluciones, pago personal y exportacion existente.

Se compararon nueve combinaciones (septiembre, octubre y noviembre de 2026; todas las tarjetas, principal y adicional) antes/despues. Los resultados completos de los servicios bancario, personal, familiar y grafica, y las celdas de la lista familiar, fueron identicos. La huella de todas las tablas tampoco cambio durante las revisiones de interfaz.

Desplazamiento vertical del escenario sintetico, con detalles cerrados:

| Ventana | Antes | Despues |
| --- | ---: | ---: |
| 680x600 | 2498 px | 1020 px |
| 1366x768 | 1283 px | 246 px |
| 1920x1080 | 868 px | 0 px |

Las medidas dependen de los registros mostrados. Las vistas pequenas mantienen desplazamiento vertical para conservar todos los controles, sin exceder el ancho de la ventana. El detalle tecnico solo ocupa espacio al desplegarlo.

## Evidencia y reproduccion

`artifacts/home-reorganization/comparativa.html` permite revisar los pares antes/despues, vistas completas y detalles abiertos. Los JSON de validacion incluyen las cifras y la huella de datos. Todas las capturas usan una base sintetica independiente; no se abrio la base real.

Desde la raiz: `.venv\Scripts\python.exe tools/review_home_reorganization.py . applied`.

Los archivos originales previos a aplicar se conservaron en `.home-reorganization/before-apply`.

La comprobacion posterior tambien paso las pruebas existentes de encabezado, nombres largos, filtros, vista compacta, restauracion de Inicio y totales mensuales. En la copia aislada pasaron otras 11 pruebas de navegacion, privacidad, resultado personal y exportacion. Se actualizaron las expectativas visuales de encabezado y vista compacta para reflejar los accesos agrupados y la seccion secundaria.
