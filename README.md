# Personal Money Console

**Personal Money Console** es una aplicación de escritorio para la gestión de finanzas personales, inspirada en el método japonés Kakeibo. Su objetivo es permitir que cada persona registre, organice, revise y comprenda sus hábitos financieros, manteniendo el control de sus datos en un entorno local y privado.

> **Estado del proyecto:** planificación y desarrollo inicial  
> **Plataforma objetivo inicial:** Windows  
> **Lenguaje principal:** Python  
> **Interfaz de escritorio:** PySide6  
> **Base de datos:** PostgreSQL local

---

## 1. Visión del proyecto

Desarrollar una aplicación de escritorio funcional que facilite la administración de las finanzas personales mediante herramientas de registro, planificación, análisis y seguimiento.

El proyecto toma como referencia la filosofía Kakeibo: no se trata solamente de registrar cuánto dinero se gasta, sino también de promover decisiones financieras conscientes, identificar hábitos de consumo y establecer objetivos de ahorro.

Personal Money Console es, en esta etapa, un proyecto personal de aprendizaje y portafolio profesional. Su uso inicial será local. La comercialización o distribución pública no forma parte del alcance actual.

## 2. Principios del proyecto

- **Privacidad:** la información financiera debe permanecer bajo el control del usuario y almacenarse localmente.
- **Funcionamiento sin conexión:** las funcionalidades principales deben operar sin necesitar Internet.
- **Control manual:** el usuario decide qué información registra y cuándo la modifica.
- **Precisión financiera:** los cálculos monetarios deben utilizar tipos de datos decimales, evitando errores propios de la aritmética de punto flotante.
- **Mantenibilidad:** el código debe organizarse mediante responsabilidades claras, pruebas automatizadas y documentación técnica.
- **Desarrollo incremental:** cada etapa debe implementarse, probarse y revisarse antes de avanzar.

## 3. Alcance y funcionalidades previstas

Los siguientes módulos representan el alcance proyectado del producto. Son objetivos de desarrollo y no funcionalidades que ya estén implementadas.

### 3.1 Panel principal

- Resumen de ingresos, gastos y ahorro del período seleccionado.
- Estado de presupuestos y objetivos de ahorro.
- Indicadores financieros y evolución mensual.
- Acceso rápido a las principales funciones.

### 3.2 Registro de ingresos y gastos

- Registrar manualmente ingresos y gastos.
- Almacenar fecha, monto, moneda, categoría, descripción y observaciones.
- Editar y eliminar registros.
- Buscar, filtrar y consultar movimientos por distintos criterios.

### 3.3 Categorías y método Kakeibo

La clasificación inicial considerará los cuatro grupos tradicionales del método Kakeibo:

- **Supervivencia (Survival):** necesidades esenciales y gastos indispensables del día a día.
- **Opcionales (Optional):** compras y consumos no esenciales.
- **Cultura (Culture):** libros, aprendizaje, actividades culturales y formación.
- **Extras (Extra):** gastos imprevistos, ocasionales o excepcionales.

Las categorías podrán personalizarse, procurando conservar su relación con estos cuatro grupos iniciales. El modelo definitivo se establecerá durante el diseño de la base de datos.

### 3.4 Presupuestos

- Crear presupuestos mensuales.
- Definir límites de gasto por categoría o grupo.
- Comparar montos planificados con gastos reales.
- Consultar el nivel de cumplimiento de cada presupuesto.

### 3.5 Ahorros y objetivos financieros

- Crear objetivos de ahorro con montos y fechas de referencia.
- Registrar aportes y, cuando corresponda, retiros.
- Consultar el avance de cada objetivo.
- Visualizar el progreso respecto de la meta establecida.

### 3.6 Informes y análisis

- Consultar ingresos y gastos a lo largo del tiempo.
- Comparar períodos y categorías.
- Visualizar tendencias y distribución de gastos mediante gráficos.
- Exportar información seleccionada para análisis personal y respaldo.

