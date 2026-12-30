# Architecture — Personal Money Console

> **Estado:** Borrador en revisión (etapa de documentación)  
> **Tipo de documento:** Arquitectura de software  
> **Proyecto:** Personal Money Console  
> **Nombre corto:** Money Console  
> **Última actualización:** Diciembre de 2026

---

## 1. Propósito y alcance del documento

Este documento define la arquitectura de **Personal Money Console** para el MVP: organización por capas, responsabilidades, reglas de dependencia, persistencia, concurrencia con PySide6, configuración, entorno PostgreSQL local, consulta externa de indicadores, respaldos, observabilidad, pruebas, empaquetado y seguridad local.

No contiene código de implementación ni esquema detallado de tablas; el primero se construirá en la etapa de desarrollo y el segundo pertenece a `DATABASE_DESIGN.md`. Las decisiones aquí registradas deben ser coherentes con `REQUIREMENTS.md` y `DOMAIN_MODEL.md`, y las decisiones técnicas relevantes se documentarán en `docs/adr/`.

---

## 2. Relación con otros documentos

- `PRODUCT_VISION.md`: propósito, principios, público y alcance conceptual.
- `REQUIREMENTS.md`: requisitos funcionales (`RF`), no funcionales (`RNF`) y criterios de aceptación (`CA`).
- `DOMAIN_MODEL.md`: entidades, agregados, invariantes y reglas de negocio.
- Este documento: cómo se estructura y ejecuta el sistema para cumplir lo anterior.
- `DATABASE_DESIGN.md`: esquema relacional, tipos, restricciones, índices y migraciones.
- `ROADMAP.md`: orden de construcción.
- `docs/adr/`: registro de decisiones arquitectónicas relevantes.

---

## 3. Principios y restricciones arquitectónicas

1. **Aplicación de escritorio local y offline-first** para uso personal en Windows.
2. **Uso local**; desde la versión 0.4.0, varios usuarios con finanzas separadas (ADR-0008). Sin nube, telemetría ni sincronización.
3. **PostgreSQL local** como único motor de base de datos; sin SQLite como sustituto en integración.
4. **Dominio puro y comprobable sin Qt, SQLAlchemy ni red**.
5. **Precisión financiera estricta** con `Decimal`/`NUMERIC`; nunca `float`.
6. **Simplicidad mantenible por una persona**, evitando sobreingeniería.
7. **Configurabilidad desde ajustes** antes de tocar código.
8. **UI fluida**: las operaciones costosas no bloquean el hilo principal.
9. **Privacidad local**: sin envíos externos salvo acción explícita del usuario.
10. **Evolución incremental** con documentación y ADR actualizados.

---

## 4. Vista general de capas

```text
┌──────────────────────────────────────────────────────────────┐
│ presentation (PySide6 / Qt Widgets)                         │
│ Ventanas, widgets, viewmodels ligeros, workers QRunnable,   │
│ diálogos, validación de entrada y presentación formateada.  │
└───────────────────────────┬──────────────────────────────────┘
                            │ depende de
┌───────────────────────────▼──────────────────────────────────┐
│ application (casos de uso / servicios de aplicación)        │
│ Orquestación, puertos de repositorio, Unit of Work, DTOs,   │
│ validaciones de flujo, coordinación de tareas.              │
└───────────────────────────┬──────────────────────────────────┘
                            │ depende de
┌───────────────────────────▼──────────────────────────────────┐
│ domain (modelo de dominio puro)                              │
│ Entidades, agregados, objetos de valor, invariantes, reglas │
│ y servicios de dominio. Sin Qt, SQLAlchemy ni HTTP.         │
└───────────────────────────▲──────────────────────────────────┘
                            │ implementa puertos / usa dominio
┌───────────────────────────┴──────────────────────────────────┐
│ infrastructure                                               │
│ SQLAlchemy 2.x, Psycopg 3, Alembic, repositorios concretos, │
│ proveedor HTTP de tasas (httpx), import/export, backup,     │
│ logging, carga de configuración, acceso a archivos.         │
└──────────────────────────────────────────────────────────────┘

config / bootstrap (composition root)
- Carga configuración, logging, engine/session factory.
- Construye repositorios, servicios de aplicación y ventana principal.
- No contiene reglas de negocio.
```

