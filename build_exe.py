"""Empacota o CEEP Horário v3.0 em executável desktop Windows (PyInstaller) e cria atalho na Área de Trabalho."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

PROJECT_ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_ROOT))

from ceep_horario.ui.icon_factory import generate_app_icon


def build() -> Path:
    assets_dir = PROJECT_ROOT / "assets"
    ico_path = generate_app_icon(assets_dir / "ceep_horario.ico", assets_dir / "ceep_horario.png")
    print(f"[1/3] Ícone gerado: {ico_path}")

    pyinstaller_exe = PROJECT_ROOT / ".venv" / "Scripts" / "pyinstaller.exe"
    cmd = [
        str(pyinstaller_exe),
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name",
        "CEEP_Horario",
        "--icon",
        str(ico_path),
        "--add-data",
        f"{ico_path};assets",
        "--collect-binaries",
        "ortools",
        "--collect-data",
        "ortools",
        "--collect-binaries",
        "pymupdf",
        "--collect-data",
        "pdfplumber",
        "--collect-data",
        "pdfminer",
        "--collect-submodules",
        "google.genai",
        "--hidden-import",
        "xlrd",
        "--hidden-import",
        "docx",
        "--hidden-import",
        "pydantic",
        "--hidden-import",
        "pdfplumber",
        "--hidden-import",
        "pymupdf",
        "--exclude-module",
        "PySide6.QtWebEngineCore",
        "--exclude-module",
        "PySide6.QtWebEngineWidgets",
        "--exclude-module",
        "PySide6.QtWebEngineQuick",
        "--exclude-module",
        "PySide6.Qt3DCore",
        "--exclude-module",
        "PySide6.Qt3DRender",
        "--exclude-module",
        "PySide6.QtQuick",
        "--exclude-module",
        "PySide6.QtQml",
        "--exclude-module",
        "PySide6.QtMultimedia",
        str(PROJECT_ROOT / "app.py"),
    ]
    print("[2/3] Executando PyInstaller...")
    subprocess.run(cmd, cwd=str(PROJECT_ROOT), check=True)

    exe_path = PROJECT_ROOT / "dist" / "CEEP_Horario" / "CEEP_Horario.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Executável esperado não encontrado: {exe_path}")
    print(f"[2/3] Executável criado com sucesso: {exe_path}")
    return exe_path


def create_desktop_shortcut(exe_path: Path) -> Path:
    ps_script = f"""
$desktop = [Environment]::GetFolderPath('Desktop')
$lnkPath = Join-Path $desktop 'CEEP Horário.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath = '{str(exe_path)}'
$shortcut.WorkingDirectory = '{str(exe_path.parent)}'
$shortcut.IconLocation = '{str(exe_path)},0'
$shortcut.Description = 'CEEP Horário v3.0 — Construtor Inteligente de Horários Escolares (BNCC, Limites Rígidos, IA e Aulas Extras)'
$shortcut.Save()
Write-Output $lnkPath
"""
    res = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
        check=True,
    )
    lnk = Path(res.stdout.strip().splitlines()[-1])
    print(f"[3/3] Atalho criado na Área de Trabalho: {lnk}")
    return lnk


if __name__ == "__main__":
    exe = build()
    create_desktop_shortcut(exe)
