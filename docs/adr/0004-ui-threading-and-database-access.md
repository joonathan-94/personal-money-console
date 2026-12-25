# ADR-0004: Concurrencia de UI y acceso a base de datos con PySide6

- **Estado:** Aceptado
- **Fecha:** Diciembre de 2026
- **Decisión:** SQLAlchemy síncrono en hilos trabajadores con `QThreadPool`/`QRunnable`, sin `asyncio`/`qasync`.
- **Relacionados:** `ARCHITECTURE.md`

## Contexto

La interfaz se construye con PySide6/Qt Widgets. Las consultas de base de datos, reportes, importaciones, exportaciones, respaldos y consultas externas de tasas pueden tardar y no deben bloquear el hilo de UI. El proyecto es mantenido por una sola persona y debe evitar complejidad innecesaria.

SQLAlchemy 2.x síncrono con Psycopg 3 es la base de persistencia elegida. Las sesiones de SQLAlchemy no son seguras para compartirse entre hilos.

## Decisión

- El hilo principal de Qt gestiona exclusivamente la interfaz: eventos, widgets, diálogos y actualización visual.
- Ninguna consulta o transacción de base de datos, reporte, importación, exportación, respaldo o llamada HTTP se ejecuta en el hilo de UI.
- Se usa SQLAlchemy síncrono en hilos trabajadores; no se adopta `asyncio` ni `qasync` en el MVP.
- Se utiliza `QThreadPool` con tareas `QRunnable` y señales Qt (`started`, `progress`, `finished`, `failed`, `cancelled`).
- Un helper de presentación (`TaskRunner` o equivalente) envuelve la ejecución de casos de uso en workers y gestiona su ciclo de vida.
- Cada worker crea su propia `Session` a partir del `sessionmaker` global; ninguna sesión se comparte entre hilos.
- La UI recibe DTOs simples, no entidades ORM adjuntas a sesión.
- Las operaciones largas muestran progreso cuando aplica y usan cancelación cooperativa en puntos seguros.
- Durante tareas que modifican datos se deshabilitan acciones dependientes para evitar condiciones de carrera.

## Notas de implementación (F8)

- `TaskRunner` emite `finished`, `failed` y `busy_changed`. La interfaz muestra un indicador de actividad; no hay progreso por etapas ni cancelación, porque las operaciones medidas tardan como máximo unos segundos.

## Consecuencias

### Positivas

- Interfaz fluida y responsiva.
- Modelo de concurrencia simple y robusto para un desarrollador solo.
- Evita la complejidad de un bucle de eventos asíncrono conviviendo con Qt.
- Frontera clara entre UI, aplicación y persistencia.

### Negativas y compromisos

- Debe respetarse estrictamente la regla de una sesión por worker y no compartir objetos ORM entre hilos.
- La cancelación es cooperativa, no abrupta.
- Requiere disciplina en el diseño de workers y en la conversión a DTOs.
- Las pruebas de UI y de workers deben cubrir los flujos críticos.

## Alternativas consideradas

- **`asyncio` + `qasync` con SQLAlchemy async:** descartado por mayor complejidad y menor madurez para este caso de uso personal.
- **Consultas bloqueantes en el hilo de UI:** descartado por congelamiento de interfaz.
- **Proceso separado para tareas largas:** sobredimensionado para el MVP.
- **Sesión compartida entre hilos:** descartado por inseguridad y condiciones de carrera.
- **Un `QThread` por operación:** más pesado y propenso a errores de ciclo de vida que `QThreadPool`/`QRunnable`.

## Referencias

- `docs/ARCHITECTURE.md`
- ADR-0002