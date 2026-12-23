# Valenza | Auditoría funcional y técnica

21 de diciembre de 2026 · Versión local de Windows · Primera revisión, sin cambios en la aplicación

## Dictamen

El mayor riesgo de uso está en los verbos **pagar, abonar y saldar**. Una persona puede haber pagado al banco con su propio dinero y seguir esperando lo que le deben. Valenza permite llevar esas dos cuentas por separado, pero los botones más destacados pueden cerrarlas juntas. Eso explica por qué puede ser difícil confiar en los pendientes después de usar la aplicación.

Antes de rediseñar la apariencia, separaría las operaciones y haría visible el periodo de cada una. Mantendría el historial, las aplicaciones por cuota y los controles de reversión. No encontré evidencia para recomendar borrar datos ni reconstruir todo desde cero.

### Cómo usar la versión actual con menos riesgo

| Lo que pasó en realidad | Ruta recomendada mientras se corrige | Qué comprobar |
|---|---|---|
| Compraste algo | Pedidos → Nuevo gasto o Importar PDF | Fecha de compra, tarjeta, importe original, descuento, cargo real, participantes y primer vencimiento si hay MSI. |
| El banco te informó cuánto pide | Inicio → elige mes de corte → Tarjetas → Capturar importe del banco | Registrar una referencia no registra un pago. El corte puede ser de noviembre y el vencimiento de diciembre. |
| Solo transferiste dinero al banco | Tarjetas → Pago real → Registrar pago a tarjeta | Verifica fecha, tarjeta e importe. En Asignar pagos / origen del dinero revisa el destino y cuánto aportó la familia. No vuelvas a registrar el pago si solo falta asignarlo. |
| Una persona te entregó dinero | Cobros → Cuenta por persona → elige persona, tarjeta y mes → Abono de esta persona | Revisa fecha, aplicación y sobrante en la vista previa. Evita el botón superior que dice «pagar banco y saldar a todos». |
| Quieres ver cuánto falta a una persona | Inicio → Cuentas familiares → Ver, o Cobros para el histórico | Distingue este corte, meses anteriores, futuros y saldo a favor. No sumes de nuevo el mes al total global. |
| Solo contaste billetes | Inicio → Revisar efectivo | El conteo por sí solo no acredita el pago al banco. |
| Quieres compartir el mes | Inicio → selecciona corte → Generar PDF | Verifica persona y periodo en el archivo antes de compartirlo. |

Si ya utilizaste una liquidación combinada, compara el historial de Tarjetas y los abonos de Cobros con los movimientos reales. Busca «Liquidación mensual» y revisa tanto la fecha de registro como el periodo indicado. No compenses una diferencia con otro pago a ciegas. Haz un respaldo desde Configuración antes de corregir registros.

## Hallazgos reproducidos

### 1. Muy alto · Un clic puede dar por recibido dinero de terceros

En una base ficticia con octubre seleccionado, hice coincidir el importe del banco y el cálculo de Valenza en $540. Pulsé **Ya pagué · saldar el mes**. Se guardaron un pago bancario por $540 y dos recibos por $600 en conjunto, de Ana y Luis. No apareció una pregunta previa. La información se mostró después de guardar. Los movimientos son registros locales. No se ejecutaron transferencias bancarias.

Repetí el flujo sin referencia del banco. Con una estimación completa el botón también registró el pago. En otra ejecución, con referencia de $1,260 y cálculo de $540, el botón seguía habilitado. El controlador sí rechaza esa diferencia al intentar guardar. El botón solo evalúa la cantidad de tarjetas agrupadas.

El comportamiento combinado es deliberado y tiene pruebas. El defecto es que un solo gesto certifica hechos independientes sin revisar quién pagó, qué importe o cuándo. Desde Cobros también se puede llamar a esa operación directamente.

**Cambio prioritario.** Ofrecer por separado «Registrar pago al banco» y «Registrar dinero recibido». Reservar «Liquidar banco y personas» para una revisión con casillas por persona, fechas editables, importe, origen y saldo posterior. Cancelar debe dejar todas las tablas intactas. Si el importe es estimado, identificarlo antes de confirmar.

