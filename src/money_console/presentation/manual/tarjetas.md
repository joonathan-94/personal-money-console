# Tarjetas de crédito

La compra es un gasto en la cuenta de la tarjeta. El pago es una transferencia desde tu banco. Así cada gasto se cuenta una sola vez, en la fecha en que compraste.

## Seguir el corte y el pago

Es opcional. Sin esto, la aplicación solo te dice cuánto debes en total.

1. En [Cuentas](tema:cuentas), crea la tarjeta o elígela y pulsa **Editar**.
2. Marca **Seguir sus fechas de corte y de pago**.
3. Escribe el **Día de corte**, que es el último día que entra en el estado de cuenta, y el **Día de pago**.
4. Si quieres, agrega el **Cupo** y el porcentaje de **Pago mínimo**.

Si un mes es más corto, se usa su último día. Si el banco cambia las fechas, edita la tarjeta: los estados se vuelven a calcular con los días nuevos.

## Lo que ves en Cuentas

Elige la tarjeta en la lista y mira el panel de abajo:

- **Por pagar**: lo que falta del último estado que cerró, y hasta cuándo.
- **Por facturar**: lo que llevas en el estado abierto. Si hay cuotas para más adelante, se indican aparte.
- **Cupo disponible**: el cupo menos toda tu deuda, también la que está en cuotas.
- **Pago mínimo**: una estimación. Manda el que dice tu banco.

**Ver estados** muestra el detalle de cada estado. Con **Siguiente** ves las cuotas que vienen.

## Pagar

**Pagar tarjeta** abre la transferencia con el monto por pagar. Puedes cambiarlo si pagas otra cantidad o por adelantado.

Lo que pagas cubre primero lo más antiguo. Si pagas de más, el resto baja el estado siguiente.

El pago también aparece en los próximos pagos de [Inicio](tema:inicio) y de [Recurrentes](tema:recurrentes). Si ya tienes una transferencia recurrente hacia esa tarjeta, no se repite.

## Comprar en cuotas

Al registrar un gasto con la tarjeta, escribe el número en **Cuotas sin interés**. El gasto cuenta completo en su fecha, y cada estado pide solo su cuota.

*Ejemplo:* $100.000 en 3 cuotas son $33.334, $33.333 y $33.333. Lo que no se reparte exacto va en la primera.

Si el banco cobra intereses, comisiones o seguros, regístralos como otro gasto en la tarjeta cuando aparezcan en el estado.

## Si no coincide con tu banco

- Revisa las compras cercanas al corte: el banco puede sumarlas en el estado siguiente.
- La deuda inicial entra en el estado de su fecha. Si ya estaba facturada, usa una fecha anterior al último corte.
- Una devolución se registra con **Nuevo ajuste** en [Movimientos](tema:movimientos), eligiendo **Aumenta el saldo**. Baja lo que debes sin cambiar tus gastos.
