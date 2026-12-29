# Requirements — Personal Money Console

> **Estado:** Borrador final en revisión (etapa de documentación)  
> **Tipo de documento:** Especificación de requisitos  
> **Proyecto:** Personal Money Console  
> **Nombre corto:** Money Console  
> **Última actualización:** Diciembre de 2026

---

## 1. Propósito y alcance del documento

Este documento especifica los requisitos funcionales y no funcionales de **Personal Money Console** a partir de la visión definida en `PRODUCT_VISION.md`. Su objetivo es establecer qué debe hacer el sistema, bajo qué restricciones de calidad y con qué criterios verificables, antes de modelar el dominio, la arquitectura y la base de datos.

No describe implementación técnica detallada ni afirma que las funcionalidades estén construidas. Las decisiones de diseño se documentarán en `DOMAIN_MODEL.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md` y los ADR correspondientes.

---

## 2. Convenciones de trazabilidad

- **RF-XXX**: Requisito funcional.
- **RNF-XXX**: Requisito no funcional.
- **CA-XXX**: Criterio de aceptación asociado a un flujo o requisito.
- **MVP**: Alcance mínimo de la primera versión operativa.
- **Post-MVP**: Evolución planificada fuera del primer corte.

Cada requisito debe poder rastrearse a un flujo de uso, a un módulo funcional y, cuando aplique, a pruebas automatizadas.

---

## 3. Supuestos, dependencias y exclusiones

### 3.1 Supuestos
- Aplicación de escritorio local y *offline-first* para uso personal inicialmente en Windows.
- Uso local, sin sincronización remota. El MVP tenía un solo usuario; la versión 0.4.0 agrega usuarios con inicio de sesión (sección 5.14).
- PostgreSQL local como base de datos principal.
- CLP como moneda principal de visualización; se admiten referencias y cuentas en USD/UF.
- Los movimientos y transferencias deben quedar trazados desde la primera versión.
- La configuración debe poder ajustarse desde la aplicación antes de recurrir al código.
- La consulta externa de indicadores es opcional, explícita y bajo demanda; el ingreso manual siempre está disponible.

### 3.2 Dependencias
- Disponibilidad local de PostgreSQL y credenciales configuradas.
- Stack Python/PySide6/SQLAlchemy/Alembic definido en documentos posteriores.
- Opcionalmente, conexión a Internet solo para consultas explícitas de indicadores si el usuario lo habilita.

### 3.3 Exclusiones explícitas
- Servicios en la nube, sincronización multidispositivo y telemetría.
- Conexión bancaria automática o scraping de bancos.
- Contabilidad empresarial, impuestos, nómina o asesoría financiera/inversión.
- Multiusuario, roles y permisos avanzados.
- Backend web o despliegue como servicio.
- Intereses, avances en efectivo y comisiones calculadas de tarjetas de crédito: se registran como gastos. El corte, el pago y las cuotas sin interés se incorporaron en la 0.6.0.

---

## 4. Actores y flujos principales de uso

### 4.1 Actor principal
- **Usuario personal**: administra sus finanzas, registra movimientos, planifica presupuestos/metas y revisa hábitos.

### 4.2 Flujos clave
1. **Configuración inicial**: verificar conexión local, definir moneda base CLP, cuentas iniciales y categorías Kakeibo.
2. **Registro rápido de gasto/ingreso**: seleccionar cuenta, monto, fecha, categoría/grupo Kakeibo y guardar.
3. **Transferencia entre cuentas**: mover fondos entre cuenta bancaria, efectivo o ahorro sin contarlo como gasto real.
4. **Retiro de efectivo**: transferir desde cuenta bancaria a “Efectivo” o alcancía.
5. **Planificación mensual**: definir presupuestos por grupo/categoría y metas de ahorro.
6. **Seguimiento**: consultar dashboard, saldos, avance de presupuestos y metas.
7. **Revisión Kakeibo**: reflexionar periódicamente sobre hábitos, gastos y ahorro.
8. **Análisis y exportación**: filtrar movimientos, generar reportes y exportar CSV/JSON/TXT.
9. **Conversión/referencia**: consultar manualmente o mediante acción explícita valores CLP/USD/UF sin alterar históricos.
10. **Respaldo/restauración**: exportar/importar respaldo estructurado y validar integridad.

---

## 5. Requisitos funcionales

