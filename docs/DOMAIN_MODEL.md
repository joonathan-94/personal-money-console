# Domain Model — Personal Money Console

> **Estado:** Borrador en revisión (etapa de documentación)  
> **Tipo de documento:** Modelo de dominio  
> **Proyecto:** Personal Money Console  
> **Nombre corto:** Money Console  
> **Última actualización:** Diciembre de 2026

---

## 1. Propósito y alcance del documento

Este documento define el modelo de dominio de **Personal Money Console**: entidades, objetos de valor, agregados, invariantes, reglas de negocio y servicios de dominio necesarios para cumplir los requisitos aprobados en `REQUIREMENTS.md`.

No describe tablas, índices ni migraciones; esos detalles pertenecen a `DATABASE_DESIGN.md`. Tampoco define capas de aplicación, concurrencia, empaquetado ni infraestructura; esos temas pertenecen a `ARCHITECTURE.md`. El dominio debe poder expresarse y probarse sin depender de PySide6, PostgreSQL ni servicios externos.

---

## 2. Relación con otros documentos y trazabilidad

- `PRODUCT_VISION.md`: define el propósito, principios y alcance conceptual.
- `REQUIREMENTS.md`: define requisitos funcionales (`RF`), no funcionales (`RNF`) y criterios de aceptación (`CA`).
- Este documento traduce esos requisitos a un lenguaje ubicuo y a reglas de dominio verificables.
- `ARCHITECTURE.md`: definirá cómo se implementan y orquestan estos conceptos.
- `DATABASE_DESIGN.md`: traducirá entidades, relaciones, precisiones e invariantes a esquema relacional.
- `ROADMAP.md`: ordenará la construcción incremental del dominio y sus casos de uso.

---

## 3. Lenguaje ubicuo y glosario

| Término | Definición |
|---|---|
| **Cuenta** | Contenedor de saldo y movimientos. Puede representar cuenta bancaria, efectivo/alcancía, ahorro, crédito/pasivo u otro. Tiene una unidad monetaria. |
| **Cuenta de activo** | Cuenta cuyo saldo firmado es positivo cuando hay fondos disponibles. |
| **Cuenta de pasivo** | Cuenta cuyo saldo firmado es negativo cuando existe deuda. En UI se presenta como deuda en valor absoluto etiquetado. |
| **Movimiento** | Registro atómico que afecta el saldo de una cuenta. Puede ser ingreso, gasto, ajuste o pierna de transferencia. |
| **Pierna de transferencia** | Movimiento vinculado a una transferencia; representa la salida en origen o la entrada en destino. |
| **Transferencia** | Operación que mueve fondos entre dos cuentas propias, generando dos piernas vinculadas. No es ingreso ni gasto real. |
| **Retiro de efectivo** | Transferencia desde una cuenta bancaria hacia una cuenta de tipo efectivo/alcancía. |
| **Categoría** | Clasificación de gastos asociada a un grupo Kakeibo. Personalizable y desactivable. |
| **Grupo Kakeibo** | Uno de los cuatro grupos fijos: *Survival*, *Optional*, *Culture*, *Extra*. |
| **Presupuesto** | Límite planificado para un período mensual, por grupo Kakeibo o por categoría. |
| **Meta de ahorro** | Objetivo de ahorro con monto y fecha objetivo opcional. Puede asociarse a una cuenta real o ser una meta virtual. |
| **Asignación de meta** | Aporte o retiro registrado contra una meta. Si la meta está asociada a cuenta, se vincula a movimientos/transferencias; si es virtual, es informativa y trazable. |
| **Revisión Kakeibo** | Instancia periódica de reflexión con plantilla fija en MVP. |
| **Recurrente** | Ingreso, gasto o transferencia que se repite. Propone fechas; no registra dinero por sí solo. |
| **Fecha respondida** | Fecha de un recurrente que el usuario confirmó u omitió. No vuelve a proponerse. |
| **Plan del mes** | Ingresos esperados y ahorro deseado de un mes. Lo demás se calcula. |
| **Gasto fijo** | Gasto que viene de un recurrente, pagado o por pagar. |
| **Estado de cuenta** | Lo que una tarjeta reúne entre dos cortes, con su fecha de pago. Se calcula; no se guarda. |
| **Cuota** | Parte de una compra con tarjeta que pide cada estado, sin interés. |
| **Colchón** | Meses que cubre el dinero propio al gasto promedio reciente. |
| **Tasa/indicador** | Registro histórico e inmutable de valor CLP por UF o USD, con fuente y fechas. |
| **Etiqueta** | Clasificación transversal opcional mediante relación muchos-a-muchos con movimientos. |
| **Período** | Mes calendario `YYYY-MM` en zona `America/Santiago`. |
| **Saldo firmado** | Saldo calculado donde activos son positivos y pasivos negativos. |

---

## 4. Convenciones transversales del dominio