**Regla de dependencia:** `presentation → application → domain`. `infrastructure` implementa puertos definidos en `application` (y usa `domain`). `domain` no depende de ninguna otra capa ni de librerías externas de infraestructura o UI.

---

## 5. Estructura del repositorio y del paquete

```text
personal-money-console/
├── docs/
│   ├── PRODUCT_VISION.md
│   ├── REQUIREMENTS.md
│   ├── DOMAIN_MODEL.md
│   ├── ARCHITECTURE.md
│   ├── DATABASE_DESIGN.md
│   ├── ROADMAP.md
│   └── adr/
│       ├── 0001-local-offline-first-architecture.md
│       ├── 0002-database-engine-selection.md
│       ├── 0003-monetary-precision-and-uf-handling.md
│       ├── 0004-ui-threading-and-database-access.md
│       ├── 0005-external-rates-provider-and-manual-fallback.md
│       └── 0006-packaging-and-distribution-windows.md
├── src/
│   └── money_console/
│       ├── __init__.py
│       ├── __main__.py
│       ├── bootstrap.py
│       ├── config/
│       ├── domain/
│       ├── application/
│       ├── infrastructure/
│       └── presentation/
├── tests/
│   ├── conftest.py
│   ├── unit/
│   │   ├── domain/
│   │   └── application/
│   ├── integration/
│   └── ui/
├── alembic/
│   ├── env.py
│   └── versions/
├── alembic.ini
├── pyproject.toml
├── .env.example
├── .gitignore
└── README.md
```

### 5.1 Responsabilidades por subpaquete

- **`domain/`**: entidades, agregados, objetos de valor (`Money`, `Period`, `RateSnapshot`), enumeraciones, invariantes, servicios de dominio (`BalanceCalculator`, `BudgetProgressCalculator`, `GoalProgressCalculator`, `CurrencyConversionService`, `TransferService`). Python puro; sin imports de Qt, SQLAlchemy, httpx ni acceso a archivos.
- **`application/`**: casos de uso y servicios de aplicación; puertos (interfaces) de repositorio, Unit of Work y proveedor de tasas; DTOs de frontera; coordinación de import/export/backup; errores de aplicación.
- **`infrastructure/`**: modelos ORM y mapeos SQLAlchemy; implementaciones de repositorios; configuración de engine/sesiones; Alembic; adaptador `httpx` para tasas; lectura/escritura de JSON/CSV/TXT; respaldo/restauración; configuración de logging y carga de settings.
- **`presentation/`**: ventanas y widgets PySide6, diálogos, modelos de vista ligeros, workers `QRunnable`/`QThreadPool`, señales Qt, formateo de moneda/fechas para mostrar, captura de errores de usuario.
- **`config/` y `bootstrap.py`**: composition root manual; carga de configuración y entorno; creación de engine y fábrica de sesiones; construcción de repositorios, servicios y ventana principal; no contiene reglas de negocio.

---

## 6. Reglas de dependencia y fronteras

1. `domain` no importa `application`, `infrastructure` ni `presentation`.
2. `application` importa `domain` y define puertos; no importa PySide6 ni SQLAlchemy directamente en su lógica (las implementaciones concretas viven en `infrastructure`).
3. `infrastructure` importa `domain` y los puertos de `application`; no importa `presentation`.
4. `presentation` importa `application` y DTOs/enums de dominio para mostrar; no importa SQLAlchemy ni sesiones.
5. La UI **nunca** recibe objetos ORM de SQLAlchemy; recibe DTOs simples (dataclasses) para evitar lazy loading entre hilos y acoplamiento.
6. La inyección de dependencias es **manual y explícita** en `bootstrap.py`; no se usa contenedor DI.
7. No hay bus de eventos ni arquitectura hexagonal ceremoniosa; los puertos existen donde aportan valor real (repositorios, Unit of Work, proveedor de tasas, reloj/fechas si hace falta en pruebas).

---

## 7. Acceso a datos y persistencia

