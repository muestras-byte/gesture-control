# Gesture Control

Aplicación de escritorio para Windows que permite controlar el computador con
gestos de la mano detectados por una webcam convencional. Todo el procesamiento
es local: sin nube, sin cuentas y sin APIs externas.

**Estado actual: Sprint 4, aplicación de escritorio (versión 0.1.0).**

- Manual de uso: [docs/MANUAL.md](docs/MANUAL.md)
- Documentación técnica: [docs/TECNICO.md](docs/TECNICO.md)

- Sprint 1 (validado): la aplicación abre la webcam, sigue una mano con
  MediaPipe Hand Landmarker, obtiene los 21 landmarks y los muestra en un visor
  de desarrollo con FPS y estado de seguimiento.
- Sprint 2: convierte los landmarks en gestos estáticos y dinámicos, con
  máquina de estados, umbrales de confianza y cooldown, y publica eventos
  normalizados.
- Sprint 3: ejecuta acciones reales en Windows según el perfil activo
  (volumen, silencio, pestañas, Alt+Tab, clics, scroll, presentaciones, brillo)
  con modo observación, armado del control y parada de emergencia.
- Sprint 4: ventana principal con Panel, Asignar gestos (catálogo de 56
  funciones), Biblioteca de gestos, Ajustes, Diagnóstico e Historial; bandeja
  del sistema; configuración persistente; seguimiento más fluido (filtro One
  Euro); ejecutable de Windows sin consola.
- Modo puntero (pedido de Juan, adelantado del roadmap 0.2): la mano mueve el
  ratón como un láser; pulgar+índice = clic/arrastrar, pulgar+medio = clic
  derecho, puño = salir. Se activa con índice extendido.

## Requisitos

- Windows 10/11 de 64 bits
- Python 3.12 (también funciona con 3.11)
- Webcam
- Internet solo para instalar dependencias y descargar el modelo una vez

## Instalación

```powershell
cd C:\Users\Usuario\Documents\Proyectos\gesture-control
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python scripts\download_model.py
```

Si `py -3.12` responde que no encuentra esa versión, usa `py -3.11` o instala
Python 3.12 desde python.org. Con `py --list` ves las versiones instaladas.

Si PowerShell bloquea la activación del entorno virtual, usa `cmd` y ejecuta
`.venv\Scripts\activate.bat`.

### Dependencias

| Paquete | Versión | Uso |
|---|---|---|
| mediapipe | 1.4.0 | Hand Landmarker (Tasks API) |
| opencv-contrib-python | 5.1.0.95 | Captura de cámara y dibujo |
| numpy | 2.5.5 (Python 3.12) o 2.4.6 (Python 3.11) | Cálculo con landmarks |
| PySide6-Essentials | 6.12.1 | Interfaz (solo QtWidgets) |
| pytest | 9.2.0 | Pruebas |
| PyAutoGUI | 0.9.54 | Teclado y ratón (solo Windows) |
| pycaw + comtypes | 20260927 / 1.5.0 | Volumen de Windows |
| pywin32 | 312 | Integración con Windows |
| screen-brightness-control | 0.27.2 | Brillo de pantalla |
| pyinstaller | 6.22.3 | Solo para crear el ejecutable (`requirements-build.txt`) |

MediaPipe instala `opencv-contrib-python` por su cuenta. **No instales también
`opencv-python`**: ambos paquetes contienen el módulo `cv2` y se pisan entre sí.

## Modelo de MediaPipe

`scripts/download_model.py` descarga una sola vez el modelo oficial
`hand_landmarker.task` (float16, unos 7.8 MB) desde
`storage.googleapis.com/mediapipe-models/...` y lo guarda en:

```
assets/mediapipe/hand_landmarker.task
```

La aplicación solo carga el modelo desde ese archivo; nunca lo descarga al
iniciar. El archivo está en `.gitignore`. Para volver a descargarlo:
`python scripts\download_model.py --force`.

## Ejecución

```powershell
python main.py                  # aplicación completa (panel + bandeja)
python main.py --minimized      # abre directamente en la bandeja (cámara apagada)
python main.py --viewer         # visor de desarrollo de los sprints 1-3
python main.py --check          # verifica cámaras y modelo sin abrir la interfaz
python main.py --list-cameras   # lista los índices de cámara disponibles
python main.py --camera 1       # usa otra cámara en esta ejecución
python main.py --no-mirror      # sin vista espejo
python main.py --debug          # registro detallado
python main.py --log-scores     # guarda las puntuaciones de gestos por fotograma en data\diagnostics
```