### 4.1 Identidad
- Las entidades internas usan identificador `bigint` autoincremental.
- Las entidades exportables o referenciables externamente (cuentas, movimientos, transferencias, categorías, presupuestos, metas, asignaciones, revisiones, tasas, etiquetas) tienen además un `uuid` público.
- El `uuid` permite importaciones idempotentes y referencias estables fuera de la base local.
- Las entidades de auditoría pueden usar solo `bigint`.

### 4.2 Dinero, unidades y precisión
- Todo monto monetario se representa con `Decimal` en Python y tipos `NUMERIC`/`DECIMAL` en persistencia. Queda prohibido `float`.
- Unidades soportadas: `CLP`, `USD`, `UF`.
- `CLP` es moneda corriente principal; `USD` es moneda corriente de referencia; `UF` es unidad de cuenta reajustable, no moneda corriente.
- Precisión lógica por unidad:
  - `CLP`: 0 decimales para presentación y validación de entrada.
  - `USD`: 2 decimales.
  - `UF`: 4 decimales.
- Las tasas/valores se almacenan con precisión de hasta 6 decimales.
- La persistencia podrá usar escala común `NUMERIC(18,4)` para montos y `NUMERIC(18,6)` para tasas, según se concrete en `DATABASE_DESIGN.md`.
- Los cálculos internos conservan precisión decimal suficiente; el redondeo se aplica en presentación o cuando una regla de negocio lo exija, usando `ROUND_HALF_UP` de forma explícita y documentada.
- El formato CLP de presentación es `$500`, `$15.000`, `$1.000.000`.

### 4.3 Signos y saldos
- Los saldos son firmados: activos positivos, pasivos negativos.
- Cada movimiento tiene una dirección relativa al saldo firmado de la cuenta:
  - `INFLOW`: aumenta el saldo firmado.
  - `OUTFLOW`: disminuye el saldo firmado.
- Fórmula base: `saldo = saldo_inicial + suma(INFLOW) - suma(OUTFLOW)`.
- En una cuenta de pasivo, un gasto con tarjeta es `OUTFLOW` y aumenta la deuda (saldo más negativo). Un pago recibido por transferencia es `INFLOW` y reduce la deuda (saldo hacia cero).
- La UI puede capturar deuda como valor positivo, pero el dominio la normaliza a saldo firmado negativo.

### 4.4 Fechas, períodos y zona horaria
- La fecha de un movimiento o transferencia es `DATE` (`occurred_on`).
- Las marcas de auditoría son `TIMESTAMPTZ`.
- La zona horaria de negocio es `America/Santiago`.
- Un período de presupuesto o revisión es `YYYY-MM` y se interpreta en `America/Santiago`.

### 4.5 Historial, edición, soft delete y auditoría
- Los movimientos pueden editarse o eliminarse con confirmación explícita.
- La eliminación de movimientos es lógica mediante `deleted_at`; no se borra físicamente en operación normal.
- Se registran eventos de auditoría (`entity_type`, `entity_id`, `action`, `occurred_at`, `summary`, `changes`) para altas, ediciones, eliminaciones, restauraciones y cambios relevantes. Guardar sin cambios no genera ninguno.
- Cuentas, categorías, metas y etiquetas se desactivan o archivan; no se eliminan si tienen historial.
- Las tasas/indicadores son inmutables: una corrección crea un nuevo registro, no sobrescribe el anterior.
- Los presupuestos de períodos cerrados se conservan históricamente y no se recalculan silenciosamente.

### 4.6 Kakeibo
- Los cuatro grupos Kakeibo son fijos en dominio: `SURVIVAL`, `OPTIONAL`, `CULTURE`, `EXTRA`.
- Las categorías pertenecen a un grupo y son personalizables.
- En MVP existe un nivel de categorías; subcategorías quedan para evolución posterior.
- Los gastos requieren categoría activa. Ingresos, ajustes y piernas de transferencia no requieren categoría Kakeibo.

---

## 5. Agregados, entidades y objetos de valor

### 5.1 Agregado `Account`

**Raíz:** `Account`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública exportable |
| `name` | texto | Obligatorio, no vacío |
| `account_type` | enum | `CHECKING`, `CASH`, `SAVINGS`, `CREDIT`, `OTHER` |
| `nature` | enum | `ASSET`, `LIABILITY`; derivada o validada según tipo |
| `currency` | enum | `CLP`, `USD`, `UF` |
| `initial_balance` | Money firmado | Saldo de apertura en unidad de la cuenta |
| `initial_balance_date` | DATE | Fecha de apertura del saldo |
| `card` | `CardTerms` opcional | Día de corte, día de pago, cupo y porcentaje mínimo. Solo `CREDIT`; el cupo usa la moneda de la cuenta |
| `is_active` | booleano | Desactivación lógica |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría básica |

**Invariantes**
- `name` no vacío.
- `CREDIT` implica `LIABILITY`; `CHECKING`, `CASH`, `SAVINGS` implican `ASSET`; `OTHER` requiere naturaleza explícita.
- `initial_balance` respeta precisión de la unidad.
- No se permiten movimientos nuevos sobre cuentas inactivas; el historial sigue consultable.
- Pueden existir múltiples cuentas `CASH` para billetera, alcancías o sobres físicos.
- El saldo actual no se almacena como verdad absoluta; se calcula desde saldo inicial y movimientos no eliminados.

