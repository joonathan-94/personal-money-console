# ADR-0003: Precisión monetaria y manejo de CLP, USD y UF

- **Estado:** Aceptado
- **Fecha:** Diciembre de 2026
- **Decisión:** Uso estricto de `Decimal`/`NUMERIC`, UF como unidad reajustable e historial inmutable de tasas.
- **Relacionados:** `DOMAIN_MODEL.md`, `DATABASE_DESIGN.md`

## Contexto

La aplicación trabaja principalmente con pesos chilenos (CLP), pero requiere referencias y conversiones con USD y UF. La UF es una unidad de cuenta reajustable en Chile, no una moneda corriente. Los errores de punto flotante son inaceptables en cálculos financieros, y los registros históricos no deben cambiar silenciosamente cuando se actualizan tasas o valores.

Se necesita formato CLP legible (`$500`, `$15.000`, `$1.000.000`), conversiones en ambos sentidos, ingreso manual de tasas y consulta externa explícita opcional, todo con trazabilidad.

## Decisión

Se establecen las siguientes reglas:

- Todo cálculo monetario usa `Decimal` en Python y `NUMERIC`/`DECIMAL` en PostgreSQL. Se prohíbe `float`, `REAL` y `DOUBLE PRECISION` para dinero.
- Montos almacenados con `NUMERIC(18,4)`; tasas/valores con `NUMERIC(18,6)`.
- Precisión lógica por unidad: CLP 0 decimales, USD 2 decimales, UF 4 decimales; tasas hasta 6 decimales.
- El redondeo de presentación es `ROUND_HALF_UP` explícito y documentado; la base conserva el valor permitido por la precisión.
- CLP se presenta con separador de miles al estilo chileno: `$500`, `$15.000`, `$1.000.000`.
- UF se modela como unidad de cuenta reajustable, no como moneda corriente.
- Los saldos son firmados: activos positivos, pasivos negativos; la UI presenta deuda en valor absoluto etiquetado.
- `ExchangeRate` es inmutable: registra `rate_type` (`UF`/`USD`), `value_clp`, `effective_date`, `fetched_at`, `source` e `is_manual`.
- Las conversiones explícitas conservan un `RateSnapshot` con la tasa usada.
- Actualizar o consultar una tasa nueva no recalcula movimientos, transferencias, presupuestos ni reportes históricos.
- La tasa vigente para una fecha se resuelve por `effective_date <= fecha`, luego `fetched_at` e `id` más recientes.
- El ingreso manual de tasas siempre está disponible, incluso sin conexión.

## Consecuencias

### Positivas

- Exactitud financiera y trazabilidad histórica.
- Posibilidad de auditar qué tasa se usó en cada conversión.
- Coherencia entre dominio, persistencia y presentación.
- Formato CLP consistente para el usuario.

### Negativas y compromisos

- Mayor cuidado en validaciones de precisión y redondeo en toda la aplicación.
- Las correcciones de tasas generan nuevos registros en lugar de sobrescribir.
- Las operaciones multimoneda requieren conservar snapshots y pruebas específicas.
- La UI debe distinguir claramente entre moneda corriente y unidad reajustable.

## Alternativas consideradas

- **`float` o tipos de punto flotante:** descartado por errores de precisión inaceptables.
- **Guardar solo equivalente en CLP:** descartado porque perdería la unidad original y la trazabilidad de conversiones.
- **Tasas mutables:** descartado porque alteraría silenciosamente el historial.
- **Tratar UF como moneda corriente:** descartado por incorrecto conceptualmente.
- **Actualización automática en segundo plano:** descartado por privacidad, offline-first y control del usuario.

## Referencias

- `docs/DOMAIN_MODEL.md`
- `docs/DATABASE_DESIGN.md`
- ADR-0001