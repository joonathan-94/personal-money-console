# Product Vision — Personal Money Console

> **Estado:** Borrador en revisión (etapa de documentación)  
> **Tipo de documento:** Visión de producto  
> **Proyecto:** Personal Money Console  
> **Nombre corto:** Money Console  
> **Última actualización:** Diciembre de 2026

---

## 1. Propósito del documento

Este documento establece la visión general de **Personal Money Console**: qué problema busca resolver, cuál es su propósito, bajo qué principios se diseña, a quién está dirigido y qué criterios guían sus decisiones. Sirve como marco común para redactar los requisitos, el modelo de dominio, la arquitectura y el diseño de base de datos. No especifica requisitos detallados ni implica que las funciones descritas ya estén implementadas.

---

## 2. Visión del producto

**Personal Money Console** será una aplicación de escritorio local y *offline-first* para la administración consciente y trazable de las finanzas personales, inspirada en el método japonés **Kakeibo** (*家計簿*).

El producto ayudará a gestionar el dinero de forma ordenada y transparente—permitiendo operar tanto en escenarios con presupuesto ajustado o sin ahorros previos como con ingresos mensuales regulares—mediante el registro riguroso de movimientos, el control entre cuentas, la planificación de presupuestos y metas, el análisis de reportes y la reflexión periódica sobre hábitos de consumo.

---

## 3. Problema y oportunidad

La gestión financiera personal pierde claridad cuando los movimientos se dispersan, no se anotan de manera sistemática, se mezclan transferencias internas con gastos reales o se revisan solo al final del mes. A su vez, muchas herramientas dependen de servicios en la nube o conexiones bancarias externas que no se ajustan a quienes prefieren registro manual y privacidad local.

Personal Money Console propone una solución de escritorio local que permite:
- Registrar y consultar cada movimiento de dinero (ingresos, gastos, retiros de efectivo y transferencias entre cuentas) desde la primera versión.
- Clasificar gastos y hábitos con apoyo de los cuatro grupos Kakeibo (*Survival*, *Optional*, *Culture*, *Extra*) y categorías configurables.
- Planificar presupuestos y objetivos de ahorro con seguimiento claro.
- Visualizar un dashboard de inicio y reportes con exportación e importación en CSV, TXT y JSON.
- Realizar revisiones periódicas al estilo Kakeibo para evaluar decisiones y hábitos.
- Efectuar conversiones y consultas de referencia entre CLP, USD y UF en ambos sentidos, manteniendo el peso chileno como formato principal (`$500`, `$15.000`, `$1.000.000`) y preservando la integridad histórica.

---

## 4. Público objetivo y contexto de uso

El producto está orientado inicialmente a un usuario individual que:
- Administra sus finanzas personales de manera autónoma y prefiere el registro manual.
- Valora la privacidad y el almacenamiento local sin cuentas cloud ni conexiones bancarias.
- Necesita llevar trazabilidad de distintas cuentas o instrumentos (por ejemplo, cuenta vista/débito, crédito, efectivo por retiros en cajero, cuentas de ahorro o instrumentos de ahorro como Cuenta 2) y mover fondos entre ellos con claridad.
- Trabaja principalmente con pesos chilenos (CLP) y requiere conversiones o referencias con USD y UF.
- Desea una herramienta configurable desde ajustes antes de tocar código, rápida y escalable conforme crece el historial.

Desde la versión 0.4.0, varias personas pueden usar la aplicación en el mismo equipo, cada una con sus finanzas. No se contempla en esta etapa una plataforma en la nube, servicio comercial, contabilidad empresarial ni asesoría financiera o de inversión.

---

## 5. Objetivos del producto

### 5.1 Objetivos funcionales y de experiencia
1. **Trazabilidad integral:** registrar y consultar cada movimiento y transferencia entre cuentas sin perder el rastro del dinero.
2. **Planificación y control:** definir presupuestos y metas de ahorro, y contrastarlos con la ejecución real.
3. **Visibilidad y análisis:** ofrecer un dashboard de inicio útil y reportes claros, con exportación e importación en CSV, TXT y JSON.
4. **Reflexión Kakeibo:** facilitar revisiones periódicas estructuradas sobre hábitos, compras y ahorro.
5. **Conversiones confiables:** convertir entre CLP, USD y UF en ambos sentidos con formato principal en CLP (`$15.000`, `$500`, `$1.000.000`) y sin alterar registros históricos.