**Reglas**
- Una cuenta de crédito es cuenta de pasivo simple; los pagos se registran como transferencia desde una cuenta de activo hacia ella.
- Con `card`, sus estados de cuenta se calculan como explica 7.8. Sin `card`, solo se conoce la deuda total.

---

### 5.2 Agregado `Category`

**Raíz:** `Category`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `name` | texto | Obligatorio |
| `kakeibo_group` | enum | `SURVIVAL`, `OPTIONAL`, `CULTURE`, `EXTRA` |
| `is_active` | booleano | Desactivación lógica |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría básica |

**Invariantes**
- `name` no vacío.
- Pertenece a exactamente un grupo Kakeibo.
- Una categoría inactiva no puede asignarse a nuevos gastos; sí conserva historial.
- No se permiten subcategorías en MVP.

---

### 5.3 Agregado `Movement`

**Raíz:** `Movement` para movimientos independientes; las piernas de transferencia pertenecen al agregado `Transfer`.

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `account_id` | referencia a Account | Cuenta afectada |
| `kind` | enum | `INCOME`, `EXPENSE`, `ADJUSTMENT`, `TRANSFER_OUT`, `TRANSFER_IN` |
| `direction` | enum | `INFLOW`, `OUTFLOW` relativo al saldo firmado |
| `amount` | Money positivo | Monto en unidad de la cuenta |
| `occurred_on` | DATE | Fecha del movimiento |
| `description` | texto | Opcional pero recomendado |
| `category_id` | referencia opcional | Obligatoria para `EXPENSE`; nula en transferencias y ajustes |
| `transfer_id` | referencia opcional | Obligatoria en piernas de transferencia |
| `linked_transfer_id` | referencia opcional | Para gasto de comisión asociado a transferencia |
| `exchange_rate_id` | referencia opcional | Snapshot de tasa si se capturó conversión explícita |
| `installments` | entero opcional | De 2 a 48; solo un gasto en una cuenta `CREDIT` |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría |
| `deleted_at` | TIMESTAMPTZ opcional | Soft delete |

**Invariantes**
- `amount > 0` y respeta precisión de la unidad.
- `account_id` debe existir y estar activa al crear; ediciones históricas no reactivan cuentas.
- `EXPENSE` requiere categoría activa y dirección `OUTFLOW` en MVP.
- `INCOME` se registra en cuenta de activo y dirección `INFLOW` en MVP.
- `ADJUSTMENT` puede ser `INFLOW` u `OUTFLOW`, no requiere categoría y no cuenta como ingreso/gasto en reportes.
- Las piernas `TRANSFER_OUT` y `TRANSFER_IN` siempre tienen `transfer_id` y quedan excluidas de reportes de ingreso/gasto real.
- Un movimiento eliminado lógicamente no afecta saldos ni reportes, pero permanece auditable.
- No se permiten montos cero, fechas inválidas ni precisión excedida.

**Reglas de edición**
- Editar un movimiento actualiza `updated_at` y, si algo cambió, genera un evento de auditoría. Sus etiquetas forman parte de él.
- Cambiar categoría, cuenta, monto o fecha debe validar invariantes y consistencia de transferencias asociadas.
- Eliminar una pierna de transferencia directamente no está permitido; se elimina la transferencia completa.

---

### 5.4 Agregado `Transfer`

**Raíz:** `Transfer`  
**Entidades internas:** piernas `Movement` de tipo `TRANSFER_OUT` y `TRANSFER_IN`.

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `from_account_id` | referencia a Account | Cuenta origen |
| `to_account_id` | referencia a Account | Cuenta destino |
| `occurred_on` | DATE | Fecha |
| `source_amount` | Money positivo | Monto en unidad de origen |
| `destination_amount` | Money positivo | Monto en unidad de destino |
| `exchange_rate_id` | referencia opcional | Obligatoria si origen y destino tienen distinta unidad |
| `description` | texto | Opcional |
| `fee_movement_id` | referencia opcional | Gasto separado por comisión |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría |
| `deleted_at` | TIMESTAMPTZ opcional | Soft delete conjunto |

**Invariantes**
- `from_account_id != to_account_id`.
- Ambas cuentas deben existir y estar activas al crear.
- `source_amount > 0`, `destination_amount > 0`.
- Si origen y destino tienen la misma unidad, `source_amount == destination_amount`.
- Si origen y destino tienen distinta unidad, se requiere `exchange_rate_id` inmutable y se conserva el snapshot usado.
- La transferencia genera exactamente dos piernas vinculadas: `TRANSFER_OUT` en origen y `TRANSFER_IN` en destino.
- Las piernas no cuentan como ingreso ni gasto real en reportes; sí afectan saldos.
- Un retiro de efectivo es una transferencia desde cuenta bancaria/activo hacia cuenta `CASH`.
- Una comisión, si existe, se registra como movimiento `EXPENSE` separado vinculado mediante `linked_transfer_id` y `fee_movement_id`; sí cuenta como gasto real.
- Eliminar una transferencia aplica soft delete a ambas piernas y, si corresponde, al gasto de comisión vinculado, con confirmación explícita.
- No se permiten transferencias a la misma cuenta, montos negativos ni cuentas inactivas.

