@echo off
setlocal
cd /d "%~dp0"
title MicroStack

REM --- najdi funkcni Python 3.10+ ---
REM Kazdy kandidat se opravdu spusti a precte se jeho verze. Navratovemu kodu "py" se
REM neveri: novy Python Install Manager hlasi chybu i pro verzi, ktera neni nainstalovana.
set "PY="
set "PYVER="
if defined MICROSTACK_PYTHON (
    call :zkus_cestu
)
if not defined PY call :zkus "py -3.13"
if not defined PY call :zkus "py -3.12"
if not defined PY call :zkus "py -3.11"
if not defined PY call :zkus "py -3.10"
if not defined PY call :zkus "py -3"
if not defined PY call :zkus "python"
if not defined PY goto :nenalezen
echo Pouzivam Python %PYVER% - prikaz: %PY%

REM --- prvni spusteni: vytvor prostredi a nainstaluj knihovny ---
if not exist ".venv\Scripts\python.exe" (
    echo Prvni spusteni: pripravuji prostredi...
    %PY% -m venv .venv
    if errorlevel 1 goto :chyba
)
if not exist ".venv\Scripts\python.exe" (
    echo Virtualni prostredi se nepodarilo vytvorit - soubor .venv\Scripts\python.exe neexistuje.
    goto :chyba
)
REM --- otisk requirements.txt: pri zmene se knihovny doinstaluji samy ---
set "HASH="
for /f "usebackq delims=" %%H in (`".venv\Scripts\python.exe" hash_zavislosti.py`) do set "HASH=%%H"
if not defined HASH set "HASH=neznamy"
set "ULOZENY="
if exist ".venv\.nainstalovano" set /p ULOZENY=<".venv\.nainstalovano"
if not "%HASH%"=="%ULOZENY%" (
    echo Instaluji nebo aktualizuji potrebne knihovny - je potreba internet.
    echo Prvni instalace trva nekolik minut, PySide6 ma stovky MB.
    if exist "wheels" (
        ".venv\Scripts\python.exe" -m pip install --no-index --find-links=wheels -r requirements.txt
    ) else (
        ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    )
    if errorlevel 1 goto :chyba
    >".venv\.nainstalovano" echo %HASH%
    if errorlevel 1 goto :chyba
)

".venv\Scripts\python.exe" -m microstack.gui.app %*
if errorlevel 1 goto :chyba
if /i "%~1"=="--check" pause
REM Po ukonceni programu okno konzole zmizi (pri dvojkliku); z cmd zustane otevrene
exit /b 0

:nenalezen
echo Python 3.10 nebo novejsi nebyl nalezen.
echo Python 3.10 or newer was not found.
echo Nainstalujte Python 3.12 nebo 3.13 z https://www.python.org/downloads/
echo a pri instalaci zaskrtnete volbu "Add python.exe to PATH".
echo Pokud pouzivate novy Python Install Manager, spustte:  py install 3.12
echo Seznam nainstalovanych verzi zobrazi prikaz:  py list
goto :chyba

:chyba
echo.
echo Spusteni se nezdarilo - viz hlaseni vyse.
echo Start failed - see the messages above.
echo Navod na reseni problemu je v souboru NAVOD.txt.
echo Pokud program spadl az po spusteni, podrobnosti jsou v:
echo %APPDATA%\MicroStack\microstack.log
pause
exit /b 1

:zkus
set "VER="
for /f "usebackq delims=" %%i in (`%~1 -c "import sys; print(sys.version_info[0]*100+sys.version_info[1])" 2^>nul ^<nul`) do set "VER=%%i"
if not defined VER goto :eof
echo %VER%| findstr /r "^[0-9][0-9][0-9]$" >nul
if errorlevel 1 goto :eof
if %VER% LSS 310 goto :eof
set "PY=%~1"
set "PYVER=%VER%"
goto :eof

:zkus_cestu
REM Cesta k python.exe muze obsahovat mezery: drzi se cela v uvozovkach. "call" brani tomu,
REM aby cmd ve "for /f" uvozovky odstranil.
set "CESTA=%MICROSTACK_PYTHON:"=%"
set "VER="
for /f "usebackq delims=" %%i in (`call "%CESTA%" -c "import sys; print(sys.version_info[0]*100+sys.version_info[1])" 2^>nul ^<nul`) do set "VER=%%i"
if not defined VER goto :eof
echo %VER%| findstr /r "^[0-9][0-9][0-9]$" >nul
if errorlevel 1 goto :eof
if %VER% LSS 310 goto :eof
set PY="%CESTA%"
set "PYVER=%VER%"
goto :eof