### 5.1 Configuración y arranque
- **RF-CFG-01 (MVP)**: La aplicación debe permitir configurar y probar la conexión a PostgreSQL local.
- **RF-CFG-02 (MVP)**: Debe existir una pantalla o sección de ajustes para preferencias generales: moneda base, formato de números CLP, idioma de interfaz español y parámetros de comportamiento.
- **RF-CFG-03 (MVP)**: La aplicación debe informar claramente si la base de datos no está disponible o si faltan migraciones, sin cerrarse de forma abrupta.
- **RF-CFG-04 (MVP)**: Debe permitir activar/desactivar funciones opcionales de consulta externa de indicadores, siempre de forma explícita.
- **RF-CFG-05 (0.2.0)**: Elegir entre los temas automático, claro, oscuro y Matrix RGB, con cambio inmediato. La aplicación recuerda el tema y el tamaño de la ventana, y permite apagar las animaciones.
- **RF-CFG-07 (0.3.0)**: En el primer inicio, la aplicación debe poder crear el usuario, la base de datos y las tablas con la contraseña de administrador de PostgreSQL, sin guardarla ni modificar usuarios o bases existentes.
- **RF-CFG-08 (0.3.0)**: Transiciones breves al abrir listas y menús, cambiar de sección y pulsar botones, en todos los temas. Se apagan en Ajustes o si Windows desactiva las animaciones.
- **RF-CFG-09 (0.5.0)**: Cada tema tiene una apariencia propia (colores, bordes y detalles) con las mismas funciones; los textos cumplen un contraste mínimo de 4,5:1. El cambio de tema se anima y no deja colores del tema anterior.
- **RF-CFG-10 (0.6.0)**: La interfaz responde donde la persona está mirando: los avisos aparecen sobre el contenido, los errores señalan el campo que hay que corregir y las acciones que borran datos se distinguen de las demás. La rueda del ratón solo cambia el campo en uso.
- **RF-CFG-11 (0.6.0)**: Las acciones de una fila están también en el botón derecho y en el teclado (`Enter` abre, `Supr` elimina con confirmación). Los gráficos muestran las cifras exactas al pasar el ratón.
- **RF-CFG-12 (0.6.0)**: Los colores se miden, no solo se eligen a la vista: textos con contraste de 4,5:1 o más, bordes de los campos y marcas de los gráficos de 3:1 o más, y colores con significado que se distinguen con daltonismo y con lentes que filtran la luz azul. Ningún dato depende solo del color. Las pruebas lo comprueban en cada combinación.
- **RF-CFG-13 (0.6.0)**: Cada usuario puede elegir, con cualquier tema, el tamaño del texto (normal, grande o muy grande), un contraste reforzado (7:1) y tonos cálidos con menos luz azul. El tamaño mínimo de la ventana no aumenta: lo que no cabe se desplaza.
- **RF-CFG-06 (Post-MVP)**: Perfiles de configuración avanzados, temas creados por el usuario y exportación/importación de preferencias.

### 5.2 Cuentas
- **RF-CTA-01 (MVP)**: Crear, editar, listar y desactivar cuentas financieras.
- **RF-CTA-02 (MVP)**: Cada cuenta debe tener nombre, tipo (vista/débito, efectivo/alcancía, ahorro, crédito/pasivo, otro), moneda (CLP, USD, UF), saldo inicial, fecha de saldo inicial y estado activo/inactivo.
- **RF-CTA-03 (MVP)**: El sistema debe calcular y mostrar saldos actuales por cuenta en su moneda y una consolidación referencial en CLP.
- **RF-CTA-04 (MVP)**: Debe impedir movimientos sobre cuentas inactivas salvo consulta histórica.
- **RF-CTA-05 (MVP)**: Debe permitir múltiples cuentas de tipo efectivo/alcancía para representar billetera, alcancías o sobres físicos.
- **RF-CTA-06 (MVP)**: Las tarjetas de crédito se modelan como cuenta de pasivo simple; los pagos se registran como transferencia desde una cuenta de activo hacia la cuenta de pasivo. Sin más datos, solo se conoce la deuda total.
- **RF-CTA-07 (0.6.0)**: Fechas de corte y de pago, cupo y pago mínimo de las tarjetas de crédito; ver 5.17.
- **RF-CTA-08 (Post-MVP)**: Conciliación bancaria asistida.