Código en `gui/home_compact.py:68–76`, `gui/app.py:1359–1389`, `gui/person_receipts.py:218–236` y `persistence/repository.py:3822–3943`. Las rutas de código de este informe parten de `src/valenza/`.

### 2. Alto · «Saldar solo a esta persona» incluye el cargo bancario compartido

Probé el método de persistencia con una compra de $1,000, descuento de $100, Ana $300 y Luis $700. Al saldar a Ana se registró un pago de $900 al banco, Ana quedó en cero y Luis siguió debiendo $700. El cálculo toma el cargo pendiente completo de los pedidos donde participa Ana. El diálogo individual sí pide confirmación y muestra los dos importes.

Es válido si realmente se pagó el pedido completo al banco. Para registrar únicamente los $300 recibidos, el flujo adecuado es el abono de persona. Mostraría «Cobrar $300 a Ana» por defecto y una opción separada «También pagué $900 al banco por los pedidos compartidos», con las demás participaciones visibles.

Código en `gui/person_receipts.py:239–266` y `persistence/repository.py:3731–3819`.

### 3. Alto · Cambia el mes al ir a Cobros y se usa la fecha de hoy para liquidar

Con octubre de 2026 seleccionado, Tarjetas mostró octubre, Pedidos indicó octubre como referencia de sus importes mensuales y Cobros abrió diciembre de 2026. El control de Cobros nace con la fecha actual. Al liquidar octubre se guardó el 21 de diciembre, día de la prueba. Pagar hoy un corte anterior es posible. El problema aparece al capturar un pago histórico sin poder indicar su fecha en ese atajo.

Propagar tarjeta y corte cuando el usuario navegue desde un resumen. Si la pantalla conserva filtros propios, mostrar una opción «Usar octubre de Inicio». Mantener separadas fecha de pago, fecha de cobro y periodo de corte. En Pedidos, hacer explícito que «Todos los meses» filtra pedidos mientras las cuotas visibles siguen teniendo un mes de referencia.

Código en `gui/person_receipts.py:37,229–230,262–266`, `gui/app.py:1376–1379,4134–4136,5135–5137`.

### 4. Alto · Tras liquidar falta clasificar el origen del dinero

Antes del caso 1, el resumen tenía $500 de dinero familiar disponible. Después, el pendiente bancario bajó a cero y la disponibilidad se volvió indeterminada. El nuevo pago no llevaba una clasificación de origen. La función de resumen evita adivinar si se usó dinero familiar. Es una protección útil, pero la operación termina anunciando éxito sin guiar al usuario al paso pendiente.

Pedir el origen durante la revisión o terminar con «Pago registrado. Falta indicar cuánto salió del dinero familiar» y un acceso directo al pago creado. No sustituir un dato desconocido por cero.

Código en `gui/bank_payment_summary.py:47–55`, `persistence/bank_allocations.py:65–100` y `persistence/repository.py:3900–3943`.

### 5. Medio · La barra lateral puede indicar una pantalla equivocada

Al invocar desde Inicio el controlador de captura bancaria para la tarjeta de prueba, el contenido pasó a Tarjetas, índice 4, pero la selección lateral siguió en Inicio, índice 0. Volver a seleccionar 0 por código dejó el contenido en 4. La lista escucha cambios de fila y la función que cambia el contenido no sincroniza la selección. Si sucede, ir a otra sección y volver a Inicio recupera la navegación.

Centralizar la navegación y probar que título, selección, foco y contenido coincidan al entrar por menú, atajo, búsqueda y revisión de efectivo. Revisar qué atajos siguen expuestos en la vista compacta. La reproducción fue mediante el controlador, sin asumir que todos los botones históricos siguen visibles.

Código en `gui/app.py:243,1349–1357,6685,6784,6829–6837`.

## Recorrido de uso

Usé PySide6 con renderizado fuera de pantalla y una base cifrada sintética. Abrí las siete secciones a 1280 × 720 y 800 × 600. Las capturas enlazadas corresponden al primer escenario, con una diferencia bancaria intencional de $720. La prueba del clic usó otra base con importes coincidentes.

