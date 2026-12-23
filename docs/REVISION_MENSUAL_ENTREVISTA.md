# Revisión funcional según entrevista — 23 de octubre de 2026

Este documento conserva el diagnóstico inicial y la implementación posterior de la entrevista. Los hallazgos iniciales describen el estado de partida; las secciones de implementación registran los cambios posteriores. No se abrieron ni modificaron cuentas reales. Se conservaron las modificaciones previas del árbol de trabajo.

## Decisiones del usuario

- Conservar todos los módulos. Primero corregir funcionamiento; después mejorar el diseño.
- Inicio abre en el mes actual, con navegación por meses. Orden: tarjetas/pagos, familiares/cobros, descuentos.
- El mes representa el vencimiento del pago bancario. Solo sus cuotas y compras correspondientes forman el importe mensual.
- MSI futuros y pendientes anteriores separados; atrasos visibles por persona y mes.
- Mostrar todos los familiares. Primero sus compras con mensualidad, abonado y pendiente.
- Los descuentos pertenecen al propietario y se muestran completos en el mes de compra. El cargo real ya los incluye: no restarlos nuevamente al banco.
- Las compras personales conservan su importe sin descuento en cada renglón. Al final del desglose mostrar: **total de tus compras sin descuentos − total de tus descuentos = total real a pagar**. Cada descuento conserva el pedido de origen; no presentar cada compra ya reducida ni un resultado neto aislado por pedido como sustituto del desglose final. Los abonos/pagos se muestran después y por separado del cálculo compras menos descuentos.
- La vista mensual y el desglose completo deben indicar su alcance. En MSI, mostrar el descuento completo como beneficio en el mes de compra no autoriza restarlo completo de la cuota bancaria de ese mes ni juntar principal futuro con compras del periodo. El resumen final usa compras y descuentos del mismo alcance; el pago mensual conserva su calendario bancario neto.
- Comparar por tarjeta el pago para no generar intereses informado, el cálculo del periodo y la diferencia, con movimientos para revisarla.
- Registrar pagos bancarios y mostrar cuánto falta por pagar y cuánto falta aportar personalmente por tarjeta, evitando descontar dos veces dinero recibido o ya pagado.
- Abonos por compra o distribuidos entre varias. Proponer cubrir lo más antiguo, con revisión. Excedentes sin destino como saldo a favor; permitir elegir una mensualidad futura específica.
- Proponer primera cuota según corte/vencimiento de la tarjeta y permitir corregirla.
- Pedidos más recientes primero; conservar pagados visibles, identificados. Filtros por persona, tarjeta, mes de pago y pendiente/pagado.
- Pedidos muestran participantes, importes originales/descuento/cargo real, cuota actual y pendiente por cobrar.
- Diseño sencillo, pocos indicadores; detalles al abrirlos.

## Hallazgos en código

