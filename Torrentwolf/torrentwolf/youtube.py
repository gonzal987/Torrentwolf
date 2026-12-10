"""Descargas de YouTube en MP4 (vídeo) o MP3 (audio) con yt-dlp.

* Sin instalar nada aparte: yt-dlp y ffmpeg (paquete `imageio-ffmpeg`) llegan con `pip install -r requirements.txt`.
  Si el equipo no tiene un motor de JavaScript (YouTube lo exige para algunos vídeos), en Windows/Linux/macOS se
  baja solo el oficial y portátil (Deno) a la carpeta de datos, igual que aMule.
* Cada archivo pasa por el antivirus al terminar, con la misma alerta de 3 opciones que el resto.
* Solo se aceptan enlaces de YouTube; las listas de reproducción se rechazan con un aviso claro.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

HOSTS_YOUTUBE = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be",
                 "www.youtube-nocookie.com", "youtube-nocookie.com"}
HOSTS_PRUEBA = {"127.0.0.1", "localhost"}              # solo con TORRENTWOLF_PRUEBAS=1 (tests con servidor local)

FORMATOS = ("MP4", "MP3")
CALIDADES = {"MP4": {"Mejor": 0, "1080p": 1080, "720p": 720, "480p": 480, "360p": 360},
             "MP3": {"320 kbps": "320", "192 kbps": "192", "128 kbps": "128"}}
CALIDAD_POR_DEFECTO = {"MP4": "Mejor", "MP3": "192 kbps"}

_RE_URL = re.compile(r"https?://[^\s<>\"']+", re.I)
_RE_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_UA = {"User-Agent": "Torrentwolf/1.0"}
_DENO_ZIP = {("windows", "x86_64"): "deno-x86_64-pc-windows-msvc.zip",
             ("windows", "arm64"): "deno-aarch64-pc-windows-msvc.zip",
             ("linux", "x86_64"): "deno-x86_64-unknown-linux-gnu.zip",
             ("linux", "arm64"): "deno-aarch64-unknown-linux-gnu.zip",
             ("darwin", "x86_64"): "deno-x86_64-apple-darwin.zip",
             ("darwin", "arm64"): "deno-aarch64-apple-darwin.zip"}


# ------------------------------------------------------------------ enlaces
def _permitidos() -> set[str]:
    return HOSTS_YOUTUBE | (HOSTS_PRUEBA if os.environ.get("TORRENTWOLF_PRUEBAS") else set())


def es_url_youtube(url: str) -> bool:
    try:
        p = urllib.parse.urlparse(url.strip())
    except ValueError:
        return False
    return p.scheme in ("http", "https") and (p.hostname or "").lower() in _permitidos()


def es_youtube_real(url: str) -> bool:
    """Como `es_url_youtube`, pero sin la excepción de pruebas (para el vigilante del portapapeles)."""
    try:
        return (urllib.parse.urlparse(url.strip()).hostname or "").lower() in HOSTS_YOUTUBE
    except ValueError:
        return False


def extraer_urls(texto: str) -> list[str]:
    """Enlaces de YouTube que haya en un texto, sin repetir y en orden."""
    vistos: list[str] = []
    for m in _RE_URL.findall(texto or ""):
        u = m.rstrip(".,;:!?)'\"")
        if es_url_youtube(u) and u not in vistos:
            vistos.append(u)
    return vistos


def es_lista(url: str) -> bool:
    """True si es una lista de reproducción pura (sin un vídeo concreto)."""
    p = urllib.parse.urlparse(url)
    q = urllib.parse.parse_qs(p.query)
    return p.path.rstrip("/") == "/playlist" and "v" not in q


def id_video(url: str, formato: str, calidad: str) -> str:
    return "y" + hashlib.sha1(f"{url}|{formato}|{calidad}".encode()).hexdigest()[:12]


def selector_formato(formato: str, calidad: str) -> str:
    if formato == "MP3":
        return "bestaudio/best"
    h = CALIDADES["MP4"].get(calidad, 0)
    if not h:
        return "bv*[ext=mp4]+ba[ext=m4a]/bv*+ba/b"
    return (f"bv*[height<={h}][ext=mp4]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]/b")


# ----------------------------------------------------------- herramientas
def buscar_ffmpeg() -> str | None:
    """ffmpeg del sistema o, si no hay, el que trae el paquete imageio-ffmpeg."""
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _clave_plataforma() -> tuple[str, str] | None:
    so = {"windows": "windows", "linux": "linux", "darwin": "darwin"}.get(platform.system().lower())
    m = platform.machine().lower()
    arq = "arm64" if m in ("arm64", "aarch64") else ("x86_64" if m in ("amd64", "x86_64", "x64") else None)
    return (so, arq) if so and arq else None


def url_deno() -> str | None:
    nombre = _DENO_ZIP.get(_clave_plataforma())
    return f"https://github.com/denoland/deno/releases/latest/download/{nombre}" if nombre else None


def buscar_deno(carpeta: Path) -> str | None:
    for n in ("deno.exe", "deno"):
        p = carpeta / n
        if p.is_file():
            return str(p)
    return None


def instalar_deno(destino: Path, url: str | None = None) -> str:
    """Baja el Deno portátil oficial (≈40 MB) y lo descomprime en `destino`. Devuelve la ruta del ejecutable."""
    url = url or url_deno()
    if not url:
        raise RuntimeError("No hay un motor de JavaScript para este sistema.")
    destino.mkdir(parents=True, exist_ok=True)
    tmp = destino / "deno.zip.tmp"
    try:
        try:
            req = urllib.request.Request(url, headers=_UA)
            with urllib.request.urlopen(req, timeout=40) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f, 256 * 1024)
        except OSError as e:
            raise RuntimeError(f"No se pudo descargar el motor de JavaScript ({e}).") from e
        raiz = destino.resolve()
        with zipfile.ZipFile(tmp) as z:
            for m in z.infolist():
                obj = (destino / m.filename).resolve()
                if raiz != obj and raiz not in obj.parents:
                    raise ValueError("El zip contiene rutas no permitidas.")
            z.extractall(destino)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    exe = buscar_deno(destino)
    if not exe:
        raise FileNotFoundError("El zip no contiene deno.")
    if os.name != "nt":
        os.chmod(exe, 0o755)
    return exe


def motores_js(carpeta_herramientas: Path) -> dict:
    """Motores JS que encuentra (portátil, Deno, Bun, Node) en el formato de `js_runtimes` de yt-dlp."""
    res: dict[str, dict] = {}
    portatil = buscar_deno(carpeta_herramientas)
    if portatil:
        res["deno"] = {"path": portatil}
    for nombre in ("deno", "bun", "node"):
        if nombre not in res:
            p = shutil.which(nombre)
            if p:
                res[nombre] = {"path": p}
    return res


def version_motor() -> str:
    try:
        from yt_dlp.version import __version__
        return __version__
    except Exception:
        return ""


# ------------------------------------------------------------------ errores
def explicar(msg: str) -> tuple[str, bool]:
    """Traduce un error de yt-dlp a un texto claro. Devuelve (texto, ¿sugerir actualizar el motor?)."""
    limpio = _RE_ANSI.sub("", msg or "").strip()
    limpio = re.sub(r"^ERROR:\s*", "", limpio)
    limpio = re.sub(r"^\[[^\]]+\]\s*[\w-]*:?\s*", "", limpio).strip()
    m = limpio.lower()
    tabla = (
        (("private video",), "El vídeo es privado.", False),
        (("confirm your age", "age-restricted", "age restricted"),
         "Vídeo con restricción de edad: exige iniciar sesión y no se puede descargar.", False),
        (("not a bot",), "YouTube pide comprobar que no eres un robot. Prueba más tarde o pulsa «Actualizar motor».", True),
        (("members-only", "members only", "join this channel"), "Vídeo solo para miembros del canal.", False),
        (("premieres in", "live event will begin", "will begin in"), "Todavía no ha empezado (estreno o directo).", False),
        (("is live", "live stream"), "Es una emisión en directo: espera a que termine para descargarla.", False),
        (("drm",), "Contenido protegido con DRM: no se puede descargar.", False),
        (("blocked it in your country", "not available in your country", "geo"),
         "No está disponible en tu país.", False),
        (("copyright",), "Bloqueado por derechos de autor.", False),
        (("video unavailable", "this video is not available", "has been removed", "does not exist",
          "no longer available", "account associated", "http error 404"), "El vídeo no está disponible.", False),
        (("unsupported url",), "Ese enlace no es de un vídeo de YouTube.", False),
        (("http error 403", "403: forbidden"), "YouTube rechazó la descarga (403). Pulsa «Actualizar motor» y reintenta.", True),
        (("http error 429", "too many requests"), "Demasiadas peticiones a YouTube. Espera unos minutos.", False),
        (("getaddrinfo", "timed out", "urlopen error", "connection reset", "unable to connect", "network is unreachable",
          "temporary failure", "name or service not known", "connection aborted"),
         "Sin conexión a Internet o YouTube no responde.", False),
        (("ffmpeg",), "No se pudo usar ffmpeg para convertir el archivo.", False),
        (("no space left", "disk full"), "No queda espacio en el disco.", False),
        (("permission denied",), "No se puede escribir en la carpeta de destino.", False),
    )
    for claves, texto, act in tabla:
        if any(c in m for c in claves):
            return texto, act
    corto = limpio if len(limpio) <= 160 else limpio[:157] + "…"
    return (f"No se pudo descargar: {corto}" if corto else "No se pudo descargar."), True


class _Parar(Exception):
    pass


class _Registro:
    """Logger mudo para yt-dlp (guarda el último error por si hace falta)."""
    def __init__(self):
        self.ultimo = ""

    def debug(self, m):
        pass

    def info(self, m):
        pass

    def warning(self, m):
        pass

    def error(self, m):
        self.ultimo = str(m)


class Video:
    def __init__(self, id_: str, url: str, formato: str, calidad: str, carpeta: str):
        self.id, self.url, self.formato, self.calidad, self.carpeta = id_, url, formato, calidad, carpeta
        self.nombre = ""
        self.ruta = ""
        self.tam = -1
        self.hecho = 0
        self.estado = "cola"   # cola analizando descargando convirtiendo pausada completa error amenaza cuarentena detenida
        self.msg = ""
        self.sugerir_actualizar = False
        self.permitido = False
        self.velocidad = 0.0
        self.eta = -1
        self._t = time.time()
        self._b = 0
        self.parar = threading.Event()
        self.hilo: threading.Thread | None = None


class GestorYoutube:
    def __init__(self, motor):
        self.motor = motor
        self.videos: dict[str, Video] = {}
        self._lock = threading.RLock()
        self._archivo = motor.carpeta_datos / "youtube.json"
        self._ultimo_guardado = 0.0
        self.carpeta_deno = motor.carpeta_datos / "herramientas" / "deno"
        self.estado_js = ""            # "", "instalando", "listo", "fallo: …"
        self.estado_actualizacion = ""  # "", "actualizando", "reiniciar", "fallo: …"
        self._hilo_js: threading.Thread | None = None
        self._cargar()

    # ------------------------------------------------------------- ajustes
    @property
    def simultaneas(self) -> int:
        return max(1, int(self.motor.config.get("youtube_simultaneas", 2)))

    def carpeta(self) -> str:
        c = self.motor.config.get("youtube_carpeta") or str(Path(self.motor.config["carpeta_descargas"]) / "YouTube")
        Path(c).mkdir(parents=True, exist_ok=True)
        return c

    def cambiar_carpeta(self, ruta: str) -> None:
        self.motor.config["youtube_carpeta"] = ruta
        self.motor.guardar_config()

    def disponible(self) -> bool:
        try:
            import yt_dlp  # noqa: F401
            return True
        except Exception:
            return False

    def info_motor(self) -> dict:
        js = motores_js(self.carpeta_deno)
        return {"yt_dlp": version_motor(), "ffmpeg": bool(buscar_ffmpeg()), "js": sorted(js),
                "js_estado": self.estado_js, "actualizacion": self.estado_actualizacion}

    # --------------------------------------------------------------- motor JS
    def preparar_js(self) -> None:
        """Si no hay ningún motor JS, baja el portátil en segundo plano (solo una vez)."""
        if motores_js(self.carpeta_deno) or self.estado_js == "instalando":
            return
        if self.estado_js.startswith("fallo") and time.time() - getattr(self, "_t_fallo", 0) < 300:
            return
        if os.environ.get("TORRENTWOLF_PRUEBAS") and not os.environ.get("TORRENTWOLF_PRUEBAS_DENO"):
            return
        self.estado_js = "instalando"

        def tarea():
            try:
                instalar_deno(self.carpeta_deno)
                self.estado_js = "listo"
            except Exception as e:
                self._t_fallo = time.time()
                self.estado_js = f"fallo: {e}"

        self._hilo_js = threading.Thread(target=tarea, daemon=True, name="youtube-js")
        self._hilo_js.start()

    def _js_runtimes(self) -> dict:
        return motores_js(self.carpeta_deno)

    # --------------------------------------------------------------- añadir
    def añadir(self, textos: list[str] | str, formato: str = "MP4", calidad: str | None = None) -> dict:
        if isinstance(textos, str):
            textos = [textos]
        formato = formato.upper()
        if formato not in FORMATOS:
            raise ValueError("Elige MP4 o MP3.")
        calidad = calidad if calidad in CALIDADES[formato] else CALIDAD_POR_DEFECTO[formato]
        urls: list[str] = []
        for t in textos:
            for u in extraer_urls(t):
                if u not in urls:
                    urls.append(u)
        if not urls:
            raise ValueError("Pega un enlace de un vídeo de YouTube (youtube.com o youtu.be).")
        añadidos, repetidos, listas = [], [], []
        for u in urls:
            if es_lista(u):
                listas.append(u)
                continue
            vid = id_video(u, formato, calidad)
            with self._lock:
                if vid in self.videos:
                    repetidos.append(u)
                    continue
                self.videos[vid] = Video(vid, u, formato, calidad, self.carpeta())
            añadidos.append(vid)
        if not añadidos and listas:
            raise ValueError("Las listas de reproducción no están soportadas: pega el enlace de cada vídeo.")
        if not añadidos and repetidos:
            raise ValueError("Ese vídeo ya está en la lista con el mismo formato.")
        self.preparar_js()
        self._guardar()
        return {"añadidos": añadidos, "repetidos": repetidos, "listas": listas}

    # ------------------------------------------------------------- controles
    def pausar(self, tid: str) -> None:
        v = self.videos.get(tid)
        if v and v.estado in ("analizando", "descargando", "convirtiendo", "cola"):
            v.parar.set()
            if v.estado == "cola":
                v.estado = "pausada"

    def reanudar(self, tid: str) -> None:
        v = self.videos.get(tid)
        if v and v.estado in ("pausada", "error"):
            v.msg = ""
            v.estado = "cola"

    def quitar(self, tid: str, borrar_archivos: bool = False) -> None:
        with self._lock:
            v = self.videos.pop(tid, None)
        if not v:
            return
        v.parar.set()
        if v.hilo and v.hilo.is_alive():
            v.hilo.join(timeout=6)
        if borrar_archivos:
            for p in self._archivos_de(v):
                try:
                    p.unlink()
                except OSError:
                    pass
            self._limpiar_temp(v)
        self._guardar()

    def _temp(self, v: Video) -> Path:
        """Carpeta de trabajo de un vídeo: ahí quedan los trozos .part (para reanudar) y las conversiones, de modo
        que un MP3 nunca consume ni pisa un MP4 ya descargado. Al terminar, el archivo final se mueve al destino."""
        return Path(v.carpeta) / ".torrentwolf" / v.id

    def _limpiar_temp(self, v: Video) -> None:
        t = self._temp(v)
        shutil.rmtree(t, ignore_errors=True)
        for carpeta in (t.parent,):
            try:
                carpeta.rmdir()                     # solo si ya está vacía
            except OSError:
                pass

    def _mover_al_destino(self, v: Video, origen: Path) -> str:
        """Pasa el archivo terminado de la carpeta de trabajo a la de destino sin pisar nada que ya exista."""
        destino = Path(v.carpeta) / origen.name
        n = 1
        while destino.exists():
            destino = Path(v.carpeta) / f"{origen.stem} ({n}){origen.suffix}"
            n += 1
        shutil.move(str(origen), str(destino))
        return str(destino)

    def _archivos_de(self, v: Video) -> list[Path]:
        return [Path(v.ruta)] if v.ruta else []

    # ------------------------------------------------------------- descarga
    def _trabajo(self, v: Video) -> None:
        try:
            import yt_dlp
            from yt_dlp.utils import DownloadCancelled
        except Exception:
            v.estado, v.msg = "error", "Falta yt-dlp: cierra Torrentwolf y ábrelo con iniciar.bat para instalarlo."
            return
        ffmpeg = buscar_ffmpeg()
        if not ffmpeg:
            v.estado, v.msg = "error", "Falta ffmpeg: reinstala las dependencias (requirements.txt)."
            return
        v.estado, v.hecho, v.velocidad, v.eta = "analizando", 0, 0.0, -1
        t0 = time.time()           # si justo se está bajando el motor JS, se espera (YouTube lo necesita)
        while self._hilo_js and self._hilo_js.is_alive() and time.time() - t0 < 180 and not v.parar.is_set():
            time.sleep(0.3)
        if v.parar.is_set():
            v.estado = "pausada"
            return
        partes: dict[str, int] = {}
        registro = _Registro()

        def hook(d):
            if v.parar.is_set():
                raise DownloadCancelled("pausa")
            info = d.get("info_dict") or {}
            if info.get("title") and not v.nombre:
                v.nombre = str(info["title"])
            if v.tam <= 0:
                formatos = info.get("requested_formats") or [info]
                total = sum(int(x.get("filesize") or x.get("filesize_approx") or 0) for x in formatos)
                if total:
                    v.tam = total
            fn = d.get("filename") or "?"
            if d.get("status") == "downloading":
                partes[fn] = int(d.get("downloaded_bytes") or 0)
                v.velocidad = float(d.get("speed") or 0.0)
                v.eta = int(d.get("eta")) if d.get("eta") is not None else -1
                v.estado = "descargando"
            elif d.get("status") == "finished":
                partes[fn] = int(d.get("total_bytes") or d.get("downloaded_bytes") or partes.get(fn, 0))
                v.velocidad = 0.0
            v.hecho = sum(partes.values())
            if v.tam < v.hecho:
                v.tam = v.hecho

        def hook_pp(d):
            if v.parar.is_set():
                raise DownloadCancelled("pausa")
            if d.get("status") == "started":
                v.estado = "convirtiendo"
                v.velocidad = 0.0

        opts = {
            "quiet": True, "no_warnings": True, "noprogress": True, "noplaylist": True, "logger": registro,
            "outtmpl": "%(title).150B.%(ext)s", "windowsfilenames": True,
            "paths": {"home": str(self._temp(v))},
            "format": selector_formato(v.formato, v.calidad), "ffmpeg_location": ffmpeg,
            "progress_hooks": [hook], "postprocessor_hooks": [hook_pp],
            "socket_timeout": 20, "retries": 5, "fragment_retries": 5, "continuedl": True,
            "concurrent_fragment_downloads": 4, "overwrites": False,
        }
        js = self._js_runtimes()
        if js:
            opts["js_runtimes"] = js
        if v.formato == "MP3":
            opts["postprocessors"] = [
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3",
                 "preferredquality": str(CALIDADES["MP3"].get(v.calidad, "192"))},
                {"key": "FFmpegMetadata", "add_metadata": True}]
        else:
            opts["merge_output_format"] = "mp4"
        try:
            Path(v.carpeta).mkdir(parents=True, exist_ok=True)
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(v.url, download=True)
            if not info:
                raise RuntimeError(registro.ultimo or "No se obtuvo información del vídeo.")
            if info.get("_type") == "playlist":
                raise RuntimeError("Las listas de reproducción no están soportadas: pega el enlace de cada vídeo.")
            if info.get("title"):
                v.nombre = str(info["title"])
            rutas = info.get("requested_downloads") or []
            ruta = (rutas[0].get("filepath") if rutas else None) or info.get("filepath")
            if not ruta or not Path(ruta).is_file():
                ext = "mp3" if v.formato == "MP3" else "mp4"
                ruta = str(Path(ydl.prepare_filename(info)).with_suffix("." + ext))
            if not Path(ruta).is_file():
                raise RuntimeError("No se encontró el archivo descargado.")
            ruta = self._mover_al_destino(v, Path(ruta))
            v.ruta = ruta
            v.tam = v.hecho = Path(ruta).stat().st_size
            self._limpiar_temp(v)
            self._al_completar(v)
        except DownloadCancelled:
            v.estado, v.msg = "pausada", ""
        except Exception as ex:
            if v.parar.is_set() or isinstance(ex, _Parar):
                v.estado, v.msg = "pausada", ""
            else:
                texto = registro.ultimo or str(ex)
                v.msg, v.sugerir_actualizar = explicar(texto)
                if isinstance(ex, RuntimeError) and not registro.ultimo:
                    v.msg, v.sugerir_actualizar = str(ex), False
                v.estado = "error"
        finally:
            v.velocidad, v.eta = 0.0, -1
            self._guardar()

    def _al_completar(self, v: Video) -> None:
        v.estado = "analizando"
        if not self.motor.config.get("av_activo", True):
            v.estado = "completa"
            return
        res = self.motor.av.escanear(Path(v.ruta))
        if res.limpio or v.permitido:
            v.estado = "completa"
            return
        v.estado = "amenaza"
        from .engine import EventoAmenaza
        self.motor._eventos.put(EventoAmenaza(
            id="youtube:" + v.id, torrent=f"YouTube · {v.nombre or v.url}", indice=0,
            ruta_relativa=Path(v.ruta).name, ruta_completa=v.ruta, amenaza=res.amenaza, motor=res.motor,
            nivel=res.nivel))

    def accion(self, ev, que: str) -> bool:
        tid = ev.id.split(":", 1)[1]
        v = self.videos.get(tid)
        if not v:
            return False
        nombre = Path(ev.ruta_completa).name
        if que == "cuarentena":
            if self.motor._mover_a_cuarentena(ev):
                v.estado, v.msg = "cuarentena", "Archivo aislado en la cuarentena."
                self.motor.al_info(f"En cuarentena: {nombre}")
            else:
                v.estado, v.msg = "error", "No se pudo mover a cuarentena."
        elif que == "permitir":
            v.permitido = True
            v.estado = "completa"
            self.motor.al_info(f"Permitido: {nombre}")
        else:
            for _ in range(2):
                try:
                    Path(ev.ruta_completa).unlink()
                    break
                except FileNotFoundError:
                    break
                except OSError:
                    time.sleep(0.5)
            v.estado, v.msg = "detenida", f"Detenida: {ev.amenaza}"
            self.motor.al_info(f"Eliminado: {nombre}")
        self._guardar()
        return True

    # ----------------------------------------------------- actualizar yt-dlp
    def actualizar_motor(self) -> bool:
        """`pip install -U yt-dlp` en segundo plano. Tras actualizar hay que reiniciar Torrentwolf."""
        if self.estado_actualizacion == "actualizando":
            return False
        self.estado_actualizacion = "actualizando"

        def tarea():
            try:
                r = subprocess.run([sys.executable, "-m", "pip", "install", "-U", "--disable-pip-version-check",
                                    "yt-dlp[default]"], capture_output=True, text=True, timeout=300,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                if r.returncode == 0:
                    self.estado_actualizacion = "reiniciar"
                else:
                    cola = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or ["error"]
                    self.estado_actualizacion = "fallo: " + cola[0][:140]
            except Exception as e:
                self.estado_actualizacion = f"fallo: {e}"

        threading.Thread(target=tarea, daemon=True, name="youtube-update").start()
        return True

    # ----------------------------------------------------------------- poll
    _TEXTOS = {
        "cola": ("En cola", "cola"), "analizando": ("Analizando…", "meta"),
        "descargando": ("Descargando", "bajando"), "convirtiendo": ("Convirtiendo el archivo…", "meta"),
        "pausada": ("Pausada", "pausada"), "completa": ("Completada", "completa"), "error": ("Error", "error"),
        "amenaza": ("⚠ Amenaza detectada: esperando tu decisión", "alerta"),
        "cuarentena": ("En cuarentena", "detenida"), "detenida": ("Detenida por el antivirus", "detenida"),
    }

    def poll(self) -> list[dict]:
        with self._lock:
            lista = list(self.videos.values())
        activos = sum(1 for v in lista if v.estado in ("analizando", "descargando", "convirtiendo"))
        for v in lista:
            if v.estado == "cola" and activos < self.simultaneas and not (v.hilo and v.hilo.is_alive()):
                v.parar.clear()
                v.estado = "analizando"
                v.hilo = threading.Thread(target=self._trabajo, args=(v,), daemon=True, name="youtube-" + v.id)
                v.hilo.start()
                activos += 1
        ahora = time.time()
        if ahora - self._ultimo_guardado > 10:
            self._guardar()
        return [self._fila(v) for v in lista]

    def _fila(self, v: Video) -> dict:
        texto, codigo = self._TEXTOS.get(v.estado, (v.estado, "otro"))
        if v.estado in ("error", "cuarentena", "detenida", "completa") and v.msg:
            texto = (texto + " · " if v.estado == "error" else "") + v.msg
        prog = (v.hecho / v.tam) if v.tam > 0 else (1.0 if v.estado == "completa" else 0.0)
        if v.estado == "convirtiendo":
            prog = 1.0
        return {"id": v.id, "tipo": "youtube", "nombre": v.nombre or v.url, "progreso": min(1.0, prog),
                "tam": max(v.tam, 0), "bajada": v.velocidad, "subida": 0, "seeds": 0, "peers": 0, "eta": v.eta,
                "estado": texto, "codigo": codigo, "ruta": v.carpeta, "amenazas": 0, "url": v.url,
                "formato": v.formato, "calidad": v.calidad, "actualizar": v.sugerir_actualizar and v.estado == "error"}

    # ---------------------------------------------------------- persistencia
    def _guardar(self) -> None:
        self._ultimo_guardado = time.time()
        with self._lock:
            datos = [{"id": v.id, "url": v.url, "formato": v.formato, "calidad": v.calidad, "carpeta": v.carpeta,
                      "nombre": v.nombre, "ruta": v.ruta, "tam": v.tam, "hecho": v.hecho, "estado": v.estado,
                      "msg": v.msg, "permitido": v.permitido} for v in self.videos.values()]
        try:
            self._archivo.write_text(json.dumps(datos, indent=1, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def _cargar(self) -> None:
        if not self._archivo.exists():
            return
        try:
            datos = json.loads(self._archivo.read_text(encoding="utf-8"))
        except Exception:
            return
        for d in datos:
            try:
                v = Video(d["id"], d["url"], d.get("formato", "MP4"), d.get("calidad", "Mejor"),
                          d.get("carpeta") or self.carpeta())
            except KeyError:
                continue
            v.nombre, v.ruta, v.tam = d.get("nombre", ""), d.get("ruta", ""), d.get("tam", -1)
            v.hecho, v.msg, v.permitido = d.get("hecho", 0), d.get("msg", ""), d.get("permitido", False)
            est = d.get("estado", "pausada")
            v.estado = "pausada" if est in ("cola", "analizando", "descargando", "convirtiendo", "amenaza") else est
            self.videos[v.id] = v

    def cerrar(self) -> None:
        for v in list(self.videos.values()):
            if v.estado in ("analizando", "descargando", "convirtiendo", "cola"):
                v.parar.set()
        for v in list(self.videos.values()):
            if v.hilo and v.hilo.is_alive():
                v.hilo.join(timeout=4)
        self._guardar()
