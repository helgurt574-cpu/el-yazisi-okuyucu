@echo off
rem El Yazisi Okuyucu - kurulum penceresini acar (internet gerekmez).
if not exist "%~dp0veri\python\pythonw.exe" (
    echo Paket eksik kopyalanmis: veri\python bulunamadi. Paketi yeniden kopyalayin.
    pause
    exit /b 1
)
start "" "%~dp0veri\python\pythonw.exe" -B "%~dp0veri\kur.py"