### 5.3 Movimientos
- **RF-MOV-01 (MVP)**: Registrar ingresos, gastos, retiros de efectivo y ajustes de saldo con fecha, monto, cuenta, categoría, descripción y estado.
- **RF-MOV-02 (MVP)**: Editar y eliminar movimientos con confirmación y registro de auditoría básico (`created_at`, `updated_at`, `deleted_at` lógico cuando aplique, y registro simple de eventos).
- **RF-MOV-03 (MVP)**: Validar monto distinto de cero, precisión decimal permitida y fecha válida.
- **RF-MOV-04 (MVP)**: Permitir filtrar y buscar movimientos por rango de fechas, cuenta, tipo, categoría, grupo Kakeibo, texto y rango de monto.
- **RF-MOV-05 (MVP)**: Soportar registro rápido de gasto/ingreso con atajos de teclado y valores por defecto configurables.
- **RF-MOV-08 (0.5.0)**: Al registrar un movimiento se puede guardar y agregar otro sin cerrar el formulario; se conservan la cuenta y la fecha.
- **RF-MOV-06 (0.6.0)**: Movimientos recurrentes; ver 5.15.
- **RF-MOV-09 (0.6.0)**: La búsqueda de texto no distingue acentos ni mayúsculas y encuentra las palabras en cualquier orden.
- **RF-MOV-10 (0.6.0)**: Sugerencias y avisos al registrar; ver 5.18.
- **RF-MOV-07 (Post-MVP)**: Adjuntar comprobantes o notas extendidas.

### 5.4 Transferencias y retiros de efectivo
- **RF-TRF-01 (MVP)**: Registrar transferencias entre dos cuentas propias como una operación vinculada de salida y entrada.
- **RF-TRF-02 (MVP)**: Impedir transferencias a la misma cuenta, montos negativos o cuentas inactivas.
- **RF-TRF-03 (MVP)**: Las transferencias internas no deben contarse como ingreso ni gasto en reportes de resultado, pero sí afectar saldos por cuenta.
- **RF-TRF-04 (MVP)**: Modelar retiro de efectivo como transferencia desde cuenta bancaria hacia la cuenta de tipo efectivo/alcancía.
- **RF-TRF-05 (MVP)**: Registrar fecha, monto, cuentas origen/destino, descripción y comisión cuando aplique. Si existe comisión, debe quedar trazable como gasto real asociado.
- **RF-TRF-06 (0.6.0)**: Transferencias recurrentes; ver 5.15.

### 5.5 Categorías y método Kakeibo
- **RF-KAK-01 (MVP)**: Mantener los cuatro grupos Kakeibo: *Survival*, *Optional*, *Culture*, *Extra*.
- **RF-KAK-02 (MVP)**: Permitir crear, editar y desactivar categorías personalizables asociadas a un grupo Kakeibo.
- **RF-KAK-03 (MVP)**: Clasificar gastos por grupo y categoría, y mostrar resúmenes por grupo.
- **RF-KAK-04 (MVP)**: Permitir reasignar categoría de movimientos existentes con registro de cambio.
- **RF-KAK-05 (0.6.0)**: Proponer la categoría según la descripción y lo registrado antes; ver 5.18.

### 5.6 Presupuestos
- **RF-PRE-01 (MVP)**: Definir presupuestos mensuales por grupo Kakeibo y/o categoría, con moneda base CLP o moneda de cuenta cuando aplique.
- **RF-PRE-02 (MVP)**: Mostrar monto planificado, gasto real acumulado, diferencia y porcentaje de uso.
- **RF-PRE-03 (MVP)**: Alertar visualmente cuando un presupuesto se acerque o supere el límite configurado.
- **RF-PRE-04 (MVP)**: Permitir editar presupuestos de períodos abiertos y conservar históricos de períodos cerrados.
- **RF-PRE-05 (Post-MVP)**: Presupuestos por períodos personalizados, arrastre de saldos y plantillas.

### 5.7 Metas de ahorro
- **RF-MET-01 (MVP)**: Crear metas con nombre, monto objetivo, fecha objetivo opcional, moneda y vehículo de ahorro asociado opcional: cuenta real (ahorro, efectivo/alcancía) o meta virtual independiente.
- **RF-MET-02 (MVP)**: Registrar aportes y retiros hacia una meta, reflejados como movimientos/transferencias cuando esté asociada a una cuenta, o como asignaciones trazables cuando sea virtual.
- **RF-MET-03 (MVP)**: Mostrar avance, monto faltante y porcentaje cumplido.
- **RF-MET-04 (MVP)**: Permitir cerrar o archivar metas conservando su historial.
- **RF-MET-05 (MVP)**: Soportar múltiples vehículos de ahorro (cuentas de ahorro reales, cuentas de efectivo/alcancía y metas virtuales) sin duplicar saldos en la consolidación.
- **RF-MET-06 (Post-MVP)**: Metas compartidas o submetas.

### 5.8 Revisión Kakeibo
- **RF-REV-01 (MVP)**: Ofrecer una revisión periódica (mensual o configurable) con secciones de reflexión sobre presupuesto, gastos, ahorro y hábitos.
- **RF-REV-02 (MVP)**: Guardar respuestas y fecha de revisión, y asociarlas al período correspondiente.
- **RF-REV-03 (MVP)**: Mostrar un resumen comparativo básico del período revisado.
- **RF-REV-04 (Post-MVP)**: Plantillas personalizables de preguntas y recordatorios.

