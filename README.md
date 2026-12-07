# Calculadora en Java - NetBeans

## Instrucciones para usar en NetBeans

### Opción 1: Crear proyecto nuevo en NetBeans

1. Abre NetBeans IDE
2. Ve a **File → New Project**
3. Selecciona **Java → Java Application**
4. Haz clic en **Next**
5. Nombre del proyecto: `Calculadora`
6. Desmarca "Create Main Class" (lo crearemos manualmente)
7. Haz clic en **Finish**

### Opción 2: Agregar la clase al proyecto

1. En el proyecto, haz clic derecho en el paquete source (src)
2. Selecciona **New → Java Class**
3. Nombre: `Calculadora`
4. Haz clic en **Finish**
5. Reemplaza todo el contenido con el código del archivo `Calculadora.java`

### Ejecutar la aplicación

1. Haz clic derecho en el archivo `Calculadora.java`
2. Selecciona **Run File** (o presiona Shift + F6)
3. La calculadora se abrirá en una ventana

## Características de la Calculadora

✓ Operaciones básicas: suma, resta, multiplicación y división
✓ Botón de limpiar (C) para resetear
✓ Punto decimal para números con decimales
✓ Diseño similar a la imagen proporcionada
✓ Interfaz gráfica con Swing
✓ Manejo de errores (división por cero)

## Estructura del Código

- **Display (JTextField)**: Muestra los números y resultados
- **Botones numéricos**: Del 0 al 9
- **Botones de operación**: +, -, *, /
- **Botón igual (=)**: Calcula el resultado
- **Botón punto (.)**: Para decimales
- **Botón C**: Limpia todo

## Distribución de Botones

```
┌─────────────────────┐
│      Display        │
├─────┬─────┬─────┬───┤
│  7  │  8  │  9  │ / │
├─────┼─────┼─────┼───┤
│  4  │  5  │  6  │ * │
├─────┼─────┼─────┼───┤
│  1  │  2  │  3  │ - │
├─────┼─────┼─────┼───┤
│  C  │  0  │  .  │ + │
├─────┴─────┴─────┴───┤
│         =           │
└─────────────────────┘
```

## Uso de la Calculadora

1. Ingresa el primer número haciendo clic en los botones numéricos
2. Selecciona una operación (+, -, *, /)
3. Ingresa el segundo número
4. Presiona "=" para ver el resultado
5. Presiona "C" para limpiar y empezar de nuevo

## Notas

- Los números enteros se muestran sin decimales
- Los números decimales se muestran con punto decimal
- La división por cero muestra "Error"
- El display no es editable manualmente
