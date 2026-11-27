"""aMule portátil: descarga automática (sin instalar nada) y listas de arranque de eD2K y Kad.

* `instalar_portatil(destino, progreso)` baja el zip portátil oficial de aMule, lo descomprime en
  `destino` y devuelve la ruta a amuled.exe.
* `preparar_listas(carpeta_config)` baja `server.met` (servidores eD2K) y `nodes.dat` (nodos de Kad)
  para que aMule se conecte solo a las dos redes en cuanto arranca.
"""
from __future__ import annotations

import os
import platform
import shutil
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

VERSION = "3.0.0"
_BASE = "https://sourceforge.net/projects/amule/files/{v}/{f}/download"
URLS_SERVIDORES = ["https://upd.emule-security.org/server.met"]
URLS_NODOS = ["https://upd.emule-security.org/nodes.dat"]
_UA = {"User-Agent": "Torrentwolf/1.0"}


def nombre_zip() -> str:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    return f"aMule-{VERSION}-Windows-{'arm64' if arm else 'x64'}.zip"


def url_zip() -> str:
    return _BASE.format(v=VERSION, f=nombre_zip())


def buscar_demonio(carpeta: Path) -> str | None:
    """Busca amuled.exe (o amuled) dentro de una carpeta, a cualquier profundidad."""
    if not carpeta.is_dir():
        return None
    for nombre in ("amuled.exe", "amuled"):
        for p in carpeta.rglob(nombre):
            if p.is_file():
                return str(p)
    return None


def _bajar(url: str, destino: Path, progreso: Callable[[int, int], None] | None = None, timeout: int = 30) -> None:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r, open(destino, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        hecho = 0
        while True:
            bloque = r.read(256 * 1024)
            if not bloque:
                break
            f.write(bloque)
            hecho += len(bloque)
            if progreso:
                progreso(hecho, total)


def extraer_zip(zip_ruta: Path, destino: Path) -> str:
    """Descomprime (rechazando rutas que se salgan de `destino`) y devuelve la ruta de amuled."""
    destino.mkdir(parents=True, exist_ok=True)
    raiz = destino.resolve()
    with zipfile.ZipFile(zip_ruta) as z:
        for m in z.infolist():
            objetivo = (destino / m.filename).resolve()
            if raiz != objetivo and raiz not in objetivo.parents:
                raise ValueError("El zip contiene rutas no permitidas.")
        z.extractall(destino)
    exe = buscar_demonio(destino)
    if not exe:
        raise FileNotFoundError("El zip de aMule no contiene amuled.exe.")
    return exe


def instalar_portatil(destino: Path, progreso: Callable[[int, int], None] | None = None,
                      url: str | None = None) -> str:
    """Descarga y descomprime aMule portátil. Lanza una excepción con un mensaje legible si falla."""
    destino.mkdir(parents=True, exist_ok=True)
    tmp = destino / "descarga.zip.tmp"
    try:
        try:
            _bajar(url or url_zip(), tmp, progreso)
        except OSError as e:
            raise RuntimeError(f"No se pudo descargar aMule ({e}). Revisa tu conexión a Internet.") from e
        try:
            return extraer_zip(tmp, destino)
        except zipfile.BadZipFile as e:
            raise RuntimeError("El archivo descargado de aMule está dañado.") from e
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


def _lista_valida(ruta: Path, minimo: int) -> bool:
    try:
        return ruta.is_file() and ruta.stat().st_size >= minimo
    except OSError:
        return False


def preparar_listas(carpeta_config: Path, dias: float = 7.0) -> dict:
    """Asegura server.met y nodes.dat recientes. Devuelve {'servidores': bool, 'nodos': bool}."""
    carpeta_config.mkdir(parents=True, exist_ok=True)
    resultado = {}
    for clave, nombre, urls, minimo in (("servidores", "server.met", URLS_SERVIDORES, 16),
                                        ("nodos", "nodes.dat", URLS_NODOS, 64)):
        ruta = carpeta_config / nombre
        fresco = _lista_valida(ruta, minimo) and time.time() - ruta.stat().st_mtime < dias * 86400
        if fresco:
            resultado[clave] = True
            continue
        ok = False
        for u in urls:
            tmp = ruta.with_suffix(ruta.suffix + ".tmp")
            try:
                _bajar(u, tmp, timeout=12)
                if _lista_valida(tmp, minimo):
                    os.replace(tmp, ruta)
                    ok = True
                    break
            except OSError:
                pass
            finally:
                try:
                    tmp.unlink()
                except OSError:
                    pass
        resultado[clave] = ok or _lista_valida(ruta, minimo)   # si falla, se queda la lista vieja
    return resultado
