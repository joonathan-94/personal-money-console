# ADR-0001: Arquitectura local y offline-first

- **Estado:** Aceptado
- **Fecha:** Diciembre de 2026
- **Decisión:** Aplicación de escritorio local y offline-first, sin nube ni telemetría.
- **Relacionados:** `PRODUCT_VISION.md`, `REQUIREMENTS.md`, `ARCHITECTURE.md`

## Contexto

Personal Money Console administra información financiera personal sensible. El usuario prioriza privacidad, control local de los datos y funcionamiento sin depender de servicios en línea, cuentas cloud, sincronización remota ni conexiones bancarias. El producto está orientado a uso personal en Windows y como proyecto de portafolio técnico.

Se requiere que las funciones centrales operen sin Internet, que no exista telemetría ni publicidad, y que cualquier consulta externa —por ejemplo, valores de UF o USD— sea explícita, opcional y bajo demanda del usuario.

## Decisión

Se adopta una arquitectura de aplicación de escritorio local y offline-first:

- Los datos residen en una base PostgreSQL local en el equipo del usuario.
- Las funciones centrales operan sin conexión a Internet.
- No se incluye telemetría, publicidad, sincronización multidispositivo ni backend en la nube.
- No se contempla conexión bancaria automática ni scraping de bancos.
- Cualquier consulta externa de indicadores es explícita, opcional, bajo demanda y con confirmación del usuario; nunca se ejecuta en segundo plano sin consentimiento.
- El respaldo y la restauración son responsabilidad del usuario, con herramientas provistas por la aplicación y documentación de apoyo.

## Consecuencias

### Positivas

- Privacidad y control local efectivos.
- Independencia de servicios externos y de conectividad permanente.
- Menor complejidad operativa al no existir backend, autenticación multiusuario ni sincronización.
- Coherencia con el propósito personal y de portafolio del proyecto.

### Negativas y compromisos

- El usuario debe instalar y mantener PostgreSQL local y gestionar sus respaldos.
- No existe sincronización automática entre dispositivos.
- Las tasas o indicadores externos solo se actualizan cuando el usuario lo solicita o los ingresa manualmente.
- La seguridad local y el resguardo de exportaciones quedan bajo responsabilidad del usuario en el MVP.

## Alternativas consideradas

- **Aplicación SaaS en la nube:** descartada por privacidad, complejidad, costos operativos y dependencia de Internet.
- **Aplicación web local con backend:** descartada por agregar stack y complejidad innecesarios para un usuario individual.
- **Arquitectura híbrida con sincronización opcional:** descartada en MVP por complejidad y riesgo de filtrar datos; evaluable solo si el enfoque del producto cambia.
- **SQLite embebido:** descartado como motor principal en ADR-0002 por integridad, tipos y paridad con el entorno PostgreSQL validado.

## Referencias

- `docs/PRODUCT_VISION.md`
- `docs/REQUIREMENTS.md`
- `docs/ARCHITECTURE.md`