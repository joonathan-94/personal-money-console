# Personal Money Console

**Personal Money Console** es una aplicación de escritorio local y *offline-first* para la gestión consciente de finanzas personales, inspirada en el método japonés **Kakeibo**. Permite registrar y trazar cada movimiento de dinero, administrar cuentas y transferencias, planificar presupuestos y metas de ahorro, analizar reportes y reflexionar sobre hábitos financieros, manteniendo los datos bajo control local.

> **Estado del proyecto:** MVP completo (F0 a F8), versión 0.6.1  
> **Plataforma objetivo inicial:** Windows  
> **Lenguaje principal:** Python  
> **Interfaz de escritorio:** PySide6 (Qt Widgets)  
> **Base de datos:** PostgreSQL local

![Inicio: saldos, próximos pagos, evolución de seis meses, metas y presupuestos](docs/images/inicio.png)

![Plan del mes: cuánto se puede gastar hoy, cuánto queda, gasto estimado y colchón](docs/images/plan-del-mes.png)

| Movimientos | Tarjetas de crédito |
|---|---|
| ![Lista de movimientos con filtros](docs/images/movimientos.png) | ![Cuentas, con lo que hay que pagar de la tarjeta, lo que se facturará, el cupo y el pago mínimo](docs/images/tarjetas.png) |

| Reportes | Revisión Kakeibo |
|---|---|
| ![Gastos por grupo y categoría](docs/images/reportes.png) | ![Comparación mensual y reflexión](docs/images/revision-kakeibo.png) |

| Sugerencias al registrar | Historial de actividad |
|---|---|
| ![Formulario de un gasto: la lista de descripciones usadas y, al elegir una, la categoría y la cuenta completadas](docs/images/sugerencias.png) | ![Lista de lo creado, cambiado y eliminado, con los datos de antes y después de un gasto](docs/images/historial.png) |

![Inicio con el tema Matrix RGB: consola negra, letras verdes, detalles morados y tres sombras que acompañan el mes](docs/images/matrix-rgb.png)

