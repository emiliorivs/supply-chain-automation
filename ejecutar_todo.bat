@echo off
REM ==========================================================================
REM  Ejecuta todo el pipeline de supply chain en orden:
REM  (todos los scripts estan en src)
REM    1) validar_datos.py dataco       2) generar_inventario.py
REM    3) generar_entradas.py (MB51)    4) validar_datos.py simulados
REM    5) analizar_reorden.py           6) preparar_tablas.py
REM    7) cargar_sql.py (SQL)           8) generar_pbip.py
REM  Las validaciones detienen el proceso si los datos traen errores.
REM  Requiere el servicio SQL Server (SQLEXPRESS) iniciado.
REM  Se detiene en el primer paso que falle y devuelve su codigo de salida
REM  (0 = todo bien), para que Power Automate Desktop pueda detectar el error.
REM  Cada ejecucion deja un log en logs\pipeline_AAAA-MM-DD_HH-MM-SS.log
REM ==========================================================================
setlocal

REM Trabajar siempre en la carpeta del .bat, sin importar desde donde se llame
cd /d "%~dp0"

REM Interprete de Python. Si Power Automate no lo encuentra en el PATH,
REM pon aqui la ruta completa, por ejemplo:
REM set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python311\python.exe"
set "PYTHON=python"

REM Salida de Python en UTF-8 para que los acentos se guarden bien en el log
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

REM Fecha y hora independientes de la configuracion regional de Windows
for /f "usebackq delims=" %%t in (`powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd_HH-mm-ss"`) do set "FECHA=%%t"
if not exist "logs" mkdir "logs"
set "LOG=logs\pipeline_%FECHA%.log"

call :escribir "INICIO del pipeline en %CD%"

"%PYTHON%" --version >> "%LOG%" 2>&1
if errorlevel 1 (
    call :escribir "ERROR: no se encontro Python. Revisa la variable PYTHON en este archivo."
    exit /b 9009
)

call :centesimas INICIO_TOTAL
call :paso src\validar_datos.py dataco    || goto :fallo
call :paso src\generar_inventario.py      || goto :fallo
call :paso src\generar_entradas.py        || goto :fallo
call :paso src\validar_datos.py simulados || goto :fallo
call :paso src\analizar_reorden.py        || goto :fallo
call :paso src\preparar_tablas.py         || goto :fallo
call :paso src\cargar_sql.py              || goto :fallo
call :paso src\generar_pbip.py            || goto :fallo

call :duracion %INICIO_TOTAL% TOTAL
call :escribir "FIN: los 8 pasos terminaron correctamente en %TOTAL% s."
endlocal & exit /b 0

:fallo
set "CODIGO=%ERRORLEVEL%"
call :escribir "PIPELINE DETENIDO. Revisa el detalle en %LOG%"
endlocal & exit /b %CODIGO%

REM --------------------------------------------------------------------------
REM :paso script.py [argumentos]  ->  lo ejecuta, guarda su salida y errores en
REM                                  el log y devuelve su codigo de salida
REM --------------------------------------------------------------------------
:paso
call :escribir "---- Ejecutando %*"
call :centesimas INICIO_PASO
"%PYTHON%" %* >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
call :duracion %INICIO_PASO% SEGUNDOS
if not "%RC%"=="0" (
    call :escribir "ERROR: %* termino con codigo %RC% tras %SEGUNDOS% s"
    exit /b %RC%
)
call :escribir "OK: %* en %SEGUNDOS% s"
exit /b 0

REM :centesimas VARIABLE  ->  guarda en VARIABLE la hora actual en centesimas de segundo.
REM %TIME% puede traer la hora con espacio ( 9:05) y los numeros con cero adelante (08),
REM que cmd lee como octales: se rellena a 2 digitos y se le antepone un 1 para evitarlo.
:centesimas
for /f "tokens=1-4 delims=:.," %%a in ("%TIME: =0%") do (
    set /a "%~1=(((1%%a-100)*60+(1%%b-100))*60+(1%%c-100))*100+(1%%d-100)"
)
exit /b 0

REM :duracion INICIO VARIABLE  ->  guarda en VARIABLE los segundos desde INICIO (1 decimal).
REM Si el paso cruza la medianoche, la resta sale negativa y se le suma un dia.
:duracion
call :centesimas FIN_MEDICION
set /a "DIF=FIN_MEDICION-%~1"
if %DIF% lss 0 set /a "DIF+=8640000"
set /a "ENTEROS=DIF/100, DECIMA=(DIF%%100)/10"
set "%~2=%ENTEROS%.%DECIMA%"
exit /b 0

REM :escribir "texto"  ->  lo muestra en pantalla y lo agrega al log con hora
:escribir
echo [%DATE% %TIME:~0,8%] %~1
>> "%LOG%" echo [%DATE% %TIME:~0,8%] %~1
exit /b 0
