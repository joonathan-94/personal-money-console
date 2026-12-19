# ADR-0005: Proveedor externo de tasas y fallback manual

- **Estado:** Aceptado
- **Fecha:** Diciembre de 2026
- **Decisión:** Consulta externa explícita bajo demanda con `mindicador.cl` como candidato configurable y ingreso manual siempre disponible.
- **Relacionados:** `REQUIREMENTS.md`, `ARCHITECTURE.md`, ADR-0001, ADR-0003

## Contexto

La aplicación necesita valores de UF y USD para referencias y conversiones. Debe funcionar offline, respetar la privacidad y no consultar Internet en segundo plano. El usuario puede no tener conexión o preferir ingresar valores manualmente.

Se requiere registrar valor, fuente, fecha de vigencia y fecha de consulta, sin alterar registros históricos. También se necesita una forma simple de obtener valores actuales cuando el usuario lo solicite explícitamente.

## Decisión

- Se define el puerto de aplicación `RateProvider` para obtener valores vigentes de UF o USD.
- El adaptador inicial en infraestructura es `MindicadorRateProvider`, usando `httpx`, URL base configurable y timeout explícito (por ejemplo, 5 segundos).
- `mindicador.cl` se considera proveedor candidato por defecto, configurable en ajustes; el contrato exacto se validará en implementación.
- La consulta externa ocurre solo por acción explícita del usuario, con confirmación previa cuando corresponda, y se ejecuta en un worker thread.
- No se realizan reintentos automáticos ni consultas programadas en segundo plano en el MVP.
- Al obtener un valor se registra un `ExchangeRate` inmutable con `source`, `effective_date`, `fetched_at`, `is_manual=False`.
- El ingreso manual siempre está disponible sin conexión y crea un `ExchangeRate` con `is_manual=True` y fuente indicada.
- Si no hay red, la API falla o la respuesta es inválida, se muestra un error claro y se ofrece el ingreso manual como alternativa.
- La UI muestra la última tasa registrada localmente con fecha y fuente como referencia; no consulta la red automáticamente.
- Las pruebas usan `FakeRateProvider` y respuestas HTTP simuladas.

## Consecuencias

### Positivas

- Control total del usuario sobre cuándo se accede a Internet.
- Funcionamiento offline garantizado.
- Trazabilidad de la fuente y fecha de cada tasa.
- Bajo acoplamiento a un proveedor concreto.

### Negativas y compromisos

- Los valores pueden quedar desactualizados hasta que el usuario consulte o ingrese manualmente.
- El contrato del proveedor externo puede cambiar y requerir mantenimiento.
- No hay actualización automática de indicadores en el MVP.
- Se debe cuidar el manejo de errores de red y timeouts.

## Alternativas consideradas

- **Consulta automática en segundo plano:** descartada por privacidad, offline-first y control del usuario.
- **Sin consulta externa en absoluto:** válida, pero menos conveniente; se mantiene como fallback permanente mediante ingreso manual.
- **Múltiples proveedores en MVP:** sobredimensionado; evaluable Post-MVP.
- **Incluir tasas estáticas en el paquete:** descartado por quedar obsoletas rápidamente.
- **Scraping bancario:** fuera de alcance y contrario a los principios del proyecto.

## Referencias

- `docs/REQUIREMENTS.md`
- `docs/ARCHITECTURE.md`
- ADR-0001
- ADR-0003