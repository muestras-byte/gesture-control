# Gesture Control 0.1: manual de uso

Gesture Control convierte tu webcam en un control por gestos para Windows. Todo
ocurre en tu computador: no se graba video, no se envían imágenes y no hace
falta Internet para usarlo.

## 1. Abrir la aplicación

- Como aplicación: la primera vez, doble clic en `crear_aplicacion.bat` (en la
  carpeta del proyecto). Después ábrela desde el acceso directo **Gesture
  Control** del Escritorio o del menú Inicio.
- Desde el código: `python main.py` con el entorno virtual activado.

La ventana abre con la **cámara apagada**. Aparece un icono azul con una mano
en la bandeja del sistema (junto al reloj; puede estar en la flecha `^`). Cuando
la cámara está encendida, el icono lleva un punto rojo.

## 2. Empezar a usarla

1. En **Panel**, pulsa **Iniciar reconocimiento**. Se enciende la luz de la webcam.
2. Muestra la mano a unos 40-80 cm de la cámara. La tarjeta "Mano" debe decir
   "Derecha" o "Izquierda".
3. Por seguridad, la app empieza en **modo observación**: reconoce los gestos y
   los anota en "Actividad reciente", pero no ejecuta nada.
4. Pulsa **Activar acciones** cuando quieras que los gestos hagan cosas.
5. Haz **palma abierta** para **armar** el control (tarjeta "Control" = Armado).
   Ya puedes usar los demás gestos.
6. Haz el gesto **OK** (aro con pulgar e índice) para **desarmar**. También se
   desarma solo tras 15 s sin usar gestos.

## 3. Gestos y acciones del perfil Default

| Gesto | Cómo hacerlo | Acción |
|---|---|---|
| Palma abierta | Cinco dedos estirados | Armar el control |
| OK | Aro pulgar-índice, demás dedos estirados | Desarmar |
| Pellizco | Pulgar con índice, demás recogidos; se ejecuta al soltar | Clic izquierdo |
| Doble pellizco | Dos pellizcos seguidos | Doble clic |
| Pellizco sostenido + giro | Como una perilla: derecha sube, izquierda baja | Volumen |
| Dos dedos (V) | Índice y medio estirados | Pestaña siguiente |
| Pulgar arriba / abajo | Puño con el pulgar | Subir / bajar volumen |
| Deslizar a izquierda / derecha | Mover la mano rápido de lado | Pestaña anterior / siguiente |
| Mover arriba / abajo | Mover la mano rápido en vertical | Scroll |
| Ondear | Saludar con la mano abierta | Cambiar aplicación (Alt+Tab) |
| Índice extendido | Solo el índice estirado | Activar el modo puntero |
| Puño | Mano cerrada | Nada (es la base de otros gestos) |

Cambia de perfil (Default, Multimedia, Productivity, Presentation) en el
selector "Perfil" del Panel.

## 4. Modo puntero: mover el ratón con la mano

Funciona como el láser de unas gafas de realidad virtual: el cursor sigue a tu
mano en tiempo real.

1. Con las acciones activas y el control armado (palma abierta), haz **índice
   extendido**, o pulsa **Modo puntero** en el Panel. La tarjeta "Control" dice
   "Puntero activo".
2. Mueve la mano: el cursor la sigue. Una zona en el centro de la cámara
   (60 % por defecto) equivale a toda la pantalla, así que no hace falta
   estirar el brazo.
3. **Clic izquierdo**: toca el pulgar con la punta del **índice** y separa.
   Si mantienes los dedos juntos y mueves la mano, **arrastras** (seleccionar
   texto, mover ventanas o pestañas).
4. **Clic derecho**: toca el pulgar con la punta del **dedo medio**.
5. **Salir**: cierra la mano en **puño** durante medio segundo, pulsa "Salir
   del puntero" o "Detener acciones", o saca la mano de la cámara 5 segundos.

Mientras el puntero está activo, los demás gestos no hacen nada. Al hacer clic,
el cursor se queda quieto un instante para que no se mueva del botón. Si el
cursor tiembla o va lento, cambia "Modo puntero" en **Ajustes**.

## 5. Asignar un gesto a otra acción