---

### 5.5 Agregado `Budget`

**Raíz:** `Budget`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `period` | `YYYY-MM` | Período en `America/Santiago` |
| `scope_type` | enum | `GROUP`, `CATEGORY` |
| `kakeibo_group` | enum opcional | Obligatorio si `scope_type = GROUP` |
| `category_id` | referencia opcional | Obligatoria si `scope_type = CATEGORY` |
| `planned_amount` | Money positivo | Monto planificado |
| `currency` | enum | `CLP` por defecto en MVP; admite unidad configurada |
| `status` | enum | `OPEN`, `CLOSED` |
| `closed_actual_amount` | Money opcional | Gasto real guardado al cerrar; nulo si está abierto |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría |

**Invariantes**
- `planned_amount > 0`.
- Un presupuesto tiene exactamente un alcance: grupo o categoría.
- No pueden coexistir dos presupuestos activos para el mismo período y alcance.
- Períodos cerrados conservan su histórico y no se recalculan silenciosamente.
- El avance se calcula desde gastos reales del período; las transferencias y ajustes no cuentan como gasto.
- Si el presupuesto está en unidad distinta de CLP, la conversión para consolidación respeta las reglas históricas de tasas.

**Reglas**
- Se permite editar presupuestos de períodos abiertos.
- Solo se cierra un período terminado; al cerrarlo, el presupuesto queda histórico y conserva su gasto real.
- Reabrir un período es una acción explícita que descarta ese gasto y lo vuelve a calcular.
- Un gasto en otra moneda se convierte con la tasa vigente en su fecha; si no existe, se informa y no se suma.
- Alertas visuales se derivan de porcentaje de uso y umbral configurable; no son un estado persistido obligatorio.

---

### 5.6 Agregado `SavingsGoal`

**Raíz:** `SavingsGoal`  
**Entidad interna:** `GoalAllocation`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `name` | texto | Obligatorio |
| `target_amount` | Money positivo | Objetivo en unidad de la meta |
| `currency` | enum | `CLP`, `USD`, `UF` |
| `target_date` | DATE opcional | Fecha objetivo |
| `account_id` | referencia opcional | Cuenta real asociada; nula si meta virtual |
| `status` | enum | `ACTIVE`, `ACHIEVED`, `ARCHIVED`, `CLOSED` |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría |

**GoalAllocation**

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `goal_id` | referencia a SavingsGoal | Meta |
| `movement_id` | referencia opcional | Movimiento o pierna vinculada si meta asociada a cuenta |
| `direction` | enum | `CONTRIBUTION`, `WITHDRAWAL` |
| `amount` | Money positivo | Monto en unidad de la meta |
| `occurred_on` | DATE | Fecha |
| `note` | texto opcional | Nota |
| `created_at` | TIMESTAMPTZ | Auditoría |

**Invariantes**
- `target_amount > 0`.
- Si `account_id` está presente, la meta se asocia a una cuenta real y las asignaciones deben vincularse a movimientos/transferencias trazables sobre esa cuenta.
- Si `account_id` es nula, la meta es virtual: las asignaciones son informativas y no crean saldo ni cuenta ficticia.
- Una asignación `CONTRIBUTION` aumenta el avance; `WITHDRAWAL` lo disminuye.
- El avance no puede duplicar saldos: una meta asociada a cuenta no crea un saldo paralelo; una meta virtual no afecta saldos reales.
- Una meta archivada o cerrada conserva historial y no acepta nuevas asignaciones.
- Un movimiento puede respaldar varias asignaciones, siempre que su suma no supere el monto del movimiento.
- Eliminar o restaurar un movimiento hace lo mismo con sus asignaciones; no se permite otro cambio que lo deje sin respaldarlas.
- `ACTIVE` y `ACHIEVED` se actualizan solos según lo ahorrado.
- Pueden existir múltiples vehículos de ahorro: cuentas de ahorro reales, cuentas `CASH`/alcancía y metas virtuales.

---

### 5.7 Agregado `KakeiboReview`

**Raíz:** `KakeiboReview`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `period` | `YYYY-MM` | Período revisado |
| `reviewed_on` | DATE | Fecha de revisión |
| `summary` | texto | Resumen del período |
| `what_worked` | texto | Qué funcionó |
| `what_to_improve` | texto | Qué mejorar |
| `savings_reflection` | texto | Reflexión de ahorro |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría |

**Invariantes**
- En MVP existe como máximo una revisión por período.
- La plantilla de campos es fija en MVP.
- La revisión queda asociada al período y conserva historial.
- Puede editarse siempre, también con los presupuestos del mes cerrados; cada cambio genera auditoría con los campos modificados, sin copiar su contenido.
- Requiere al menos una respuesta y no admite meses futuros ni una fecha de revisión anterior al mes.
- Eliminar una revisión es definitivo y requiere confirmación explícita.
- El resumen comparativo (ingresos, gastos por grupo, aportes a metas y presupuestos superados) se calcula al consultarlo; no se guarda.
- Plantillas configurables y recordatorios quedan para Post-MVP.

---

### 5.8 Agregado `ExchangeRate`

**Raíz:** `ExchangeRate`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `rate_type` | enum | `UF`, `USD` |
| `value_clp` | Decimal positivo | Valor en CLP por unidad |
| `effective_date` | DATE | Fecha de vigencia |
| `fetched_at` | TIMESTAMPTZ | Fecha de consulta o registro |
| `source` | texto | Fuente, p. ej. manual o API configurada |
| `is_manual` | booleano | Distingue ingreso manual de consulta externa |
| `created_at` | TIMESTAMPTZ | Auditoría |

**Invariantes**
- `value_clp > 0`.
- `rate_type` solo `UF` o `USD`.
- El registro es inmutable: una corrección crea un nuevo registro.
- Toda conversión histórica que se conserve debe referenciar el `ExchangeRate` usado.
- La tasa vigente para una fecha se resuelve por `effective_date <= fecha`, priorizando la fecha de vigencia más reciente y, en empate, el registro más reciente.
- Actualizar o consultar una tasa nueva no modifica movimientos, transferencias, presupuestos ni reportes históricos ya registrados.
- La consulta externa es explícita y bajo demanda; si falla, se permite ingreso manual. El proveedor concreto se definirá en `ARCHITECTURE.md`/ADR.

---

### 5.9 `Tag` y relación `MovementTag`

**Raíz:** `Tag`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad interna |
| `uuid` | UUID | Identidad pública |
| `name` | texto | Obligatorio, normalizado |
| `is_active` | booleano | Desactivación lógica |
| `created_at`, `updated_at` | TIMESTAMPTZ | Auditoría |

**Relación `MovementTag`**
- Muchos-a-muchos entre `Movement` y `Tag`.
- Una etiqueta inactiva no se asigna a nuevos movimientos; conserva historial.
- Las etiquetas son opcionales y transversales; no reemplazan categoría Kakeibo.

---

### 5.10 `AuditEvent`

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `id` | bigint | Identidad |
| `entity_type` | texto | Tipo de entidad afectada |
| `entity_id` | bigint/UUID | Identidad afectada |
| `action` | texto | `CREATE`, `UPDATE`, `SOFT_DELETE`, `RESTORE`, `DEACTIVATE`, `ARCHIVE`, etc. |
| `occurred_at` | TIMESTAMPTZ | Fecha/hora |
| `summary` | texto | Resumen legible del cambio |
| `changes` | mapa opcional | Cada campo del registro, con su valor anterior y el nuevo; son iguales si no cambió |

**Invariantes**
- Append-only en operación normal.
- No reemplaza soft delete ni historial de tasas; los complementa.
- Desde la 0.6.0 guarda el registro completo, antes y después, así que se entiende por sí solo aunque ese registro cambie otra vez o se borre. Las cuentas, categorías, metas y etiquetas constan por su nombre de ese momento. De las reflexiones Kakeibo solo consta qué respuesta cambió.
- Los datos que no guardaron los eventos más antiguos se completan al leerlos con los valores actuales, y se indica.
- No se requiere auditoría de nivel empresarial: no hay firmas ni protección frente a quien tenga acceso directo a la base.

---

### 5.11 Agregado `RecurringItem` (0.6.0)

**Raíz:** `RecurringItem`. **Entidad interna:** `ResolvedDate`.

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `name`, `amount` | texto, `Money` | Obligatorios; monto mayor que cero en la moneda de la cuenta |
| `kind` | `RecurringKind` | Un gasto lleva categoría; una transferencia, segunda cuenta |
| `frequency`, `starts_on` | `Frequency`, fecha | Definen todas las fechas |
| `ends_on` | fecha opcional | Incluida; no anterior a `starts_on` |
| `resumed_on`, `is_active` | fecha, booleano | Pausa sin acumular fechas |

**Invariantes**
- Las fechas se calculan siempre desde `starts_on`: un mes corto usa su último día y no altera los siguientes.
- Las fechas se generan de a una, solo hasta donde se muestran. Las de varios recurrentes se unen en orden con `heapq.merge`.
- Una fecha tiene como máximo una respuesta. Confirmarla crea el movimiento o la transferencia en la misma transacción.
- Las fechas sin respuesta dejan de proponerse después de un año.
- Editar o eliminar un recurrente no modifica movimientos ya registrados.

---

### 5.12 Agregado `MonthlyPlan` (0.6.0)

| Campo | Tipo de dominio | Regla |
|---|---|---|
| `period` | `Period` | Único |
| `expected_income` | `Money` | Mayor que cero |
| `savings_target` | `Money` | Entre cero y `expected_income`, en la misma moneda |