### 7.1 Engine, pool y sesiones
- SQLAlchemy 2.x síncrono con driver **Psycopg 3** (`postgresql+psycopg://...`).
- Un `Engine` global creado en `bootstrap.py` al iniciar la aplicación, con `pool_pre_ping=True`, `pool_size` moderado (p. ej. 5) y `max_overflow` acotado (p. ej. 5).
- `sessionmaker` configurado con `expire_on_commit=False` y sin autocommit.
- Cada unidad de trabajo usa su propia `Session`; **ninguna sesión se comparte entre hilos**.
- `connect_args` incluye `application_name="money_console"` y parámetros de conexión desde configuración.
- La zona horaria de negocio es `America/Santiago`; las fechas de movimiento son `DATE` y las marcas de auditoría `TIMESTAMPTZ`.

### 7.2 Repositorios y Unit of Work
- Repositorios pragmáticos por agregado (`AccountRepository`, `MovementRepository`, `TransferRepository`, `CategoryRepository`, `BudgetRepository`, `SavingsGoalRepository`, `KakeiboReviewRepository`, `ExchangeRateRepository`, `TagRepository`, `AuditEventRepository`).
- Interfaces de repositorio definidas en `application/ports/`; implementaciones SQLAlchemy en `infrastructure/persistence/`.
- `UnitOfWork` ligero que expone la sesión y confirma o revierte al finalizar el caso de uso.
- Consultas de reportes y dashboard pueden usar consultas SQLAlchemy directas en `infrastructure` sin sobre-abstractar cada consulta.
- Las operaciones que modifican varias entidades (p. ej. registrar transferencia con dos piernas y posible comisión) se ejecutan en una única transacción.

### 7.3 Migraciones
- **Alembic** con `alembic.ini` y `alembic/env.py` que obtiene la URL desde la configuración de la aplicación/entorno.
- Las migraciones se versionan en `alembic/versions/`.
- El arranque detecta si hay migraciones pendientes comparando revisión actual contra `head` y ofrece aplicarlas mediante confirmación explícita.

### 7.4 Frontera de datos hacia la UI
- Los casos de uso devuelven DTOs (dataclasses) con datos ya calculados y formateables.
- No se devuelven entidades ORM adjuntas a sesión para evitar `DetachedInstanceError` y consultas implícitas en el hilo de UI.
- Las conversiones de presentación (formato CLP `$15.000`, fechas, porcentajes) ocurren en `presentation`.

### 7.5 Número de consultas
- Cada pantalla abre una sola unidad de trabajo y lee cada dato una vez; el número de consultas no depende de cuántos movimientos, fechas o tasas haya. `tests/integration/test_queries.py` lo comprueba.
- Las tasas de un período se piden juntas, en una consulta por moneda.
- Lo que recorre todos los movimientos (CSV) lee filas livianas en lugar de entidades, y la importación guarda por lotes en una sola transacción.
- Ninguna consulta envía un valor por movimiento: PostgreSQL admite 65.535 como máximo.

---

## 8. Concurrencia y asincronía con PySide6

### 8.1 Regla del hilo de UI
- El hilo principal de Qt solo gestiona interfaz: eventos, widgets, diálogos y actualización visual.
- Ninguna consulta o transacción de base de datos, reporte, importación, exportación, backup o llamada HTTP se ejecuta en el hilo de UI.

