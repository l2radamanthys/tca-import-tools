@echo off
setlocal

cd /d "%~dp0"

if not defined HOST set "HOST=127.0.0.1"
if not defined PORT set "PORT=5001"
set "POS_COUNT=0"

:parse_args
if "%~1"=="" goto run
if /i "%~1"=="-h" goto usage
if /i "%~1"=="--help" goto usage
if "%~1"=="/?" goto usage
if /i "%~1"=="PORT" (
    if not "%~2"=="" (
        set "PORT=%~2"
        shift
        shift
        goto parse_args
    )
)
if /i "%~1"=="HOST" (
    if not "%~2"=="" (
        set "HOST=%~2"
        shift
        shift
        goto parse_args
    )
)
if /i "%~1"=="--port" (
    if not "%~2"=="" (
        set "PORT=%~2"
        shift
        shift
        goto parse_args
    )
)
if /i "%~1"=="--host" (
    if not "%~2"=="" (
        set "HOST=%~2"
        shift
        shift
        goto parse_args
    )
)
if "%POS_COUNT%"=="0" (
    set "PORT=%~1"
    set "POS_COUNT=1"
) else if "%POS_COUNT%"=="1" (
    set "HOST=%~1"
    set "POS_COUNT=2"
)
shift
goto parse_args

:usage
echo Uso: run.bat [PUERTO [HOST]] ^| [PORT=5001] [HOST=127.0.0.1]
echo.
echo Ejemplos:
echo   run.bat
echo   run.bat 8080
echo   run.bat PORT=8080
echo   run.bat HOST=0.0.0.0 PORT=8080
exit /b 0

:run
where uv >nul 2>&1
if errorlevel 1 (
    echo Error: no se encontro 'uv' en el PATH. Instalalo desde https://docs.astral.sh/uv/
    exit /b 1
)

uv run uvicorn app.main:app --reload --host %HOST% --port %PORT%
exit /b %errorlevel%