### 3.7 Revisión mensual Kakeibo

Incorporar un espacio de revisión periódica que ayude al usuario a reflexionar sobre preguntas como:

- ¿Cuánto dinero tuve disponible?
- ¿Cuánto gasté y cuánto logré ahorrar?
- ¿Qué gastos fueron necesarios y cuáles podría haber evitado?
- ¿Qué decisiones financieras resultaron positivas?
- ¿Qué puedo mejorar durante el próximo mes?

### 3.8 Herramientas financieras: CLP, USD y UF

Se contempla un módulo opcional para realizar conversiones, consultar valores de referencia y efectuar simulaciones financieras utilizando:

- Peso chileno (CLP).
- Dólar estadounidense (USD).
- Unidad de Fomento (UF).

Este módulo será complementario: no debe ser una dependencia para el funcionamiento de las herramientas principales de administración financiera.

Criterios para el manejo de valores de referencia:

- La actualización de valores externos será voluntaria y solicitada explícitamente por el usuario.
- No se realizarán consultas automáticas en segundo plano.
- Los valores utilizados se almacenarán localmente.
- Cada valor obtenido externamente deberá conservar su fuente, fecha de vigencia y fecha de consulta.
- El usuario podrá ingresar valores manualmente si prefiere no utilizar una fuente externa.
- Los cálculos históricos deberán conservar el valor de referencia utilizado originalmente.
- Antes de implementar consultas en línea se seleccionará y documentará una fuente confiable para los valores aplicables en Chile.

---

## 4. Privacidad y conectividad

La aplicación se diseñará para reducir al mínimo las dependencias externas y mantener la información financiera en el equipo del usuario.

### Fuera del alcance inicial

- Cuentas en la nube o sincronización externa.
- Autenticación mediante proveedores externos.
- Conexión directa a cuentas bancarias.
- Importación automática de movimientos bancarios.
- Publicidad, analítica de uso o telemetría.
- Servicios en línea obligatorios.
- Consulta automática de cotizaciones en segundo plano.

El acceso a Internet podrá utilizarse exclusivamente en el módulo opcional de valores de referencia y solo después de una acción explícita del usuario. El flujo principal de administración financiera deberá seguir funcionando sin conexión.

El funcionamiento local no elimina la necesidad de proteger el equipo, las credenciales de PostgreSQL y las copias de seguridad. Los procedimientos de respaldo y restauración se diseñarán y documentarán durante el desarrollo.

## 5. Tecnologías propuestas

| Área | Tecnología | Propósito |
|---|---|---|
| Lenguaje | Python | Lógica de la aplicación y reglas de negocio |
| Interfaz de escritorio | PySide6 + Qt Widgets | Construcción de la interfaz gráfica |
| Base de datos | PostgreSQL local | Almacenamiento persistente de información |
| ORM | SQLAlchemy 2.x | Mapeo y consultas a la base de datos |
| Driver PostgreSQL | Psycopg 3 | Conexión con PostgreSQL |
| Migraciones | Alembic | Control de versiones del esquema de datos |
| Gráficos | Matplotlib | Informes y visualizaciones financieras |
| Pruebas | Pytest | Pruebas automatizadas |
| Calidad de código | Ruff | Análisis y formato del código |
| Empaquetado | PyInstaller o `pyside6-deploy` | Generación de ejecutable para Windows |

La arquitectura inicial será de escritorio: la aplicación se conectará a la base de datos local mediante su capa de infraestructura.

**FastAPI, un frontend web, Docker, AWS y el despliegue en servicios externos no forman parte de la arquitectura inicial.**

### Precisión en los cálculos financieros

- Utilizar `Decimal` de Python para operaciones monetarias.
- Utilizar `NUMERIC` en PostgreSQL para almacenar montos y valores decimales.
- Evitar `float` para cálculos financieros.
- Definir explícitamente las reglas de monedas, precisión y redondeo durante el diseño del dominio y de la base de datos.

