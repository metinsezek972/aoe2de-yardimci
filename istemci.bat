@echo off
rem AoE2 Yardımcı ekranı: maç geçmişi, analizler, yapay zekâ koçu, yardımcıyı başlat.
chcp 65001 >nul
cd /d "%~dp0"

if not exist .venv\Scripts\pythonw.exe (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python bulunamadi. https://www.python.org/downloads/ adresinden Python 3.12 kur,
    echo kurulumda "Add python.exe to PATH" kutusunu isaretle, sonra bu dosyayi tekrar calistir.
    pause
    exit /b 1
  )
  echo Ilk kurulum yapiliyor, bu birkac dakika surebilir...
  python -m venv .venv || goto :hata
  .venv\Scripts\python -m pip install --upgrade pip >nul
)

rem Eksik paket varsa kur (daha önce sadece run.bat ile kurulduysa istemci paketleri eksik olabilir)
.venv\Scripts\python -c "import webview, anthropic, mgz, mss" 2>nul
if errorlevel 1 (
  echo Gerekli paketler kuruluyor...
  .venv\Scripts\python -m pip install -r requirements.txt || goto :hata
)

start "" .venv\Scripts\pythonw.exe -m istemci.uygulama
exit /b 0

:hata
echo Kurulum sirasinda bir hata olustu. Yukaridaki mesaji kontrol et.
pause
exit /b 1
