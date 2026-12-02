@echo off
setlocal
pushd "%~dp0" || exit /b 1

for %%I in (pythonw.exe) do set "gui_python=%%~$PATH:I"
if defined gui_python (
    for %%I in ("%gui_python%") do "%%~dpIpython.exe" -c "import tkinter, pymysql" >nul 2>&1
    if not errorlevel 1 (
        start "" "%gui_python%" "sushi_ordering.py" --table 1
        if not errorlevel 1 goto done
    )
)

where /q python.exe
if errorlevel 1 (
    py.exe -3 "sushi_ordering.py" --table 1
) else (
    python.exe "sushi_ordering.py" --table 1
)
if errorlevel 1 (
    echo.
    echo Sushi House could not start. See the error above.
    pause
    popd
    exit /b 1
)

:done
popd
exit /b 0
