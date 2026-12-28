# ADR-0006: Empaquetado y distribución en Windows

- **Estado:** Aceptado
- **Fecha:** Diciembre de 2026
- **Decisión:** PyInstaller en modo `--onedir` y `--windowed` para el MVP, con PostgreSQL como prerrequisito documentado.
- **Relacionados:** `ARCHITECTURE.md`, `ROADMAP.md`

## Contexto

La plataforma objetivo inicial es Windows. La aplicación usa Python, PySide6/Qt Widgets, Matplotlib, SQLAlchemy y Psycopg. Se necesita una forma reproducible de distribuir el MVP para uso personal y demostración en portafolio, sin convertir el empaquetado en un proyecto paralelo desproporcionado.

PostgreSQL local es un prerrequisito externo y no se empaqueta en el MVP. La aplicación debe escribir configuración y logs en el directorio de usuario y diagnosticar problemas de conexión o migraciones.

## Decisión

- Se usa PyInstaller en modo `--onedir` y `--windowed` para generar una carpeta distribuible con ejecutable, icono y metadatos de versión.
- Se incluyen los hooks/plugins necesarios de PySide6 y el backend de Matplotlib; se excluyen dependencias de desarrollo.
- PostgreSQL no se instala ni se empaqueta automáticamente en el MVP; se documenta como prerrequisito y la aplicación diagnostica conexión, versión y migraciones.
- La configuración y los logs se escriben en `%APPDATA%\money_console\`.
- La distribución inicial es una carpeta comprimida.
- Se incluye un smoke test de empaquetado temprano en F0/F1 para detectar problemas de hooks antes del cierre.
- El `demo_seed` es una herramienta de desarrollo/repositorio, no forma parte del empaquetado de producción del MVP.
- Instalador formal (MSI/Inno Setup), `pyside6-deploy`/Nuitka y empaquetado portable de PostgreSQL quedan Post-MVP.

## Notas de implementación (F8)

- La configuración, los registros y las copias de seguridad se guardan en `%LOCALAPPDATA%\money_console\`, que no se sincroniza entre equipos.
- El diagnóstico comprueba conexión y migraciones, pero no la versión de PostgreSQL.
- `scripts/build_windows.py` reemplaza al smoke de empaquetado de F0 e incluye las migraciones, el icono y la guía `LEEME.txt`.
- Desde la versión 0.2.0 no se incluye Matplotlib (ADR-0007) y el script quita los archivos de Qt sin uso: OpenGL por software, Direct2D y las traducciones que no son al español.

## Consecuencias

### Positivas

- Empaquetado más simple y depurable que `--onefile`.
- Arranque más rápido y menor extracción temporal.
- Detección temprana de problemas de PySide6/Matplotlib.
- Separación clara entre aplicación y prerrequisito de base de datos.

### Negativas y compromisos

- La carpeta distribuible es más grande que un único ejecutable.
- El usuario debe instalar y configurar PostgreSQL local.
- No hay instalador ni actualización automática en el MVP.
- Se requiere probar en un entorno Windows limpio antes de cerrar F8.
- La firma de código y la distribución formal quedan fuera del MVP.

## Notas de la versión 0.3.0

- Se agrega un instalador con **Inno Setup 6**: es gratuito, permite instalar sin permisos de administrador, trae los textos en español y se define en un solo archivo versionado. La carpeta comprimida se mantiene.
- PostgreSQL sigue siendo un requisito aparte. El instalador avisa si no lo encuentra y la aplicación crea la base en el primer inicio.
- El instalador no está firmado. Quitar el aviso de Windows exige un certificado de pago.

## Alternativas consideradas

- **PyInstaller `--onefile`:** descartado por extracción temporal, arranque más lento y mayores fricciones con antivirus.
- **`pyside6-deploy`/Nuitka:** evaluable Post-MVP; no se adopta como principal en MVP.
- **Instalador MSI/Inno Setup:** útil, pero fuera del alcance inicial; se evaluará después del MVP.
- **Empaquetar PostgreSQL portable:** complejo y sobredimensionado para el MVP.
- **Docker como distribución de escritorio:** no encaja con el enfoque de aplicación local Windows.

## Referencias

- `docs/ARCHITECTURE.md`
- `docs/ROADMAP.md`
- ADR-0001
- ADR-0002