# Personal Money Console

**Personal Money Console** es una aplicación de escritorio local y *offline-first* para la gestión consciente de finanzas personales, inspirada en el método japonés **Kakeibo**. Permite registrar y trazar cada movimiento de dinero, administrar cuentas y transferencias, planificar presupuestos y metas de ahorro, analizar reportes y reflexionar sobre hábitos financieros, manteniendo los datos bajo control local.

> **Estado del proyecto:** F0 a F7 completadas: cuentas, categorías, etiquetas, tasas, movimientos, transferencias, presupuestos, metas de ahorro, revisión Kakeibo, dashboard, reportes, importación y exportación CSV y respaldos disponibles desde la interfaz. Siguiente fase: F8 (datos de demostración, empaquetado y cierre del MVP)
> **Plataforma objetivo inicial:** Windows  
> **Lenguaje principal:** Python  
> **Interfaz de escritorio:** PySide6 (Qt Widgets)  
> **Base de datos:** PostgreSQL local

---

## 1. Propósito y enfoque

El proyecto busca resolver la gestión cotidiana del dinero en un entorno privado y sin depender de cuentas en la nube, sincronización remota ni conexiones bancarias. Está concebido para uso personal—adaptable tanto a etapas con presupuesto acotado o sin ahorros acumulados como a períodos de ingreso mensual regular—y como proyecto de portafolio técnico en GitHub.

Principios clave:
- **Privacidad y control local:** los datos residen en el equipo del usuario, sin telemetría ni servicios obligatorios en línea.
- **Trazabilidad de movimientos y cuentas:** registro explícito de ingresos, gastos, retiros de efectivo y transferencias entre cuentas desde la primera versión.
- **Precisión decimal y formato CLP:** cálculos monetarios con `Decimal` en Python y `NUMERIC`/`DECIMAL` en PostgreSQL (sin `float`), presentando los pesos chilenos en formato `$500`, `$15.000` o `$1.000.000`, junto con soporte de conversiones y referencias con USD y UF.
- **Configurabilidad y rendimiento:** ajustes configurables sin modificar código, consultas ágiles y diseño preparado para crecer en volumen de registros y fluidez en interfaz.

---

## 2. Alcance general previsto

Las siguientes áreas corresponden a la planificación del producto. Hoy están disponibles el dashboard, los reportes con gráficos y su exportación, el intercambio de datos en CSV, los respaldos completos en JSON, las cuentas, los movimientos, las transferencias y retiros de efectivo, los presupuestos mensuales, las metas de ahorro, la revisión Kakeibo mensual, las categorías y etiquetas, y las conversiones con tasas manuales o consultadas en línea:
- **Dashboard principal:** resumen de saldos por cuenta, ingresos, gastos, ahorro, presupuestos y accesos rápidos.
- **Movimientos y cuentas:** registro, edición, eliminación, filtros, retiros de efectivo y transferencias entre cuentas (p. ej., cuenta corriente/vista, efectivo, ahorro o cuentas de ahorro previsional/voluntaria como Cuenta 2).
- **Categorías y método Kakeibo:** clasificación articulada con los cuatro grupos Kakeibo (*Survival*, *Optional*, *Culture*, *Extra*) y categorías personalizables.
- **Presupuestos y metas de ahorro:** planificación mensual, seguimiento de límites y aportes/retiros hacia metas.
- **Reportes, importación y exportación:** gráficos, comparativas e intercambio de datos en CSV, TXT y JSON.
- **Revisión Kakeibo:** instancia periódica de reflexión sobre hábitos, decisiones y resultados del período.
- **Conversiones CLP / USD / UF:** conversiones y referencias en ambos sentidos con registro de valores y fechas, sin alterar cálculos históricos.

---

## 3. Stack tecnológico inicial

