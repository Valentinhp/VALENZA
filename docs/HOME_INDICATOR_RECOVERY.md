# Inicio: recuperacion de indicadores originales

## Fuentes historicas revisadas

Se inspecciono `git show HEAD:src/valenza/gui/app.py` (HEAD ec9ed05), la copia previa de `app.py` en `.home-reorganization/before-apply`, y las capturas historicas de `artifacts/home-reorganization/before-*`. No se ejecuto ni restauro codigo financiero antiguo.

| Indicador existente | Situacion previa a esta recuperacion | Resultado |
| --- | --- | --- |
| Mi parte pendiente | Movido a una seccion secundaria colapsada | Tarjeta principal; saldo neto actual |
| Cobros familiares pendientes | Movido a una seccion secundaria colapsada | Tarjeta principal; pendiente total, no mensual |
| Descuentos personales | Movido a una seccion secundaria colapsada | Tarjeta principal; descuentos completos solo en el mes de compra |
| Deuda bancaria total | Definido en Git; ya oculto en la copia local anterior a la reorganizacion | Recuperado por la prioridad explicita actual; incluye MSI futuros |
| Compromisos mensuales | Tarjeta definida en Git; oculta localmente, aunque el bloque bancario seguia visible | Recuperada; mismo pendiente mensual identificado actual |
| Mi parte de las cuotas del mes | Existia en PersonalPaymentView, oculto con su seccion | La misma tarjeta y su QLabel original pasan a la cuadricula principal |
| Resultado personal previsto | En seccion secundaria | Visible bajo las tarjetas, antes de abonos personales |
| Abonos familiares recibidos | En detalles secundarios | Visible; abonos activos acumulados del alcance elegido |
| Comparacion de mi pendiente neto | En detalles secundarios | Visible bajo las tarjetas |
| Saldo a favor / participaciones por revisar | Condicionales, en detalles secundarios | Visibles si existe importe, conservando la condicion original |
| Compromisos por mes (barras) | En seccion secundaria colapsada | Grafica siempre expuesta |
| Distribucion mensual por persona | Detras de un boton | Grafica siempre expuesta; el boton solo desplaza hasta ella |
| Calendario de mensualidades y sus totales | Resumen de tres periodos y calendario completo | Conservados, con texto adaptable; anteriores, futuros y sin fecha separados |

El pendiente personal total de PersonalPaymentView coincide con el indicador principal de Mi parte pendiente y mantiene tambien su acceso al desglose y exportacion. No se creo otra formula ni otro saldo.

## Presentacion

Se recuperaron las tarjetas Warm Finance con los iconos existentes. La cuadricula usa seis columnas en ventanas grandes, tres en medianas y dos en pequenas. Las tarjetas no desaparecen al cerrar detalles, cambiar tarjeta o cambiar mes. Los saldos se identifican como actuales/todos los meses y las cifras mensuales incluyen el periodo. El selector indica explicitamente Todas las tarjetas: suma y ajusta su ancho.

Los valores personales siguen protegidos por Mostrar/Ocultar importes; la tarjeta permanece en su sitio y se enmascara su importe. Los datos desconocidos siguen siendo desconocidos. Si Compromisos mensuales muestra solo una parte identificada, se advierte que faltan datos en el subtitulo, conservando el mismo importe.

La altura del contenido usa el ancho real del texto para impedir recortes y evitar espacio sobrante al cerrar detalles. Las ultimas tarjetas de cada fila aprovechan el ancho disponible.

## Proteccion financiera

El unico archivo de aplicacion modificado es `src/valenza/gui/home_layout.py`: composicion, etiquetas, geometria y privacidad de presentacion. Se conservaron las fuentes actuales `personal_payment`, `dashboard_scope`, `bank_payment_summary`, compromisos mensuales y descuentos por fecha de compra. No se cambiaron bases reales, persistencia, migraciones, formulas, MSI, calendarios financieros, abonos, pagos ni exportaciones.

Se verificaron por comparacion binaria los archivos protegidos enumerados en `artifacts/home-indicator-recovery/protected-sources.json`.

## Validacion

Primero se trabajo y valido en `.home-indicator-recovery`, copia aislada de src/tests. Las capturas comparan el Inicio historico local, el Inicio reorganizado y los indicadores recuperados a 680x600, 1366x768 y 1920x1080.

En nueve combinaciones de mes/tarjeta, los resultados completos de los servicios bancario, personal, familiar y grafica y las celdas familiares coinciden antes/despues. La huella de todas las tablas de la base sintetica tambien coincide: la interfaz no escribio datos.

Las pruebas comprueban los seis indicadores y las dos graficas visibles, su independencia de los desplegables, importes actuales, filtros, privacidad sin desaparicion de tarjetas, textos de mensualidades y resumen sin recortes, y reduccion correcta de altura al cerrar detalles. Tambien se comprobaron pruebas existentes de filtros, encabezado, totales mensuales, pago personal y resumen bancario. Las expectativas antiguas que exigian ocultar indicadores se actualizaron para la prioridad actual; no se cambiaron expectativas monetarias.

## Evidencia

- `artifacts/home-indicator-recovery/comparativa.html`: capturas historicas, previas y recuperadas.
- `git-inventory.txt`: definiciones de los indicadores historicos.
- `current-validation.json` / `restored-validation.json`: datos de la comparacion aislada.
- `applied-validation.json`: comprobacion sobre la version aplicada.

Reproduccion desde la raiz: `.venv\Scripts\python.exe tools/review_home_indicator_recovery.py . applied`.