1. **Dos bases mensuales distintas.** `gui/home_month_summary.py` calcula Inicio como deuda actual menos cuotas futuras, anteriores y sin fecha. Las compras normales y otros cargos no se filtran ahí por vencimiento. `persistence/bank_periods.py:period_forecast` sí agrupa movimientos por vencimiento. `tests/test_home_month_total.py:test_home_original_residual_independent_of_cards_due_forecast` conserva explícitamente una compra normal en Inicio aun cuando Tarjetas indica cero para ese mes. Debe sustituirse la base residual de Inicio por una base mensual común.
2. **Selector con alcance parcial.** `gui/app.py` mantiene participaciones personales, cobros, deuda total y descuentos como actuales/acumulados al cambiar el mes. El propio texto del selector lo declara. La tabla bancaria principal de Inicio compara deuda total. Debe priorizarse el periodo elegido y relegarse la deuda total a detalle.
3. **Separación MSI existente y aprovechable.** Hay cuotas con fechas, importes en centavos, aplicaciones de pagos y separación actual/futuro/anterior/sin fecha. No hace falta rehacer todos los módulos. Hay que usar consistentemente esa base y revisar casos de dos planes en una tarjeta.
4. **Calendario familiar vinculado al neto bancario.** `finance/installment_projection.py:person_installment_amounts` distribuye las cuotas del banco en proporción a las participaciones. `repository.py:upcoming_obligations` lo usa para cobros. Si el descuento es exclusivo del propietario, la mensualidad familiar debe derivarse de la responsabilidad familiar acordada, con ajustes/devoluciones explícitos, no reducirse proporcionalmente por el descuento bancario. Debe conservarse visible cualquier diferencia entre responsabilidad y financiación.
5. **Descuento distribuido en otra vista.** `gui/personal_payment.py` reparte el descuento entre cuotas. La entrevista pide mostrar el beneficio completo en el mes de compra y conservar cada compra personal sin descontar. Añadir al pie del desglose el total de compras, menos el total de descuentos y el total real resultante, con origen de cada descuento consultable. Separar el indicador de beneficio de la distribución de pagos; no desplazar ni alterar el calendario bancario por cambiar la presentación del descuento. Los abonos no modifican el total de descuentos y se detallan después.
6. **Compras familiares anteriores mezcladas.** `gui/home_people_month.py` arrastra compras normales pendientes al importe de personas del mes. `repository.py:collection_monthly_summaries` trata todo pendiente no MSI como actual. Reemplazarlo por clasificación por periodo, con atrasos separados.
7. **Aplicaciones bancarias incompletas.** `period_forecast` resta aplicaciones identificadas a cuotas MSI; las compras normales tienen aplicado cero. Pagos sin asignar reducen deuda total, pero dejan el mensual incompleto. Ampliar asignación a cargos normales/periodos y mostrar una propuesta revisable; no inferir silenciosamente que un pago cubre el mes seleccionado.
8. **Comparación oficial insuficiente.** `gui/bank_reconciliation.py:monthly_comparison_text` declara que NO_INTEREST no genera diferencia contra el mensual interno. Se necesita definir misma tarjeta, periodo, fecha/base y movimientos incluidos antes de ofrecer una diferencia útil. La consulta guardada no debe confundirse con un saldo actualizado después de pagar.
9. **Abonos sin selección de cuota familiar.** Los abonos se aplican a participaciones; `upcoming_obligations` consume lo abonado desde la primera cuota. Incluir futuros en el abono global no equivale a elegir una cuota futura específica. Añadir destino de cuota conservando trazabilidad.
10. **Saldo a favor parcialmente soportado.** Existen ingresos y aplicaciones separadas, pero `record_global_receipt` exige distribuir todo el importe. Revisar el flujo completo para permitir sobrante sin asignar y aplicarlo después. No equiparar automáticamente este sobrante a créditos por descuentos o devoluciones.
11. **Pedidos parcialmente adecuados.** `list_orders` ordena por fecha descendente; la tabla ya muestra original, cargo real y descuento. El filtro actual es activo/anulado/todos y el estado mostrado es activo/anulado, no cobrado/pendiente. Faltan filtros acordados, mensualidad y resumen de participantes/abonos.
12. **Fecha inicial MSI manual.** El formulario exige primer vencimiento y valida conflictos de calendario, pero no ofrece la propuesta automática elegida. Reutilizar reglas de corte/vencimiento y conservar corrección explícita.

## Orden recomendado de implementación

1. Unificar cálculo mensual bancario y clasificación de cobros. Cubrir dos MSI de distintos inicios, compra normal fuera del periodo, atrasos, pagos parciales y descuentos exclusivos del propietario. Integrar la presentación de compras personales sin descuento y la resta consolidada al final del desglose, conservando separados beneficio por fecha de compra y pago por vencimiento.
2. Completar aplicaciones bancarias por periodo/cargo y abonos familiares por cuota, con saldo a favor sin destino. Mantener separados ingreso familiar, dinero utilizado para pagar al banco y aportación propia; definir su trazabilidad para no contar efectivo dos veces.
3. Reorganizar Inicio con esa base, comparación del pago para no generar intereses y diferencia revisable. Mostrar sin fecha/sin asignar como pendiente de revisar, nunca como cero confirmado.
4. Ajustar cuentas por persona, filtros y estados de Pedidos; proponer fechas MSI.
5. Revisar presentación visual con capturas y referencias del aspecto anterior, conservando todos los módulos.

