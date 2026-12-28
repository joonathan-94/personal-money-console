# Contraseña y bloqueo

## Entrar

La aplicación pide tu usuario y tu contraseña cada vez que se abre. La primera vez creas el administrador. La contraseña necesita al menos 8 caracteres.

Tras cinco intentos fallidos hay que esperar, y la espera aumenta con cada error.

## Código de recuperación

Se muestra una sola vez, al elegir tu contraseña por primera vez. *Anótalo y guárdalo fuera de este equipo.* Si olvidas la contraseña:

1. Pulsa **Olvidé mi contraseña**.
2. Escribe el código y una contraseña nueva.
3. Guarda el código nuevo: el anterior deja de servir.

Sin el código, solo un administrador puede ponerte una contraseña temporal. Si eres el único administrador, no hay otra forma de entrar.

## Bloquear

- `Ctrl+L`, o **Archivo > Bloquear**, oculta todo hasta que escribas tu contraseña.
- Tras 15 minutos sin uso se bloquea sola. Un administrador puede cambiar ese tiempo en [Ajustes](tema:ajustes).

Bloquear conserva lo que estabas escribiendo. **Cerrar sesión** lo descarta.

## Qué protege

La contraseña protege dentro de la aplicación, pero no cifra la base de datos ni los [respaldos](tema:respaldos). Quien use tu sesión de Windows podría leerlos por fuera. Protege también tu cuenta de Windows.