### 5.9 Dashboard y reportes
- **RF-DASH-01 (MVP)**: Dashboard inicial con saldos por cuenta, consolidado en CLP, ingresos/gastos del período, avance de presupuestos y metas.
- **RF-DASH-02 (MVP)**: Accesos rápidos a registro de gasto, ingreso, transferencia y revisión Kakeibo.
- **RF-DASH-03 (0.5.0)**: El inicio compara ingresos y gastos del mes con los mismos días del mes anterior, y muestra la tasa de ahorro, el gasto diario promedio, el gasto por grupo Kakeibo y las categorías con más gasto.
- **RF-DASH-04 (0.6.0)**: El inicio muestra los tres próximos pagos recurrentes, con los atrasados primero, y permite registrarlos. Sin recurrentes, se ve igual que antes.
- **RF-DASH-05 (0.6.0)**: El inicio muestra cuánto se puede gastar hoy según el plan del mes. Sin un plan en este mes ni en el anterior, no aparece.
- **RF-REP-01 (MVP)**: Reportes filtrables por período, cuenta, grupo Kakeibo y categoría.
- **RF-REP-02 (MVP)**: Gráficos básicos: evolución de gastos/ingresos, distribución por grupo Kakeibo y avance de metas.
- **RF-REP-03 (MVP)**: Exportar reportes a CSV, JSON y TXT legible.
- **RF-REP-04 (Post-MVP)**: Reportes comparativos interanuales. La proyección del mes está en 5.16.

### 5.10 Importación y exportación
- **RF-IMP-01 (MVP)**: Exportar datos estructurados completos en JSON con versión de esquema y metadatos.
- **RF-IMP-02 (MVP)**: Exportar e importar movimientos, cuentas y categorías en CSV con validación previa.
- **RF-IMP-03 (MVP)**: Exportar resúmenes legibles en TXT.
- **RF-IMP-04 (MVP)**: Validar integridad, duplicados y referencias antes de confirmar una importación; mostrar resumen de errores.
- **RF-IMP-05 (MVP)**: Permitir respaldo/restauración desde JSON con confirmación explícita.
- **RF-IMP-06 (Post-MVP)**: Importación de cartolas bancarias TXT/CSV con mapeo asistido.

### 5.11 Monedas, CLP, USD y UF
- **RF-MON-01 (MVP)**: Mostrar montos CLP con formato `$500`, `$15.000`, `$1.000.000`.
- **RF-MON-02 (MVP)**: Registrar valores/tasas de conversión CLP/USD/UF con valor, fuente, fecha de vigencia y fecha de consulta/registro.
- **RF-MON-03 (MVP)**: Permitir conversiones en ambos sentidos y guardar referencia histórica sin modificar movimientos pasados.
- **RF-MON-04 (MVP)**: Distinguir UF como unidad reajustable, no como moneda corriente, preservando su precisión decimal.
- **RF-MON-05 (MVP)**: Permitir el ingreso manual de tasas/valores de conversión en cualquier momento, disponible sin conexión.
- **RF-MON-06 (MVP)**: Ofrecer una acción explícita bajo demanda (botón/consulta) para obtener valores actuales de UF/USD desde una fuente pública configurable, mostrando confirmación previa y registrando valor, fuente, fecha de consulta y fecha de vigencia. La operación no debe ejecutarse automáticamente en segundo plano.
- **RF-MON-07 (MVP)**: Si la consulta externa falla o no hay conexión, la aplicación debe informar el error y permitir el ingreso manual como alternativa sin bloquear el flujo.
- **RF-MON-08 (MVP)**: Los valores y conversiones registrados deben conservar historial inmutable; actualizar valores nuevos no altera movimientos ni reportes históricos.
- **RF-MON-09 (Post-MVP)**: Actualización programada opt-in, múltiples fuentes configurables y caché configurable.

