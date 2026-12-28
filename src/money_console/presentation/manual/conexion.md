# Conexión con la base de datos

Tus datos se guardan en PostgreSQL, un programa gratuito que funciona en tu equipo. Esta ventana aparece cuando la aplicación no logra conectarse o falta preparar algo.

## La primera vez

1. Instala PostgreSQL 15 o posterior y anota la contraseña que elijas.
2. Pulsa **Crear la base por mí** y escribe esa contraseña. Solo se usa en ese momento y no se guarda.

La aplicación crea la base y las tablas, y continúa.

## Si ya tenías una base

Escribe sus datos y pulsa **Probar conexión**. Si todo va bien, pulsa **Guardar y reintentar**.

## Después de actualizar

Una versión nueva puede necesitar cambios en las tablas. Si lo pide, pulsa **Preparar tablas** y luego **Guardar y reintentar**. Tus datos se conservan.

## Problemas comunes

- *El servidor no responde:* PostgreSQL está detenido. Reinicia el equipo o inicia el servicio `postgresql` en los Servicios de Windows.
- *El usuario o la contraseña no son correctos:* aquí va la contraseña del usuario de la base, no la de tu usuario en la aplicación.
- *Una versión más nueva ya actualizó la base:* instala la última versión de la aplicación.