**Cálculos** (`domain/monthly_plan.py`, sin acceso a datos)
- `guide_spending`: lo que quedaba al empezar el día, dividido por los días que faltan contando hoy. Redondea hacia abajo, así las partes nunca suman más de lo que hay.
- `project_expense`: gastos fijos, más lo no fijo hasta hoy llevado al mes completo, más lo registrado con fecha futura. Antes del día 7 no estima.
- `months_covered`: dinero propio dividido por el gasto mensual promedio. Un mes cuenta si sus registros empiezan a más tardar el día 7.

El plan guarda solo lo que decide el usuario; los gastos fijos y lo gastado se leen cada vez de recurrentes y movimientos.

---

## 6. Objetos de valor y enumeraciones

### 6.1 `Money`
- `amount`: `Decimal` (puede ser positivo para montos de movimiento o firmado para saldos).
- `unit`: `CLP`, `USD`, `UF`.
- Valida precisión lógica por unidad.
- No usa `float`.
- Operaciones permitidas: suma/resta entre misma unidad; conversión explícita usando `ExchangeRate`; comparación; redondeo explícito.

### 6.2 `Period`
- Representa `YYYY-MM` en `America/Santiago`.
- Se usa en presupuestos y revisiones Kakeibo.
- Define límites de fecha del período para cálculo de avance.

### 6.3 `RateSnapshot`
- Referencia a `ExchangeRate` usado en una conversión o transferencia cross-currency.
- Conserva `exchange_rate_id`, valor, fuente, `effective_date` y `fetched_at` al momento de la operación.

### 6.4 Enumeraciones principales
- `AccountType`: `CHECKING`, `CASH`, `SAVINGS`, `CREDIT`, `OTHER`.
- `AccountNature`: `ASSET`, `LIABILITY`.
- `CurrencyUnit`: `CLP`, `USD`, `UF`.
- `MovementKind`: `INCOME`, `EXPENSE`, `ADJUSTMENT`, `TRANSFER_OUT`, `TRANSFER_IN`.
- `MovementDirection`: `INFLOW`, `OUTFLOW`.
- `KakeiboGroup`: `SURVIVAL`, `OPTIONAL`, `CULTURE`, `EXTRA`.
- `BudgetScope`: `GROUP`, `CATEGORY`.
- `BudgetStatus`: `OPEN`, `CLOSED`.
- `GoalStatus`: `ACTIVE`, `ACHIEVED`, `ARCHIVED`, `CLOSED`.
- `AllocationDirection`: `CONTRIBUTION`, `WITHDRAWAL`.
- `ExchangeRateType`: `UF`, `USD`.
- `RecurringKind`: `INCOME`, `EXPENSE`, `TRANSFER`.
- `Frequency`: `WEEKLY`, `MONTHLY`, `YEARLY`.
- `ResolutionStatus`: `CONFIRMED`, `SKIPPED`.

---

## 7. Reglas y servicios de dominio

### 7.1 Cálculo de saldos
- **Servicio:** `BalanceCalculator`.
- Calcula saldo firmado por cuenta: saldo inicial + sumatoria de `INFLOW` - sumatoria de `OUTFLOW`, excluyendo movimientos con `deleted_at`.
- Para cuentas de pasivo, el saldo firmado es negativo cuando hay deuda.
- La UI presenta deuda como valor absoluto etiquetado.
- La consolidación en CLP usa tasas según regla de reporte: dashboard con última tasa disponible; reportes históricos con tasa vigente a la fecha del movimiento o snapshot almacenado.
- El consolidado del dashboard suma los saldos de las cuentas activas y de las inactivas que aún tienen dinero o deuda.
- Un monto sin tasa vigente a su fecha no se incluye en los totales y se informa aparte; nunca se convierte con una tasa posterior.
- Cada reporte conserva período, filtros, moneda y tasas usadas, también al exportarlo.
- Los ingresos no tienen categoría: un reporte filtrado por grupo Kakeibo o categoría contiene solo gastos y omite las metas.
- El avance de metas de un reporte considera las asignaciones hasta su fecha final.

### 7.2 Registro de transferencias y retiros
- **Servicio:** `TransferService` o caso de uso de dominio.
- Crea `Transfer` y dos piernas `Movement` de forma atómica.
- Valida cuentas activas, cuentas distintas, montos positivos y consistencia de unidades.
- Si hay cambio de unidad, exige `ExchangeRate` y conserva `RateSnapshot`.
- Si hay comisión, crea movimiento `EXPENSE` separado vinculado a la transferencia.
- Un retiro de efectivo se modela como transferencia hacia cuenta `CASH`.
- No permite eliminar una pierna aislada.

### 7.3 Conversión y consolidación
- **Servicio:** `CurrencyConversionService`.
- Convierte entre CLP, USD y UF en ambos sentidos usando `ExchangeRate` inmutable.
- No recalcula movimientos históricos al registrar tasas nuevas.
- UF se trata como unidad reajustable con precisión de 4 decimales.
- Las conversiones explícitas conservan `RateSnapshot`.
- La consulta externa de tasas es un servicio de aplicación/infraestructura; el dominio solo registra y valida `ExchangeRate`.

