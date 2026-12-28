# Respaldos

Un respaldo es una copia de todas tus finanzas en un archivo. Es lo que te salva si falla el disco o cambias de equipo.

## Automáticos

Al abrir la aplicación se crea uno al día, solo si hubo cambios, y se conservan los últimos 10. En **Archivo > Ajustes**, pestaña **Respaldos**, eliges cada cuánto, cuántos y en qué carpeta.

Se guardan comprimidos, en archivos terminados en `.json.gz`, para que ocupen menos. No hace falta descomprimirlos para restaurarlos. Puedes seguir trabajando mientras se crean.

Si puedes, elige una carpeta en otro disco: una copia en el mismo no sirve si ese disco falla.

Si al pie de la ventana lees **Sin respaldo automático**, algo impidió crearlo. Deja el ratón encima para ver el motivo.

## A mano

**Archivo > Crear respaldo** guarda uno donde tú elijas. Hazlo antes de un cambio grande.

## Restaurar

**Archivo > Restaurar respaldo** *reemplaza todos tus datos* por los del archivo. Antes guarda una copia de lo que tienes ahora y te dice dónde quedó. Si algo falla, no cambia nada.

Sirve cualquier respaldo de la aplicación, también los de versiones anteriores.

## Cambiar de equipo

1. En el equipo anterior, crea un respaldo y cópialo a una memoria USB.
2. En el nuevo, instala PostgreSQL y la aplicación, y crea tu usuario.
3. En **Inicio** pulsa **Restaurar un respaldo**.

## Ten en cuenta

- Cada usuario respalda solo sus finanzas.
- No incluye los ajustes, los usuarios ni las contraseñas.
- El archivo no está cifrado: guárdalo en un lugar seguro.
- Los archivos `.json.gz` no se abren en las versiones 0.5.0 y anteriores. Para llevar tus datos a una de ellas usa **Crear respaldo**.
