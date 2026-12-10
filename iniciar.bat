@echo off
title Torrentwolf
cd /d "%~dp0"

rem Busca una version de Python compatible (3.13, 3.12, 3.11 o 3.10), aunque haya otras mas nuevas instaladas.
set "PY="
set "PYW="
for %%V in (3.13 3.12 3.11 3.10) do call :probar %%V
if defined PY goto tengopython

python -c "import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)" >nul 2>nul
if errorlevel 1 goto sinpython
set "PY=python"
set "PYW=pythonw"

:tengopython
echo Usando: %PY%
%PY% -c "import libtorrent, customtkinter, PIL, yt_dlp, imageio_ffmpeg" >nul 2>nul
if not errorlevel 1 goto arrancar

echo Instalando dependencias, espera un momento...
%PY% --version
%PY% -m pip install -r requirements.txt > instalacion.log 2>&1
if not errorlevel 1 goto arrancar

echo.
echo ==================== ERROR AL INSTALAR ====================
type instalacion.log
echo ============================================================
echo.
echo El error completo tambien esta guardado en instalacion.log
pause
exit /b 1

:sinpython
echo No se encontro Python 3.10 - 3.13.
echo Torrentwolf necesita una de esas versiones: la 3.14 y 3.15 aun no son compatibles.
echo Instala Python 3.13 desde https://www.python.org/downloads/release/python-3139/
echo y marca la casilla "Add python.exe to PATH" al instalar.
pause
exit /b 1

:arrancar
start "" %PYW% main.py
exit /b 0

:probar
if defined PY goto :eof
py -%1 -c "pass" >nul 2>nul
if errorlevel 1 goto :eof
set "PY=py -%1"
set "PYW=pyw -%1"
goto :eof