### 5.12 Respaldos y mantenimiento
- **RF-MAN-01 (MVP)**: Guía o acción para respaldar la base PostgreSQL local y restaurar desde respaldo validado.
- **RF-MAN-02 (MVP)**: Diagnóstico básico de estado de base de datos, migraciones y versión.
- **RF-MAN-03 (0.3.0)**: Crear respaldos automáticos al abrir la aplicación, cada día o cada semana y solo si hubo cambios. La cantidad de copias que se conservan y la carpeta son configurables, y se pueden desactivar.
- **RF-MAN-04 (0.6.0)**: Las copias automáticas y las de seguridad se guardan comprimidas. Los respaldos sin comprimir de versiones anteriores deben seguir pudiendo restaurarse.
- **RF-MAN-05 (0.6.0)**: Los respaldos con un formato de datos anterior se convierten al restaurarlos. Uno creado con una versión más nueva se rechaza y pide actualizar la aplicación.
- **RF-MAN-06 (0.6.0)**: Consultar el historial de actividad: qué se creó, cambió, eliminó o restauró y cuándo, con todos los datos del registro antes y después. Solo se consulta: no se edita ni deshace cambios.
- **RF-MAN-07 (0.6.0)**: Buscar en el historial por nombre, cuenta, categoría, etiqueta, nota o monto, y filtrarlo por sección, período y acción, con la cantidad de cada acción a la vista. Se busca lo que cada evento muestra.
- **RF-MAN-08 (0.6.0)**: Cada sección abre su parte del historial y cada fila de una lista, el suyo. El de una transferencia incluye su comisión. Desde un evento se llega al movimiento o la transferencia, aunque esté eliminado.
- **RF-MAN-09 (0.6.0)**: Guardar sin cambios no se registra. De las reflexiones Kakeibo consta qué respuesta cambió, nunca su texto. Lo que no guardaron los eventos anteriores a la 0.6.0 se muestra como está ahora, con un aviso.

### 5.13 Ayuda
- **RF-AYU-01 (0.5.0)**: Un botón de ayuda y la tecla `F1` deben abrir un manual de usuario dentro de la aplicación, en español, sin conexión, con índice y búsqueda.
- **RF-AYU-02 (0.5.0)**: El manual debe explicar cómo usar cada sección, el método Kakeibo, los respaldos y los puntos importantes que el usuario debe conocer. Al abrirlo, muestra primero la sección en la que está el usuario.
- **RF-AYU-03 (0.5.0)**: Cada función nueva debe incluir su explicación en el manual.

### 5.14 Usuarios y acceso
- **RF-USR-01 (0.4.0)**: La aplicación debe pedir usuario y contraseña cada vez que se abre. En el primer inicio se crea el administrador, que conserva los datos existentes.
- **RF-USR-02 (0.4.0)**: Cada usuario debe tener sus finanzas separadas; la aplicación no muestra ni modifica las de otro.
- **RF-USR-03 (0.4.0)**: Al crear un usuario se muestra una sola vez un código de recuperación para cambiar la contraseña olvidada.
- **RF-USR-04 (0.4.0)**: Tras cinco intentos fallidos, la espera para volver a intentar debe aumentar.
- **RF-USR-05 (0.4.0)**: La sesión debe bloquearse tras 15 minutos sin uso (ajustable o desactivable) sin perder lo que se estaba escribiendo, y poder bloquearse o cerrarse a mano.
- **RF-USR-06 (0.4.0)**: El administrador debe poder crear, desactivar y desbloquear usuarios, cambiar su rol y restablecer contraseñas, sin ver sus finanzas. Nadie puede desactivar ni cambiar el rol de su propio usuario, y los usuarios no se borran.
- **RF-USR-07 (0.4.0)**: Las contraseñas que pone el administrador son temporales y deben cambiarse al entrar. Cada usuario puede cambiar la suya.
- **RF-USR-08 (0.4.0)**: Tema, moneda base, cuenta y categoría por defecto, avisos y respaldos son de cada usuario. El bloqueo por inactividad y el servicio de tasas solo los cambia un administrador.
- **RF-USR-09 (0.6.0)**: Cada usuario puede ver cuándo se entró con su cuenta y los intentos fallidos. Un administrador ve los de todos, nunca sus finanzas. Un nombre que no corresponde a ningún usuario no se muestra, porque podría ser una contraseña escrita en el campo equivocado.

### 5.15 Recurrentes y próximos pagos (0.6.0)
- **RF-REC-01**: Guardar ingresos, gastos y transferencias que se repiten cada semana, mes o año, con un monto esperado y una fecha de término opcional.
- **RF-REC-02**: Si el mes no tiene el día elegido (29, 30 o 31), usar el último día, sin cambiar las fechas siguientes.
- **RF-REC-03**: Proponer cada fecha para que el usuario la confirme, corrigiendo el monto o el día si hace falta, o la omita. Nunca se registra dinero sin confirmación.
- **RF-REC-04**: Una fecha se responde una sola vez, también si dos ventanas la confirman a la vez.
- **RF-REC-05**: Mostrar las fechas atrasadas de hasta un año y las de los próximos 30 días.
- **RF-REC-06**: Pausar y reanudar sin acumular las fechas intermedias. Editar o eliminar un recurrente no cambia lo ya registrado.
- **RF-REC-07**: Conservar el historial de fechas respondidas. Se puede volver a proponer una omitida, o una cuyo movimiento se eliminó.