### 7.4 Presupuestos
- **Servicio:** `BudgetProgressCalculator`.
- Suma gastos reales del período y alcance, excluyendo transferencias, ajustes y movimientos eliminados.
- Calcula planificado, real, diferencia y porcentaje de uso.
- Determina alerta según umbral configurable.
- No modifica presupuestos cerrados.

### 7.5 Metas de ahorro
- **Servicio:** `GoalProgressCalculator`.
- Calcula avance desde `GoalAllocation`: contribuciones menos retiros.
- Para meta asociada a cuenta, valida vínculo con movimientos/transferencias trazables.
- Para meta virtual, no afecta saldos reales.
- Evita doble conteo en consolidación.

### 7.6 Revisión Kakeibo
- **Servicio:** `KakeiboReviewService`.
- Valida período, unicidad en MVP y campos fijos.
- Asocia la revisión al período y conserva historial.
- Puede obtener resumen comparativo básico del período para mostrar en UI.

### 7.7 Importación/exportación y validación de dominio
- Las importaciones deben validar invariantes de dominio antes de persistir.
- El `uuid` público permite detectar duplicados e idempotencia.
- JSON estructurado incluye versión de esquema y metadatos.
- CSV valida referencias, unidades, precisión y duplicados.
- Una importación CSV es todo o nada: una sola fila con errores impide importar el archivo.
- Importar CSV solo agrega: lo que ya existe se omite y nunca se modifica.
- Un movimiento es duplicado si existe su `uuid`, aunque esté eliminado. Sin `uuid`, lo es si coincide su contenido; cada movimiento guardado cuenta como duplicado de una sola fila, porque dos gastos iguales el mismo día son válidos.
- Cuentas y categorías son duplicadas si existe su `uuid` o su nombre.
- Las transferencias no se importan desde CSV, porque exigen sus dos piernas; las comisiones se importan como gastos independientes.
- TXT en MVP es exportación legible; importación de cartolas queda Post-MVP.

### 7.8 Estados de una tarjeta (0.6.0)
Módulo `domain/credit_card.py`, sin acceso a datos.
- `CardTerms.statement_of`: el estado que incluye una fecha. Va del día siguiente al corte anterior hasta el corte, incluido. Se paga en el mismo mes si el día de pago es posterior al de corte; si no, en el siguiente. Un día que el mes no tiene pasa a ser el último.
- `CardEntry`: una compra suma y un pago resta. En cuotas, cada estado pide `monto / cuotas` redondeado hacia abajo, y la primera cuota incluye la diferencia.
- `review_card` parte de la deuda total. Resta lo que entra después del último corte y así obtiene lo que falta pagar. Por eso todo pago cubre primero lo más antiguo y basta leer desde el último estado cerrado, más las compras en cuotas de los últimos 48 meses.
- Siempre se cumple: por pagar + próximo estado + estados posteriores = deuda, salvo que haya saldo a favor.
- La deuda inicial entra en el estado de su fecha. Un corte cuenta como cerrado al día siguiente.

### 7.9 Sugerencias y avisos (0.6.0)
Módulos `domain/habits.py`, `domain/doubts.py` y `domain/text.py`, sin acceso a datos. Dos textos se comparan sin acentos, mayúsculas ni signos.

**Lo habitual (`Habits`)**, a partir de los últimos 5.000 movimientos con descripción de dos años:
- Agrupa los de igual descripción. Cada uno pesa la mitad que otro 90 días más nuevo, así que una costumbre nueva reemplaza pronto a la anterior.
- `complete`: las palabras conocidas están ordenadas, y una búsqueda binaria encuentra las que empiezan como lo escrito.
- `recall`: propone la categoría y la cuenta que reúnan el 60 % del peso, y el último monto si al menos la mitad de los recientes repite el anterior. Para una descripción nueva, la categoría en la que coincida el 75 % de las parecidas, sin contar números ni palabras como «de» o «con».

**Lo que puede ser un error**; el usuario decide:
- `find_repeated`: mismo monto y una descripción equivalente, con tres días de diferencia como máximo. Sin descripción, solo el mismo día, cuenta y categoría. Si ya hubo dos así de cercanos, es una costumbre y no se pregunta.
- `find_usual`: un monto que supera a la vez el triple de la mediana, la mediana más cuatro desviaciones medianas y 1,25 veces el mayor. La mediana no se altera por un gasto excepcional. Exige cinco movimientos con esa descripción u ocho de su categoría.
- `find_pending`: una fecha sin responder de un recurrente parecido, a siete días como máximo.

El servicio pregunta después de escribir el movimiento y antes de confirmar la transacción (`NeedsConfirmationError`): si el usuario no insiste, no queda rastro.

---

## 8. Invariantes globales