## Criterios de aceptación

- Un plan de $1,200 a tres meses aporta $400 al mes correspondiente. Otro de $600 a tres meses que inicia el mes siguiente no cambia el pago del primero; al coincidir, aportan $600, no $1,800.
- Una compra normal con vencimiento en noviembre no aumenta octubre.
- Un atraso de octubre sigue visible como octubre al revisar noviembre y no modifica la cuota nueva.
- Un descuento propio no reduce la deuda familiar acordada ni se resta dos veces al cargo bancario.
- Dos compras personales de $600 y $400 siguen mostrando $600 y $400. Con descuentos propios de $120 y $80, el pie del desglose completo muestra compras $1,000, descuentos −$200 y total real $800. No sustituir los renglones por $480 y $320. Cualquier abono se muestra aparte; no altera el total original de compras ni el descuento obtenido.
- El resumen de descuentos respeta el alcance indicado (mes de compra o desglose completo); una compra MSI futura no aumenta el pago mensual por mostrar su importe completo en el detalle. El descuento ya incluido en cuotas bancarias no se resta nuevamente.
- Un pago aplicado reduce solo el destino identificado; un pago sin destino se señala para revisar.
- Un anticipo puede aplicarse a una cuota futura elegida sin marcar como pagado al banco. Un excedente sin elección queda a favor.
- Inicio y Tarjetas coinciden para la misma tarjeta, periodo y base. Total futuro separado.
- La comparación oficial identifica tipo de importe, fecha y periodo; no vuelve a restar pagos ya reflejados en la referencia.

## Verificación ejecutada

### Primera implementación

- Inicio y el selector de tarjeta usan ahora `period_forecast`, igual que Tarjetas: vencimientos del mes y aplicaciones identificadas, con anteriores/futuros separados. Los casos incompletos se indican como «Por revisar».
- El detalle personal mantiene cada compra sin descontar y muestra al final compras, descuentos, total real, abonos y pendiente, con origen de descuentos consultable.
- El indicador de descuentos en Inicio usa el mes de compra y muestra completo el descuento de pedidos activos, incluidos MSI.
- Verificación de esta etapa: 34 pruebas aprobadas en `test_monthly_interview`, `test_personal_payment`, `test_monthly_card_forecast`, `test_home_month_total` y `test_bank_period_experience`. `git diff --check` sin errores. Pruebas ejecutadas con bases sintéticas; sin cambios a cuentas reales.
- Pendiente: responsabilidad y calendario familiar independiente del neto bancario; selección de cuota familiar futura y sobrante sin destino; aplicaciones bancarias a compras normales/periodos; comparación oficial y aportación propia; reorganización completa de Inicio; filtros/estados de Pedidos; propuesta inicial de fechas MSI; diseño y revisión visual. Las pruebas antiguas que exigían conservar la fórmula residual de Inicio deben migrarse a la nueva regla por vencimiento. No se declara completa la implementación del plan.

### Segunda implementación: cuentas familiares

- Las cuotas familiares se calculan con la participación acordada, sin reducirla proporcionalmente por descuentos bancarios del propietario. Los abonos existentes se consumen una sola vez en la proyección y no se reescriben sus registros.
- Compras normales se clasifican por vencimiento bancario (o fecha de origen para efectivo), separando futuros, anteriores y sin fecha.
- El desplegable de compras por persona muestra le toca/abonado/falta del mes, atrasos por mes y futuros separados, manteniendo también los totales completos identificados.
- La gráfica mensual deja de arrastrar compras normales anteriores al importe del mes.
- Pruebas de esta etapa: 29 aprobadas en cuentas familiares, entrevista mensual, calendario MSI, acordeón por persona y conciliación de cobros. La batería incluye tamaños pequeños y verifica que la consulta no escribe en las tablas financieras. No se declara terminada la selección de anticipos por cuota ni la gestión nueva de sobrantes.