En el Panel pulsa **Iniciar reconocimiento** y muestra la mano. **Detener
cámara** libera el dispositivo de inmediato. Cerrar la ventana la deja en la
bandeja del sistema; **Salir** (menú de la bandeja) apaga la cámara y termina
el proceso. La cámara nunca se enciende sola.

### Crear el ejecutable de Windows

Lo más simple: doble clic en **`crear_aplicacion.bat`**. Crea el ejecutable y
los accesos directos "Gesture Control" en el Escritorio y el menú Inicio.

A mano:

```powershell
pip install -r requirements-build.txt
pyinstaller gesture_control.spec --noconfirm
```

Resultado: `dist\GestureControl\GestureControl.exe` (abre sin consola). Se
distribuye la carpeta `dist\GestureControl` completa; el modelo, los perfiles y
la configuración van dentro. No necesita Internet ni Python instalado.

## Pruebas

```powershell
python -m pytest
```

Las pruebas automatizadas usan una cámara falsa, así que no necesitan webcam.
Cubren inicialización, errores de acceso, liberación de la cámara, procesamiento
de landmarks y pérdida de seguimiento. Las pruebas del modelo real se omiten si
el modelo no está descargado. Para probar la detección con una foto propia:

```powershell
$env:GC_HAND_IMAGE = "C:\ruta\foto_con_mano.jpg"; python -m pytest tests\test_hand_tracker.py
```

La validación con la webcam real se hace a mano con `python main.py` (ver la
lista de comprobación más abajo).

## Gestos (Sprint 2)

| Gesto | id | Tipo | Cómo se detecta |
|---|---|---|---|
| Palma abierta | `open_palm` | estático | Los cinco dedos extendidos |
| Puño cerrado | `fist` | estático | Cuatro dedos flexionados y pulgar recogido |
| Pellizco | `pinch` | estático | Punta del pulgar tocando la punta del índice, con medio, anular y meñique recogidos |
| OK | `ok_sign` | estático | Aro entre pulgar e índice, con medio, anular y meñique estirados |
| Doble pellizco | `double_pinch` | secuencia | Dos pellizcos en menos de 700 ms |
| Dos dedos | `two_fingers` | estático | Índice y medio extendidos, anular y meñique flexionados |
| Pulgar arriba / abajo | `thumb_up` / `thumb_down` | estático | Puño con el pulgar extendido apuntando arriba o abajo en la imagen |
| Índice extendido | `index_pointing` | estático | Solo el índice extendido |
| Desplazamiento izquierda / derecha | `swipe_left` / `swipe_right` | dinámico | Movimiento horizontal rápido y recto de al menos 1/4 del alto de la imagen en menos de 700 ms |
| Movimiento arriba / abajo | `move_up` / `move_down` | dinámico | Igual, en vertical (1/5 del alto) |
| Ondeamiento | `wave` | dinámico | Mano abierta oscilando de lado a lado con 3 o más cambios de sentido |

"Izquierda" y "derecha" son las del usuario, no las de la imagen.

### Reglas de confirmación

- Los gestos estáticos solo se evalúan con la mano quieta; con la mano en
  movimiento solo se buscan gestos dinámicos.
- Cada gesto tiene `min_confidence` (confianza mínima), `stability_ms` (tiempo
  que debe sostenerse) y `cooldown_ms` (espera antes de volver a dispararse).
  Además hay un cooldown global de 300 ms tras cualquier gesto.
- Estados: `IDLE` (sin mano), `TRACKING`, `CANDIDATE`, `CONFIRMED` y `COOLDOWN`.
- Un gesto sostenido se dispara **una sola vez**; para repetirlo hay que
  soltarlo (150 ms) y volver a hacerlo.
- Se rechazan y cuentan: candidatos que no se sostienen lo suficiente, cambios
  de gesto, pérdida de la mano, confianza baja y poses ambiguas (dos gestos
  incompatibles con puntuaciones parecidas).
- El pellizco simple se emite al vencer la ventana de doble pellizco (hasta
  700 ms de espera). Si se desactiva `double_pinch`, el pellizco es inmediato.

### Configuración

Los valores por defecto están en `config/gesture_definitions.json`. Para
cambiarlos sin tocar el código, crea
`%LOCALAPPDATA%\GestureControl\gesture_definitions.json` solo con lo que
quieras modificar, por ejemplo:

