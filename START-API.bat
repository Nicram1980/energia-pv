@echo off
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -c "import fastapi, uvicorn, sklearn, pandas, yaml" 2>nul
if errorlevel 1 (
  echo Brakuje bibliotek. W tym oknie wpisz:
  echo   %PY% -m pip install fastapi uvicorn scikit-learn pandas pyyaml joblib
  cmd /k
  exit /b
)
echo API dziala tylko na tym komputerze: http://127.0.0.1:8000/docs
echo Zatrzymanie: Ctrl+C albo zamkniecie okna.
start "" /min cmd /c "timeout /t 6 /nobreak >nul & start http://127.0.0.1:8000/docs"
%PY% -m uvicorn api.main:app --host 127.0.0.1 --port 8000
pause
