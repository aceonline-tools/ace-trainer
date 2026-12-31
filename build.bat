@echo off
rem Builds dist\AceTrainer.exe. Needs Python 3.10 or newer; everything else goes into build\env.
cd /d "%~dp0"
if not exist build\env\Scripts\python.exe python -m venv build\env || exit /b 1
build\env\Scripts\python -m pip install -q --disable-pip-version-check PySide6-Essentials pyinstaller || exit /b 1
build\env\Scripts\python -m PyInstaller --noconfirm --clean --log-level WARN --onefile --windowed --noupx ^
    --name AceTrainer --specpath build --workpath build\work --distpath dist run.py || exit /b 1
echo Done: %~dp0dist\AceTrainer.exe