```json
{"gestures": {"wave": {"enabled": false}, "fist": {"stability_ms": 500}}}
```

Si ese archivo tiene un error, se ignora y se usan los valores por defecto.

### Eventos

Cada gesto confirmado produce un evento como este, que se guarda en
`%LOCALAPPDATA%\GestureControl\logs\gesture_events.jsonl`:

```json
{"event": "gesture_detected", "gesture_id": "pinch", "confidence": 0.96,
 "hand": "right", "duration_ms": 320, "kind": "static", "timestamp": 1797609812.673}
```

### Medir la precisión con sesiones de prueba

1. Abre el visor (`python main.py`) y realiza cada gesto, por ejemplo, 20 veces,
   con pausas entre repeticiones.
2. Ejecuta el informe con las repeticiones que hiciste:

```powershell
python scripts\session_report.py --minutes 15 --expect fist=20 open_palm=20 thumb_up=20
```

El informe muestra eventos por gesto, confianza media, tasa de detección y
eventos inesperados (posibles falsos positivos). Repite la sesión con distinta
luz y distancia antes de dar un umbral por bueno.

## Acciones y perfiles (Sprint 3)

### Seguridad: cómo se activan las acciones

1. Al abrir el programa está en **modo observación**: muestra qué haría cada
   gesto, pero no ejecuta nada.
2. El botón **Activar acciones** pasa al modo activo.
3. Aun así, las acciones solo se ejecutan con el **control armado**:
   - **Palma abierta** arma el control.
   - **OK** (aro entre pulgar e índice, con los otros tres dedos estirados)
     lo desarma y cancela lo pendiente. El puño no tiene acción asignada porque
     es la base de otros gestos.
   - Se desarma solo tras 15 segundos sin acciones.
4. **Detener acciones** (o llevar el puntero a una esquina de la pantalla)
   vuelve al modo observación de inmediato.
5. Como máximo 4 acciones por segundo. Ningún gesto ejecuta comandos de
   consola; los atajos solo admiten teclas de una lista permitida.

Las acciones de teclado van a la ventana que tenga el foco. Para probarlas,
deja el visor abierto a un lado y haz clic en la ventana destino (navegador,
PowerPoint...). La cámara sigue funcionando aunque el visor no tenga el foco.

### Perilla de volumen y brillo

Pellizca (pulgar con índice) y, **sin soltar**, gira la mano como si giraras
una perilla: hacia tu derecha sube y hacia tu izquierda baja. Hay una zona
muerta de 15° antes de empezar y cada 8° es un paso (2 % de volumen o 3 % de
brillo). Si giras, el pellizco no produce clic; un pellizco sin giro hace clic
al soltarlo.

El brillo usa `screen-brightness-control`: funciona en pantallas de portátil y
en monitores externos con DDC/CI activado en su menú. Si tu pantalla no lo
admite, la acción aparece como "falló" en la actividad.

### Perfiles de fábrica

| Gesto | Default | Multimedia | Productivity | Presentation |
|---|---|---|---|---|
| Palma abierta | Armar control | Armar control | Armar control | Armar control |
| OK | Desarmar | Desarmar | Desarmar | Desarmar |
| Puño | - | - | - | - |
| Pellizco | Clic izquierdo | Reproducir/pausar | Clic izquierdo | Diapositiva siguiente |
| Doble pellizco | Doble clic | Silenciar | Doble clic | Diapositiva anterior |
| Pellizco + giro | Perilla de volumen | Perilla de volumen | Perilla de brillo | - |
| Dos dedos | Pestaña siguiente | Silenciar | Ctrl+W | Iniciar presentación (F5) |
| Pulgar arriba / abajo | Volumen +/- 5 % | Volumen +/- 5 % | Adelante / atrás | - / Terminar (Esc) |
| Desplazamiento izq. / der. | Pestaña anterior / siguiente | Pista anterior / siguiente | Pestaña anterior / siguiente | Diapositiva siguiente / anterior |
| Movimiento arriba / abajo | Scroll | Volumen +/- 10 % | Scroll | - |
| Ondeamiento | Alt+Tab | - | Alt+Tab | - |