### 5.16 Plan del mes, colchón y proyección (0.6.0)
- **RF-PLA-01**: Guardar para cada mes los ingresos esperados y el ahorro deseado, con un solo plan por mes, editable. Al crearlo se proponen montos según los recurrentes o el último plan.
- **RF-PLA-02**: Calcular lo disponible: ingresos esperados − ahorro − gastos fijos. Los fijos son los recurrentes de tipo gasto, pagados o por pagar; el mes actual incluye los atrasados.
- **RF-PLA-03**: Repartir lo que queda en partes iguales entre los días que faltan y mostrar cuánto se puede gastar hoy y hasta el domingo, o hasta fin de mes si llega antes. Cada gasto lo ajusta.
- **RF-PLA-04**: Pagar un gasto fijo no reduce lo que se puede gastar hoy.
- **RF-PLA-05**: Estimar el gasto del mes desde el día 7: fijos más el ritmo diario del resto. Se presenta como estimación y funciona sin plan.
- **RF-PLA-06**: Mostrar cuántos meses cubre el dinero propio, descontando deudas, según el promedio de Supervivencia y el de todos los gastos de hasta seis meses completos. Funciona sin ingresos y sin plan.
- **RF-PLA-07**: Mostrar en la Revisión Kakeibo el ahorro planeado para ese mes.

### 5.17 Tarjetas con corte y pago (0.6.0)
- **RF-TAR-01**: Indicar por tarjeta, si el usuario quiere, el día de corte, el día de pago, el cupo y el porcentaje de pago mínimo. Sin esos datos funciona como cualquier cuenta de pasivo.
- **RF-TAR-02**: Si el mes no tiene el día de corte o de pago, usar el último. Una compra del día de corte entra en el estado que cierra ese día.
- **RF-TAR-03**: Mostrar lo que falta pagar y hasta cuándo, lo que se facturará en el próximo corte, las cuotas posteriores, el cupo disponible y un pago mínimo aproximado. Lo que falta, lo próximo y lo posterior suman siempre la deuda.
- **RF-TAR-04**: Todo pago cubre primero lo más antiguo. Pagar por adelantado baja el estado siguiente.
- **RF-TAR-05**: Registrar una compra en 2 a 48 cuotas sin interés. El gasto cuenta completo en su fecha y cada estado pide solo su cuota; la primera incluye lo que no se divide exacto.
- **RF-TAR-06**: Abrir el pago como una transferencia ya completada, que el usuario confirma o corrige.
- **RF-TAR-07**: Incluir en los próximos pagos lo que pide cada tarjeta, sin repetirlo si ya existe una transferencia recurrente hacia ella. No es un gasto fijo del plan.
- **RF-TAR-08**: Ver el detalle de cada estado, incluidos los futuros con las cuotas ya comprometidas.

### 5.18 Sugerencias y avisos al registrar (0.6.0)
- **RF-SUG-01**: Mientras se escribe la descripción, ofrecer las que ya se usaron: primero las que empiezan igual y, entre ellas, las más habituales y recientes.
- **RF-SUG-02**: Con una descripción conocida, proponer la categoría, la cuenta y el monto que suelen acompañarla. El monto, solo si suele repetirse. Con una nueva, proponer la categoría si las descripciones parecidas coinciden.
- **RF-SUG-03**: Nunca cambiar lo que el usuario eligió o escribió. Lo propuesto se distingue a la vista y no se guarda sin que haya podido verlo.
- **RF-SUG-04**: Preguntar antes de guardar si el movimiento parece ya registrado, si su monto está muy por encima de lo habitual o si corresponde a una fecha pendiente de un recurrente. Siempre se puede guardar igual.
- **RF-SUG-05**: Comparar solo con historial suficiente. Lo que se repite por costumbre no se pregunta.
- **RF-SUG-06**: Calcular todo en el equipo, sin Internet. Cada usuario puede desactivar las dos ayudas.

---

## 6. Requisitos no funcionales

### 6.1 Privacidad y operación local
- **RNF-PRV-01 (MVP)**: Los datos residen localmente; no se envía información a servicios externos sin acción explícita del usuario.
- **RNF-PRV-02 (MVP)**: Las funciones centrales operan sin Internet.
- **RNF-PRV-03 (MVP)**: No se incluye telemetría ni publicidad.

### 6.2 Precisión e integridad financiera
- **RNF-INT-01 (MVP)**: Todo cálculo monetario usa `Decimal` en Python y tipos `NUMERIC`/`DECIMAL` en PostgreSQL; prohibido `float`.
- **RNF-INT-02 (MVP)**: Las reglas de redondeo y precisión por moneda deben ser explícitas y consistentes en dominio, persistencia y presentación.
- **RNF-INT-03 (MVP)**: Las transferencias deben mantener consistencia entre cuentas origen/destino y no alterar totales de ingresos/gastos reales.
- **RNF-INT-04 (MVP)**: Los valores históricos de tasas/UF no deben recalcularse silenciosamente al actualizar valores nuevos.