## 6. Enfoque de arquitectura

El código se organizará por capas para separar la interfaz, los casos de uso, las reglas de negocio y los detalles técnicos.

- **Presentación (`presentation`):** ventanas, diálogos y componentes reutilizables de PySide6.
- **Aplicación (`application`):** casos de uso y servicios que coordinan las operaciones.
- **Dominio (`domain`):** entidades financieras, objetos de valor y reglas de negocio.
- **Infraestructura (`infrastructure`):** conexión PostgreSQL, modelos SQLAlchemy, repositorios y adaptadores para consultar valores externos.

Este enfoque busca que las reglas financieras puedan probarse sin depender de la interfaz gráfica ni de una conexión real a la base de datos en cada prueba.

### Estructura inicial propuesta

```text
personal-money-console/
├── alembic/                      # Migraciones de la base de datos
├── docs/                         # Documentación funcional y técnica
├── src/
│   └── money_console/
│       ├── main.py
│       ├── presentation/
│       │   ├── windows/
│       │   ├── dialogs/
│       │   └── widgets/
│       ├── application/
│       │   ├── services/
│       │   └── use_cases/
│       ├── domain/
│       │   ├── entities/
│       │   ├── value_objects/
│       │   └── rules/
│       ├── infrastructure/
│       │   ├── database/
│       │   ├── repositories/
│       │   └── exchange_rates/
│       └── resources/
├── tests/
├── .env.example
├── .gitignore
├── pyproject.toml
└── README.md
```

Esta estructura es una propuesta inicial. Podrá ajustarse a medida que se validen las responsabilidades de cada módulo y las necesidades reales de implementación.

## 7. Plan de desarrollo

El desarrollo se organizará en etapas para mantener un avance controlado y verificable.

### Fase 0 — Definición del producto y decisiones técnicas

- Confirmar nombre, propósito, principios y alcance inicial.
- Definir requerimientos funcionales y no funcionales.
- Documentar el modelo de clasificación Kakeibo.
- Definir el enfoque inicial de arquitectura y base de datos.
- Registrar las decisiones técnicas relevantes mediante ADR (*Architecture Decision Records*).

### Fase 1 — Repositorio y estructura base

- Crear el repositorio local y el repositorio remoto en GitHub.
- Incorporar README, `.gitignore` y `pyproject.toml`.
- Establecer la estructura `src/` y el paquete inicial.
- Definir el flujo de trabajo con Git y las convenciones de commits.

### Fase 2 — Entorno de desarrollo y persistencia

- Crear y configurar el entorno virtual de Python.
- Instalar y configurar las dependencias iniciales.
- Establecer la conexión con PostgreSQL local.
- Configurar SQLAlchemy y Alembic.
- Incorporar pruebas iniciales y validar las migraciones de base de datos.

### Fase 3 — MVP de finanzas personales

- Implementar el modelo de dominio y los casos de uso.
- Desarrollar el registro de ingresos y gastos.
- Implementar los grupos Kakeibo y las categorías personalizables.
- Crear las primeras pantallas de escritorio y conectarlas con la capa de aplicación.

### Fase 4 — Presupuestos, objetivos y revisión mensual

- Implementar presupuestos mensuales y límites por categoría.
- Incorporar objetivos de ahorro y seguimiento de avances.
- Desarrollar el flujo de reflexión mensual Kakeibo.
- Construir un panel principal con información persistida.

### Fase 5 — Informes y análisis financiero

- Incorporar filtros por fecha y categoría.
- Implementar comparaciones mensuales y por período.
- Añadir gráficos y opciones de exportación.

### Fase 6 — Herramientas CLP, USD y UF