| Pantalla y evidencia | Qué dificulta la tarea | Ajuste propuesto |
|---|---|---|
| [Inicio](output/audit21/0-1280.png) | Destaca $540 de compromisos y muestra $1,260 por pagar en otra zona. Ambos pueden ser correctos. La diferencia se lee después del botón de liquidar. «Mostrar importes» convive con cifras familiares y bancarias visibles. | Poner primero «Banco pide $1,260 · Valenza calcula $540 · Revisar $720». Cambiar el texto de privacidad a «Mostrar mis importes» o dar opción de ocultar todo. |
| [Usuarios](output/audit21/1-800.png) | Crear y editar comparten campo y se puede marcar propietario, que también se administra en Configuración. | Identificar el modo «Nueva persona» o «Editando a Ana» y explicar en un solo lugar qué cambia al elegir propietario. |
| [Pedidos](output/audit21/2-1280.png) | Se mezclan gasto, pedido, cargo y cuota. En la primera tarjeta aparecen $540 de cargo, $180 de cuota, $200 de participación y $600 por cobrar. La opción de orden aparece recortada. | Agrupar en dos líneas «Banco» y «Persona». Separar este corte del total del pedido. Dar espacio al ordenamiento y mostrar filtros activos. |
| [Cobros](output/audit21/3-1280.png) | Arriba hay filtros globales y debajo otra persona, tarjeta y mes. Se puede ver «Todos», Ana y un PDF deshabilitado al mismo tiempo. En el ejemplo Ana debe cero ese mes, pero el botón principal permite actuar sobre todos. | Una sola selección de persona para el recibo y PDF. Dejar el histórico en su propia vista. Dar prioridad a «Registrar abono de Ana». |
| [Tarjetas](output/audit21/4-1280.png) | Aparecen $1,260 de banco, $540 calculados, $500 familiares disponibles y $760 de aportación propia. Más abajo hay $60 a favor del mes y $320 de pendiente personal histórico. | Explicar la operación $1,260 − $500 = $760. Aclarar que aportar hoy al banco y deber por compras propias responden a preguntas distintas. Mostrar el mes junto a la captura. |
| [Suscripciones](output/audit21/5-800.png) | Sin servicios hay dos botones de creación y una sección de edición deshabilitada. Se explica bien que una previsión no es un cargo. | Conservar esa explicación y una sola acción hasta que exista un servicio. |
| [Configuración](output/audit21/6-1280.png) | El respaldo y el diagnóstico son fáciles de ubicar. El diálogo de apertura agrupa fallos de acceso, contraseña y actualización. | Mantener la ubicación. Diferenciar los errores recuperables de archivo o migración sin mostrar detalles sensibles. |

En 1280 × 720 medí 987 píxeles de desplazamiento vertical adicional en Inicio, 798 en Cobros, 823 en Tarjetas y 363 en Pedidos. A 800 × 600 fueron 1,921, 1,175, 1,211 y 613. Los contenedores principales medidos no tenían desplazamiento horizontal. Hay demasiada distancia entre el resumen, la acción y los detalles que permiten validarla. Priorizaría una tarea visible por pantalla. El resto puede abrirse a petición.

### Otros riesgos identificados por lectura de código

* **PDF mixto.** En `ocr/order_import.py:395–421`, si el documento tiene texto nativo se reconstruyen sus páginas. El OCR solo entra si el texto conjunto queda vacío. Una página escaneada junto a otra con texto puede quedar sin interpretar. Probar una portada con texto y una segunda página escaneada con el total. Avisar qué páginas no se pudieron leer.
* **Bloqueo durante OCR.** `gui/app.py:3896` lee el archivo en la ruta del evento de interfaz y `ocr/local_extractors.py:40–57` espera a Tesseract sin tiempo máximo. Un documento lento puede dejar la ventana sin respuesta. Mover extracción a una tarea cancelable con progreso. Conservar la validación de repartos y aviso de duplicado de `gui/pdf_import.py:1282–1332`.
* **Capturas sin guardar.** `gui/app.py:7035–7045` protege el cierre en la base real si se inició la captura manual y hay comercio o descripción. Ese control no cubre por sí mismo importe, fechas, campos de banco o abonos a medio escribir. Probar cierre y navegación en cada formulario. La prueba visual usó modo de pruebas y por eso no valida este aviso de producción.
* **Inicio de sesión.** `gui/app.py:7107–7123` y `gui/unlock.py:137` reutilizan el mismo aviso ante ciertos errores de respaldo, migración y apertura. Si la copia falla por falta de espacio, volver a escribir la contraseña no resuelve el problema. Conservar la copia previa y ofrecer una vía de diagnóstico.
* **Lanzador.** En `pyproject.toml`, los comandos valenza y valenza-demo apuntan a la misma función. La demostración requiere además el argumento --demo. Usar valenza-demo solo conduce al flujo normal de apertura. Añadir un punto de entrada explícito y una prueba que garantice que la demo no pide la base habitual.

