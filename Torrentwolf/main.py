"""Torrentwolf - cliente de torrents con antivirus integrado.

Ejecutar:  python main.py            (o doble clic en  iniciar.bat)
También acepta .torrent o enlaces magnet como argumento.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from torrentwolf.ui import ejecutar  # noqa: E402

if __name__ == "__main__":
    ejecutar(sys.argv[1:])
