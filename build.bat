@echo off
setlocal
pushd "%~dp0" || exit /b 1

if not exist ".venv\Scripts\python.exe" (
    >&2 echo Python was not found in .venv. Run these commands from the repository root:
    >&2 echo   py -3 -m venv .venv
    >&2 echo   .\.venv\Scripts\python.exe -m pip install -r requirements-dev.lock
    popd
    exit /b 1
)

".venv\Scripts\python.exe" -c "from setuptools import build_meta; build_meta.build_sdist('dist'); build_meta.build_wheel('dist')"
set "BUILD_EXIT_CODE=%ERRORLEVEL%"
popd

if "%BUILD_EXIT_CODE%"=="0" echo Wheel and source archive written to "%~dp0dist".
exit /b %BUILD_EXIT_CODE%