## Código obsoleto, rendimiento y mantenimiento

Inventarié 67 módulos Python en src, con 22,637 líneas en conjunto. La ventana principal ocupa 7,127 y el repositorio 4,439. Juntos concentran aproximadamente el 51 % del código. El tamaño importa aquí porque una acción mezcla selección de periodo, textos, consultas, navegación y escritura.

1. **Código aparentemente sin uso.** En el análisis de definiciones y referencias de src, `_parse_day` (1855), `_make_purchases_page` (3163) y `_build_obsolete_order_compatibility_page` (4439) solo aparecen en su definición en app.py. Revisar llamadas dinámicas, tests y herramientas antes de eliminarlos. El último contiene una segunda construcción del formulario antiguo.
2. **Código antiguo que sí se ejecuta.** Se construye `_make_legacy_purchases_page` al iniciar con repositorio y se agrega como octava página aunque el menú tiene siete. Se cargan catálogos y compras ocultas. Además, `_show_page` acepta índices del contenedor y `_refresh_visible_data` indexa la lista más corta. El índice 7 queda fuera de esa lista. Es un riesgo interno, sin una ruta normal de menú demostrada. Separar compatibilidad y crearla solo cuando sea necesaria. No borrar las tablas históricas.
3. **Trabajo repetido.** Con tres pedidos, tres personas y una tarjeta, el rastreo SQL registró 165 sentencias al ir a Pedidos, 405 a Cobros, 397 a Tarjetas y 927 al volver a Inicio. Emitir un cambio de tarjetas ejecutó 1,878 sentencias, solo 110 textos SQL distintos. El tiempo observado fue 1.53 s con rastreo y otras pruebas en marcha. No es una medida de rendimiento de la base real. En `gui/app.py:6834–6863` se refrescan las siete secciones ante cualquier cambio que no sea navegación. `gui/order_months.py` consulta cuotas por pedido. Refrescar solo la vista activa, invalidar el resto y reutilizar los datos de la misma actualización.
4. **Reglas repartidas.** La comprobación de importes de liquidación está duplicada en Inicio y Cobros. Los formularios conocen consultas y detalles de persistencia. Crear una sola operación de vista previa para tarjeta, periodo, cargos, personas, fechas y aportaciones. Volver a validar al guardar dentro de la transacción.
5. **Historial usado como estado operativo.** `persistence/bank_allocations.py:5–23,65–83` reconstruye aplicaciones y aportaciones leyendo eventos y JSON. Preservar esos eventos. Antes de cambiar el esquema, medir con historiales largos y evaluar una consulta agrupada o una proyección verificable. No limpiar registros de auditoría como si fueran caché.
6. **Orden del proyecto.** Al inicio había 401 directorios en la raíz, 389 con nombre iniciado por punto. Git mostraba 58 archivos modificados y 58 sin seguimiento, entre ellos módulos importados por la versión actual. Guardar solo los cambios de archivos conocidos podría dejar una copia incompleta. Inventariar primero bases, respaldos, evidencia y artefactos reproducibles. Consolidar validaciones futuras bajo output y probar una instalación limpia. No borré esas carpetas.

## Pruebas y diagnóstico de fallos

Pytest detectó **977 casos**. La ejecución general quedó esperando un diálogo modal en la prueba de geometría de captura bancaria. Una segunda ejecución con traza localizó la espera en `gui/app.py:1407,5722`. Detuve ambas ejecuciones bloqueadas. En un conjunto dirigido independiente de **88 casos, 85 pasaron y 3 fallaron**. No se puede extrapolar ese resultado al resto de la suite.

