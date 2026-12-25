# ADR-0007: Gráficos dibujados con Qt

- **Estado:** Aceptado
- **Fecha:** Diciembre de 2026
- **Decisión:** Dibujar los gráficos con `QPainter` y retirar Matplotlib.
- **Relacionados:** `ARCHITECTURE.md`, ADR-0004, ADR-0006

## Contexto

El MVP usaba Matplotlib para tres gráficos sencillos: evolución de ingresos y gastos, distribución por grupo y avance de metas. Matplotlib y sus dependencias ocupaban unos 55 de los 169 MB del ejecutable, y cargarlos tomaba cerca de 0,8 segundos antes del primer gráfico. Cada gráfico se generaba como imagen en un worker, por lo que había que repetirlo al cambiar el tamaño de la ventana.

Los temas visuales de la versión 0.2.0 exigen, además, que los gráficos cambien de colores y de letra al instante.

## Decisión

- `presentation/charts.py` dibuja los gráficos con `QPainter`, en el hilo de UI y con datos ya calculados.
- Los colores se definen por tema en `presentation/theme.py`, con contraste suficiente y diferencias visibles para personas con daltonismo.
- Cada gráfico conserva una descripción para lectores de pantalla y las tablas con los mismos datos.
- Matplotlib deja de ser una dependencia del proyecto.

## Consecuencias

### Positivas

- Ejecutable más liviano y primer gráfico sin espera.
- Los gráficos siguen el tema y el tamaño de la ventana sin imágenes intermedias.
- Menos dependencias que actualizar.

### Negativas y compromisos

- Los ejes, las escalas y las leyendas son código propio que hay que mantener y probar.
- Un tipo de gráfico nuevo requiere programarlo; si se necesitan muchos, habrá que revisar esta decisión.

## Alternativas consideradas

- **Mantener Matplotlib:** descartado por su peso y su tiempo de carga para tres gráficos sencillos.
- **Qt Charts:** forma parte de `PySide6-Addons`, un paquete mucho más grande que el proyecto evita.
- **PyQtGraph:** requiere NumPy y está pensado para datos científicos en tiempo real.

## Referencias

- `docs/ARCHITECTURE.md`
- ADR-0004
- ADR-0006