### 5.2 Objetivos técnicos y de calidad
- Mantener una arquitectura modular por capas (`presentation`, `application`, `domain`, `infrastructure`) con límites claros.
- Garantizar precisión decimal (`Decimal` / `NUMERIC`) y evitar aritmética de punto flotante (`float`) en cálculos monetarios.
- Asegurar un funcionamiento rápido y escalable ante volúmenes crecientes de registros, aplicando concurrencia o asincronía cuando sea coherente para mantener la fluidez de la interfaz.
- Maximizar la configurabilidad de parámetros y preferencias del sistema sin requerir cambios de código.
- Soportar pruebas automatizadas, migraciones controladas y documentación clara para uso diario y portafolio en GitHub.

---

## 6. Principios rectores

1. **Privacidad y control local:** los datos permanecen en el entorno local del usuario; no hay telemetría, publicidad ni cuentas externas obligatorias.
2. **Offline-first:** las funciones centrales operan sin conexión a Internet; cualquier consulta externa de indicadores será explícita, opcional y nunca en segundo plano sin consentimiento.
3. **Precisión financiera:** toda operación monetaria usa tipos decimales exactos y reglas explícitas de redondeo e historización de tasas/valores.
4. **Claridad y configurabilidad:** interfaz práctica para el uso cotidiano y opciones configurables antes de recurrir al código.
5. **Simplicidad arquitectónica sin sobreingeniería:** diseño sólido, extensible y realista para desarrollo individual.
6. **Evolución incremental:** avance por etapas verificables, revisando y aprobando cada hito antes de ampliar el alcance.

---

## 7. Alcance conceptual del producto

Las siguientes áreas forman el alcance conceptual planificado (su detalle, prioridades y criterios se especificarán en los documentos posteriores):

| Área | Propósito general |
|---|---|
| Dashboard | Resumir estado de cuentas, ingresos, gastos, ahorro, presupuestos y evolución. |
| Cuentas y movimientos | Gestionar cuentas/instrumentos, ingresos, gastos, retiros de efectivo y transferencias. |
| Categorías y Kakeibo | Organizar gastos en torno a *Survival*, *Optional*, *Culture* y *Extra* con personalización. |
| Presupuestos y metas | Planificar límites periódicos y seguir aportes, retiros y avances de objetivos. |
| Reportes e intercambio | Analizar períodos y gráficos, e importar/exportar datos en CSV, TXT y JSON. |
| Revisión Kakeibo | Guiar la reflexión periódica sobre hábitos, compras y metas. |
| Conversiones y configuración | Convertir CLP/USD/UF en ambos sentidos y ajustar parámetros de la aplicación. |

---

## 8. Contexto tecnológico en evaluación

La propuesta tecnológica inicial para la aplicación de escritorio en Windows contempla **Python**, **PySide6 (Qt Widgets)**, **PostgreSQL local**, **SQLAlchemy 2.x**, **Psycopg 3**, **Alembic**, **Matplotlib**, **Pytest**, **Ruff** y **PyInstaller** o **`pyside6-deploy`**. No se contempla un backend web con FastAPI, frontend web, Docker ni despliegue en nube en la arquitectura inicial. Los detalles de capas, base de datos, respaldos y empaquetado se precisarán en `ARCHITECTURE.md`, `DATABASE_DESIGN.md` y los correspondientes ADR.

---

## 9. Criterios para decisiones futuras

Ante alternativas técnicas o de diseño, se priorizará la opción que:
1. Resguarde mejor la privacidad y el control local de los datos.
2. Preserve la exactitud numérica y la trazabilidad de movimientos y valores de referencia.
3. Resuelva el problema con la menor complejidad innecesaria y sea mantenible por una sola persona.
4. Mantenga un buen rendimiento y responda con fluidez en la interfaz.
5. Evite dependencias externas innecesarias y permita evolucionar de forma incremental.

---

## 10. Relación con otros documentos y gobernanza

Este documento se complementa con `REQUIREMENTS.md`, `DOMAIN_MODEL.md`, `ARCHITECTURE.md`, `DATABASE_DESIGN.md`, `ROADMAP.md` y los registros en `docs/adr/`. Se elabora y aprueba en la rama `docs/project-documentation` antes de fusionarse a `main`, y cualquier modificación sustancial posterior deberá quedar registrada en el historial de Git.