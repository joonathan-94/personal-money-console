# Importar y exportar CSV

Un CSV es una tabla que se abre con Excel y programas parecidos. Puedes intercambiar cuentas, categorías y movimientos en **Archivo > Exportar a CSV** e **Importar desde CSV**.

## La forma más fácil

1. Exporta, aunque no tengas datos: el archivo sirve de plantilla.
2. Complétalo en tu planilla y guárdalo como CSV.
3. Impórtalo. Verás un resumen antes de confirmar.

Importa primero cuentas y categorías, y al final movimientos. Las etiquetas deben existir.

## Reglas

- Si una fila tiene errores, no se importa nada.
- Lo que ya existe se omite y nunca se modifica.
- Fechas: `2026-01-31`, `31-01-2026` o `31/01/2026`.
- Números sin puntos de miles y con coma para los decimales: `1500,75`.
- Un gasto necesita categoría. Un ajuste necesita el sentido: Entrada o Salida.
- La columna `cuotas` es opcional y solo sirve en gastos con tarjeta de crédito.
- El día de corte, el de pago y el cupo no van en el CSV de cuentas. Escríbelos al editar la tarjeta.
- Las transferencias se exportan, pero no se importan.

Para copiar todo de un equipo a otro no uses CSV: usa un [respaldo](tema:respaldos).
