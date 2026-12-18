# Gesture Control

Aplicación de escritorio para Windows que permitirá controlar el computador con
gestos de la mano detectados por una webcam convencional. Todo el procesamiento
es local: sin nube, sin cuentas y sin APIs externas.

**Estado actual: Sprint 1, captura y visión artificial.** La aplicación abre la
webcam, sigue una mano con MediaPipe Hand Landmarker, obtiene los 21 landmarks y
los muestra en un visor de desarrollo con FPS y estado de seguimiento. Todavía
no reconoce gestos ni ejecuta acciones (Sprints 2 y 3).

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

### Dependencias (Sprint 1)

| Paquete | Versión | Uso |
|---|---|---|
| mediapipe | 1.4.0 | Hand Landmarker (Tasks API) |
| opencv-contrib-python | 5.1.0.95 | Captura de cámara y dibujo |
| numpy | 2.5.5 (Python 3.12) o 2.4.6 (Python 3.11) | Cálculo con landmarks |
| PySide6-Essentials | 6.12.1 | Interfaz (solo QtWidgets) |
| pytest | 9.2.0 | Pruebas |

MediaPipe instala `opencv-contrib-python` por su cuenta. **No instales también
`opencv-python`**: ambos paquetes contienen el módulo `cv2` y se pisan entre sí.
PyAutoGUI, pycaw, comtypes, pywin32 y PyInstaller se agregarán en los sprints
que los necesiten.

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
python main.py                  # visor de desarrollo
python main.py --check          # verifica cámaras y modelo sin abrir la interfaz
python main.py --list-cameras   # lista los índices de cámara disponibles
python main.py --camera 1       # preselecciona otra cámara
python main.py --no-mirror      # sin vista espejo
python main.py --debug          # registro detallado
```

En el visor: elige la cámara, pulsa **Iniciar** y muestra la mano. **Detener
cámara** libera el dispositivo de inmediato; cerrar la ventana también lo hace.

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

## Arquitectura (Sprint 1)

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
  │  señal Qt (solo el resultado más reciente)
  ▼
DebugViewer          ui/debug_viewer.py + ui/overlay.py   hilo de la interfaz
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

- `gesture_control.log`: eventos de la aplicación.
- `performance.log`: FPS, tiempo de procesamiento y tasa de detección cada 5 s,
  más un resumen al detener.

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

## Validación manual del Sprint 1 (webcam real)

- [ ] `python main.py --check` lista la cámara y carga el modelo.
- [ ] Al iniciar, se ve la imagen y la luz de la webcam se enciende.
- [ ] Con una mano a la vista, el estado es "Mano detectada" y se ven 21/21 landmarks.
- [ ] El seguimiento se mantiene con movimientos normales.
- [ ] Al sacar la mano, el estado pasa a "Seguimiento perdido" y luego "Sin mano"; al volver, "Recuperaciones" aumenta.
- [ ] "Detener cámara" apaga la luz de la webcam de inmediato.
- [ ] Al cerrar la ventana, la luz de la webcam se apaga y el proceso termina.
- [ ] `performance.log` muestra FPS entre 15 y 30.
