# ADR-0008: Usuarios locales con un esquema de PostgreSQL cada uno

- **Estado:** Aceptada
- **Fecha:** 2026-12-28
- **Versión:** 0.4.0

## Contexto

La aplicación nació para una sola persona. Se requiere que varias la usen en el mismo equipo sin ver las finanzas de las demás, con un administrador que gestione los accesos.

## Decisión

- Cada usuario tiene **un esquema de PostgreSQL** con las mismas tablas. Tras iniciar sesión, el motor de base de datos fija `search_path` en ese esquema, sin incluir ningún otro.
- El primer administrador usa el esquema `public`: los datos existentes no se mueven.
- Los usuarios y los eventos de acceso viven en el esquema `app_system`, con su propia cadena de migraciones (`alembic/system`). Las migraciones de finanzas se aplican a cada usuario.
- Contraseñas y códigos de recuperación se guardan con `hashlib.scrypt` y sal propia.

## Alternativas consideradas

- **Columna `user_id` en todas las tablas:** obliga a modificar cada consulta y un filtro olvidado mezclaría usuarios.
- **Una base por usuario:** exige la contraseña de administrador de PostgreSQL cada vez que se crea un usuario.

## Consecuencias

- Los repositorios, los respaldos y la importación funcionan sin cambios dentro del espacio de cada usuario.
- Actualizar recorre un esquema por usuario.
- Las preferencias de cada usuario van en `users/user_N.toml`; las del primer administrador siguen en `config.toml`, junto con las del sistema.
- Un administrador puede restablecer la contraseña de otro y entrar con la temporal. La persona lo notará, porque su contraseña deja de servir.
- El inicio de sesión protege **dentro de la aplicación**. Todos comparten el usuario de PostgreSQL y nada se cifra: quien tenga esa contraseña o la sesión de Windows puede leer los datos por fuera.
- Una versión anterior a la 0.4.0 abre la base sin pedir contraseña y muestra los datos del primer administrador.