### Tercera implementación: anticipos y dinero sin aplicar

- El abono global permite conservar sobrante sin aplicar, incluso si la persona no tiene deuda elegible. La vista previa indica cuánto quedará a favor; las cuotas futuras no se cubren automáticamente.
- «Usar saldo a favor» permite elegir el ingreso existente, la compra y el importe. Revalida el saldo al confirmar y no crea otro ingreso ni pago bancario. Una segunda aplicación al mismo pedido se suma al registro existente.
- «Abonar a una mensualidad futura» muestra cuotas con fecha y pendiente, permite elegir una y valida su importe al guardar. La proyección descuenta ese destino específico y conserva FIFO para abonos anteriores sin destino. La anulación del ingreso revierte también su efecto en la cuota elegida.
- Destinos explícitos conservados en la auditoría del abono global, sin migración de esquema; movimientos existentes conservados. La interfaz de aplicación de saldo a favor elige compra (distribución ordinaria de sus cuotas); todavía no permite seleccionar una cuota específica al reutilizar ese saldo.
- Pruebas: 4 casos nuevos aprobados, incluidos los diálogos, sobrante total/parcial, uso posterior sin duplicar ingresos, destino futuro sin pagar cuotas anteriores, reintentos y anulación. También pasaron 26 casos de cuentas familiares, conciliación, calendario MSI y desglose personal. Sin uso de cuentas reales.

### Integración del plan completo

- Resumen compartido `BankMonthView` en Inicio y Tarjetas, con importe bancario, pendiente calculado, diferencia, pagado, faltante y dinero propio necesario. Acceso directo a captura del importe oficial y revisión de movimientos.
- Aplicaciones a compras normales, MSI y otros cargos en `bank_allocations`; correcciones auditadas sin borrar el pago. Asignar un pago ya existente al guardar una consulta no vuelve a restarlo de la referencia bancaria. Consultas anteriores sin fotografía individual de pagos conservan su referencia y solicitan actualizarla antes de calcular el faltante.
- El origen familiar de los pagos se identifica explícitamente, se resta del efectivo familiar asignado a la cuenta y no se cuenta dos veces. Un origen desconocido se presenta como pendiente de revisión.
- Saldo a favor reutilizable tanto en compras como en cuotas específicas. La aplicación y su auditoría forman una transacción atómica con savepoints. Los abonos anteriores sin destino específico mantienen su distribución ordinaria.
- Precio bruto de las participaciones conservado en sus compras y cuotas, incluido el propietario; su costo neto se muestra en el resumen final separado. El estado pagado de un pedido personal considera ese costo real, sin alterar su precio original ni convertir el descuento en un ingreso.
- Inicio abre en el mes actual, tiene flechas, prioriza tarjetas y cuentas familiares y conserva saldos globales y gráficas detrás de una opción explícita. Atrasos visibles por persona y mes; importes sin fecha señalados para revisión.
- Pedidos ofrece filtros por persona, tarjeta, mes de pago y estado, con resúmenes adaptables y tabla completa opcional. Se conservan los pagados y los registros anulados consultables por filtro.
- Captura e importación proponen el primer vencimiento MSI según el calendario; conservan cualquier fecha manual y permiten recalcular expresamente.
- PDF conserva compras brutas, resumen final de descuentos, cuotas acordadas, abonos y anticipos específicos. La versión familiar omite descuentos y resultados privados del propietario. Se revisan páginas renderizadas además de extracción de texto.
- Se mantiene el sistema Warm Finance, logotipo y todos los módulos. Se ajusta efectivo a la pantalla disponible y la revisión de importaciones a ventanas pequeñas.