### 6.3 Rendimiento y escalabilidad
- **RNF-REN-01 (MVP)**: La interfaz debe permanecer fluida al consultar y filtrar volúmenes crecientes de movimientos; las operaciones costosas no deben bloquear el hilo de UI.
- **RNF-REN-02 (MVP)**: Las consultas principales del dashboard y listados deben apoyarse en índices y consultas eficientes.
- **RNF-REN-03 (MVP)**: El sistema debe ser escalable a decenas de miles de movimientos sin degradación inaceptable en uso personal.
- **RNF-REN-04 (0.6.0)**: Ninguna consulta puede quedar esperando sin fin: las que superan el límite de tiempo se detienen con un mensaje claro y sin cambiar datos.
- **RNF-REN-05 (0.6.0)**: Respaldar y exportar no debe cargar todos los datos en memoria ni impedir que el usuario siga registrando.
- **RNF-REN-06 (0.6.0)**: Al abrir la aplicación solo se prepara la sección visible; las demás, la primera vez que se visitan.
- **RNF-REN-07 (0.6.0)**: Las sugerencias se calculan al abrir el formulario, no en cada tecla: escribir nunca espera a la base de datos.

### 6.4 Usabilidad y experiencia
- **RNF-UX-01 (MVP)**: Interfaz en español, clara y orientada a registro rápido.
- **RNF-UX-02 (MVP)**: Formato CLP legible y consistente en toda la aplicación.
- **RNF-UX-03 (MVP)**: Errores de validación deben explicar causa y acción correctiva.
- **RNF-UX-04 (MVP)**: Flujos destructivos (eliminar, restaurar, sobrescribir) requieren confirmación explícita.
- **RNF-UX-05 (0.5.0)**: Sin cuentas, Inicio ofrece los primeros pasos (moneda, primera cuenta y categorías sugeridas) en un solo formulario. La cuenta y las categorías se crean juntas o no se crea ninguna.
- **RNF-UX-06 (0.5.0)**: Las secciones sin datos explican para qué sirven y ofrecen la acción para empezar.
- **RNF-UX-07 (0.5.0)**: El menú agrupa las secciones, los filtros menos usados se abren a pedido indicando cuántos están activos, y los grupos Kakeibo se explican donde se eligen.
- **RNF-UX-08 (0.5.0)**: Los textos evitan la jerga técnica y contable.
- **RNF-UX-09 (0.6.0)**: Al abrir, una ventana muestra qué se está cargando. Las tareas que tardan más de un cuarto de segundo muestran un indicador de actividad.
- **RNF-UX-10 (0.6.0)**: Las fechas anteriores a 1970 o más de un año en el futuro y los textos de más de 500 caracteres se rechazan al registrar, con la causa.
- **RNF-UX-11 (0.6.0)**: Los formularios se abren listos para escribir en su primer campo.

### 6.5 Mantenibilidad y calidad
- **RNF-CAL-01 (MVP)**: Arquitectura modular por capas con límites claros.
- **RNF-CAL-02 (MVP)**: Pruebas automatizadas con Pytest para dominio, reglas monetarias y flujos críticos.
- **RNF-CAL-03 (MVP)**: Linting y formato con Ruff.
- **RNF-CAL-04 (MVP)**: Migraciones controladas con Alembic.
- **RNF-CAL-05 (MVP)**: Documentación técnica y ADR actualizados ante decisiones relevantes.

### 6.6 Seguridad local y respaldos
- **RNF-SEG-01 (MVP)**: Credenciales de base local no deben quedar hardcodeadas en el repositorio; usar configuración/entorno.
- **RNF-SEG-02 (MVP)**: Restauración de respaldos debe validar estructura/versión antes de aplicar cambios.
- **RNF-SEG-03 (Post-MVP)**: Cifrado opcional de respaldos exportados o bloqueo por PIN local.

### 6.7 Portabilidad y empaquetado
- **RNF-POR-01 (MVP)**: Ejecutable/paquete instalable para Windows mediante PyInstaller o `pyside6-deploy`, documentando requisitos de PostgreSQL local.
- **RNF-POR-03 (0.3.0)**: Instalador para Windows sin permisos de administrador, que actualiza la versión anterior y conserva los datos al desinstalar.
- **RNF-POR-02 (Post-MVP)**: Evaluar compatibilidad con otros sistemas operativos sin comprometer el enfoque inicial.

---

## 7. Alcance MVP vs. evolución posterior

