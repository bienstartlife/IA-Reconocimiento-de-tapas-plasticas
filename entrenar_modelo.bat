@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title Tapas - Entrenamiento y ejecucion
cd /d "%~dp0"

rem ---- Buscar un Python compatible con PyTorch (3.10 a 3.13) ----
set "PY="
for %%V in (3.12 3.13 3.11 3.10) do (
    if not defined PY (
        py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V"
    )
)
if not defined PY (
    echo No se encontro Python 3.10 a 3.13.
    echo PyTorch todavia no funciona con Python 3.14 o 3.15.
    echo Instala Python 3.12 con:  winget install Python.Python.3.12
    echo y vuelve a abrir esta ventana.
    pause
    exit /b 1
)

rem ---- Entorno virtual propio (sirve para entrenar y para ejecutar el proyecto) ----
set "VENV=.venv_entrenamiento"
if not exist "%VENV%\Scripts\python.exe" (
    echo Creando entorno virtual con %PY% ...
    %PY% -m venv "%VENV%"
    if errorlevel 1 (
        echo No se pudo crear el entorno virtual.
        pause
        exit /b 1
    )
)
set "VPY=%VENV%\Scripts\python.exe"

"%VPY%" -c "import ultralytics, cv2, numpy" >nul 2>nul
if errorlevel 1 (
    echo.
    echo Instalando ultralytics, PyTorch y OpenCV. Es la primera vez y puede tardar
    echo varios minutos ^(descarga cerca de 1 a 2 GB^). Espera...
    "%VPY%" -m pip install --upgrade pip
    "%VPY%" -m pip install ultralytics opencv-python numpy
    if errorlevel 1 (
        echo.
        echo No se pudieron instalar las librerias. Revisa tu conexion a internet.
        pause
        exit /b 1
    )
)

:menu
cls
echo ==============================================================
echo    TAPAS PLASTICAS - ENTRENAMIENTO Y EJECUCION
echo ==============================================================
echo.
echo    1. Ver estado: cuantas fotos hay de cada tipo
echo    2. Preparar el dataset  ^(recorta las tapas, separa train/val^)
echo    3. ENTRENAR el modelo   ^(prepara el dataset solo si falta^)
echo    4. Evaluar el modelo    ^(matriz de confusion^)
echo    5. Probar el modelo con una foto
echo    6. Abrir la carpeta donde van las fotos ^(dataset_origen^)
echo    7. EJECUTAR EL PROYECTO ^(main.py^)
echo    8. TODO EN UNO: preparar + entrenar + evaluar
echo    9. TOMAR FOTOS con la camara ^(para entrenar^)
echo    0. Salir
echo.
choice /c 1234567890 /n /m "Elige una opcion: "
set "op=%errorlevel%"
if "%op%"=="1" goto estado
if "%op%"=="2" goto preparar
if "%op%"=="3" goto entrenar
if "%op%"=="4" goto evaluar
if "%op%"=="5" goto probar
if "%op%"=="6" goto carpeta
if "%op%"=="7" goto ejecutar
if "%op%"=="8" goto todo
if "%op%"=="9" goto fotos
goto fin

:estado
echo.
"%VPY%" entrenamiento.py estado
echo.
pause
goto menu

:preparar
call :hacer_preparar
echo.
pause
goto menu

:entrenar
call :asegurar_dataset
if not "!RC!"=="0" (
    echo.
    echo No se pudo preparar el dataset. Revisa el mensaje de arriba:
    echo normalmente faltan fotos en dataset_origen\buena y dataset_origen\defectuosa.
    echo.
    pause
    goto menu
)
echo.
echo Entrenando... en CPU puede tardar de varios minutos a un par de horas
echo segun la cantidad de fotos. No cierres esta ventana.
echo.
"%VPY%" entrenamiento.py entrenar
echo.
pause
goto menu

:todo
call :hacer_preparar
if not "!RC!"=="0" (
    echo.
    echo No se pudo preparar el dataset. Revisa el mensaje de arriba.
    echo.
    pause
    goto menu
)
echo.
echo Entrenando... en CPU puede tardar de varios minutos a un par de horas.
echo No cierres esta ventana. Al terminar se evalua el modelo solo.
echo.
"%VPY%" entrenamiento.py entrenar
echo.
pause
goto menu

:evaluar
echo.
"%VPY%" entrenamiento.py evaluar
echo.
pause
goto menu

:probar
echo.
set "foto="
set /p "foto=Arrastra aqui la foto (o escribe su ruta) y pulsa Enter: "
if not defined foto goto menu
set "foto=!foto:"=!"
"%VPY%" entrenamiento.py predecir "!foto!"
echo.
pause
goto menu

:carpeta
if not exist "dataset_origen" mkdir "dataset_origen"
"%VPY%" entrenamiento.py estado >nul 2>nul
start "" "dataset_origen"
goto menu

:fotos
"%VPY%" captura_fotos.py
echo.
pause
goto menu

:ejecutar
if not exist "main.py" (
    echo.
    echo No encuentro main.py en esta carpeta:
    echo %cd%
    echo Este .bat debe estar en la misma carpeta que main.py.
    echo.
    pause
    goto menu
)
if exist "requirements.txt" if not exist "%VENV%\req_ok.txt" (
    echo.
    echo Instalando las librerias del proyecto ^(requirements.txt^)...
    "%VPY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo.
        echo No se pudieron instalar las librerias del proyecto.
        pause
        goto menu
    )
    echo ok>"%VENV%\req_ok.txt"
)
if not exist "models\calidad_tapas.pt" (
    echo.
    echo Aviso: todavia no hay modelo entrenado ^(models\calidad_tapas.pt^).
    echo El proyecto arranca igual, pero sin el clasificador de calidad por IA.
)
echo.
echo Iniciando el proyecto...
"%VPY%" main.py
echo.
echo El programa se cerro. Si hubo un error, copialo y pasamelo.
pause
goto menu

rem ---------------- subrutinas ----------------
:hacer_preparar
echo.
echo Ademas de las fotos que pusiste en dataset_origen, puedo usar las fotos que
echo el inspector guardo solo ^(validaciones, alarmas y tomas^). Sus etiquetas son
echo automaticas y pueden tener errores: conviene revisarlas.
echo.
choice /c SN /n /m "Incluir esas fotos automaticas? (S/N): "
if errorlevel 2 (
    "%VPY%" entrenamiento.py preparar
) else (
    "%VPY%" entrenamiento.py preparar --incluir-auto
)
set "RC=%errorlevel%"
exit /b %RC%

:asegurar_dataset
set "RC=0"
if not exist "dataset\train\buena" set "RC=1"
if not exist "dataset\train\defectuosa" set "RC=1"
if "%RC%"=="0" exit /b 0
echo.
echo El dataset todavia no esta preparado. Lo preparo ahora...
call :hacer_preparar
exit /b %RC%

:fin
endlocal
exit /b 0