### 8.2 Modelo de ejecución
- SQLAlchemy **síncrono** en hilos trabajadores; no se usa `asyncio` ni `qasync` en el MVP.
- Se utiliza `QThreadPool` con tareas `QRunnable` y un objeto de señales Qt (`QObject`) para emitir `finished` y `failed`; `TaskRunner` añade `busy_changed` para el indicador de actividad.
- Un helper de presentación (`TaskRunner` o similar) envuelve la ejecución de un caso de uso en un worker, gestiona el ciclo de vida y evita que la ventana se cierre durante tareas críticas o muestra confirmación.
- Las tareas de solo lectura rápidas también pueden ejecutarse mediante el mismo mecanismo para mantener uniformidad y fluidez.
- Los gráficos se dibujan con `QPainter` en el hilo de UI (ADR-0007): reciben datos ya calculados por un worker.
- Las transiciones son breves (hasta 0,6 s) y se omiten si las animaciones están apagadas. Los colores de cada tema salen de un solo lugar (`presentation/palettes.py`), que también los adapta al contraste reforzado y a los tonos cálidos; `presentation/theme.py` los aplica junto con el tamaño del texto. `tests/ui/test_palettes.py` audita cada combinación: contraste, daltonismo y luz azul filtrada. Una medida que deba crecer con el texto usa `scaled()`.
- `presentation/motion.py` anima lo común a toda la aplicación desde un solo filtro de eventos: botones, casillas, listas, menús y el velo sobre la ventana mientras hay un formulario abierto. Un control nuevo no necesita código propio. Al bloquear la sesión se terminan primero las animaciones en curso (`finish_popups`), para que ninguna vuelva a mostrar una ventana oculta.
- El cambio de sección depende del tema (`Motion.show_page`): todas las variantes heredan de `PageFade`, que pinta una foto de la sección anterior sobre la nueva, así que la sección nueva ya se puede usar mientras dura la animación.
- Un `InputError` puede llevar el campo que lo causó (`field`); `FormDialog` lo marca y le da el foco. `RecordTable.set_actions` ofrece los botones de la sección en el menú de la fila y en el teclado, con las mismas reglas de activación.
- `infrastructure/audit.py` toma cada registro completo de la propia sesión de SQLAlchemy antes de escribirlo, así que un repositorio solo dice qué ocurrió. Una columna nueva entra sola en el historial; las que no interesan al usuario se excluyen allí. Una prueba exige que todas tengan nombre en español (`FIELDS`, en `presentation/activity_text.py`). `ActivityRepository` lee una página con una consulta, más una por tabla si hay eventos antiguos que completar.
- `NeedsConfirmationError` (`application/errors.py`) permite a un servicio preguntar antes de confirmar una transacción. `FormDialog` muestra la pregunta, cambia el botón a «… igual» y, al pulsarlo, repite la operación sin preguntar. Si el usuario cambia algo que influye, se vuelve a preguntar.
- `LatestTask` (`presentation/task_runner.py`) sirve para lo que se busca mientras se escribe o se filtra: solo se entrega el último resultado. `TypingPause` espera a que el usuario deje de escribir.
- El manual de ayuda es un archivo Markdown por tema en `presentation/manual/`, y `presentation/help.py` define el índice. Cada sección y cada formulario indican su tema en `help_topic`. Las pruebas exigen que todos lo tengan, que los enlaces funcionen, que los atajos estén al día y que los textos en negrita existan en la interfaz.
- Solo el tema Matrix RGB usa temporizadores de animación permanentes (hasta 20 cuadros por segundo en el panel de lluvia, `presentation/code_rain.py`, y en las sombras, `presentation/month_shadows.py`; 12 en el resto), que se detienen con la ventana oculta o minimizada y al apagar las animaciones.
- `MainWindow` crea cada sección la primera vez que se abre (`page()`), no al iniciar. Reserva desde el principio el tamaño mínimo de la mayor, para que la ventana no cambie de tamaño al visitarlas. Una prueba lo comprueba.
- `presentation/startup.py` muestra la ventana de carga antes de importar el resto del programa, que se carga en otro hilo.
- `TaskRunner` ejecuta hasta cuatro tareas a la vez y las demás esperan su turno. Si se pide recargar una sección cuya carga anterior aún no empieza, esa carga se descarta. Las tareas de fondo (`quiet=True`), como el respaldo automático, no activan el indicador de actividad.

### 8.3 Sesiones por hilo
- Cada worker crea su propia `Session` a partir del `sessionmaker` global; la sesión se abre y cierra dentro del worker.
- El `Engine` es thread-safe según SQLAlchemy; no se comparten conexiones ni sesiones entre tareas.

### 8.4 Operaciones largas y cancelación
- Importación, exportación, reportes grandes, backup/restauración y consulta externa de tasas se ejecutan en workers con feedback de progreso cuando aplique.
- El MVP muestra un indicador de actividad, sin porcentaje ni cancelación. Si se agrega más adelante, la cancelación será cooperativa mediante un indicador revisado en puntos seguros (p. ej. entre filas de importación). Si una operación ya inició una transacción crítica, se prioriza consistencia sobre cancelación abrupta.
- Durante tareas que modifican datos, se deshabilitan acciones dependientes para evitar condiciones de carrera en la UI.

---

## 9. Configuración y credenciales