- **Lenguaje:** Python
- **Interfaz gráfica:** PySide6 y Qt Widgets (paquete `PySide6-Essentials`, sin WebEngine ni complementos)
- **Base de datos:** PostgreSQL local (versión validada: 18; mínima recomendada: 15+)
- **Acceso a datos y migraciones:** SQLAlchemy 2.x, Psycopg 3 y Alembic
- **Visualización:** Matplotlib
- **Calidad y pruebas:** Pytest y Ruff
- **Empaquetado Windows:** PyInstaller (`--onedir`) en MVP; `pyside6-deploy` evaluable Post-MVP

---

## 4. Estructura de documentación

La documentación se organiza en `docs/` para evitar duplicaciones y mantener responsabilidades claras:
- `docs/PRODUCT_VISION.md`: visión, problema, público, principios, alcance conceptual y criterios de decisión.
- `docs/REQUIREMENTS.md`: requisitos funcionales y no funcionales, flujos clave y alcance MVP vs. evolutivo.
- `docs/DOMAIN_MODEL.md`: modelo de cuentas/movimientos, Kakeibo, presupuestos, metas y reglas de CLP/USD/UF.
- `docs/ARCHITECTURE.md`: capas, concurrencia/asincronía, configurabilidad, respaldos y distribución.
- `docs/DATABASE_DESIGN.md`: esquema relacional, índices, precisión decimal, migraciones y seeds.
- `docs/ROADMAP.md`: fases de desarrollo, hitos y criterios de avance.
- `docs/adr/`: registros de decisiones de arquitectura (*Architecture Decision Records*):
  - `0001-local-offline-first-architecture.md`
  - `0002-database-engine-selection.md`
  - `0003-monetary-precision-and-uf-handling.md`
  - `0004-ui-threading-and-database-access.md`
  - `0005-external-rates-provider-and-manual-fallback.md`
  - `0006-packaging-and-distribution-windows.md`

---

## 5. Flujo de trabajo y estado actual

El desarrollo del MVP avanza por fases según `docs/ROADMAP.md`. La base técnica (F0), los catálogos (F1), las tasas (F2), los movimientos (F3), las transferencias (F4), los presupuestos y metas (F5) y la revisión Kakeibo (F6) están completos, con interfaz y pruebas. También F7: dashboard, reportes, intercambio CSV y respaldos JSON. La siguiente fase es F8: datos de demostración, empaquetado y cierre del MVP.

