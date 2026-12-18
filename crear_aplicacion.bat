@echo off
rem Crea la aplicacion de escritorio de Gesture Control:
rem   1) instala PyInstaller en el entorno .venv
rem   2) genera dist\GestureControl\GestureControl.exe (sin consola)
rem   3) crea accesos directos en el Escritorio y en el menu Inicio
rem Uso: doble clic en este archivo (o ejecutarlo desde cmd / PowerShell).
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] No existe el entorno .venv en esta carpeta.
  echo Crea el entorno primero:  python -m venv .venv
  goto :fin
)
set "PY=.venv\Scripts\python.exe"

if not exist "assets\mediapipe\hand_landmarker.task" (
  echo Descargando el modelo de MediaPipe, solo esta vez...
  "%PY%" scripts\download_model.py || goto :error
)

echo.
echo Cerrando Gesture Control si estaba abierto...
taskkill /IM GestureControl.exe /F >nul 2>&1
timeout /t 2 /nobreak >nul
if exist "dist\GestureControl" rd /s /q "dist\GestureControl"
if exist "dist\GestureControl" (
  echo [ERROR] No se pudo borrar la version anterior en dist\GestureControl.
  echo Cierra las ventanas del Explorador abiertas en esa carpeta y vuelve a intentar.
  goto :fin
)

echo.
echo [1/3] Instalando dependencias de empaquetado...
"%PY%" -m pip install -q -r requirements-build.txt || goto :error

echo.
echo [2/3] Creando el ejecutable (tarda de 2 a 5 minutos)...
"%PY%" -m PyInstaller gesture_control.spec --noconfirm --log-level WARN || goto :error
if not exist "dist\GestureControl\GestureControl.exe" goto :error

echo.
echo [3/3] Creando accesos directos...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$exe = (Resolve-Path 'dist\GestureControl\GestureControl.exe').Path;" ^
  "$ws = New-Object -ComObject WScript.Shell;" ^
  "foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {" ^
  "  $lnk = $ws.CreateShortcut((Join-Path $dir 'Gesture Control.lnk'));" ^
  "  $lnk.TargetPath = $exe; $lnk.WorkingDirectory = (Split-Path $exe);" ^
  "  $lnk.IconLocation = $exe; $lnk.Description = 'Control del computador con gestos'; $lnk.Save() }" || goto :error

echo.
echo LISTO. Abre "Gesture Control" desde el Escritorio o el menu Inicio.
echo Ejecutable: %CD%\dist\GestureControl\GestureControl.exe
goto :fin

:error
echo.
echo [ERROR] Algo fallo. Copia todo el texto de esta ventana y envialo.

:fin
echo.
pause