| Caso | Resultado y diagnóstico | Corrección que verificaría |
|---|---|---|
| `test_bank_manual_completion.py:47` | Guarda corte de octubre sin periodo explícito. En diciembre el sistema asume diciembre y lo rechaza. El fallo ocurre antes de probar la restauración. | Pasar octubre explícitamente y probar también el rechazo del periodo equivocado. En la prueba gráfica fijar el selector y hacer que un diálogo inesperado falle sin bloquear. |
| `test_collections_reconciliation.py:34` | El test esperaba que $100 futuros no fueran elegibles sin permiso. Reproduje $100 futuros al consultar octubre y $100 vencidos al calcular con la fecha actual. La validación de abonos usa la fecha actual aunque el recibo sea de octubre. | Definir si un abono retroactivo se valida al día de recepción o al día de captura. Usar la misma fecha explícita en vista previa y guardado. Es una decisión funcional pendiente. |
| `test_receipt_credit_destinations.py:46` | Esperaba $400 futuros en octubre de 2030 y obtuvo cero. Con corte el 20 y vencimiento el 10, las cuotas de octubre, noviembre y diciembre corresponden a cortes de septiembre, octubre y noviembre. Al anticipar la tercera quedan $400 anteriores y $400 corrientes en octubre. Al revertir, reaparecen $400 en noviembre. | Corregir el calendario esperado por la prueba y comprobar los tres cortes. En la reproducción no se perdió la cuota. |

Pasaron casos de reversión ante fallos de liquidación, bloqueo de doble aplicación del mismo pago, corrección de destinos, separación de saldo a favor, filtros de pedidos y devoluciones MSI. Mantendría esas protecciones. Las transacciones anidadas mediante puntos de guardado en `persistence/database.py:621–634` son especialmente importantes para las liquidaciones combinadas.

**Evidencia local.** [Resultados de las 88 pruebas](output/audit21/focus.log) · [Traza del bloqueo](output/audit21/verbose.log) · [Escenario de navegación](output/audit21/check.py) · [Clic de liquidación](output/audit21/click2.py) · [Compra compartida](output/audit21/shared2.py) · [Medición SQL](output/audit21/trace.py) · [Comprobación de fechas](output/audit21/dates.py). Son auxiliares de diagnóstico locales y dependen del código actual. Los enlaces requieren conservar la carpeta output/audit21 junto al informe.

## Orden de corrección y condiciones para darlo por resuelto

1. **Proteger los registros.** Separar pago bancario, cobro personal y liquidación conjunta. Verificar que pagar al banco deje intactas las cuentas familiares, cobrar a Ana deje intacto el banco y cancelar no escriba movimientos. Probar los tres casos en pedidos compartidos, con descuentos y MSI.
2. **Unificar fechas y navegación.** Seleccionar octubre y una tarjeta, recorrer Inicio, Pedidos, Cobros y Tarjetas, volver y generar PDF. Comprobar que coincidan corte y tarjeta o que cualquier cambio sea explícito. Permitir fechas reales distintas para pago y cobro.
3. **Recuperar la suite completa.** Fijar fechas, detectar modales inesperados y repetir los 977 casos sin interacción. Verificar por separado respaldo, restauración y migración sobre copias sintéticas.
4. **Simplificar las pantallas.** En Inicio responder primero cuánto pide el banco, cuánto se recibió y cuánto falta aportar. En Cobros destacar al pagador seleccionado. Validar con alguien que no conozca el programa y pedirle que registre un abono parcial sin ayuda.
5. **Reducir deuda técnica.** Medir con 10, 100 y 1,000 pedidos, separar cálculos de la interfaz, eliminar duplicados confirmados y verificar que una instalación limpia arranque con el mismo modelo de datos.

**Límites.** Revisión estructural del conjunto y lectura detallada de rutas seleccionadas. No fue una inspección línea por línea de todos los módulos ni una prueba con usuarios externos. No abrí la base personal ni comprobantes privados. No validé de extremo a extremo todos los tipos de PDF, OCR, restauraciones, suscripciones, resolución de conflictos o configuraciones de Windows. Las capturas se generaron mediante Qt fuera de pantalla. No se modificó el programa ni se aplicaron las recomendaciones.