Guía actual de uso: [GUIA_MENSUAL.md](GUIA_MENSUAL.md). Los resultados históricos que figuran debajo describen sus respectivas etapas; el cierre de validación está al final.

### Resultado histórico del diagnóstico inicial

Antes de integrar el resumen compartido, las pruebas dirigidas de `test_home_month_total.py`, `test_monthly_card_forecast.py`, `test_installment_projection.py`, `test_bank_payment_summary.py` y `test_collections_reconciliation.py` dieron **39 aprobadas y 1 fallida**. El primer intento quedó limitado por permisos sobre temporales; se repitió fuera del entorno restringido con autorización.

El fallo inicial fue la ausencia de `MainWindow.dashboard_bank_payments`. La integración posterior lo conecta a Inicio y Tarjetas; aquella ronda inicial no incluía la suite completa ni revisión visual.

### Evidencia de aceptación del resultado integrado

| Necesidad | Verificación |
|---|---|
| MSI por mes, anteriores y futuros separados | `test_monthly_interview`, `test_family_month_account`, `test_monthly_card_forecast` |
| Comparación bancaria y pagos sin doble descuento | `test_bank_month_workflow`, `test_bank_payment_summary` |
| Compras brutas menos descuentos al final | `test_personal_payment`, `test_personal_result_presentation`, PDF personal renderizado |
| Abonos y saldo a favor sin anticipar MSI automáticamente | `test_individual_surplus`, `test_receipt_credit_destinations`, `test_global_receipts` |
| Recibido distinto de aplicado y pago bancario | Casos de sobrante total/parcial, cuenta familiar y PDF de saldo a favor |
| Pedidos pagados, filtros y fecha MSI editable | `test_orders_interview`, `test_manual_concepts`, `test_pdf_import_preview` |
| Presentación y módulos conservados | Capturas sintéticas de Inicio, Pedidos, Tarjetas y desglose familiar en dos tamaños; pruebas GUI |

Las capturas reproducibles se generan con `tools/preview_interview.py`. Los ejemplos PDF revisados tienen cinco páginas personales y tres familiares. El ejemplo familiar muestra $600 recibidos, $500 aplicados y $100 a favor, conservando $700 de deuda pendiente. Ninguna de estas comprobaciones utiliza la base real.

### Cierre de validación

- Primera pasada completa de integración: **900 casos, 897 aprobados, 2 fallidos y 1 omitido**, en `output/interview-complete-validation.xml`. Los dos fallos exigían que la tabla completa de Pedidos estuviera siempre abierta; la vista actual presenta primero resúmenes y conserva la tabla opcional.
- Tras corregir esas expectativas y completar los últimos ajustes de abonos individuales, pasaron **los 18 casos** de `test_individual_surplus.py` y `test_manual_concepts.py`. Incluyen los dos casos anteriores, sobrante parcial/total, cancelación, corrección de importes, conservación del borrador global, recibido/aplicado/favor y generación del PDF.
- Una repetición completa adicional se detuvo deliberadamente al **39%, sin fallos registrados**, para evitar prolongar la entrega. No constituye una pasada completa aprobada de la última revisión; el cierre se apoya en la pasada anterior y las comprobaciones posteriores de los cambios afectados.
- La única omisión de la pasada completa requiere un PDF privado suministrado expresamente con `VALENZA_RECEIPT_TEST_PDF`; no se abrió ningún documento privado. La importación también tiene casos sintéticos.
- `compileall` y `git diff --check` completados sin errores. Capturas finales de cuatro pantallas en dos tamaños y las ocho páginas de los ejemplos PDF revisadas visualmente.
- No se abrió ni modificó la base real. El lanzador `Abrir-Valenza.cmd` carga directamente el código actualizado; cerrar la aplicación anterior y abrirla con ese archivo permite usar los cambios. No se generó un ejecutable nuevo.
