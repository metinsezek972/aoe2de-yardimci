@echo off
rem AoE2 DE Yardımcı - paneli başlatır.
rem Oyunu "Tam masaüstü" ya da "Pencereli" modda aç; "Tam ekran"da panel görünmez.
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
  .venv\Scripts\python -m pip install -r requirements.txt || goto :hata
  echo Oyun dosyalarindan bilgi tabani hazirlaniyor...
  .venv\Scripts\python -m aoe2helper.kb_build || goto :hata
)

start "" .venv\Scripts\pythonw.exe -m aoe2helper.main %*
exit /b 0

:hata
echo Kurulum sirasinda bir hata olustu. Yukaridaki mesaji kontrol et.
pause
exit /b 1