Los perfiles están en `profiles/*.json`. Para cambiar una asignación sin tocar
el código, copia el perfil a `%LOCALAPPDATA%\GestureControl\profiles\` y
edítalo; esa copia tiene prioridad. Ejemplo de asignación:

```json
"two_fingers": {"action": "hotkey", "params": {"keys": ["ctrl", "c"]}, "enabled": true}
```

Acciones disponibles: `none`, `arm_control`, `disarm_control`,
`toggle_control`, `left_click`, `double_click`, `scroll_up`, `scroll_down`
(`amount`), `alt_tab`, `show_desktop`, `next_tab`, `prev_tab`, `browser_back`,
`browser_forward`, `volume_up`, `volume_down` (`step`), `mute_toggle`,
`play_pause`, `next_track`, `prev_track`, `volume_knob`, `brightness_knob`
(`step`), `next_slide`, `prev_slide`, `start_presentation`,
`end_presentation` y `hotkey` (`keys`).

El perfil activo se guarda en `%LOCALAPPDATA%\GestureControl\settings.json`
y cada ejecución se registra en `logs\actions.jsonl`.

## Arquitectura

```
Webcam
  │  hilo "camera-N"
  ▼
CameraManager        perception/camera_manager.py   captura, guarda solo el último fotograma
  │  hilo "frame-processor"
  ▼
FrameProcessor       perception/frame_processor.py  espejo, inferencia, FPS, logs de rendimiento
  ├─ HandTracker     perception/hand_tracker.py     MediaPipe Hand Landmarker (modo VIDEO)
  └─ landmark_processor.py                          21 landmarks, normalización, suavizado,
  │                                                  estados TRACKING / LOST / NO_HAND
  ▼
GestureEngine        engine/gesture_engine.py       (Sprint 2, mismo hilo de procesamiento)
  ├─ GestureClassifier   recognition/gesture_classifier.py
  │    ├─ StaticGestureRecognizer   recognition/static_gestures.py
  │    ├─ DynamicGestureRecognizer  recognition/dynamic_gestures.py
  │    └─ MotionHistory             recognition/motion_detector.py
  ├─ GestureStateMachine recognition/gesture_states.py
  ├─ CooldownManager     engine/cooldown_manager.py
  └─ EventManager        engine/event_manager.py   -> GestureEvent -> suscriptores
  │
  ▼
