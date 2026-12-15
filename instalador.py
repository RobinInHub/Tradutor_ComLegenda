"""Baixa um modelo Whisper para modelos/ numa janela do CMD (como administrador).

Uso pela interface: abrir_cmd_admin(nome). Uso manual: python instalador.py medium
"""
from __future__ import annotations

import ctypes
import logging
import sys
from pathlib import Path

from config import BASE


def python_exe() -> str:
    """Python com console (python.exe) do .venv; o pythonw.exe nao mostra o CMD."""
    venv = BASE / ".venv" / "Scripts" / "python.exe"
    if venv.is_file():
        return str(venv)
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").is_file():
        return str(exe.with_name("python.exe"))
    return str(exe)


def abrir_cmd_admin(nome: str) -> bool:
    """Abre um CMD elevado (pede permissao do Windows) que baixa o modelo. False se nao abriu."""
    if sys.platform != "win32":
        return False
    script = Path(__file__).resolve()
    params = f'/k ""{python_exe()}" "{script}" {nome}"'
    r = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", params, str(BASE), 1)
    return r > 32


def main() -> int:
    if len(sys.argv) != 2:
        print("Uso: python instalador.py <modelo>")
        return 2
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    import modelos

    nome = sys.argv[1]
    print(f"Pasta de destino: {modelos.caminho(nome)}")
    try:
        modelos.baixar(nome)
    except Exception as e:
        print(f"\nFALHOU: {e}")
        print("Nada foi marcado como instalado. Feche esta janela e tente de novo.")
        return 1
    print("\nConcluido. Pode fechar esta janela e voltar ao programa.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