### 9.1 Archivo de configuración
- Archivo `config.toml` en el directorio de configuración del usuario (en Windows, bajo `%LOCALAPPDATA%\money_console\`), obtenido en `bootstrap.py` mediante `platformdirs` y pasado a la capa de configuración.
- Contiene preferencias generales, parámetros de conexión no sensibles, opciones de red y comportamiento de la aplicación.
- Lectura con `tomllib` (biblioteca estándar); escritura mediante un escritor TOML simple o plantilla controlada por la aplicación.
- La configuración no se guarda en la base de datos.

### 9.2 Credenciales y entorno
- Las credenciales locales de PostgreSQL se leen de variables de entorno o archivo `.env` local no versionado; `.env.example` documenta las claves esperadas (p. ej. `MONEY_CONSOLE_DATABASE_URL`).
- Nunca se hardcodean credenciales en el repositorio ni se registran en logs.
- Si no hay credenciales disponibles en una ejecución empaquetada, la aplicación muestra el diálogo de configuración de conexión.
- No se usa `keyring` en el MVP para no sumar dependencias; queda evaluable Post-MVP.

### 9.3 `QSettings`
- Se usa solo para estado de ventana/UI si es necesario (tamaño, posición, columnas); no para configuración funcional principal.

### 9.4 Ubicaciones de archivos
- Configuración: `%LOCALAPPDATA%\money_console\config.toml` (o equivalente de `platformdirs`).
- Logs: `%LOCALAPPDATA%\money_console\logs\`.
- Exportaciones y respaldos manuales: por defecto carpeta elegida por el usuario mediante diálogo; se recuerda la última ubicación en preferencias.

---

## 10. Arranque, diagnóstico y migraciones

Flujo de arranque en `bootstrap.py` / `__main__.py`:

1. Determinar directorio de configuración y cargar `config.toml` + variables de entorno.
2. Configurar logging (archivo rotativo + consola en desarrollo).
3. Construir `Engine` y `sessionmaker` con la configuración resuelta.
4. Verificar conectividad con PostgreSQL (`SELECT 1` con timeout corto).
5. Verificar versión de Alembic actual vs. `head`.
6. Si falta base, credenciales o conectividad: mostrar diálogo de diagnóstico con causa clara, opción de reintentar y acceso a configuración; no cerrar abruptamente.
7. Si hay migraciones pendientes: mostrar diálogo explicando y botón explícito para aplicarlas. Si la base fue actualizada por una versión más nueva de la aplicación, indicar que hay que instalarla, sin ofrecer migraciones.
8. Construir repositorios, servicios de aplicación y ventana principal.
9. Iniciar el bucle de eventos de Qt.

La aplicación debe poder iniciar en modo diagnóstico limitado (sin ventana principal funcional) cuando la base no esté disponible, para permitir corregir la configuración.

---

## 11. Entorno local de PostgreSQL y bases de datos

### 11.1 Versión y roles
- Entorno local confirmado: **PostgreSQL 18** con superusuario `postgres` operativo (verificado en pgAdmin).
- Versión mínima recomendada: PostgreSQL 15+; el entorno validado es 18.
- Recomendación de seguridad local: crear un rol dedicado `money_console` con `LOGIN` y contraseña, propietario de las bases del proyecto. Alternativa aceptable en desarrollo local por simplicidad: usar el rol `postgres` siempre que la contraseña no quede hardcodeada en el repositorio.

### 11.2 Nomenclatura de bases
Siguiendo el patrón existente del entorno (`workdesk_dev`, `workdesk_test`):
- `money_console_dev`: desarrollo y uso manual local.
- `money_console_test`: pruebas de integración automatizadas.
- No se reutilizan bases de otros proyectos.
- Las pruebas deben validar que la base de test termine en `_test` antes de truncar o modificar datos.

### 11.3 Parámetros de conexión
- Host local (`localhost`), puerto configurable (por defecto `5432`), base según entorno, `sslmode` local deshabilitado o preferido según configuración.
- Codificación UTF-8; zona horaria de sesión/negocio `America/Santiago` (se puede fijar en conexión y/o en rol).
- URL de ejemplo en `.env.example`:
  `MONEY_CONSOLE_DATABASE_URL=postgresql+psycopg://money_console:changeme@localhost:5432/money_console_dev`

### 11.4 Creación inicial de bases
Para desarrollo, la creación es manual (pgAdmin o `psql`) y se documenta en el README. Pasos resumidos:

```sql
CREATE ROLE money_console LOGIN PASSWORD 'changeme';
CREATE DATABASE money_console_dev OWNER money_console ENCODING 'UTF8';
CREATE DATABASE money_console_test OWNER money_console ENCODING 'UTF8';
ALTER ROLE money_console SET timezone TO 'America/Santiago';
```

Desde la versión 0.3.0, el botón **Crear la base por mí** del diálogo de conexión hace lo mismo para el uso normal (`infrastructure/provisioning.py`):

- Pide la contraseña del administrador de PostgreSQL, la usa una vez y no la guarda.
- Crea el rol con una contraseña aleatoria, crea la base en UTF-8 y aplica las migraciones. La conexión se guarda antes de crear las tablas, para no perder esa contraseña.
- Nunca modifica una base ni un rol existentes. Si el rol ya existe, exige su contraseña. Si la creación falla, elimina el rol que acaba de crear.

El esquema se crea y actualiza con Alembic.

---

## 12. Consulta externa de indicadores

- Puerto de aplicación `RateProvider` con operación para obtener valor vigente de UF o USD.
- Adaptador inicial en `infrastructure`: `MindicadorRateProvider` usando `httpx`, con URL base configurable y timeout explícito (p. ej. 5 s), sin reintentos automáticos en segundo plano.
- Proveedor candidato por defecto: `mindicador.cl` (API pública chilena sin clave). El contrato exacto se validará en implementación.
- La consulta ocurre **solo por acción explícita** del usuario (botón/consulta), previa confirmación cuando corresponda, y se ejecuta en worker thread.
- Al obtener el valor, se registra un `ExchangeRate` inmutable con `rate_type`, `value_clp`, `effective_date`, `fetched_at`, `source="mindicador.cl"`, `is_manual=False`. El usuario puede revisar/confirmar antes de usarlo en una conversión.
- Si no hay red, la API falla o la respuesta es inválida: se muestra error claro y se ofrece el formulario de ingreso manual; nunca se bloquea el flujo.
- El ingreso manual siempre está disponible sin conexión y crea un `ExchangeRate` con `is_manual=True` y fuente indicada.
- La UI muestra la última tasa registrada localmente (con fecha y fuente) como referencia; no se consulta la red en segundo plano ni con temporizadores automáticos en MVP.
- Las pruebas usan un `FakeRateProvider`; el adaptador HTTP se prueba con respuestas simuladas.

---

## 13. Respaldos y restauración

- **Respaldo principal en MVP:** exportación/restauración completa en JSON desde la aplicación.
- El JSON incluye `schema_version`, `app_version`, `exported_at` y entidades con sus `uuid` públicos para idempotencia y referencias estables.
- **Restauración:**
  1. Validación previa de estructura, versión y referencias; un formato anterior se convierte paso a paso (`_UPGRADES`, un paso por versión) y uno más nuevo se bloquea con mensaje claro.
  2. Confirmación explícita del usuario.
  3. Exportación de seguridad automática del estado actual antes de restaurar (archivo timestamped en la carpeta `backups` de la configuración local).
  4. Aplicación en una única transacción; ante error, rollback completo.
- **Lectura por partes:** el respaldo y los CSV se escriben a medida que se leen, sin cargar todo en memoria. El respaldo lee una instantánea (`REPEATABLE READ`), por lo que es coherente y no bloquea a quien sigue registrando. Restaurar sí bloquea las tablas; envía las filas en bloques JSON que PostgreSQL convierte, en vez de una por una.
- **Compresión:** las copias automáticas y las de seguridad usan gzip (`.json.gz`). Las que crea el usuario siguen siendo `.json`. Ambas se restauran igual, porque se reconocen por su contenido.
- **Respaldos automáticos (0.3.0):**
  - Se revisan al abrir la aplicación y cada hora mientras está abierta. Se crea uno cuando la última copia supera el plazo elegido (un día o una semana) y los datos cambiaron desde entonces.
  - Usan el mismo formato y un worker. Se guardan en `backups\auto\<base de datos>\` o en la carpeta elegida, siempre separados por base.
  - Solo después de guardar la copia nueva se borran las sobrantes, y únicamente archivos con el nombre `auto_AAAA-MM-DD_HHMMSS.json.gz` (o `.json`, el de versiones anteriores).
  - Un fallo no interrumpe: la barra de estado muestra «Sin respaldo automático» con el motivo, y se reintenta en la siguiente revisión.
- La restauración reemplaza el contenido de datos de la aplicación según diseño validado; no mezcla silenciosamente datos incompatibles.
- **`pg_dump`/`pg_restore`:** se documenta como opción manual avanzada para el usuario; no se automatiza en MVP.
- Las exportaciones JSON/CSV contienen datos financieros personales; se advierte al usuario que los resguarde adecuadamente (cifrado/PIN Post-MVP).

---

## 14. Logging, errores y observabilidad

### 14.1 Logging
- Módulo `logging` estándar; configuración en `infrastructure`/`bootstrap`.
- `RotatingFileHandler` en `%LOCALAPPDATA%\money_console\logs\app.log` (rotación por tamaño, p. ej. 5 MB × 3 archivos) y consola en desarrollo.
- Nivel configurable en ajustes; por defecto `INFO` en archivo y `DEBUG` en consola de desarrollo.
- Sin telemetría ni envío externo.
- Privacidad en logs: por defecto no registrar montos, descripciones ni datos sensibles; solo identificadores, conteos, duración y códigos de error. Detalle financiero solo en `DEBUG` explícito local.

### 14.2 Errores y excepciones
- Cada consulta se detiene a los 60 s y cada espera por un bloqueo, a los 10 s (`infrastructure/database.py`). La unidad de trabajo los convierte, junto con los bloqueos mutuos y el disco lleno, en `OperationStoppedError` con un mensaje claro. Respaldar y restaurar no tienen límite de tiempo.
- Jerarquía de errores de dominio/aplicación (p. ej. `DomainError`, `ValidationError`, `NotFoundError`, `ConflictError`, `ImportValidationError`, `RateProviderError`, `DatabaseUnavailableError`).
- `presentation` traduce errores a diálogos claros con causa y acción sugerida.
- Se instala un manejador global de excepciones no controladas (`sys.excepthook` y manejo en hilo principal Qt) que registra el error y muestra mensaje sin cerrar abruptamente cuando sea posible.
- Los workers capturan excepciones y emiten señal `failed` con error tipado; nunca dejan la UI colgada.

---

## 15. Pruebas, calidad y CI

### 15.1 Estrategia de pruebas
- **Unitarias de dominio:** Python puro, sin BD ni Qt; cubren `Money`, redondeo, saldos firmados, transferencias, presupuestos, metas, tasas y revisión Kakeibo.
- **Unitarias de aplicación:** con repositorios falsos en memoria; validan casos de uso y orquestación.
- **Integración:** PostgreSQL real en `money_console_test`; esquema creado con `alembic upgrade head` una vez por sesión de pruebas; las tablas se vacían antes y después de cada prueba, con `DELETE` porque con pocas filas tarda mucho menos que `TRUNCATE`. Verificación obligatoria de que la base termine en `_test`.
- **UI:** pruebas mínimas con `pytest-qt` si aportan valor; no se busca cobertura exhaustiva de widgets en MVP.
- **Import/export/backup:** pruebas con archivos temporales y validación de idempotencia/rollback.

### 15.2 Herramientas
- **Pytest** como runner.
- **Ruff** para lint y formato.
- Configuración de herramientas en `pyproject.toml`.
- Cobertura opcional con `pytest-cov` (Post-MVP o informativa; no bloqueante en MVP).

### 15.3 CI
- GitHub Actions en push/PR.
- Job de lint: `ruff check` y `ruff format --check`.
- Job de pruebas unitarias.
- Job de integración con service container de PostgreSQL (imagen 18 o compatible) ejecutando migraciones y pruebas de integración marcadas; si el entorno no está disponible, las pruebas de integración se omiten localmente y se ejecutan en CI.
- El CI no contiene secretos reales; usa variables de servicio temporales.

---

## 16. Empaquetado y distribución en Windows

- **MVP:** PyInstaller en modo `--onedir` y `--windowed`, generando carpeta distribuible con ejecutable, icono y metadatos de versión.
- Incluir hooks/plugins necesarios de PySide6; excluir dependencias de desarrollo y archivos de Qt sin uso.
- Documentar requisito de PostgreSQL local y pasos de primer arranque (configuración de conexión/migraciones).
- No se instala ni empaqueta PostgreSQL automáticamente en MVP.
- Se distribuye como instalador y como carpeta comprimida. `scripts/build_windows.py` genera ambos.
- **Instalador (0.3.0):** Inno Setup 6, en `installer/money-console.iss`. Instala para el usuario actual de Windows, sin permisos de administrador; cierra el programa y reemplaza la versión anterior; al desinstalar conserva la base, la configuración y los respaldos.
- El workflow `windows.yml` genera el instalador en un Windows limpio y ejecuta `scripts/check_installer.ps1`, que instala, abre, actualiza y desinstala.
- La aplicación empaquetada escribe configuración/logs en `%LOCALAPPDATA%\money_console\`.

---

## 17. Seguridad local

- Sin credenciales en el repositorio; `.env` y `config.toml` local fuera de Git.
- Rol de base recomendado con privilegios acotados a las bases del proyecto.
- No se registran secretos ni montos sensibles en logs por defecto.
- Validación de entradas y restauración antes de aplicar cambios.
- Confirmación explícita en operaciones destructivas (eliminar, restaurar, sobrescribir).
- Desde la versión 0.4.0 hay inicio de sesión y bloqueo por inactividad (ADR-0008). Las contraseñas y el código de recuperación se guardan como hash `scrypt`.
- El inicio de sesión protege dentro de la aplicación: no cifra la base ni los respaldos.

---

## 18. Trazabilidad de RNF hacia mecanismos arquitectónicos

| RNF / requisito | Mecanismo arquitectónico |
|---|---|
| Privacidad y operación local | Sin telemetría; red solo por acción explícita; datos en PostgreSQL local |
| Precisión monetaria | `Decimal` en dominio; `NUMERIC` en BD; redondeo explícito; formato en presentación |
| Integridad de transferencias | Agregado `Transfer` + dos piernas en una transacción; UoW |
| Historial de tasas | `ExchangeRate` inmutable; `RateSnapshot` en operaciones que convierten |
| Rendimiento y fluidez UI | Workers `QThreadPool`/`QRunnable`; sesiones por hilo; consultas indexadas en BD |
| Escalabilidad personal | Esquema relacional con índices (ver `DATABASE_DESIGN.md`); paginación/filtros en consultas |
| Configurabilidad | `config.toml` en directorio de usuario + pantalla de ajustes |
| Mantenibilidad | Capas con dependencias unidireccionales; Pytest/Ruff/Alembic; ADR |
| Respaldos y restauración | Export/import JSON versionado; transacción y export de seguridad previo |
| Empaquetado Windows | PyInstaller `--onedir`; documentación de prerrequisitos |
| Errores claros | Jerarquía de errores; diálogos de diagnóstico; logging rotativo |

---

## 19. Límites y exclusiones de la arquitectura MVP

- Sin backend web, nube, Docker local obligatorio ni despliegue remoto.
- Sin `asyncio`/`qasync`; concurrencia con hilos Qt + SQLAlchemy síncrono.
- Sin bus de eventos, plugins ni framework DI.
- Sin i18n framework (UI en español fijo).
- Sin cifrado de BD (el inicio de sesión llegó después del MVP, ADR-0008).
- Sin consulta automática/programada de indicadores en segundo plano.
- Sin empaquetado portable de PostgreSQL ni instalador MSI en MVP.
- SQLite no se usa para pruebas de integración ni como motor alternativo.

---

## 20. ADR planificados

- `0001-local-offline-first-architecture.md`
- `0002-database-engine-selection.md`
- `0003-monetary-precision-and-uf-handling.md`
- `0004-ui-threading-and-database-access.md`
- `0005-external-rates-provider-and-manual-fallback.md`
- `0006-packaging-and-distribution-windows.md`
- `0007-charts-with-qt.md`
- `0008-local-users-and-separate-spaces.md`

Cada ADR registrará contexto, decisión, consecuencias y alternativas consideradas.

---

## 21. Gobernanza

Este documento se complementa con `PRODUCT_VISION.md`, `REQUIREMENTS.md`, `DOMAIN_MODEL.md`, `DATABASE_DESIGN.md`, `ROADMAP.md` y `docs/adr/`. Se elabora y aprueba en la rama `docs/project-documentation` antes de fusionarse a `main`; toda modificación sustancial posterior debe quedar registrada en el historial de Git.