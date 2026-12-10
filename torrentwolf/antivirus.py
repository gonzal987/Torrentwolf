"""Motor antivirus de Torrentwolf.

Capas de detección (de más a menos fiable):
  1. Firmas locales: EICAR (archivo de prueba estándar) + hashes SHA-256 conocidos
     (se pueden añadir en  datos/firmas.txt , un hash por línea).
  2. Microsoft Defender (solo Windows, si está disponible): se llama a MpCmdRun.exe.
  3. Heurísticas: ejecutables disfrazados de vídeo/música/imagen, doble extensión
     (pelicula.mp4.exe), scripts y accesos directos peligrosos.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Cadena estándar de prueba EICAR (inofensiva, la detectan todos los antivirus).
EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

# Extensiones que ejecutan código y que NO deberían venir en una descarga normal.
EXT_PELIGROSAS = {
    ".exe", ".scr", ".pif", ".com", ".bat", ".cmd", ".vbs", ".vbe", ".js", ".jse",
    ".wsf", ".wsh", ".hta", ".lnk", ".msi", ".ps1", ".jar", ".reg", ".cpl", ".dll",
    ".sys", ".apk",
}
# Extensiones "inocentes" que los atacantes usan para disfrazar un ejecutable.
EXT_SENUELO = {
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".mp3", ".flac",
    ".wav", ".ogg", ".m4a", ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".pdf",
    ".doc", ".docx", ".xls", ".xlsx", ".txt", ".srt", ".epub", ".zip", ".rar",
}
# Cabeceras ("magic bytes") de ejecutables.
MAGIC_EJECUTABLES = {
    b"MZ": "ejecutable de Windows (PE)",
    b"\x7fELF": "ejecutable de Linux (ELF)",
    b"\xca\xfe\xba\xbe": "ejecutable Mach-O / clase Java",
    b"\xcf\xfa\xed\xfe": "ejecutable de macOS (Mach-O)",
}

MAX_BYTES_FIRMA = 64 * 1024 * 1024  # hash completo solo hasta 64 MB (los grandes: cabecera)


@dataclass
class Resultado:
    limpio: bool
    amenaza: str = ""
    motor: str = ""
    nivel: str = "limpio"  # limpio | sospechoso | malware

    def __bool__(self) -> bool:  # True = se encontró algo
        return not self.limpio


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloque in iter(lambda: f.read(1024 * 1024), b""):
            h.update(bloque)
    return h.hexdigest()


class Antivirus:
    def __init__(self, carpeta_datos: Path):
        self.carpeta_datos = Path(carpeta_datos)
        self.carpeta_datos.mkdir(parents=True, exist_ok=True)
        self.archivo_firmas = self.carpeta_datos / "firmas.txt"
        if not self.archivo_firmas.exists():
            self.archivo_firmas.write_text(
                "# Torrentwolf - firmas SHA-256 de malware conocido (una por línea).\n"
                "# Formato:  <sha256>  nombre de la amenaza\n",
                encoding="utf-8",
            )
        self.firmas: dict[str, str] = {}
        self.recargar_firmas()
        self.defender = self._buscar_defender()
        self.usar_defender = True
        self.marcar_ejecutables = True

    # ------------------------------------------------------------------ firmas
    def recargar_firmas(self) -> None:
        self.firmas.clear()
        for linea in self.archivo_firmas.read_text(encoding="utf-8").splitlines():
            linea = linea.strip()
            if not linea or linea.startswith("#"):
                continue
            partes = linea.split(None, 1)
            h = partes[0].lower()
            if len(h) == 64:
                self.firmas[h] = partes[1] if len(partes) > 1 else "Malware conocido"

    # ---------------------------------------------------------------- defender
    @staticmethod
    def _buscar_defender() -> str | None:
        if os.name != "nt":
            return None
        candidatos = []
        base = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Windows Defender" / "MpCmdRun.exe"
        candidatos.append(base)
        plataforma = Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows Defender" / "Platform"
        if plataforma.exists():
            for sub in sorted(plataforma.iterdir(), reverse=True):
                candidatos.append(sub / "MpCmdRun.exe")
        for c in candidatos:
            if c.exists():
                return str(c)
        return None

    def _escanear_defender(self, path: Path) -> Resultado | None:
        if not (self.defender and self.usar_defender):
            return None
        try:
            flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
            r = subprocess.run(
                [self.defender, "-Scan", "-ScanType", "3", "-File", str(path), "-DisableRemediation"],
                capture_output=True, text=True, timeout=180, creationflags=flags,
            )
        except Exception:
            return None
        salida = (r.stdout or "") + (r.stderr or "")
        # Código 2 = amenaza encontrada. 0 = limpio.
        if r.returncode == 2 or "found" in salida.lower() and "found no threats" not in salida.lower():
            nombre = "Amenaza detectada por Microsoft Defender"
            for linea in salida.splitlines():
                if linea.strip().lower().startswith("threat"):
                    nombre = linea.split(":", 1)[-1].strip() or nombre
                    break
            return Resultado(False, nombre, "Microsoft Defender", "malware")
        return Resultado(True)

    # -------------------------------------------------------------- heurística
    @staticmethod
    def _heuristica(path: Path, cabecera: bytes) -> Resultado | None:
        nombre = path.name.lower()
        partes = nombre.split(".")
        ext = "." + partes[-1] if len(partes) > 1 else ""
        # Doble extensión: pelicula.mp4.exe
        if ext in EXT_PELIGROSAS and len(partes) > 2 and ("." + partes[-2]) in EXT_SENUELO:
            return Resultado(False, f"Doble extensión engañosa ({'.'.join(partes[-2:])})",
                             "Heurística", "malware")
        # Ejecutable con extensión de vídeo, música, imagen, documento...
        if ext in EXT_SENUELO:
            for magic, desc in MAGIC_EJECUTABLES.items():
                if cabecera.startswith(magic) and ext not in (".zip",):
                    return Resultado(False, f"Un {desc} disfrazado de {ext}", "Heurística", "malware")
        if ext in {".scr", ".pif", ".vbs", ".vbe", ".hta", ".wsf", ".wsh", ".jse", ".lnk", ".cpl", ".reg"}:
            return Resultado(False, f"Archivo ejecutable peligroso ({ext})", "Heurística", "sospechoso")
        if ext in {".exe", ".bat", ".cmd", ".msi", ".ps1", ".js", ".jar", ".dll", ".apk"}:
            return Resultado(False, f"Programa ejecutable dentro de la descarga ({ext})",
                             "Heurística", "sospechoso")
        return None

    # ------------------------------------------------------------------ escaneo
    def escanear(self, ruta: str | os.PathLike) -> Resultado:
        path = Path(ruta)
        try:
            if not path.is_file():
                return Resultado(True)
            tam = path.stat().st_size
            with open(path, "rb") as f:
                cabecera = f.read(4096)
                # EICAR: puede estar al inicio de un archivo pequeño
                if tam <= 4096 and EICAR in cabecera:
                    return Resultado(False, "EICAR-Test-File (archivo de prueba de antivirus)",
                                     "Firmas Torrentwolf", "malware")
            if tam <= MAX_BYTES_FIRMA:
                h = _sha256(path)
                if h in self.firmas:
                    return Resultado(False, self.firmas[h], "Firmas Torrentwolf", "malware")
            d = self._escanear_defender(path)
            if d is not None and d.limpio is False:
                return d
            her = self._heuristica(path, cabecera)
            if her is not None and (her.nivel == "malware" or self.marcar_ejecutables):
                return her
            return Resultado(True)
        except (PermissionError, FileNotFoundError, OSError):
            return Resultado(True)

    def info_motor(self) -> str:
        partes = [f"Firmas locales: {len(self.firmas) + 1}", "Heurística: activa"]
        if self.defender:
            partes.append("Microsoft Defender: " + ("activo" if self.usar_defender else "desactivado"))
        elif os.name == "nt":
            partes.append("Microsoft Defender: no encontrado")
        return " · ".join(partes)


def crear_archivo_eicar(destino: str | os.PathLike) -> Path:
    """Crea el archivo de prueba EICAR (para comprobar que la alerta funciona)."""
    p = Path(destino)
    p.write_bytes(EICAR)
    return p


if __name__ == "__main__":
    av = Antivirus(Path(__file__).resolve().parent.parent / "datos")
    for arg in sys.argv[1:]:
        r = av.escanear(arg)
        print(arg, "->", "LIMPIO" if r.limpio else f"{r.nivel.upper()}: {r.amenaza} [{r.motor}]")