1. Todo monto usa `Decimal`/`NUMERIC`; nunca `float`.
2. CLP se presenta con 0 decimales y formato `$15.000`; USD 2; UF 4; tasas hasta 6.
3. Los saldos son firmados: activos positivos, pasivos negativos.
4. Las transferencias internas no son ingreso ni gasto real.
5. Un retiro de efectivo es transferencia hacia cuenta `CASH`.
6. Las cuentas de crédito son pasivos. El corte y el pago son opcionales, y las cuotas no cambian el gasto ni el saldo.
7. Los gastos requieren categoría activa; las categorías pertenecen a un grupo Kakeibo fijo.
8. Las tasas/indicadores son inmutables y no alteran históricos.
9. La consulta externa de tasas es explícita, bajo demanda y opcional; el ingreso manual siempre está disponible.
10. Los movimientos eliminados son soft delete y no afectan saldos/reportes.
11. Las metas asociadas a cuenta no duplican saldos; las virtuales no crean cuentas ficticias.
12. Presupuestos y revisiones usan período `YYYY-MM` en `America/Santiago`.
13. Etiquetas son opcionales y no reemplazan categoría Kakeibo.
14. Solo existen movimientos confirmados en MVP; no hay estados pendientes/planificados.
15. El saldo inicial es apertura, no ingreso.

---

## 9. Eventos de dominio (planificados, no implementados)

Son candidatos para trazabilidad y pruebas; no implican infraestructura de eventos en MVP:

- `AccountCreated`, `AccountDeactivated`
- `MovementCreated`, `MovementUpdated`, `MovementSoftDeleted`, `MovementRestored`
- `TransferRegistered`, `TransferSoftDeleted`
- `BudgetExceeded`, `BudgetClosed`
- `GoalContributionRegistered`, `GoalAchieved`, `GoalArchived`
- `KakeiboReviewCompleted`
- `ExchangeRateRegistered`
- `ImportValidated`, `BackupRestored`

---

## 10. Trazabilidad con requisitos

| Área de requisitos | Agregados/servicios principales |
|---|---|
| Configuración y arranque | Configuración de aplicación; diagnóstico de BD; no es núcleo de dominio |
| Cuentas | `Account`, `BalanceCalculator` |
| Movimientos | `Movement`, `AuditEvent` |
| Sugerencias y avisos | `Habits`, `find_repeated`, `find_usual`, `find_pending` |
| Transferencias y retiros | `Transfer`, `Movement` (piernas), `TransferService` |
| Categorías Kakeibo | `Category`, `KakeiboGroup` |
| Presupuestos | `Budget`, `BudgetProgressCalculator` |
| Metas de ahorro | `SavingsGoal`, `GoalAllocation`, `GoalProgressCalculator` |
| Revisión Kakeibo | `KakeiboReview`, `KakeiboReviewService` |
| Dashboard/reportes | `BalanceCalculator`, `BudgetProgressCalculator`, `GoalProgressCalculator`, `CurrencyConversionService` |
| Importación/exportación | Validación de invariantes, `uuid`, JSON/CSV/TXT |
| CLP/USD/UF | `Money`, `ExchangeRate`, `RateSnapshot`, `CurrencyConversionService` |
| Respaldos/mantenimiento | `AuditEvent`, validación de restauración; infraestructura en `ARCHITECTURE.md` |

---

## 11. Decisiones aprobadas y límites del MVP

- Identidad interna `bigint` + `uuid` público exportable.
- Transferencias con dos piernas vinculadas y `Transfer` como agregado.
- Efectivo/alcancías como cuentas `CASH` múltiples.
- Metas asociadas a cuenta o virtuales; sin doble conteo.
- Saldos firmados; pasivos negativos y UI con etiqueta de deuda.
- Precisión CLP 0, USD 2, UF 4; tasas 6; `ROUND_HALF_UP` explícito.
- Tasas inmutables con fuente, vigencia y fecha de consulta.
- Revisión Kakeibo con plantilla fija en MVP.
- Categorías de un nivel bajo cuatro grupos fijos.
- Período mensual `YYYY-MM` en `America/Santiago`.
- Soft delete en movimientos + auditoría simple; desactivación/archivo en catálogos.
- Comisiones de transferencia como gasto separado vinculado.
- Dashboard con última tasa; reportes históricos con tasa de fecha/snapshot.
- UF soportada en modelo; UI MVP enfocada en CLP y referencias UF/USD.
- Etiquetas opcionales M:N.
- Solo movimientos confirmados.
- Saldo inicial como apertura, no ingreso.
- Fechas de movimiento `DATE`; auditoría `TIMESTAMPTZ`.

No quedan preguntas bloqueantes para este documento. Los detalles de tablas, índices, restricciones SQL, migraciones y elección concreta de proveedor de indicadores se resolverán en `DATABASE_DESIGN.md`, `ARCHITECTURE.md` y ADR.

---

## 12. Gobernanza y relación con otros documentos

Este documento se complementa con `PRODUCT_VISION.md`, `REQUIREMENTS.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `ROADMAP.md` y `docs/adr/`. Se elabora y aprueba en la rama `docs/project-documentation` antes de fusionarse a `main`; toda modificación sustancial posterior debe quedar registrada en el historial de Git.