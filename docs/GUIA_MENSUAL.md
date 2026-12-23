# Cómo revisar el mes en Valenza

**Para saldar todo de una vez**, ve a Inicio, elige el mes de corte y busca la tarjeta. Pulsa **Marcar todo como pagado** cuando también quieras dar por saldadas las cuentas de todas las personas de ese corte. Se guarda con la fecha de hoy. Valenza lleva el registro local y no envía dinero al banco.

Cuando veas **Pagado**, terminaste. El botón de Cobros hace lo mismo y se desactiva para esa tarjeta y mes. No repitas el pago en Tarjetas. Si la tarjeta ya está cubierta y quedan cuentas personales, **Saldar cuentas pendientes** solo afecta esas cuentas.

## Cobrar y anotar por persona

En **Cobros**, elige tarjeta y mes de corte. Cada fila muestra lo que falta de ese mes. El pendiente anterior aparece por separado, incluso si el mes seleccionado ya figura como pagado.

* **Marcar pagado** registra el saldo completo de esa persona para el corte elegido, con fecha de hoy. Los demás participantes, el banco y las otras mensualidades conservan sus saldos. Si después cierras el mes completo, Valenza toma solo lo pendiente.
* **Añadir nota** guarda un recordatorio privado por persona, tarjeta y corte. Por ejemplo, «Faltan $400 del escritorio. Me los da el viernes». Escribir un importe en la nota no cambia la deuda. Para quitarla, abre **Editar nota**, vacía el campo y acepta. Las versiones anteriores quedan en el registro local cifrado. Las notas no se incluyen en los PDF familiares.
* **Ver detalle** abre la cuenta individual. Arriba ves cuánto falta en el corte, las compras y tu nota. Al final se muestran por separado los pendientes de otros meses y el total de todas las tarjetas.

Si recibiste todo, pulsa **Marcar pagado**. Si recibiste una parte, escribe el importe en **Abono parcial**. Por ejemplo, si te deben $400 y escribes $150, verás que quedarían $250. Usa **Fecha y referencia** si el dinero llegó otro día. Pulsa **Revisar abono**, comprueba el reparto entre compras y elige **Guardar abono**. El importe escrito se conserva como borrador durante la sesión al cambiar de persona, tarjeta o mes.

Desde el detalle también puedes editar la nota, adelantar una cuota o aplicar saldo a favor cuando esté disponible. **Historial y correcciones** muestra los abonos de esa persona de todos los meses y tarjetas. Pulsa **Volver a la lista** para consultar al resto.

## 1. Mira la tarjeta y su mes de corte

El mes seleccionado corresponde al corte, aunque la fecha límite sea del mes
siguiente. Compra del 26 de octubre, corte del 23 de noviembre y límite del
3 de diciembre: se muestra en noviembre. Se conservan ambos datos de fecha.
Consulta el criterio completo en [CORTE_MENSUAL.md](CORTE_MENSUAL.md).

Inicio abre en el mes actual. Usa las flechas para consultar otro. Si una compra tiene tres cuotas de $400, solo aparece $400 en cada mes correspondiente. Una segunda compra que empieza el mes siguiente no aumenta el mes actual.

Por cuenta bancaria aparecen el pago para no generar intereses informado por ti, el pendiente que calcula Valenza, la diferencia, lo pagado y aplicado al mes, y lo que falta. Las tarjetas declaradas de una misma línea se cuentan una sola vez.

**Capturar importe del banco** abre la tarjeta y el formulario correspondiente. Guarda el importe con el periodo correcto. **Revisar diferencia** permite consultar compras, cuotas, pagos, futuros, anteriores y movimientos sin fecha.

## 2. Casos especiales de pago manual

Para un pago parcial o con otra fecha, usa **Tarjetas → Historial y pagos manuales → Agregar pago manual** solo si falta ese movimiento. Después abre **Asignar pagos / origen del dinero** desde el resumen mensual. Elige el pago existente, su compra o mensualidad de destino y el importe. Esto no crea otro pago. Puedes cubrir varios cargos con el mismo pago mientras quede dinero disponible.

Si te equivocaste de destino, **Quitar asignaciones de este pago** conserva el pago y revierte sus aplicaciones con historial; después puedes repartirlo nuevamente. Anular un pago real es una operación diferente.