ActionRouter         engine/action_router.py        (Sprint 3, hilo "action-router")
  ├─ ProfileManager  engine/profile_manager.py      perfil activo: gesto -> acción
  ├─ acciones        actions/*.py                   BaseAction + backends PyAutoGUI, pycaw, brillo
  └─ registro        logs/actions.jsonl
  │
  │  señal Qt (solo el resultado más reciente)
  ▼
AppController        app/controller.py              une cámara, motor y acciones; señales Qt
  ▼
MainWindow           ui/main_window.py              Panel, Asignar gestos, Biblioteca, Ajustes,
                                                    Diagnóstico, Historial + TrayManager (bandeja)
```

- Captura, inferencia e interfaz corren en tres hilos distintos; la interfaz
  nunca bloquea la cámara y, si se atrasa, descarta resultados viejos.
- `landmark_processor.py` no depende de MediaPipe ni de OpenCV. Su
  `normalize_to_hand()` (origen en la muñeca, escala por tamaño de palma) es la
  base para el reconocimiento de gestos del Sprint 2.
- Estados de seguimiento: `TRACKING` (mano en el fotograma), `LOST` (se perdió
  hace menos de 500 ms) y `NO_HAND`.
- La lateralidad (`Left`/`Right`) corresponde a la mano real del usuario con la
  vista espejo activada (por defecto).

### Datos y registros

Los registros se guardan en `%LOCALAPPDATA%\GestureControl\logs\`:

- `gesture_control.log`: eventos de la aplicación, incluidos los gestos reconocidos.
- `gesture_events.jsonl`: un evento de gesto por línea (Sprint 2).
- `actions.jsonl`: cada acción ejecutada, observada o bloqueada (Sprint 3).
- `performance.log`: FPS, tiempo de procesamiento y tasa de detección cada 5 s,
  más un resumen al detener.

Ajustes y personalizaciones (Sprint 4), en `%LOCALAPPDATA%\GestureControl\`:

- `settings.json`: cámara, fluidez, seguridad, comportamiento y perfil activo.
- `profiles\*.json`: copias de los perfiles que modificaste.
- `gesture_definitions.json`: gestos activados y su sensibilidad.

Borrar esos archivos devuelve todo a los valores de fábrica.

Nunca se guardan ni se transmiten imágenes.

## Solución de problemas

| Síntoma | Qué revisar |
|---|---|
| "No se pudo abrir la cámara" | Cierra Teams, Zoom, la app Cámara u otras que usen la webcam. En Configuración > Privacidad > Cámara, activa "Permitir que las aplicaciones de escritorio accedan a la cámara". |
| No aparece ninguna cámara | Prueba `python main.py --list-cameras`. Algunas webcam USB aparecen en el índice 1 o 2. |
| `No matching distribution found for numpy` | El entorno virtual usa una versión de Python sin soporte. Revisa con `python --version` dentro del entorno; debe ser 3.11 o 3.12. |
| "Falta una dependencia" | El `pip install -r requirements.txt` no terminó bien; revisa su salida y repítelo. |
| "No se encontró el modelo" | Ejecuta `python scripts\download_model.py`. |
| `ImportError` con `cv2` | Hay dos paquetes de OpenCV. `pip uninstall opencv-python opencv-contrib-python` y luego `pip install -r requirements.txt`. |
| FPS bajos | Mejora la iluminación; cierra apps que usen mucha CPU. La resolución por defecto es 640×480. |
| La cámara tarda en abrir | Se usa DirectShow, que suele ser el backend más rápido. Si una cámara solo funciona con MSMF, avísanos para hacerlo configurable. |
| Mano detectada como la contraria | Verifica que no uses `--no-mirror` con una cámara que ya espeja la imagen. |

## Validación manual del Sprint 4

- [ ] `python main.py` abre la ventana con la cámara apagada.
- [ ] Iniciar / Detener desde el Panel y desde el menú de la bandeja; la luz de la webcam lo sigue.
- [ ] Cerrar la ventana la deja en la bandeja; Salir termina el proceso y apaga la cámara.
- [ ] En "Asignar gestos", cambiar una acción funciona de inmediato sin reiniciar.
- [ ] Un atajo propio (p. ej. `ctrl+shift+t`) funciona; uno inválido se rechaza.
- [ ] Los cambios de la Biblioteca y Ajustes se conservan al cerrar y volver a abrir.
- [ ] El seguimiento se ve fluido en Diagnóstico y los gestos responden rápido.
- [ ] `dist\GestureControl\GestureControl.exe` abre sin consola y funciona igual.

## Validación manual del Sprint 3

- [ ] En modo observación, los gestos aparecen como "observación" y no pasa nada.
- [ ] Con "Activar acciones" y palma abierta, el control aparece ARMADO.
- [ ] Pulgar arriba / abajo sube y baja el volumen de Windows.
- [ ] Pellizco + giro funciona como perilla de volumen, sin hacer clic.
- [ ] Dos dedos y los desplazamientos cambian de pestaña en el navegador.
- [ ] Ondeamiento cambia de aplicación (Alt+Tab).
- [ ] El OK desarma, el puño no hace nada y "Detener acciones" vuelve a observación.
- [ ] Cambiar de perfil en el visor cambia lo que hace cada gesto.

## Validación manual del Sprint 2 (webcam real)

- [ ] Cada gesto estático aparece en "Pose actual" al hacerlo frente a la cámara.
- [ ] Sostener un gesto 3 segundos produce un solo evento en "Actividad reciente".
- [ ] Mover la mano rápido sin hacer un gesto no produce eventos.
- [ ] Desplazamientos, movimientos verticales y ondeamiento se reconocen.
- [ ] Pellizco y doble pellizco se distinguen.
- [ ] `scripts\session_report.py` con 20 repeticiones por gesto muestra la tasa de cada uno.

## Validación manual del Sprint 1 (webcam real)

- [ ] `python main.py --check` lista la cámara y carga el modelo.
- [ ] Al iniciar, se ve la imagen y la luz de la webcam se enciende.
- [ ] Con una mano a la vista, el estado es "Mano detectada" y se ven 21/21 landmarks.
- [ ] El seguimiento se mantiene con movimientos normales.
- [ ] Al sacar la mano, el estado pasa a "Seguimiento perdido" y luego "Sin mano"; al volver, "Recuperaciones" aumenta.
- [ ] "Detener cámara" apaga la luz de la webcam de inmediato.
- [ ] Al cerrar la ventana, la luz de la webcam se apaga y el proceso termina.
- [ ] `performance.log` muestra FPS entre 15 y 30.
