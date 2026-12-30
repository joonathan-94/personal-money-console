# Roadmap — Personal Money Console

> **Estado:** 1.0.0 (MVP y versiones posteriores implementados)  
> **Tipo de documento:** Hoja de ruta de desarrollo  
> **Proyecto:** Personal Money Console  
> **Nombre corto:** Money Console  
> **Última actualización:** Diciembre de 2026

---

## 1. Propósito y alcance del documento

Este documento define la secuencia de construcción de **Personal Money Console** desde el cierre de la etapa documental hasta la finalización del MVP. Describe fases, objetivos, entregables, dependencias, criterios de cierre y tamaño relativo de cada etapa, además de hitos de portafolio, riesgos, estrategia Git por fase y la evolución posterior al MVP.

No repite requisitos, dominio, arquitectura ni diseño de base de datos: referencia los documentos aprobados. No incluye fechas calendario ni estimaciones en horas; usar tamaño relativo (`S`, `M`, `L`) es más honesto y útil para un proyecto personal.

---

## 2. Relación con otros documentos

- `PRODUCT_VISION.md`: propósito, principios y alcance conceptual.
- `REQUIREMENTS.md`: requisitos funcionales, no funcionales y criterios de aceptación.
- `DOMAIN_MODEL.md`: entidades, invariantes y reglas de negocio.
- `ARCHITECTURE.md`: capas, persistencia, concurrencia, configuración, entorno, empaquetado y CI.
- `DATABASE_DESIGN.md`: esquema relacional, migraciones y *seeds*.
- Este documento: orden, dependencias y criterios de cierre de cada fase.
- `docs/adr/`: decisiones arquitectónicas registradas.

---

## 3. Enfoque de construcción