En **De todo este pago, dinero recibido de familiares**, registra cuánto dinero familiar utilizaste. Introduce cero si lo pagaste completamente con dinero propio. Sin ese dato, Valenza no supone que el dinero familiar siga disponible. Los saldos a favor sin compra asignada se conservan en Cobros, sin atribuirlos arbitrariamente a una tarjeta.

Una consulta bancaria es una referencia fechada. Asignar un pago que ya estaba registrado al guardar esa consulta no vuelve a restarlo de su importe. Un pago nuevo aplicado a ese mes sí reduce la referencia ajustada. Si faltan datos, aparece **Por revisar**.

En **Cobros**, selecciona persona, tarjeta y mes y usa **Saldar solo a esta persona · tarjeta y mes** para aplicar su abono y registrar el pago bancario de los pedidos identificados que le corresponden en ese periodo. No salda a las demás personas ni otros pedidos de la tarjeta. Para limitarlo aún más, abre un pedido en **Pedidos** y usa **Saldar este pedido · persona y mes**.

## 3. Consulta la cuenta familiar

Todos los familiares siguen visibles, incluso sin deuda del mes. El desglose muestra primero sus compras: lo que toca en el mes, lo abonado y lo que falta. Los atrasos aparecen separados por mes, y las cuotas futuras aparte. La consulta utiliza pagos guardados actualmente; no reconstruye cuánto se debía en una fecha pasada.

Tus descuentos no reducen sus cuotas. Una compra familiar acordada en $1,200 a tres meses conserva tres cuotas de $400 aunque el cargo al banco haya sido menor.

## 4. Registra lo que te entregan

En Cobros puedes registrar un abono a una compra o repartir un abono global. La propuesta cubre lo más antiguo y se revisa antes de guardar. El sobrante queda a favor, sin pagar automáticamente compras futuras. La vista previa indica cuánto se aplica y cuánto queda disponible.

La misma revisión se abre si un abono individual supera lo exigible de una compra MSI. Al corregir el importe de un abono individual, el exceso también queda a favor; cambiar solamente la fecha o referencia conserva el reparto. El desglose por persona muestra ese saldo separado y distingue el dinero recibido de lo aplicado a compras.

El PDF generado desde Inicio solo incluye compras y cuotas cuyo **mes de corte** corresponde al seleccionado. Se usa el calendario propio de cada tarjeta, aunque la compra se haya hecho el mes anterior o la fecha límite caiga después. En MSI se muestra únicamente la cuota de ese periodo; los meses anteriores, futuros y los pagos históricos no se mezclan en el desglose mensual.

**Abonar a una mensualidad futura** permite elegir una cuota concreta. **Usar saldo a favor** permite elegir el dinero ya recibido y una compra o cuota específica. Usar ese saldo no crea otro ingreso. Los cobros familiares nunca equivalen a pagos automáticos al banco.

## 5. Revisa tus descuentos al final

Cada compra personal conserva su precio sin descuento. El desglose completo de la tarjeta termina así:

| Concepto | Ejemplo ficticio |
|---|---:|
| Total de compras sin descuentos | $1,000 |
| Menos: total de descuentos | −$200 |
| Total real a pagar | $800 |
| Abonos personales registrados | −$100 |
| Pendiente después de abonos | $700 |

Cada descuento conserva el pedido de origen. El indicador del mes reconoce el ahorro completo una sola vez en el corte de la compra, también en MSI; el calendario bancario conserva las cuotas netas, sin restarlo dos veces. Sin calendario, se conserva provisionalmente el mes de compra. El desglose completo y el indicador mensual tienen alcances distintos, indicados en pantalla.

## 6. Encuentra un pedido

Pedidos muestra los más recientes primero, con filtros por persona, tarjeta, mes de corte y estado. Cada resumen conserva original, descuento, cargo bancario, participantes, cuota del mes y pendiente por cobrar. **Ver tabla completa** mantiene disponible la vista de columnas. Los pagados no desaparecen.

Al registrar MSI, Valenza propone el primer vencimiento con el corte de la tarjeta. Puedes corregirlo; una fecha manual no se reemplaza al cambiar otros datos. **Usar fecha sugerida por la tarjeta** vuelve a calcularla explícitamente.

Usuarios, Suscripciones, Revisar efectivo, Reportes y Configuración se conservan. El conteo de efectivo sigue siendo independiente de cobros y pagos bancarios.