Los commits siguen convenciones en inglés (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`), manteniendo la documentación principal en español y los identificadores de código en inglés.

---

## 6. Puesta en marcha técnica (F0)

Prerrequisitos:
- Windows con Python 3.12 (`py -3.12 --version` debe funcionar).
- PostgreSQL 18 local con rol `money_console` y bases `money_console_dev` / `money_console_test`.

### 6.1 Entorno virtual y dependencias

```bash
py -3.12 -m venv .venv
source .venv/Scripts/activate
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

### 6.2 Base de datos y configuración local

En pgAdmin o `psql` (sobre la base `postgres`):

```sql
CREATE ROLE money_console LOGIN PASSWORD 'TU_PASSWORD_LOCAL';
CREATE DATABASE money_console_dev OWNER money_console ENCODING 'UTF8';
CREATE DATABASE money_console_test OWNER money_console ENCODING 'UTF8';
ALTER ROLE money_console SET timezone TO 'America/Santiago';
ALTER DATABASE money_console_dev SET timezone TO 'America/Santiago';
ALTER DATABASE money_console_test SET timezone TO 'America/Santiago';
```

Copia `.env.example` a `.env` en la raíz del repo y ajusta la contraseña:

```dotenv
MONEY_CONSOLE_DATABASE_URL=postgresql+psycopg://money_console:TU_PASSWORD_LOCAL@localhost:5432/money_console_dev
MONEY_CONSOLE_TEST_DATABASE_URL=postgresql+psycopg://money_console:TU_PASSWORD_LOCAL@localhost:5432/money_console_test
```

### 6.3 Migraciones y arranque

```bash
alembic upgrade head
alembic current
python -m money_console
```

Para crear las categorías Kakeibo sugeridas (opcional; puede repetirse sin duplicar ni sobrescribir):

```bash
python -m money_console.infrastructure.seeds.base
```

También puedes agregarlas desde la aplicación, en **Categorías > Agregar sugeridas**.

Primeros pasos en la aplicación: crea una cuenta, agrega categorías y registra movimientos. Atajos principales:

| Atajo | Acción |
|---|---|
| `Ctrl+G` / `Ctrl+I` / `Ctrl+J` | Nuevo gasto / ingreso / ajuste |
| `Ctrl+T` / `Ctrl+R` | Nueva transferencia / retiro de efectivo |
| `Ctrl+0` a `Ctrl+9` | Cambiar de sección (`Ctrl+0` abre Inicio) |
| `F5` | Actualizar |
| `Ctrl+,` | Ajustes |

Los montos se escriben con punto para los miles y coma para los decimales (`1.234,56`).

### 6.4 Respaldos

**Archivo > Crear respaldo** guarda todos los datos en un archivo JSON. No incluye los ajustes de la aplicación ni la conexión a la base.

**Archivo > Restaurar respaldo** valida el archivo, pide confirmación y **reemplaza todos los datos actuales**. Antes guarda una copia de seguridad en la subcarpeta `backups` de la carpeta de configuración (en Windows, `%LOCALAPPDATA%\money_console\backups`) y muestra su ruta. Si algo falla, no cambia nada. Esas copias no se borran solas.

Los archivos no están cifrados: guárdalos en un lugar seguro. Como alternativa avanzada, PostgreSQL permite copiar la base completa:

```bash
pg_dump --format=custom --file=money_console.dump money_console_dev
pg_restore --clean --if-exists --dbname=money_console_dev money_console.dump
```

### 6.5 Importar y exportar CSV

En **Archivo > Exportar a CSV** e **Importar desde CSV** se intercambian movimientos, cuentas y categorías. Una exportación, aunque esté vacía, sirve como plantilla.

| Archivo | Columnas obligatorias | Columnas opcionales |
|---|---|---|
| Cuentas | `nombre`, `tipo`, `moneda`, `saldo_inicial`, `fecha_saldo_inicial` | `naturaleza`, `activa`, `uuid` |
| Categorías | `nombre`, `grupo` | `activa`, `uuid` |
| Movimientos | `fecha`, `tipo`, `cuenta`, `monto` | `moneda`, `sentido`, `categoria`, `etiquetas`, `descripcion`, `uuid`, `cuenta_uuid`, `categoria_uuid` |

- Importa primero cuentas y categorías, y después movimientos. Las etiquetas deben existir.
- Fechas: `2026-01-31`, `31-01-2026` o `31/01/2026`. Números: sin separador de miles y con coma para los decimales (`1500,75`). Las deudas llevan saldo inicial negativo.
- Los gastos requieren `categoria`; los ajustes, `sentido` (Entrada o Salida). Varias etiquetas se separan con comas.
- Antes de importar se muestra un resumen. Si una fila tiene errores no se importa nada; las filas que ya existen se omiten y nunca se modifican.
- Las transferencias se exportan, pero no se importan: para trasladarlas usa un respaldo.

### 6.6 Actualizaciones

Al actualizar a una versión nueva puede haber migraciones pendientes: aplícalas con `alembic upgrade head` o con el botón **Aplicar migraciones** del diálogo de diagnóstico.

Si PostgreSQL no está disponible o faltan migraciones, se abrirá el diálogo de diagnóstico de conexión.

### 6.4 Pruebas, lint y smoke de empaquetado

```bash
pytest
ruff check .
ruff format --check .
python scripts/smoke_packaging.py
```

El smoke de empaquetado genera un ejecutable mínimo en `smoke_dist/money-console-smoke/` para validar temprano los hooks de PySide6 y Matplotlib.