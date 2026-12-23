<div align="center">

# VALENZA

### Finanzas personales y familiares, con cada movimiento en su lugar.

**Una aplicación de escritorio para administrar compras, participaciones, cobros, tarjetas y compromisos financieros con claridad, trazabilidad y control local.**

<br>

![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![PySide6](https://img.shields.io/badge/Interfaz-PySide6-41CD52?style=for-the-badge&logo=qt&logoColor=white)
![SQLCipher](https://img.shields.io/badge/Datos-SQLCipher-36454F?style=for-the-badge&logo=sqlite&logoColor=white)
![Windows](https://img.shields.io/badge/Plataforma-Windows%20x64-0078D4?style=for-the-badge&logo=windows&logoColor=white)

<br>

**Local primero** · **Datos cifrados** · **Repartos auditables** · **Control financiero claro**

[Guía rápida](docs/USO_DIARIO.md) · [Características](#caracteristicas) · [Instalación](#instalacion) · [Modelo financiero](#modelo-financiero) · [Seguridad](#seguridad) · [Documentación](#documentacion)

</div>

---

## ✨ Una forma más clara de llevar tus cuentas

Cuando una compra incluye productos de varias personas, descuentos, pagos a meses, devoluciones o una recompra, una sola cifra deja de contar toda la historia.

**Valenza** organiza esas piezas sin confundirlas. Permite saber **qué se compró**, **a quién le corresponde**, **cuánto se cargó realmente a la tarjeta**, **qué dinero ya se recibió** y **qué falta por pagar**.

### Primeros pasos

1. En **Usuarios**, marca **Soy yo** en tu perfil y agrega a quienes comparten gastos contigo.
2. En **Tarjetas**, registra la cuenta, la fecha de corte y la fecha límite de pago.
3. En **Pedidos**, elige **Nuevo gasto** o **Importar PDF**. Revisa los importes y a quién corresponde cada parte.
4. En **Inicio**, selecciona el mes de corte y la tarjeta. **Pendiente entre todos** ya incluye la parte familiar. Evita sumar de nuevo **Por cobrar a familiares**.
5. En **Cobros**, pulsa **Marcar pagado** junto al nombre de quien cubrió su parte. Para un abono parcial, abre **Ver detalle**.

### ¿Cuánto gastamos y cuánto falta pagar?

En **Inicio → Cuentas familiares** puedes elegir entre tres opciones.

| Opción | Qué muestra |
|---|---|
| **PDF general** | El reparto de la tarjeta y el corte elegidos, con compras, abonos y pendientes por persona. Selecciona **Todas las tarjetas** para reunirlas en un informe. |
| **PDF individual** | Elige un nombre en el desplegable, incluido el tuyo. El informe reúne todas las tarjetas de esa persona para el corte elegido. El del titular también muestra descuentos y saldos a favor. |
| **Gráfica de gastos** | Compara seis meses de corte para todos o para una persona. Usa el filtro de tarjeta de Inicio e indica cuánto subió o bajó el gasto frente al mes anterior. |

Ambos PDF incluyen la gráfica. Si a Luis le corresponde una cuota de $200 y abona $150, la gráfica conserva **$200 de gasto** y el pendiente baja a **$50**. En una compra a meses solo cuenta la cuota asignada a cada corte. Los meses sin registros aparecen en cero.

<a id="caracteristicas"></a>

## 🧩 Qué puedes hacer

| Módulo | Funcionalidades |
|:--|:--|
| **🏠 Inicio** | Indicadores personales y familiares, compromisos por mes, distribución del pendiente, calendario MSI y resultado previsto, con explicaciones de periodos y desgloses. |
| **👥 Usuarios** | Crear y editar personas, configurar al propietario y desactivar o reactivar personas conservando sus movimientos históricos. |
| **🛍️ Pedidos** | Registrar compras por conceptos y responsables; revisar importaciones y saldar un pedido para una persona y un mes sin liquidar los demás. |
| **↩️ Devoluciones y recompras** | Vincular reembolsos, sustituciones y compensaciones, con ajustes de reparto e historial auditable. |
| **🤝 Cobros** | Consultar pendientes e historial, editar o anular abonos y saldar a una sola persona por tarjeta y mes o a todas las personas del mes. Consultar un abono y editarlo son acciones separadas. |
| **💳 Tarjetas** | Separar cargos, pagos bancarios reales, consultas de saldo, instrumentos y seguimiento de MSI; consultar la programación por vencimiento y comparar manualmente con el banco. |
| **🔁 Suscripciones** | Crear, editar, pausar o cancelar previsiones en Valenza; registrar o vincular cargos reales, revisar recargos y eliminar definitivamente con vista previa y respaldo cifrado. |
| **💵 Revisar efectivo** | Contar dinero de forma independiente, marcar pedidos y parciales, guardar cortes JSON o versiones dentro de la app, consultarlos y retomarlos. |
| **🔎 Buscar** | Localizar personas, pedidos, compras históricas, tarjetas, abonos y pagos bancarios desde **Buscar · Ctrl+K**, sin mostrar importes en los resultados. |
| **📄 Reportes PDF** | Generar el desglose de compras y cuotas del mes de corte seleccionado, usando el calendario propio de cada tarjeta. |
| **⚙️ Configuración** | Configurar al propietario, crear y restaurar respaldos cifrados y ejecutar un diagnóstico de integridad. |

### Cobros consolidados, sin abrir cada pedido

Selecciona una persona, consulta su pendiente, introduce el importe recibido y **revisa cómo se distribuirá** entre sus cuentas antes de confirmar. Los MSI futuros no se incluyen automáticamente; requieren una decisión explícita.

Un abono global se registra como **un ingreso con varias aplicaciones**, evitando contar varias veces una misma transferencia. Los abonos individuales siguen disponibles.

Al seleccionar un abono del historial, Valenza muestra una **consulta de solo lectura**. Para modificarlo, utiliza **Editar abono seleccionado**: se actualiza el registro original, sin crear otro ingreso. **Volver a mi selección y borrador** recupera el contexto de captura anterior.

### Contar dinero y conservar tus cortes

Desde **Inicio → Revisar efectivo**, puedes marcar pedidos completos, indicar cantidades parciales y añadir dinero propio u otro efectivo. Este conteo es independiente: **no registra abonos, pagos al banco ni cambios de deuda**.

| Acción | Qué conserva y dónde encontrarlo |
|:--|:--|
| **Guardar corte** | Crea un archivo **JSON** en la ubicación que elijas, con importes y casillas seleccionadas. |
| **Abrir corte** | Recupera un JSON compatible y actualiza sus importes, marcas y barra de avance. También admite cortes anteriores de preparación. |
| **Guardar en la app** | Conserva una versión interna del conteo para la tarjeta seleccionada. |
| **Conteos guardados** | Permite consultar versiones por fecha e importes, abrir una para continuar o exportarla a JSON. |
| **Nuevo conteo** | Comienza desde cero sin borrar los archivos ni las versiones previamente guardadas. |

La barra compara lo identificado con el dinero físico o el objetivo del corte; si no se indicó dinero físico, muestra el avance frente al total de referencia de los pedidos. Las versiones guardadas **no se suman entre sí**.

### Encontrar registros y comprobar lo guardado

**Buscar · Ctrl+K** abre el registro correspondiente; las compras históricas llevan a sus participaciones en Cobros. Los resultados no muestran cantidades, aunque los importes personales estén visibles en Inicio.

Los avisos de guardado indican dónde consultar lo registrado; al generar un PDF se muestra el nombre y la ubicación del archivo. Los borradores de gastos nuevos se conservan **mientras Valenza siga abierta**: cerrar el formulario no equivale a guardar el gasto en la base.

### Devoluciones sin perder el historial

Los movimientos de devolución, recompra y compensación se conservan separados de la compra original. Los repartos pueden corregirse mediante ajustes auditables, sin convertir automáticamente una compensación en un pago recibido o bancario.

El seguimiento distingue reembolsos pendientes y acreditados, su destino y las recompras vinculadas. No presupone que un saldo reembolsado siga disponible en Mercado Pago ni reconstruye su consumo posterior sin registros que lo demuestren.

### Suscripciones con un alcance explícito

Una previsión mensual no crea por sí sola un cargo bancario. Si el cargo ya fue importado como pedido, puedes **vincularlo** a la suscripción en lugar de registrarlo otra vez.

Al editar, revisa la opción de **quitar o reducir también los recargos de cargos ya registrados** y su vista previa: puede ajustar deuda familiar anterior sin modificar el cargo bancario ni los abonos. Pausar o cancelar la previsión conserva los pendientes existentes.

> [!IMPORTANT]
> **Cancelar una previsión en Valenza no cancela el servicio ni los cobros del proveedor.** La baja del servicio se gestiona directamente con el proveedor. **Eliminar definitivamente** es otra operación: su confirmación explica los registros vinculados que retirará y exige un respaldo cifrado.

---

<a id="modelo-financiero"></a>

## ⚖️ Una regla fundamental: cada cosa en su lugar

Valenza distingue conceptos que en una hoja de cálculo suelen mezclarse:

| Concepto | Qué representa | Qué **no** representa |
|:--|:--|:--|
| **Participación familiar** | Lo que corresponde pagar a una persona por sus compras. | El cargo real a la tarjeta. |
| **Descuento personal** | Un beneficio aplicado al costo de la operación. | Un abono hecho por un familiar. |
| **Cargo real** | El importe efectivamente cargado al instrumento bancario. | La suma necesariamente exigible a la familia. |
| **Abono recibido** | Dinero entregado por una persona para cubrir su pendiente. | Un pago automático al banco. |
| **Pago bancario** | Dinero pagado efectivamente a una institución. | Un cobro familiar. |
| **Consulta bancaria** | Una referencia de saldo informada o capturada. | Un movimiento que cambie la deuda calculada. |
| **Previsión** | Un compromiso o resultado esperado. | Dinero cobrado o cargo bancario confirmado. |
| **Conteo de efectivo** | Dinero identificado manualmente durante una revisión. | Un abono registrado, un pago bancario o un saldo disponible confirmado. |

### Ejemplo: un descuento que beneficia a quien realizó la compra

Supongamos una operación **ficticia** con **$600.00 MXN** en productos, un **descuento personal de $60.00 MXN** y un **cargo real de $540.00 MXN**.

Si los productos familiares suman **$480.00 MXN** y la compra personal **$120.00 MXN**, el costo personal neto previsto es **$60.00 MXN** (`120.00 − 60.00`), sin reducir la participación familiar.

Este es un **ejemplo ilustrativo**, no un registro incluido en la aplicación.

### MSI y compromisos futuros

Los meses sin intereses se gestionan con sus periodos y aplicaciones de pago. Se distinguen cuotas anteriores, actuales, futuras y periodos todavía no confirmados. **Un compromiso previsto no equivale por sí mismo a un cargo confirmado por el banco.**

En el detalle de un pedido puedes **anularlo** conservando su historial o **eliminarlo definitivamente**. La eliminación borra de Valenza el pedido, sus cuotas MSI, devoluciones/recompras, aplicaciones de pagos y auditoría asociada. También elimina los abonos y pagos bancarios vinculados, incluso si se compartían con otros pedidos, por lo que sus saldos pueden cambiar. No modifica operaciones externas ni borra respaldos o archivos exportados.

### Un mes de corte, con futuros y anteriores separados

Inicio abre en el mes actual. El selector **Mes de corte** y sus flechas agrupan los cargos bancarios y los pendientes familiares por el corte de ese mes. La fecha límite de pago se conserva como referencia: una compra del 26 de octubre con corte el 23 de noviembre y límite el 3 de diciembre pertenece a noviembre. Cada compra conserva su calendario: los periodos anteriores se muestran por persona y mes, y las cuotas futuras permanecen separadas. Las vistas completas conservan sus saldos globales y no reconstruyen saldos históricos.

**Inicio** y **Tarjetas** muestran el total del corte, lo pagado y lo pendiente entre todas las personas. Si todos cubrieron su parte, incluida la tuya, el mes queda **Pagado**. Usa **Marcar todo como pagado** solo si ya se cubrieron todas las partes que aún aparecen pendientes en esa tarjeta y ese corte.

El **registro bancario es opcional**. Marcar las partes como pagadas no crea un pago al banco ni transfiere dinero. Si también llevas el control bancario, abre **Tarjetas → Ver registro bancario opcional** para comparar el saldo y revisar qué compras cubre cada pago.

En **Cobros**, elige tarjeta y mes. **Marcar pagado** en una fila cubre solo el saldo de esa persona para el corte elegido. **Añadir nota** guarda un recordatorio privado de ese corte, separado de los importes y del PDF. En **Ver detalle** puedes registrar un pago parcial, usar saldo a favor, adelantar una cuota o consultar el historial de esa persona. El botón al final de la lista cubre las partes que sigan pendientes en ese mes.

En el detalle de **Pedidos**, **Saldar este pedido · persona y mes** permite elegir un solo pedido, persona y corte. El PDF de Inicio muestra las compras y cuotas del mes de corte seleccionado según el calendario de cada tarjeta.

Las consultas bancarias conservan tipo, fecha, periodo y fotografía de sus registros. El **pago para no generar intereses** se compara con el pendiente identificado del mismo periodo. Solo se descuentan de esa referencia pagos nuevos aplicados al mes: reasignar un pago que ya existía al guardar la consulta no lo descuenta otra vez. Las comparaciones de deuda total conservan su alcance histórico. Ninguna estimación sustituye el estado de cuenta oficial.

Las compras personales se muestran **sin reducir sus importes**. Al final del desglose completo aparece **total de compras − total de descuentos = total real a pagar**, seguido de los abonos y el pendiente. El indicador mensual de descuentos reconoce el ahorro completo en el corte de la compra, una sola vez incluso en MSI; no vuelve a restarlo de las cuotas bancarias. Los PDFs no aplican retroactivamente el calendario actual a compras anteriores: sin calendario histórico, el periodo queda por confirmar en lugar de sumarse al mes actual. Las cuotas familiares conservan el importe acordado.

En Cobros puedes conservar sobrantes como **saldo a favor**, utilizarlos después sin registrar otro ingreso o adelantar una **cuota específica**. En Pedidos, filtra por persona, tarjeta, mes de corte y estado; los pagados siguen disponibles. Consulta la [guía del flujo mensual](docs/GUIA_MENSUAL.md).

---

<a id="instalacion"></a>

## 🚀 Instalación

### Requisitos

- **Windows x64**, entorno comprobado para el proyecto.
- **Python 3.12 o superior**; la configuración verificada utiliza **Python 3.13**.
- Disponibilidad de las dependencias de **SQLCipher** para tu plataforma y versión de Python.
- **Tesseract OCR** *(opcional)* para documentos escaneados que requieran reconocimiento de texto.

> [!IMPORTANT]
> SQLCipher es obligatorio para las bases persistentes. El uso de SQLite sin cifrado está limitado a pruebas sintéticas explícitas en memoria.

### 1. Preparar el entorno

Desde PowerShell, en la carpeta del proyecto:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[gui,ocr,cipher,test]"
```

Si utilizas otra versión compatible de Python, adapta el primer comando.

### 2. Iniciar Valenza

```powershell
.\.venv\Scripts\python.exe -m valenza.gui.app
```

También puedes ejecutar **`Abrir-Valenza.cmd`** desde la carpeta del proyecto, una vez preparado el entorno. El comando instalado `valenza` inicia la aplicación.

### 3. Explorar con datos sintéticos

¿Quieres conocer la interfaz sin abrir una base personal?

```powershell
.\.venv\Scripts\python.exe -m valenza.gui.app --demo
```

El comando `valenza-demo --demo` también permite explorar el entorno de demostración.

> [!TIP]
> La opción `--test-database` utiliza una base separada (`valenza-test.db`) e incorpora una identificación visual permanente. **No utilices una base personal para desarrollo o pruebas.**

### Registrar un pedido a mano o desde PDF

El **título** identifica la compra y el **comercio** indica dónde se hizo. Puedes guardar «Regalo de cumpleaños» en «Amazon» y buscarlo por cualquiera de los dos nombres con **Ctrl+K**. Valenza sugiere títulos numerados, recargas y nombres utilizados anteriormente.

- **Nuevo gasto** permite copiar el título a una fila vacía con **Usar título como concepto**. Si varias personas comparten el gasto, pulsa **Dividir**, agrega a los participantes y elige **Dividir por igual** o escribe los importes.
- **Importar PDF** abre un comprobante a la vez. Comprueba la tarjeta, los productos, los descuentos y las devoluciones. **Ir al campo** te lleva al dato que requiere atención. **Deshacer reparto** recupera las asignaciones anteriores a la última acción «Todo para…».
- **Ver / editar pedido → Editar título** cambia el nombre de un pedido activo sin modificar el comercio ni el reparto.

### Importación de documentos

**PyMuPDF** permite extraer texto de PDF de manera local. Para archivos escaneados, instala **Tesseract** por separado y añade su ejecutable al `PATH`. Los PDF que ya contienen texto no lo necesitan.

---

<a id="seguridad"></a>

## 🔐 Privacidad y protección de datos

Valenza está pensado para trabajar con información financiera local y separar los datos personales de los entornos de prueba.

- **Base persistente cifrada con SQLCipher.** La clave se solicita en la interfaz y no debe almacenarse en Git.
- **Sin OCR en la nube.** El procesamiento documental descrito se realiza localmente.
- **Migraciones con respaldo.** Las migraciones de bases existentes crean y verifican un respaldo cifrado antes de actualizar el esquema.
- **Respaldos desde Configuración.** Crear respaldo conserva una copia cifrada y verificada; Restaurar respaldo requiere confirmación, reemplaza los datos activos y conserva antes una copia de seguridad.
- **Protección ante claves incorrectas.** Una contraseña equivocada no reemplaza la base existente.
- **Auditoría de correcciones.** Los ajustes financieros compatibles conservan trazabilidad de los cambios.
- **Pruebas aisladas.** Los tests utilizan datos sintéticos, fixtures anonimizados y bases temporales.

Los cortes **JSON exportados son archivos legibles y no están cifrados**. Pueden contener nombres, importes y selecciones: guárdalos como información privada. No equivalen a un respaldo completo de la base. Las versiones internas de los conteos se conservan dentro de la base cifrada.

**Ubicación habitual de la base en Windows:**

```text
%USERPROFILE%\AppData\Local\Valenza\valenza.db
```

Si existe una base de una instalación anterior de **SGCCC**, Valenza continúa utilizándola en su ubicación original, sin moverla ni duplicarla. La misma compatibilidad de ubicación aplica a la base de pruebas.

> [!CAUTION]
> El cifrado no sustituye una política de respaldos ni la protección del equipo y de la contraseña. No publiques bases de datos, claves, documentos personales o archivos de configuración privada.

---

## 🧪 Desarrollo y pruebas

La suite de pruebas cubre reglas financieras, persistencia cifrada, migraciones e interfaz. Para ejecutar las pruebas Qt sin una ventana visible:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider --basetemp=.test-run
```

> [!WARNING]
> `--basetemp` debe apuntar a un directorio **desechable**: pytest elimina su contenido anterior. Algunas pruebas OCR pueden omitirse cuando Tesseract no está instalado.

Para regenerar los cuatro documentos sintéticos básicos:

```powershell
.\.venv\Scripts\python.exe tools/create_synthetic_documents.py
```

Los demás fixtures de importación se conservan versionados. Los documentos personales originales no forman parte del proyecto.

### Tecnologías

| Componente | Tecnología |
|:--|:--|
| Aplicación | Python |
| Interfaz de escritorio | PySide6 / Qt |
| Persistencia cifrada | SQLCipher |
| Lectura de PDF | PyMuPDF |
| OCR opcional | Tesseract |
| Pruebas automatizadas | pytest |

---

<a id="documentacion"></a>

## 📚 Documentación

| Recurso | Contenido |
|:--|:--|
| [**CHANGELOG.md**](CHANGELOG.md) | Historial de actualizaciones. |
| [**Brand Experience**](docs/BRAND_EXPERIENCE.md) | Sistema Warm Finance, recursos locales y validación visual. |
| [**Desglose por persona en Inicio**](docs/INICIO_DESGLOSE_PERSONAS.md) | Personas desplegables, pedidos pendientes y liquidados. |
| [**Claridad: etapas 1 a 3**](docs/CLARIDAD-ETAPAS-1-A-3.md) | Acciones y confirmaciones, significado de cifras, consulta de abonos y navegación. Incluye resultados de validación; las evidencias de `artifacts/` se conservan localmente y no se publican en Git. |
| [**Auditoría de claridad**](docs/AUDITORIA-CLARIDAD-VALENZA.md) | Diagnóstico, hallazgos y propuestas; las etapas 4 y 5 siguen pendientes de autorización. |
| [**Buscador**](docs/BUSCADOR_ETAPA1.md) | Alcance de búsqueda y privacidad de los resultados. |
| [**Revisión de efectivo**](docs/REVISION_EFECTIVO.md) | Conteo independiente y separación respecto a cobros y pagos. |
| [**Preparar pago y cortes**](docs/PREPARAR_PAGO.md) | Formato de cortes y antecedentes de la preparación independiente. |
| [**Total mensual de Inicio**](docs/INICIO_TOTAL_MENSUAL.md) | Alcance del indicador y separación de mensualidades. |
| [**Periodos y comparación bancaria**](docs/PERIODOS_Y_COMPARACION_BANCARIA.md) | Previsión por vencimiento, saldos actuales y consultas guardadas. |
| [**Seguimiento de reembolsos**](docs/SEGUIMIENTO-REEMBOLSO-ALTERNATIVA-A.md) | Estados, destinos, recompras y límites de trazabilidad. |
| [**Recargos de suscripciones**](docs/RECARGOS-SUSCRIPCIONES-ACTUALIZACION.md) | Reducción de recargos anteriores y efecto sobre el recuento independiente. |
| [**Eliminar suscripciones**](docs/ELIMINACION-SUSCRIPCIONES.md) | Alcance de la eliminación definitiva, restricciones y respaldo previo. |
| [**Validación de administración**](docs/VALIDACION_ADMIN_2026-10-13.md) | Pruebas de Suscripciones, Usuarios y Configuración. |
| [**Estado actual**](docs/ESTADO_ACTUAL.md) | Capacidades vigentes y límites conocidos. |
| [**Validación del 12 de octubre de 2026**](docs/VALIDACION_2026-10-12.md) | Resultados registrados de pruebas y empaquetado. |
| [**Estabilización y uso cotidiano**](docs/ESTABILIZACION.md) | Edición de cuentas, respaldos, restauración y reportes familiares. |
| [**Preparación para GitHub**](docs/GITHUB_PREPARACION.md) | Revisión y publicación privada del repositorio. |

> Los archivos de `docs/` también contienen modelos y notas históricas. **Este README describe la ejecución actual**; consulta el estado y el changelog para conocer los cambios y las limitaciones.

## 🛡️ Antes de publicar el repositorio

El archivo `.gitignore` excluye bases de datos, respaldos, claves, configuración privada, PDF personales, capturas, registros y temporales, con excepciones explícitas para fixtures binarios revisados. También excluye `artifacts/` y los cortes locales de la raíz con nombres `corte-*.json` y `preparacion-*.json`; si exportas con otro nombre o ubicación, comprueba que el archivo no se incluya en Git.

**Revisa siempre los archivos antes de subirlos:** `.gitignore` no puede detectar secretos incrustados en código o documentos. Consulta la [guía de preparación para GitHub](docs/GITHUB_PREPARACION.md).

### Punto de recuperación del código

La etiqueta `v0.1.0-pre-estabilizacion` identifica el código anterior a una serie de cambios importantes. Puedes recuperarlo en una rama independiente:

```powershell
git switch -c recuperar-base v0.1.0-pre-estabilizacion
```

Esta etiqueta **no reemplaza un respaldo cifrado de tus datos**.

---

## 📌 Alcance actual

Valenza es una herramienta local de **organización y seguimiento financiero**. Permite registrar compras, repartir gastos, llevar cobros y pagos, revisar efectivo y comparar tus cuentas con la información que consultas en el banco. Procesa los documentos localmente y distingue los saldos consultados, los compromisos previstos y los movimientos registrados para que puedas entender y comprobar tus cuentas.

<div align="center">

---

### VALENZA

**Tus compras. Tus cuentas. Cada centavo en su lugar.**

<sub>Aplicación de escritorio · Python · PySide6 · SQLCipher</sub>

</div>
