# ADR-0002: Selección de PostgreSQL local como motor de base de datos

- **Estado:** Aceptado
- **Fecha:** Diciembre de 2026
- **Decisión:** PostgreSQL local con SQLAlchemy 2.x, Psycopg 3 y Alembic.
- **Relacionados:** `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, ADR-0001

## Contexto

El dominio requiere integridad relacional fuerte, precisión decimal exacta, restricciones, índices, transacciones y consultas de reportes sobre cuentas, movimientos, transferencias, presupuestos, metas y tasas históricas. El entorno local ya dispone de PostgreSQL 18 operativo con el superusuario `postgres`, y existe experiencia previa con bases separadas de desarrollo y pruebas.

El proyecto es de un solo usuario y debe seguir siendo mantenible por una persona, pero sin sacrificar rigor financiero ni capacidades de evolución.

## Decisión

Se adopta PostgreSQL local como único motor de base de datos del MVP:

- Versión validada: PostgreSQL 18; versión mínima recomendada PostgreSQL 15+.
- Acceso con SQLAlchemy 2.x síncrono y driver Psycopg 3.
- Migraciones con Alembic.
- Bases separadas: `money_console_dev` para desarrollo y `money_console_test` para pruebas de integración.
- Esquema `public` con tablas en `snake_case` plural y restricciones con nomenclatura determinista.
- SQLite no se usa como sustituto en pruebas de integración ni como motor alternativo del MVP.
- La aplicación no crea bases automáticamente; diagnostica, guía y aplica migraciones con confirmación explícita.
- En MVP no se empaqueta PostgreSQL portable; se documenta como prerrequisito local.

## Consecuencias

### Positivas

- Tipos `NUMERIC`/`DECIMAL`, restricciones `CHECK`, claves foráneas, índices parciales y transacciones robustas.
- Paridad entre desarrollo, pruebas y uso real.
- Buen soporte para consultas de reportes y crecimiento del historial.
- Aprovechamiento de un entorno PostgreSQL ya validado localmente.

### Negativas y compromisos

- Requiere instalación, configuración y mantenimiento de PostgreSQL local.
- Las pruebas de integración necesitan PostgreSQL real y un service container en CI.
- El empaquetado de la aplicación no es autosuficiente respecto de la base de datos.
- Se debe cuidar la gestión de credenciales locales y la creación manual de rol y bases.

## Alternativas consideradas

- **SQLite embebido:** más simple de distribuir, pero descartado por menores garantías de concurrencia, tipos y restricciones frente al rigor financiero requerido, y por alejarse del entorno PostgreSQL validado.
- **MySQL/MariaDB:** descartado por menor alineación con el entorno local y con las decisiones de tipos/índices ya tomadas.
- **DuckDB:** orientado a analítica, no a operación transaccional del dominio.
- **Base de datos en la nube:** contradice ADR-0001 y el principio de privacidad local.

## Referencias

- `docs/ARCHITECTURE.md`
- `docs/DATABASE_DESIGN.md`
- ADR-0001