### 7.1 Incluido en MVP
- Configuración de conexión local y ajustes básicos.
- Gestión de cuentas con moneda, saldos y múltiples cuentas de efectivo/alcancía.
- Movimientos de ingreso, gasto, retiro de efectivo y ajustes.
- Transferencias entre cuentas y retiros a efectivo.
- Tarjetas de crédito como cuenta de pasivo simple con pagos por transferencia.
- Categorías Kakeibo y personalización.
- Presupuestos mensuales y metas de ahorro con soporte de cuentas reales, efectivo/alcancía y metas virtuales.
- Revisión Kakeibo periódica.
- Dashboard y reportes básicos con exportación CSV/JSON/TXT.
- Importación/exportación validada y respaldo JSON.
- Registro histórico de tasas CLP/USD/UF, ingreso manual y consulta externa explícita bajo demanda.
- Diagnóstico básico y lineamientos de respaldo local.

### 7.2 Fuera del MVP (Post-MVP)
- Ciclos de facturación de tarjetas de crédito (incorporados en la 0.6.0).
- Importación asistida de cartolas bancarias.
- Consulta externa automática/programada de indicadores y múltiples fuentes.
- Plantillas de movimientos.
- Reglas automáticas de categorización (la 0.6.0 propone la categoría según el historial).
- Cifrado opcional de respaldos.
- Multiusuario, nube o conexión bancaria.

---

## 8. Criterios de aceptación clave (alto nivel)

- **CA-01 Registro de gasto**: Un gasto registrado en una cuenta actualiza su saldo, aparece en listados/filtros y se refleja en el resumen Kakeibo correspondiente.
- **CA-02 Transferencia interna**: Una transferencia entre cuentas disminuye origen y aumenta destino, sin incrementar ingresos/gastos reales en reportes.
- **CA-03 Retiro de efectivo**: Un retiro desde cuenta bancaria a “Efectivo” o alcancía reduce la cuenta origen y aumenta el efectivo/alcancía, sin contarse como gasto de consumo.
- **CA-04 Precisión monetaria**: Los cálculos y saldos usan `Decimal`/`NUMERIC`, respetan precisión por moneda y muestran CLP con formato `$15.000`.
- **CA-05 Historial de UF/USD**: Actualizar una tasa no modifica movimientos históricos ya registrados; las conversiones guardan valor, fuente y fechas.
- **CA-06 Presupuesto mensual**: Al registrar gastos del período, el presupuesto muestra avance y alerta al superar el límite configurado.
- **CA-07 Exportación/importación**: Un JSON exportado puede validarse e importarse sin duplicar movimientos ni perder referencias esenciales.
- **CA-08 Revisión Kakeibo**: Una revisión periódica guarda respuestas y queda asociada al período consultado.
- **CA-09 Arranque sin BD**: Si PostgreSQL local no responde, la aplicación muestra un mensaje claro y permite reintentar/configurar sin fallar abruptamente.
- **CA-10 Consulta externa explícita**: Al ejecutar la consulta externa con Internet disponible, se obtiene y registra el valor con fuente y fecha; sin Internet o si falla, se informa y se permite ingreso manual.
- **CA-11 Metas de ahorro**: Una meta asociada a una cuenta refleja sus aportes/retiros sin duplicar saldos; una meta virtual registra asignaciones trazables sin crear cuentas ficticias.

---

## 9. Decisiones adoptadas en la revisión de requisitos

- **Tarjetas de crédito**: cuenta de pasivo simple en MVP; pagos como transferencia. Desde la 0.6.0, corte, pago, cupo y cuotas sin interés opcionales. Los intereses se registran como gasto.
- **Metas de ahorro**: soporte de cuentas reales, efectivo/alcancía y metas virtuales; asociación opcional a cuenta; aportes/retiros trazables.
- **TXT**: exportación legible en MVP; importación de cartolas como evolución.
- **UF/USD**: ingreso manual siempre disponible + consulta externa explícita bajo demanda en MVP; proveedor concreto a definir en `ARCHITECTURE.md`/ADR (candidato: API pública tipo `mindicador.cl`).
- **Edición/eliminación**: confirmación + soft delete/auditoría simple.
- **Moneda por cuenta**: confirmada, con consolidación referencial en CLP.

No quedan preguntas abiertas bloqueantes para este documento. Los detalles de modelado (identidad, transferencias vinculadas, convención de signos, precisión por moneda, etc.) se resolverán en `DOMAIN_MODEL.md`.

---

## 10. Gobernanza y relación con otros documentos

Este documento se complementa con `PRODUCT_VISION.md`, `DOMAIN_MODEL.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `ROADMAP.md` y `docs/adr/`. Se elabora y aprueba en la rama `docs/project-documentation` antes de fusionarse a `main`; toda modificación sustancial posterior debe quedar registrada en el historial de Git.