1. Abre **Asignar gestos**.
2. Elige el perfil que quieres editar.
3. En la fila del gesto, abre la lista **Acción** y elige una de las 56
   funciones, agrupadas por categoría: Control, Windows, Navegador, Edición,
   Multimedia y Presentación.
4. Si la acción tiene parámetros (paso de volumen, cantidad de scroll), ajústalos
   en la columna **Parámetros**.
5. Para un atajo propio elige **Atajo de teclado** y escribe las teclas
   separadas por `+`, por ejemplo `ctrl+shift+t`, `win+e` o `alt+f4`. Pulsa Enter.
   Las teclas no permitidas se rechazan y no se guardan.
6. El cambio se guarda y se aplica al instante. **Restaurar perfil de fábrica**
   deshace todos los cambios de ese perfil.

Las perillas (volumen, brillo y scroll) solo se pueden asignar al gesto de
pellizco con giro, y ese gesto solo acepta perillas.

## 6. Ajustar la sensibilidad de los gestos

En **Biblioteca de gestos**:

- **Activo**: apaga un gesto que se dispare sin querer.
- **Confianza mínima**: súbela (p. ej. 0.75) si un gesto se confunde con otro.
- **Estabilidad**: cuánto tiempo hay que sostener la postura (200 ms por defecto).
- **Espera entre usos**: tiempo mínimo antes de que el mismo gesto se repita.

Pulsa **Guardar cambios**; se aplican sin apagar la cámara.

## 7. Ajustes

- **Cámara**: elige la cámara (botón "Buscar cámaras" con el reconocimiento
  detenido), la resolución y la vista espejo.
- **Fluidez**: "Estabilidad en reposo" (menos temblor) y "Respuesta al
  movimiento" (menos retraso). Los valores recomendados son 1.5 y 8.
- **Modo puntero**: área de la cámara que cubre la pantalla, estabilidad y
  respuesta del cursor.
- **Seguridad**: exigir armado y tiempo de desarmado automático.
- **Aplicación**: seguir en la bandeja al cerrar, abrir minimizada e iniciar
  con Windows. Al iniciar con Windows la app queda en la bandeja **con la
  cámara apagada**.

## 8. Detener todo de inmediato

Cualquiera de estas opciones detiene las acciones y desarma el control:

- Botón **Detener acciones** del Panel o del menú de la bandeja.
- `Ctrl+Shift+X` con la ventana enfocada.
- Llevar el puntero del ratón a una esquina de la pantalla: la siguiente acción
  de teclado o ratón se cancela y todo se detiene (seguro de PyAutoGUI).
- Gesto OK.

**Detener cámara** (Panel o bandeja) apaga la webcam al momento.

## 9. Segundo plano y salida

- Cerrar la ventana con la X la deja trabajando en la bandeja (la primera vez
  se muestra un aviso). Doble clic en el icono la vuelve a abrir.
- **Salir** en el menú de la bandeja apaga la cámara y termina el proceso.

## 10. Diagnóstico e historial

- **Diagnóstico** muestra la cámara con los 21 puntos de la mano, FPS,
  latencia y la puntuación de cada postura. Úsalo para revisar la luz y el
  encuadre. La imagen solo se dibuja mientras esa página está abierta.
- **Historial** lista todos los gestos y acciones de la sesión, con filtro por
  resultado, y abre la carpeta de registros.

## 11. Problemas frecuentes

| Problema | Solución |
|---|---|
| "No se pudo abrir la cámara" | Cierra Teams, Zoom o la app Cámara. Revisa Configuración > Privacidad > Cámara. |
| Los gestos se ven pero no pasa nada | Revisa que diga "Acciones ACTIVAS" y que el control esté Armado (palma abierta). |
| Un gesto se dispara solo | Súbele la confianza mínima o desactívalo en Biblioteca de gestos. |
| Movimientos con retraso | En Ajustes, sube "Respuesta al movimiento"; mejora la luz. |
| Puntos temblorosos | En Ajustes, baja "Estabilidad en reposo" (p. ej. 1.0). |
| Quiero volver a fábrica | Botones de restaurar en cada página, o borra `%LOCALAPPDATA%\GestureControl`. |
