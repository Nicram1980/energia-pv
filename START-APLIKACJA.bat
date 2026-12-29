@echo off
cd /d "%~dp0"
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% -c "import streamlit, altair, requests, sklearn, pandas, yaml, joblib" 2>nul
if not errorlevel 1 goto start
echo Brakuje bibliotek. Nacisnij dowolny klawisz, aby je zainstalowac, albo zamknij okno.
pause >nul
%PY% -m pip install streamlit==1.69.0 altair==6.4.0 requests==2.34.2 scikit-learn==1.9.0 pandas pyyaml joblib
if errorlevel 1 (
  echo Instalacja nie powiodla sie. Komunikat jest powyzej.
  pause
  exit /b 1
)
:start
echo Aplikacja dziala tylko na tym komputerze i otworzy sie w przegladarce.
echo Zatrzymanie: Ctrl+C albo zamkniecie okna.
%PY% -m streamlit run app/aplikacja.py --server.address 127.0.0.1
pause