- Definir reglas de conversión y manejo de valores históricos.
- Incorporar ingreso manual de valores.
- Seleccionar y documentar una fuente confiable para actualizaciones opcionales.
- Almacenar fuente, fecha de vigencia y fecha de consulta.
- Implementar conversiones y simulaciones financieras.

### Fase 7 — Calidad y distribución para Windows

- Ampliar las pruebas automatizadas y validaciones.
- Revisar privacidad, manejo de errores e integridad de datos.
- Implementar procesos de respaldo y restauración.
- Mejorar usabilidad y accesibilidad.
- Generar y probar un ejecutable para Windows.
- Documentar instalación, configuración y uso.

Las fases podrán solaparse cuando tenga sentido, pero cada hito deberá revisarse y probarse antes de avanzar al siguiente.

## 8. Plan de documentación

La carpeta `docs/` reunirá progresivamente la documentación del producto y de sus decisiones técnicas. Se contempla inicialmente:

- `PRODUCT_VISION.md`: propósito, visión y principios del producto.
- `REQUIREMENTS.md`: requerimientos funcionales y no funcionales.
- `KAKEIBO_METHODOLOGY.md`: metodología y clasificación de gastos.
- `ARCHITECTURE.md`: arquitectura y responsabilidades de las capas.
- `DATABASE_DESIGN.md`: modelo de datos y criterios de persistencia.
- `PRIVACY_SECURITY.md`: privacidad, protección de datos y respaldos.
- `EXCHANGE_RATES.md`: manejo de CLP, USD, UF y fuentes de referencia.
- `ROADMAP.md`: etapas, hitos y seguimiento del desarrollo.
- `adr/`: registro de decisiones de arquitectura.

La documentación estará escrita principalmente en español. Los identificadores del código, nombres de paquetes, ramas y mensajes de commit se mantendrán en inglés cuando corresponda.

## 9. Flujo de trabajo y control de versiones

El proyecto se desarrollará de manera incremental:

1. Seleccionar una tarea o funcionalidad acotada.
2. Revisar el diseño antes de implementar.
3. Desarrollar y probar los cambios.
4. Ejecutar las verificaciones de calidad de código.
5. Actualizar la documentación cuando cambie el comportamiento o la arquitectura.
6. Crear un commit con un mensaje claro en inglés.
7. Subir los cambios y revisar la integración antes de incorporarlos a `main`.

Se utilizarán prefijos de Conventional Commits, por ejemplo:

- `feat:` nueva funcionalidad.
- `fix:` corrección de errores.
- `docs:` cambios de documentación.
- `test:` incorporación o modificación de pruebas.
- `refactor:` reorganización interna sin cambiar el comportamiento esperado.
- `chore:` tareas de mantenimiento y configuración.

## 10. Decisiones pendientes

Los siguientes puntos se definirán en las etapas correspondientes:

- Versiones específicas de Python y PostgreSQL.
- Esquema detallado de la base de datos.
- Reglas de monedas, precisión y redondeo.
- Diseño visual definitivo y navegación de la interfaz.
- Fuente y estrategia de actualización de valores de referencia.
- Formato y procedimiento de respaldo y restauración.
- Herramienta definitiva de empaquetado para Windows.
- Licencia del proyecto, antes de invitar a terceros a reutilizar o distribuir el código.

El nombre **Personal Money Console** ha sido seleccionado como nombre de trabajo del proyecto. Las búsquedas públicas preliminares no identificaron una coincidencia exacta relevante de software, pero la disponibilidad marcaria no ha sido certificada legalmente.

## 11. Estado actual

**Hito actual:** Fase 1 — Repositorio y estructura base.

**Próximos pasos:**

1. Revisar e incorporar este README al repositorio.
2. Completar la configuración inicial de GitHub.
3. Crear `.gitignore` y `pyproject.toml`.
4. Preparar la documentación funcional y técnica inicial.
5. Configurar el entorno de desarrollo local.

Las funcionalidades descritas en este documento son parte del alcance planificado y se implementarán gradualmente.