1. **Vertical slices desde F1.** Después de la base técnica (F0), cada fase entrega una capacidad funcional end-to-end: dominio, persistencia, aplicación, UI y pruebas. Esto reduce el riesgo de integración tardía y permite hitos demostrables de portafolio en el camino.
2. **Sin fechas, sí tamaño relativo.** Cada fase se etiqueta como `S` (pequeña), `M` (mediana) o `L` (grande). Las estimaciones en horas envejecen mal para proyectos personales.
3. **Cada fase es una rama con PR a `main` y squash merge.** Commits convencionales (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`) en inglés.
4. **Definition of Done común por fase:**
   - Código de la fase implementado según dominio y arquitectura.
   - Pruebas unitarias de dominio y aplicación cuando aplique.
   - Pruebas de integración con PostgreSQL real cuando aplique.
   - Pruebas mínimas de UI si aportan valor.
   - `ruff check` y `ruff format --check` limpios.
   - CI verde.
   - `README.md` actualizado si cambian instrucciones de uso o instalación.
   - ADR nuevo si la fase introduce una decisión técnica relevante no cubierta.
5. **Prerrequisito:** la Fase 0 arranca solo después del merge del PR documental actual (`docs/project-documentation`) a `main`. Este PR incluye `PRODUCT_VISION.md`, `REQUIREMENTS.md`, `DOMAIN_MODEL.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, este `ROADMAP.md`, los ADR `0001`–`0006` y la actualización final de `README.md`.

---

## 4. Fases del MVP

### F0 — Base técnica y esqueleto

- **Objetivo:** dejar el repositorio y el paquete técnicamente listos para construir funcionalidades con calidad, CI y diagnóstico local.
- **Depende de:** cierre documental en `main`.
- **Tamaño:** `M`.

**Entregables**
- Estructura `src/money_console/` con subpaquetes `config`, `domain`, `application`, `infrastructure`, `presentation`.
- `pyproject.toml`, Ruff, Pytest, `.gitignore`, `.env.example`.
- Carga de configuración (`config.toml` + variables de entorno), logging rotativo y `bootstrap.py` con composition root manual.
- `Engine`/`sessionmaker` SQLAlchemy con Psycopg 3; modo diagnóstico cuando PostgreSQL no responde; diálogo de configuración de conexión.
- Alembic configurado y migración inicial completa `0001_initial_schema.py` según `DATABASE_DESIGN.md`.
- CI básico: lint + pruebas unitarias.
- Smoke de empaquetado mínimo con PyInstaller `--onedir` (ventana vacía que arranca y cierra correctamente).
- Documentación de arranque técnico en `README.md`, incluyendo creación manual de rol y bases `money_console_dev` / `money_console_test` (vía pgAdmin o `psql`).
- Estructura base de `audit_events` y del servicio de auditoría.

**Criterios de cierre**
- `ruff check` y `ruff format --check` limpios; CI verde.
- Pruebas unitarias mínimas pasan.
- Migración aplicada correctamente en `money_console_dev` y `money_console_test`.
- Modo diagnóstico funciona sin PostgreSQL disponible, sin cierre abrupto.
- Smoke de empaquetado arranca en Windows.
- `README.md` contiene pasos reproducibles de puesta en marcha.

---

### F1 — Cuentas, categorías, etiquetas y `base_seed`

- **Objetivo:** gestionar los catálogos base del dominio y dejar el sistema en condiciones de operar con datos mínimos.
- **Depende de:** F0.
- **Tamaño:** `M`.

**Entregables**
- Entidades y agregados `Account`, `Category`, `Tag` con reglas de dominio (naturaleza, precisión inicial, unicidad normalizada, desactivación).
- Repositorios y casos de uso CRUD con auditoría básica en altas/ediciones/desactivaciones.
- UI de gestión de cuentas, categorías y etiquetas.
- Pantalla de ajustes generales (moneda base, formato CLP, preferencias iniciales).
- `base_seed` idempotente con las categorías iniciales sugeridas; ejecutable desde onboarding/ajustes y desde comando de mantenimiento.
- CI con job de integración PostgreSQL 18 (service container).

**Criterios de cierre**
- CRUD funcional y probado para cuentas, categorías y etiquetas.
- Reglas de dominio verificadas en unitarios e integración (`CREDIT` ⇒ `LIABILITY`, unicidad de nombre normalizado, etc.).
- `base_seed` idempotente comprobado; reejecución no duplica ni sobrescribe cambios del usuario.
- Pantalla de ajustes operativa.
- CI con integración verde.

---

### F2 — Monedas y tasas

- **Objetivo:** registrar, consultar explícitamente y usar tasas UF/USD sin romper el historial.
- **Depende de:** F1.
- **Tamaño:** `M`.

**Entregables**
- `ExchangeRate` inmutable con fuente, `effective_date`, `fetched_at`, `is_manual`.
- Ingreso manual de tasas (siempre disponible, sin conexión).
- Consulta externa explícita bajo demanda con `MindicadorRateProvider` (`httpx`, timeout configurable, sin reintentos automáticos) y confirmación previa.
- Fallback a ingreso manual cuando falla o no hay red.
- Resolución de tasa vigente por fecha y `RateSnapshot` para conversiones explícitas.
- `FakeRateProvider` para pruebas.
- UI de tasas: histórico, ingreso manual y acción explícita de consulta.

**Criterios de cierre**
- Ingreso manual y consulta externa explícita funcionan y están probados.
- Resolución de tasa vigente probada con múltiples registros y fechas.
- Histórico inmutable verificado: registrar nueva tasa no modifica registros previos.
- Snapshot usado en conversiones explícitas queda trazable.
- Manejo de error de red sin bloquear el flujo.

---

### F3 — Movimientos

- **Objetivo:** registrar ingresos, gastos y ajustes con precisión, filtros, registro rápido, soft delete y auditoría.
- **Depende de:** F1, F2.
- **Tamaño:** `L`.

**Entregables**
- `Movement` con `INCOME`, `EXPENSE`, `ADJUSTMENT`; validaciones de monto, precisión por moneda, cuenta activa y categoría obligatoria para gasto.
- Soft delete con confirmación, restauración y auditoría simple.
- Filtros combinables: fecha, cuenta, tipo, categoría, grupo Kakeibo, texto y rango de monto.
- Registro rápido con atajos de teclado y valores por defecto configurables.
- Cálculo de saldos por cuenta (`BalanceCalculator`) y presentación en UI.
- Lógica de dominio que excluye `ADJUSTMENT` de totales de ingreso/gasto en reportes (aunque los reportes formales lleguen en F7).
- UI de listado, formulario y detalle de movimientos.

**Criterios de cierre**
- CRUD de movimientos completo con confirmación y soft delete.
- Precisión y restricciones verificadas en unitarios e integración.
- Saldos calculados coinciden con casos de prueba.
- Filtros combinables y búsqueda funcionan.
- Registro rápido operativo.
- Auditoría registrada para altas, ediciones y eliminaciones.
- Suite de pruebas de dominio e integración para movimientos.

---

### F4 — Transferencias y retiros de efectivo

- **Objetivo:** mover fondos entre cuentas propias con trazabilidad total, soporte multimoneda y comisiones separadas.
- **Depende de:** F3.
- **Tamaño:** `L`.

**Entregables**
- Agregado `Transfer` con dos piernas vinculadas (`TRANSFER_OUT`, `TRANSFER_IN`) en transacción única.
- Comisión como `EXPENSE` separado vinculado a la transferencia.
- Retiro de efectivo como transferencia hacia cuenta `CASH`.
- Multimoneda con `ExchangeRate` y snapshot inmutable.
- Prohibiciones: misma cuenta, cuentas inactivas, piernas aisladas.
- UI de transferencias y retiros.
- Confirmación de que las transferencias no cuentan como ingreso ni gasto real en totales.

**Criterios de cierre**
- Transferencia crea exactamente dos piernas y actualiza saldos consistentemente.
- Comisión modelada como gasto separado y vinculada.
- Multimoneda con tasa snapshot funciona y queda trazable.
- Retiro de efectivo modelado correctamente.
- Transferencias excluidas de totales de ingreso/gasto real.
- No se permite eliminar una pierna aislada.
- Pruebas exhaustivas de invariantes y rollback transaccional.

---

### F5 — Presupuestos y metas de ahorro

- **Objetivo:** planificar y seguir presupuestos mensuales y metas de ahorro con vehículos reales o virtuales.
- **Depende de:** F3, F4.
- **Tamaño:** `M`.

**Entregables**
- `Budget` por grupo Kakeibo o por categoría, en período `YYYY-MM` con zona `America/Santiago`.
- Cálculo de avance y alertas visuales configurables.
- Conservación de presupuestos de períodos cerrados sin recálculo silencioso.
- `SavingsGoal` con asociación opcional a cuenta real o comportamiento virtual.
- `GoalAllocation` con contribuciones y retiros trazables; meta asociada a cuenta exige movimiento; meta virtual no crea cuenta ficticia.
- Prevención de doble conteo en consolidación.
- UI de presupuestos y metas.

**Criterios de cierre**
- CRUD funcional de presupuestos y metas.
- Cálculo de avance correcto verificado con casos límite.
- Alertas visuales funcionan con umbrales configurables.
- Asignaciones trazables y sin doble conteo.
- Períodos cerrados conservan histórico.
- Pruebas de dominio e integración.

---

### F6 — Revisión Kakeibo

- **Objetivo:** ofrecer la revisión periódica estructurada con plantilla fija en MVP.
- **Depende de:** F5.
- **Tamaño:** `S`.

**Entregables**
- `KakeiboReview` con período único, plantilla fija de campos (`summary`, `what_worked`, `what_to_improve`, `savings_reflection`) y fecha de revisión.
- Historial conservado y editable, con auditoría de cada cambio.
- Resumen comparativo básico del período revisado para mostrar en UI.
- UI de revisión y consulta histórica.

**Criterios de cierre**
- CRUD de revisión funcional.
- Unicidad por período verificada.
- Historial conservado tras edición.
- Resumen comparativo básico funcional.
- Pruebas de dominio e integración.

---

### F7 — Dashboard, reportes e import/export

- **Objetivo:** dar visibilidad al estado financiero y permitir intercambio/respaldo de datos.
- **Depende de:** F3, F4, F5, F6.
- **Tamaño:** `L`.

**Entregables**
- Dashboard inicial: saldos por cuenta, consolidado en CLP, ingresos/gastos del período, avance de presupuestos y metas, accesos rápidos.
- Reportes filtrables por período, cuenta, grupo Kakeibo y categoría, con metadatos reproducibles.
- Gráficos básicos con Matplotlib (reemplazado por Qt en la versión 0.2.0, ADR-0007): evolución de gastos/ingresos, distribución por grupo Kakeibo, avance de metas.
- Exportación a CSV, JSON y TXT legible.
- Importación CSV validada con detección de duplicados y rollback ante error.
- Respaldo y restauración JSON completa con `schema_version`, `app_version`, `exported_at` y validación previa; exportación de seguridad automática del estado actual antes de restaurar.
- Confirmación explícita en todas las operaciones destructivas y de restauración.

**Criterios de cierre**
- Dashboard funcional con datos reales y tiempos de respuesta fluidos.
- Gráficos generados en worker threads sin bloquear UI.
- Export/import CSV probado con casos válidos, duplicados y errores.
- Backup/restore JSON probado con rollback completo ante error.
- Reportes reproducibles conservan período, filtros y tasas usadas.
- Todo ejecutado en worker threads con feedback de progreso cuando aplique.

---

### F8 — Demo seed, empaquetado y cierre MVP

- **Objetivo:** dejar el MVP listo para demostración, evaluación por terceros y uso real personal.
- **Depende de:** F7.
- **Tamaño:** `M`.

**Entregables**
- `demo_seed` definitivo, idempotente, seguro y con verificación de base `_dev`/`_demo`; contenido completo según `DATABASE_DESIGN.md` (cuentas, categorías, etiquetas, tasas ficticias, movimientos de varios meses, transferencias multimoneda con comisión, presupuestos abiertos y cerrados, metas reales y virtuales, revisiones Kakeibo).
- Prueba manual de rendimiento con `demo_seed` / `perf_seed` generando decenas de miles de movimientos para validar fluidez.
- Empaquetado formal con PyInstaller `--onedir` y `--windowed`, incluyendo hooks de PySide6 y Matplotlib.
- Prueba en entorno Windows limpio (usuario nuevo o carpeta limpia): arranque, diagnóstico, configuración de conexión y aplicación de migraciones.
- `README.md` actualizado con capturas reales, instrucciones de uso y guía para probar con `demo_seed`.
- Checklist explícito de cierre MVP.
- Revisión y actualización de ADR si surgieron decisiones nuevas durante el desarrollo.

**Criterios de cierre**
- `demo_seed` idempotente, seguro y ejecutable en base de desarrollo.
- Ejecutable probado en Windows limpio, con guía de prerrequisitos PostgreSQL.
- Prueba de rendimiento documentada.
- `README.md` con capturas y guía de prueba.
- Checklist MVP completo.
- CI verde en `main`; sin secretos en el repositorio.

**Prueba de rendimiento** (diciembre de 2026, 50.140 movimientos, 1.500 tasas por moneda, PostgreSQL 18 local, mediana de varias ejecuciones). Compara las versiones 0.1.0 y 0.2.0, ejecutadas por turnos en el mismo equipo.

| Operación | Antes | Después | Consultas |
|---|---|---|---|
| Inicio | 40 ms | 27 ms | 11 → 9 |
| Inicio en USD | 119 ms | 34 ms | 187 → 10 |
| Movimientos: primera página | 25 ms | 11 ms | 10 → 6 |
| Movimientos: última página | 40 ms | 27 ms | 10 → 6 |
| Movimientos: búsqueda de texto | 39 ms | 25 ms | 10 → 6 |
| Revisión Kakeibo | 10 ms | 7 ms | 11 → 6 |
| Reporte de 12 meses | 38 ms | 27 ms | 8 → 7 |
| Reporte de 36 meses | 81 ms | 71 ms | 8 → 7 |
| Reporte de 36 meses en USD | 610 ms | 107 ms | 1.096 → 8 |
| Exportar movimientos a CSV | 2,0 s | 0,5 s | 5 |
| Analizar ese CSV al importar | 1,7 s | 0,9 s | 4 |
| Importar 10.000 movimientos | 20,3 s | 2,2 s | 26.006 → 16 |
| Crear respaldo | 1,7 s | 0,9 s | 14 |

Los planes de PostgreSQL usan los índices existentes donde conviene, por lo que no se agregó ninguno.

Se repite con `demo_seed --extra-movements 50000` y `scripts/measure_performance.py`.

**Prueba del ejecutable** (diciembre de 2026): ZIP extraído en una carpeta limpia, sin Python en el `PATH` y con configuración aislada. Se validaron diagnóstico, contraseña incorrecta, migraciones, primer y segundo inicio y las diez secciones. No se probó en otro equipo ni con otro usuario de Windows. La prueba se repitió con la versión 0.2.0, que además recuerda el tema: la carpeta bajó de 169 a 102 MB y el ZIP, de 85 a 47 MB. En la 0.6.1 se dejaron fuera las partes de Qt y de Python que el programa no usa, y las bibliotecas que se colaban desde el `PATH` del equipo que compila: la carpeta bajó de 99 a 86 MB, el ZIP de 47 a 39 MB y el instalador de 38 a 31 MB.

**Checklist de cierre MVP**
- [x] Fases F0–F7 cerradas y fusionadas en `main`.
- [x] CI verde en `main` tras fusionar F8.
- [x] `demo_seed` reproducible y seguro.
- [x] `README.md` con capturas, guía de prueba y prerrequisitos.
- [x] ADR vigentes y coherentes con lo implementado.
- [x] Empaquetado Windows validado en carpeta limpia.
- [x] Sin secretos ni credenciales en el repositorio.
- [x] Tag/versión inicial del MVP (`v0.1.0`), publicada en GitHub Releases.

---

## 5. Hitos de portafolio

Demostrables en GitHub, sin esperar al final:

- **Hito documental (antes de F0):** PR documental fusionado en `main` con visión, requisitos, dominio, arquitectura, base de datos, roadmap y ADR `0001`–`0006`.
- **Hito F0:** repositorio técnicamente listo con CI, migración inicial, modo diagnóstico y smoke de empaquetado.
- **Hito F4:** núcleo financiero real operativo (cuentas, movimientos, transferencias, retiros de efectivo, comisiones y multimoneda) — capturas tempranas.
- **Hito F7:** dashboard, reportes, import/export y backup/restore.
- **Hito F8:** MVP demo-ready con `demo_seed`, capturas reales, guía de prueba y empaquetado Windows.

---

## 6. Estrategia Git por fase

- Rama por fase en inglés y con prefijo convencional: `feature/f0-project-skeleton`, `feature/f1-accounts-categories`, `feature/f2-rates`, `feature/f3-movements`, `feature/f4-transfers`, `feature/f5-budgets-goals`, `feature/f6-kakeibo-review`, `feature/f7-dashboard-reports`, `feature/f8-demo-packaging`.
- Commits dentro de la rama con mensajes convencionales en inglés (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`, `chore:`).
- PR a `main` al cerrar cada fase, con resumen de entregables y criterios de cierre cumplidos.
- **Rebase and merge** a `main` para conservar el historial granular de cada fase con un historial lineal.
- ADR nuevos durante desarrollo: si una decisión cambia, el ADR anterior se marca como `Reemplazado por ADR-XXXX` y no se edita su decisión original.

---

## 7. Riesgos y mitigaciones

| Riesgo | Impacto | Mitigación |
|---|---|---|
| PyInstaller + PySide6 + Matplotlib con hooks problemáticos | Alto (bloquea F8) | Smoke de empaquetado en F0/F1; ajustar hooks temprano |
| PostgreSQL local no disponible o mal configurado | Medio (bloquea uso) | Modo diagnóstico + diálogo de configuración + guía reproducible |
| Consulta externa de tasas falla o cambia de contrato | Medio | Timeout, fallback a ingreso manual, `FakeRateProvider` en pruebas, URL configurable |
| Transferencias multimoneda con errores de redondeo o snapshot | Alto | Pruebas exhaustivas de invariantes, `RateSnapshot` inmutable, rollback transaccional |
| Rendimiento con muchos movimientos | Medio | Índices según `DATABASE_DESIGN.md`, filtros/paginación, prueba manual en F8 |
| Sobrecarga documental | Medio | No crear documentos nuevos salvo necesidad; cada uno con responsabilidad clara |
| Scope creep (funciones Post-MVP colándose en MVP) | Medio | Lista explícita de Post-MVP; rechazar cambios fuera de criterios de fase |
| Pérdida de foco sin fechas | Bajo/Medio | Tamaño relativo + hitos de portafolio + fases autocontenidas |
| Demo con datos ficticios mal etiquetados usados como reales | Bajo | Advertencia clara en `demo_seed`, separación de bases y confirmación explícita |

---

## 8. Límites y supuestos del roadmap

- Sin fechas calendario ni estimaciones en horas/días; solo tamaño relativo `S`/`M`/`L`.
- Sin historias de usuario detalladas ni backlog tipo Scrum; el roadmap es secuencial y personal.
- Sin herramientas externas de gestión (Jira, Trello); todo vive en el repositorio.
- El roadmap no repite requisitos ni diseño; referencia los documentos aprobados.
- La Fase 0 arranca solo tras el merge del PR documental a `main`.
- Decisiones técnicas nuevas durante el desarrollo se documentan en ADR; las ya tomadas no se reabren salvo motivo nuevo.
- El cierre del MVP corresponde al cumplimiento del checklist de F8, no a un calendario.

---

## 9. Post-MVP

### 9.1 Versiones planificadas

| Versión | Contenido | Estado |
|---|---|---|
| 0.2.0 | Temas, gráficos con Qt y optimización de consultas | Publicada |
| 0.3.0 | Respaldos automáticos e instalador para Windows | Publicada |
| 0.4.0 | Usuarios con finanzas separadas, roles e inicio de sesión | Publicada |
| 0.5.0 | Nuevo diseño, animaciones, primeros pasos guiados y manual de ayuda integrado | Publicada |
| 0.6.0 | Optimización general (9.2), movimientos recurrentes, plan del mes, opciones de lectura, historial de actividad, tarjetas con corte y pago, sugerencias y avisos | Publicada |
| 0.6.1 | Descarga más liviana y nuevas animaciones de los temas claro y Matrix RGB, y pequeños personajes en cada tema | Publicada |
| 1.0.0 | Ajustes finales y revisión completa | Publicada |

Cada versión es utilizable por sí sola, por lo que el orden puede cambiar al terminar cualquiera.

### 9.2 Prueba con 500.000 movimientos

Se adelantó desde la 1.0.0 para corregir los límites antes de agregar funciones. Diciembre de 2026: 500.143 movimientos, 9.208 tasas y PostgreSQL 18 local. Compara la 0.5.0 con la versión optimizada, ejecutadas por turnos en el mismo equipo (mediana de tres rondas).

| Pantalla | 0.5.0 | Optimizada |
|---|---|---|
| Inicio | 195 ms | 187 ms |
| Inicio en USD | 191 ms | 150 ms |
| Movimientos: última página | 390 ms | 69 ms |
| Movimientos: búsqueda de texto | 229 ms | 103 ms |
| Reporte de 12 meses | 100 ms | 53 ms |
| Reporte de 36 meses | 305 ms | 152 ms |
| Reporte de 36 meses: un grupo | 91 ms | 52 ms |
| Reporte de 36 meses en USD | 354 ms | 267 ms |

Sin cambios apreciables: la primera página de Movimientos (60 a 150 ms, según cómo cuente PostgreSQL), el filtro por grupo y monto (unos 90 ms) y la Revisión Kakeibo (unos 25 ms). Solo el reporte de 36 meses en USD supera la meta de 200 ms.

| Archivos y ventana | 0.5.0 | Optimizada |
|---|---|---|
| Crear respaldo: tiempo | 16,7 s | 9,4 s |
| Crear respaldo: mayor pausa de la ventana | 1.327 ms | 34 ms |
| Crear respaldo: memoria | unos 2 GB | 138 MB |
| Respaldo automático: tamaño | 424 MB | 36 MB |
| Exportar movimientos a CSV: memoria | 543 MB | 172 MB |
| Cambiar de tema con todas las tasas | 2,4 a 3,4 s | 0,3 a 0,5 s |
| Abrir: tiempo hasta ver algo en pantalla | unos 2 s | unos 0,4 s |

**Límites conocidos** con ese volumen: restaurar un respaldo tarda unos 130 s, revisarlo usa unos 2 GB de memoria y la ventana puede detenerse hasta 3 s. No se agregaron índices ni saldos acumulados: con 50.000 movimientos todas las pantallas tardan menos de 80 ms.

Después de esta medición, la 0.6.0 cambió la forma de restaurar: con 57.000 movimientos y su historial completo, de 18 a 8 s.

Se repite con `demo_seed --extra-movements 500000` y `scripts/measure_performance.py` (con `--files`, respaldo y CSV). Las tasas adicionales se cargaron aparte.

#### Segunda medición, sobre la 0.6.1

Diciembre de 2026, sobre la 0.6.1: 500.000 movimientos, otros tantos eventos en el historial, 9.200 tasas, 12 recurrentes y una tarjeta, en PostgreSQL 18 local. Se mide lo que cada pantalla pide a la base (mediana); los eventos del historial se repartieron en el tiempo y con el formato actual, como en un uso real.

| Pantalla | Tiempo |
|---|---|
| Inicio (en CLP y en USD) | 125 a 150 ms |
| Movimientos: primera página, última y búsqueda | 48 a 190 ms |
| Cuentas, Metas y estado de la tarjeta | 79 a 85 ms |
| Recurrentes y Plan del mes | 93 a 120 ms |
| Reporte de 12 y de 36 meses | 45 y 128 ms |
| Historial | 112 ms |
| Tasas | 148 ms |
| Presupuestos, Revisión Kakeibo, categorías y etiquetas | menos de 20 ms |
| Sugerencias al abrir un gasto y aviso al guardarlo | menos de 40 ms |

**Sobre la meta de 200 ms**, y se dejan así:

- Buscar texto en el historial: unos 0,9 s. Con 50.000 eventos (más de diez años anotando diez al día) tarda unos 100 ms. Bajarlo exigiría guardar una copia del texto en cada evento y una migración, que no se justifican.
- Reporte de 36 meses en USD: 208 ms, casi todo en convertir cada día con su tasa.

No se cambiaron consultas ni índices.

### 9.3 Ideas sin planificación

- Importación asistida de cartolas bancarias en TXT/CSV con mapeo.
- Consulta externa programada de tasas con opt-in explícito y múltiples fuentes.
- Cifrado opcional de respaldos.
- Uso de `keyring` u otro gestor local para credenciales.
- `pg_trgm` y vistas materializadas si el rendimiento lo requiere.
- Benchmarks automatizados y cobertura bloqueante con `pytest-cov`.
- `pyside6-deploy`/Nuitka y empaquetado portable de PostgreSQL.
- Compatibilidad con otros sistemas operativos.
- Sincronización cloud y conexión bancaria (explícitamente fuera del enfoque actual).

---

## 10. Trazabilidad y gobernanza

Este documento se complementa con `PRODUCT_VISION.md`, `REQUIREMENTS.md`, `DOMAIN_MODEL.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `docs/adr/` y `README.md`. Se elabora y aprueba en la rama `docs/project-documentation` antes de fusionarse a `main`; toda modificación sustancial posterior debe quedar registrada en el historial de Git.