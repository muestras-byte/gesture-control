# Gesture Control 0.1: documentación técnica

## Capas y responsabilidades

| Capa | Módulos | Depende de |
|---|---|---|
| Perception | `perception/` (CameraManager, HandTracker, FrameProcessor, landmark_processor) | OpenCV, MediaPipe |
| Recognition | `recognition/` (static/dynamic gestures, classifier, state machine, knob) | NumPy |
| Gesture Engine | `engine/gesture_engine.py`, `event_manager.py`, `cooldown_manager.py` | Recognition |
| Action Router | `engine/action_router.py`, `profile_manager.py`, `actions/` | Solo `GestureEvent` |
| Presentation | `app/controller.py`, `ui/` | Señales Qt |

El reconocimiento nunca importa acciones; el router nunca sabe cómo se detectó
un gesto. La única unión es `GestureEvent` publicado por `EventManager`.

## Hilos

1. `camera-N`: lee la cámara y guarda solo el último fotograma.
2. `frame-processor`: MediaPipe, filtro One Euro, motor de gestos.
3. `action-router`: ejecuta acciones (PyAutoGUI, pycaw, brillo) fuera del hilo de visión.
4. Hilo de Qt: interfaz. `AppController` cruza de hilo con señales en cola y
   entrega solo el resultado más reciente (sin perder eventos de gesto).

## Fluidez del seguimiento (Sprint 4)

- `OneEuroSmoother` (`perception/landmark_processor.py`): filtro One Euro por
  coordenada. Con la mano quieta corta a `filter_min_cutoff` Hz (menos temblor);
  con movimiento rápido sube el corte en proporción a `filter_beta` (menos
  retraso). Se reinicia si la mano desaparece más de 0,5 s o cambia de lado.
- Cámara en formato MJPG (`CameraSettings.fourcc`), que da 30 FPS reales en la
  mayoría de webcams USB.
- Tiempos de confirmación más cortos: estabilidad 200 ms, ventana de doble
  pellizco 650 ms, paso de perilla 6°.

## Desplazamiento vs. ondeamiento

Un desplazamiento horizontal con la mano abierta espera `open_swipe_hold_ms`
(300 ms): si en ese tiempo la mano vuelve en sentido contrario es un saludo
(wave) y no se emite ningún desplazamiento hasta que termine la ventana del
ondeamiento. Con la mano en otra postura el desplazamiento sale de inmediato.

## Modo puntero

- `recognition/pointer.py` (`PointerTracker`): posición = centro de la palma
  (muñeca + nudillos de índice, medio y meñique), que casi no se mueve al
  pellizcar. Un área central de la imagen (`PointerSettings.region`) se proyecta
  sobre la pantalla; filtro One Euro propio, zona muerta y congelado de 180 ms
  al iniciar un clic. Clic izquierdo pulgar-índice con histéresis (presionar
  0.28, soltar 0.42 palmas) y arrastre mientras siga cerrado; clic derecho
  pulgar-medio. Un dedo recogido (punta a menos de 0.95 palmas de la muñeca)
  nunca hace clic. Salida: puño 600 ms o 5 s sin mano.
- `GestureEngine`: con `pointer_mode` solo publica eventos `kind="pointer"`
  (`data`: x, y, botones, eventos, exit). `request_pointer_mode()` es seguro
  desde cualquier hilo.
- `ActionRouter`: acción de control `pointer_toggle` (exige acciones activas y
  armado). Los movimientos se ejecutan en el hilo de procesamiento (moverse
  tarda < 1 ms); solo los clics se registran. Parada de emergencia, modo
  observación, apagar la cámara o un error sacan del modo y sueltan el botón.
  El cursor se limita a 1 px del borde para no disparar el FAILSAFE.

## Catálogo de acciones

`engine/action_router.default_registry()` registra 56 acciones (`ids()`), cada
una con `action_id`, `name`, `category`, `default_params`, `requires_arming` y
`continuous`. Las acciones continuas (perillas) reciben `params["value"]` con
los pasos de giro; el router rechaza combinar una acción continua con un gesto
discreto y al revés. Para agregar una acción: subclase de `BaseAction` (o un
`HotkeyAction`) en `actions/*.py` y añadirla a la lista de su módulo. La
interfaz la muestra automáticamente.

Atajos personalizados (`hotkey`): solo teclas de `_ALLOWED_KEYS`, máximo 4. No
existe ninguna acción que ejecute comandos, PowerShell o programas.

## Persistencia

Todo en `%LOCALAPPDATA%\GestureControl` (`app/settings.user_data_dir()`):

| Archivo | Escribe | Lee |
|---|---|---|
| `settings.json` | `save_settings`, `ProfileManager.set_active` | `load_settings`, `ProfileManager` |
| `profiles/<id>.json` | `ProfileManager.set_mapping` | `ProfileManager.reload` (sobrescribe fábrica) |
| `gesture_definitions.json` | `save_gesture_config` | `load_gesture_config` (fusión sobre fábrica) |
| `logs/*.log`, `logs/*.jsonl` | logging, `EventLogWriter`, router | Historial, scripts |

Las escrituras son atómicas (archivo `.tmp` + `replace`). Un archivo inválido
se ignora y se usan los valores de fábrica.

## Bandeja y ciclo de vida

- `QApplication.setQuitOnLastWindowClosed(False)`; cerrar la ventana la oculta
  si `minimize_to_tray` está activo y hay bandeja disponible.
- `MainWindow.quit_app()` → `AppController.shutdown()`: apaga la cámara,
  parada de emergencia del router, cierra hilos y registros.
- Inicio con Windows (`app/autostart.py`): valor `GestureControl` en
  `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` con `--minimized`. Sin
  privilegios de administrador. La cámara no se enciende al iniciar.

## Empaquetado

`gesture_control.spec` (PyInstaller 6.22.3, modo carpeta, sin consola):
incluye el modelo, `config/`, `profiles/`, el icono y `collect_all("mediapipe")`.
En el ejecutable `PROJECT_ROOT` apunta a `sys._MEIPASS`, de modo que los
archivos de fábrica se leen desde `_internal\` y los datos del usuario siguen
en `%LOCALAPPDATA%`. Se eligió modo carpeta porque un único .exe descomprime
MediaPipe y Qt en cada arranque y no cumpliría el objetivo de inicio < 5 s.

## Pruebas

`python -m pytest`: cámara falsa, manos sintéticas (`tests/hand_factory.py`),
backends falsos de teclado/volumen/brillo y pruebas de la interfaz con
`QT_QPA_PLATFORM=offscreen` (`tests/test_ui.py`). Las pruebas con webcam real y
acciones reales de Windows son manuales (README, "Validación manual").