Las capturas usan los datos ficticios de demostración. Para probarla con ellos, ve a [6.4](#64-probar-con-datos-de-demostración); para generar el instalador, a [6.8](#68-instalador-para-windows).

**Instalar en Windows:** descarga `money-console-X.Y.Z-setup.exe` desde [Releases](https://github.com/joonathan-94/personal-money-console/releases), instálalo y, en el primer inicio, pulsa **Crear la base por mí**. Necesitas [PostgreSQL](https://www.postgresql.org/download/windows/) 15 o posterior.

---

## 1. Propósito y enfoque

El proyecto busca resolver la gestión cotidiana del dinero en un entorno privado y sin depender de cuentas en la nube, sincronización remota ni conexiones bancarias. Está concebido para uso personal—adaptable tanto a etapas con presupuesto acotado o sin ahorros acumulados como a períodos de ingreso mensual regular—y como proyecto de portafolio técnico en GitHub.

Principios clave:
- **Privacidad y control local:** los datos residen en el equipo del usuario, sin telemetría ni servicios obligatorios en línea.
- **Trazabilidad de movimientos y cuentas:** registro explícito de ingresos, gastos, retiros de efectivo y transferencias entre cuentas desde la primera versión.
- **Precisión decimal y formato CLP:** cálculos monetarios con `Decimal` en Python y `NUMERIC`/`DECIMAL` en PostgreSQL (sin `float`), presentando los pesos chilenos en formato `$500`, `$15.000` o `$1.000.000`, junto con soporte de conversiones y referencias con USD y UF.
- **Configurabilidad y rendimiento:** ajustes configurables sin modificar código, consultas ágiles y diseño preparado para crecer en volumen de registros y fluidez en interfaz.

---

## 2. Funciones

Todas estas áreas están disponibles:
- **Dashboard principal:** saldos por cuenta; ingresos, gastos y ahorro del mes comparados con los mismos días del mes anterior; tasa de ahorro, gasto diario promedio, gasto por grupo Kakeibo, mayores categorías, presupuestos, metas y accesos rápidos.
- **Movimientos y cuentas:** registro, edición, eliminación, filtros, retiros de efectivo y transferencias entre cuentas (p. ej., cuenta corriente/vista, efectivo, ahorro o cuentas de ahorro previsional/voluntaria como Cuenta 2).
- **Sugerencias y avisos:** al escribir la descripción se completan la categoría, la cuenta y el monto habituales, y la aplicación pregunta si algo parece repetido, fuera de lo normal o pendiente en Recurrentes. Se calcula en el equipo, sin Internet, y se puede apagar.
- **Categorías y método Kakeibo:** clasificación articulada con los cuatro grupos Kakeibo (*Survival*, *Optional*, *Culture*, *Extra*) y categorías personalizables.
- **Presupuestos y metas de ahorro:** planificación mensual, seguimiento de límites y aportes/retiros hacia metas.
- **Recurrentes y próximos pagos:** ingresos, gastos y transferencias semanales, mensuales o anuales que la aplicación propone en su fecha. Solo se registran al confirmarlos.
- **Tarjetas de crédito:** con su día de corte y de pago, cuánto pagar y hasta cuándo, lo que se facturará después, el cupo disponible y las compras en cuotas sin interés. Es opcional por tarjeta.
- **Plan del mes:** ingresos esperados, ahorro y gastos fijos para saber cuánto puedes gastar hoy y esta semana, cuánto costaría el mes a este ritmo y cuántos meses cubren tus ahorros.
- **Reportes, importación y exportación:** gráficos, comparativas e intercambio de datos en CSV, TXT y JSON.
- **Revisión Kakeibo:** instancia periódica de reflexión sobre hábitos, decisiones y resultados del período.
- **Manual de ayuda:** dentro de la aplicación, sin conexión, con índice y búsqueda.
- **Temas:** automático (sigue a Windows), claro, oscuro y Matrix RGB, de estilo consola.
- **Lectura cómoda:** tres tamaños de texto, contraste reforzado y tonos cálidos con menos luz azul, en cualquier tema. Los colores se distinguen también con daltonismo.
- **Historial de actividad:** qué se creó, cambió o eliminó y cuándo, con todos los datos antes y después. Con búsqueda, filtros y acceso desde cada sección, y con los accesos de cada usuario.
- **Conversiones CLP / USD / UF:** conversiones y referencias en ambos sentidos con registro de valores y fechas, sin alterar cálculos históricos.

---

## 3. Stack tecnológico inicial

- **Lenguaje:** Python
- **Interfaz gráfica:** PySide6 y Qt Widgets (paquete `PySide6-Essentials`, sin WebEngine ni complementos)
- **Base de datos:** PostgreSQL local (versión validada: 18; mínima recomendada: 15+)
- **Acceso a datos y migraciones:** SQLAlchemy 2.x, Psycopg 3 y Alembic
- **Visualización:** gráficos dibujados con Qt (`QPainter`)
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
  - `0007-charts-with-qt.md`
  - `0008-local-users-and-separate-spaces.md`

---

## 5. Flujo de trabajo y estado actual

El MVP se desarrolló por fases según `docs/ROADMAP.md`, de F0 (base técnica) a F8 (datos de demostración, empaquetado y cierre). Las ideas para después del MVP están en la sección final de ese documento.

Los commits siguen convenciones en inglés (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`), manteniendo la documentación principal en español y los identificadores de código en inglés.

---

## 6. Puesta en marcha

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

La primera vez, **Inicio** ofrece los primeros pasos: elegir la moneda, crear la primera cuenta y agregar las categorías sugeridas. Las secciones sin datos explican para qué sirven y tienen un botón para empezar.

El botón **Ayuda** de cada sección, o `F1`, abre el manual en el tema de la pantalla actual. Tiene índice y búsqueda, y funciona sin conexión.

El menú agrupa las secciones en **Día a día**, **Planificación**, **Análisis** y **Configuración**. Atajos principales:

| Atajo | Acción |
|---|---|
| `Ctrl+G` / `Ctrl+I` / `Ctrl+J` | Nuevo gasto / ingreso / ajuste |
| `Ctrl+T` / `Ctrl+R` | Nueva transferencia / retiro de efectivo |
| `Ctrl+0` a `Ctrl+9` | Cambiar de sección, en el orden del menú (`Ctrl+0` abre Inicio) |
| `F1` | Manual de ayuda |
| `F5` | Actualizar |
| `Ctrl+H` | Historial de actividad |
| `Ctrl++` / `Ctrl+-` | Agrandar / reducir el texto |
| `Ctrl+Shift+T` | Cambiar al tema siguiente |
| `Ctrl+,` | Ajustes |
| `Ctrl+L` | Bloquear |

**Acceso:** en el primer inicio creas el administrador y guardas el código de recuperación. La aplicación pide la contraseña al abrir y se bloquea tras 15 minutos sin uso (ajustable). El inicio de sesión no cifra la base de datos.

**Usuarios:** el administrador crea cuentas en la sección **Usuarios** con una contraseña temporal; cada persona elige la suya al entrar. Cada usuario tiene sus propias finanzas y preferencias. La contraseña propia se cambia en **Archivo > Cambiar contraseña**.

Los montos se escriben con punto para los miles y coma para los decimales (`1.234,56`).

En las listas, `Enter` abre la fila elegida, `Supr` la elimina (siempre pregunta antes) y el botón derecho muestra lo que puedes hacer con ella. Los gráficos muestran las cifras exactas al pasar el ratón.

El mismo menú ofrece **Ver historial**, con todo lo que ocurrió con esa fila. El botón **Historial** de cada sección muestra lo que se hizo en ella, y `Ctrl+H`, todo.

Al registrar un movimiento, `↓` en la descripción muestra las que más usas.

El tema se elige con el botón al pie del menú lateral o en **Ver > Tema**, cambia al instante y se recuerda. Ahí mismo están el tamaño del texto, el contraste reforzado y los tonos cálidos. Las transiciones (listas, menús, botones, secciones, cambio de tema, cifras, barras y gráficos) y las animaciones de Matrix RGB se apagan en **Ajustes**; tampoco se muestran si Windows tiene desactivados los efectos de animación. Cada tema cambia de sección a su manera: en claro se despliega de arriba abajo y en Matrix RGB se deshace en columnas. Cada tema tiene además su propio maneki-neko al pie del menú.

### 6.4 Probar con datos de demostración

Usa una base aparte, para no mezclar datos ficticios con los tuyos. Crea la base con pgAdmin o `psql`:

```sql
CREATE DATABASE money_console_demo OWNER money_console ENCODING 'UTF8';
```

Cambia en `.env` el nombre de la base de `MONEY_CONSOLE_DATABASE_URL` a `money_console_demo` y ejecuta:

```bash
alembic upgrade head
python -m money_console.infrastructure.seeds.demo --database-url "postgresql+psycopg://money_console:TU_PASSWORD_LOCAL@localhost:5432/money_console_demo" --confirm
python -m money_console
```

- Carga seis meses de datos relativos a la fecha actual: cuentas, movimientos, transferencias, tasas inventadas, presupuestos, metas, revisiones, recurrentes y planes.
- Solo funciona en bases cuyo nombre termina en `_demo` o `_dev`, y se detiene si ya hay cuentas que no son de la demostración. Repetir el comando no duplica nada.
- Con `--extra-movements 50000` agrega movimientos para probar el rendimiento; `python scripts/measure_performance.py --database-url URL` mide las pantallas y cuenta sus consultas sin modificar datos. Con `--files` mide el respaldo y los CSV.

Al terminar, vuelve a poner tu base en `.env`.

### 6.5 Respaldos

**Archivo > Crear respaldo** guarda todos los datos en un archivo JSON. No incluye los ajustes de la aplicación ni la conexión a la base.

**Archivo > Restaurar respaldo** valida el archivo, pide confirmación y **reemplaza todos los datos actuales**. Antes guarda una copia de seguridad en la subcarpeta `backups` de la carpeta de configuración (en Windows, `%LOCALAPPDATA%\money_console\backups`) y muestra su ruta. Si algo falla, no cambia nada. Esas copias no se borran solas.

**Respaldos automáticos:** al abrir la aplicación se crea uno al día, solo si hubo cambios, y se conservan los últimos 10. Se guardan comprimidos (`.json.gz`) y se restauran igual que los demás. En **Archivo > Ajustes > Respaldos** puedes elegir la frecuencia, la cantidad y la carpeta; una en otro disco también te protege si falla el principal. Los más recientes aparecen en **Archivo > Restaurar respaldo**.

Los respaldos de versiones anteriores se convierten al restaurarlos. Al revés no: uno creado con esta versión no se abre en la 0.5.0 ni en las anteriores.

Los archivos no están cifrados: guárdalos en un lugar seguro. Como alternativa avanzada, PostgreSQL permite copiar la base completa:

```bash
pg_dump --format=custom --file=money_console.dump money_console_dev
pg_restore --clean --if-exists --dbname=money_console_dev money_console.dump
```

### 6.6 Importar y exportar CSV

En **Archivo > Exportar a CSV** e **Importar desde CSV** se intercambian movimientos, cuentas y categorías. Una exportación, aunque esté vacía, sirve como plantilla.

| Archivo | Columnas obligatorias | Columnas opcionales |
|---|---|---|
| Cuentas | `nombre`, `tipo`, `moneda`, `saldo_inicial`, `fecha_saldo_inicial` | `naturaleza`, `activa`, `uuid` |
| Categorías | `nombre`, `grupo` | `activa`, `uuid` |
| Movimientos | `fecha`, `tipo`, `cuenta`, `monto` | `moneda`, `sentido`, `categoria`, `etiquetas`, `descripcion`, `cuotas`, `uuid`, `cuenta_uuid`, `categoria_uuid` |

- Importa primero cuentas y categorías, y después movimientos. Las etiquetas deben existir.
- Fechas: `2026-01-31`, `31-01-2026` o `31/01/2026`. Números: sin separador de miles y con coma para los decimales (`1500,75`). Las deudas llevan saldo inicial negativo.
- Los gastos requieren `categoria`; los ajustes, `sentido` (Entrada o Salida). Varias etiquetas se separan con comas.
- Antes de importar se muestra un resumen. Si una fila tiene errores no se importa nada; las filas que ya existen se omiten y nunca se modifican.
- Las transferencias se exportan, pero no se importan: para trasladarlas usa un respaldo.

### 6.7 Actualizaciones

Al actualizar a una versión nueva puede haber migraciones pendientes: aplícalas con `alembic upgrade head` o con el botón **Preparar tablas** del diálogo de diagnóstico.

Si PostgreSQL no está disponible o faltan migraciones, se abrirá el diálogo de diagnóstico de conexión.

### 6.8 Instalador para Windows

Requiere [Inno Setup 6](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`):

```bash
python scripts/build_windows.py
```

Genera en `dist/`:

- `money-console-X.Y.Z-setup.exe`: instalador, sin permisos de administrador.
- `money-console-X.Y.Z-windows.zip`: la misma aplicación en una carpeta comprimida.

Quien la use no necesita Python, pero sí PostgreSQL: en el primer inicio, el botón **Crear la base por mí** crea la base y las tablas. Para actualizar basta con ejecutar el instalador nuevo; desinstalar no borra los datos ni los respaldos. El programa no está firmado, por lo que Windows puede mostrar un aviso.

GitHub Actions (`windows.yml`) prueba el instalador en un Windows limpio con `scripts/check_installer.ps1`.

### 6.9 Pruebas y lint

```bash
pytest
ruff check .
ruff format --check .
```

Las pruebas de integración vacían las tablas de la base indicada en `MONEY_CONSOLE_TEST_DATABASE_URL`, cuyo nombre debe terminar en `_test`.