"""Capturador de enlaces y gestor de descargas directas (HTTP/HTTPS) de Torrentwolf.

* Extrae enlaces de cualquier texto (portapapeles, listas pegadas...).
* Descarga cada archivo en varios trozos a la vez (8 conexiones por defecto) para ir más rápido.
* Se puede pausar y reanudar (incluso después de cerrar el programa, si el servidor admite rangos).
* Cada archivo pasa por el antivirus al terminar, con la misma alerta de 3 opciones.
* Los enlaces magnet y los .torrent se redirigen al motor de torrents.

Límite deliberado: si un enlace lleva a una PÁGINA web (típico de sitios de alojamiento con temporizador,
captcha o botón de «descargar») y no a un archivo, Torrentwolf no se salta esos pasos: avisa y te deja abrir
la página en el navegador. En cuanto consigas el enlace directo, pégalo o cópialo y se descarga aquí.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 Torrentwolf/1.0"
TROZO = 256 * 1024
_RE_ENLACE = re.compile(r"""(magnet:\?[^\s<>"']+|ed2k://\|[^\s<>"']+|https?://[^\s<>"'\[\]()]+)""", re.I)
_CARACTERES_MALOS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def extraer_enlaces(texto: str) -> list[str]:
    """Devuelve los enlaces http(s) y magnet que haya en un texto, sin repetir y en orden."""
    vistos: list[str] = []
    for m in _RE_ENLACE.findall(texto or ""):
        u = m.rstrip(".,;:!?'\"")
        if u and u not in vistos:
            vistos.append(u)
    return vistos


def id_enlace(url: str) -> str:
    return "e" + hashlib.sha1(url.encode()).hexdigest()[:12]


def nombre_seguro(nombre: str) -> str:
    n = _CARACTERES_MALOS.sub("_", nombre).strip(" .")
    return n[:180] or "descarga"


def _nombre_desde_cabeceras(cd: str, url: str) -> str:
    if cd:
        m = re.search(r"filename\*\s*=\s*[^']*''([^;]+)", cd, re.I)
        if m:
            return nombre_seguro(urllib.parse.unquote(m.group(1).strip().strip('"')))
        m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
        if m:
            return nombre_seguro(urllib.parse.unquote(m.group(1).strip()))
    base = os.path.basename(urllib.parse.urlparse(url).path)
    return nombre_seguro(urllib.parse.unquote(base)) if base else "descarga"


def _contexto_ssl():
    return ssl.create_default_context()


def _peticion(url: str, extra: dict | None = None) -> urllib.request.Request:
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Encoding": "identity"}
    if extra:
        h.update(extra)
    return urllib.request.Request(url, headers=h)


class Enlace:
    def __init__(self, id_: str, url: str, carpeta: str):
        self.id = id_
        self.url = url
        self.url_final = ""
        self.carpeta = carpeta
        self.nombre = ""
        self.tam = -1
        self.hecho = 0
        self.estado = "cola"   # cola analizando descargando pausada completa error pagina amenaza cuarentena detenida
        self.msg = ""
        self.rangos = False
        self.permitido = False
        self.segmentos: list[list[int]] = []
        self.conexiones_activas = 0
        self.velocidad = 0.0
        self._t = time.time()
        self._b = 0
        self.parar = threading.Event()
        self.hilo: threading.Thread | None = None
        self.lock = threading.Lock()
        self.torrent_enviado = False

    @property
    def ruta(self) -> Path:
        return Path(self.carpeta) / (self.nombre or "descarga")


class GestorEnlaces:
    def __init__(self, motor):
        self.motor = motor
        self.enlaces: dict[str, Enlace] = {}
        self._lock = threading.RLock()
        self._archivo = motor.carpeta_datos / "enlaces.json"
        self._ultimo_guardado = 0.0
        self._cargar()

    # ------------------------------------------------------------- ajustes
    @property
    def conexiones(self) -> int:
        return max(1, min(32, int(self.motor.config.get("enlaces_conexiones", 8))))

    @property
    def simultaneas(self) -> int:
        return max(1, int(self.motor.config.get("enlaces_simultaneas", 3)))

    def carpeta(self) -> str:
        c = self.motor.config.get("enlaces_carpeta") or str(Path(self.motor.config["carpeta_descargas"]) / "Enlaces")
        Path(c).mkdir(parents=True, exist_ok=True)
        return c

    # --------------------------------------------------------------- añadir
    def añadir(self, textos: list[str] | str) -> dict:
        """Añade enlaces. Los magnet y .torrent van al motor de torrents. Devuelve un resumen."""
        if isinstance(textos, str):
            textos = extraer_enlaces(textos)
        res = {"enlaces": 0, "magnets": 0, "ed2k": 0, "repetidos": 0, "errores": []}
        for u in textos:
            if u.lower().startswith("ed2k://"):
                try:
                    self.motor.emule.añadir(u)
                    res["ed2k"] += 1
                except Exception as ex:
                    res["errores"].append(f"ed2k: {ex}")
                continue
            if u.lower().startswith("magnet:"):
                try:
                    self.motor.añadir_magnet(u)
                    res["magnets"] += 1
                except Exception as ex:
                    res["errores"].append(f"magnet: {ex}")
                continue
            tid = id_enlace(u)
            with self._lock:
                if tid in self.enlaces:
                    res["repetidos"] += 1
                    continue
                e = Enlace(tid, u, self.carpeta())
                e.nombre = _nombre_desde_cabeceras("", u)
                self.enlaces[tid] = e
            res["enlaces"] += 1
        self._guardar()
        return res

    # -------------------------------------------------------------- control
    def pausar(self, tid: str) -> None:
        e = self.enlaces.get(tid)
        if e and e.estado in ("analizando", "descargando", "cola"):
            e.parar.set()
            if e.estado == "cola":
                e.estado = "pausada"

    def reanudar(self, tid: str) -> None:
        e = self.enlaces.get(tid)
        if e and e.estado in ("pausada", "error", "pagina"):
            if e.estado == "pagina":
                e.url_final = ""
            e.msg = ""
            e.estado = "cola"

    def quitar(self, tid: str, borrar_archivos: bool = False) -> None:
        with self._lock:
            e = self.enlaces.pop(tid, None)
        if not e:
            return
        e.parar.set()
        if e.hilo and e.hilo.is_alive():
            e.hilo.join(timeout=5)
        part = Path(str(e.ruta) + ".twpart")
        for p in (part, Path(str(part) + ".json")):
            try:
                p.unlink()
            except OSError:
                pass
        if borrar_archivos:
            try:
                e.ruta.unlink()
            except OSError:
                pass
        self._guardar()

    # ------------------------------------------------------------- descarga
    def _sondear(self, e: Enlace) -> None:
        e.estado = "analizando"
        ctx = _contexto_ssl()
        try:
            r = urllib.request.urlopen(_peticion(e.url, {"Range": "bytes=0-0"}), timeout=25, context=ctx)
        except urllib.error.HTTPError as he:
            if he.code == 416:  # archivo vacío o rango no válido
                r = urllib.request.urlopen(_peticion(e.url), timeout=25, context=ctx)
            else:
                raise
        with r:
            e.url_final = r.geturl()
            tipo = r.headers.get_content_type()
            cd = r.headers.get("Content-Disposition", "")
            if r.status == 206:
                total = (r.headers.get("Content-Range", "").split("/")[-1] or "").strip()
                e.tam = int(total) if total.isdigit() else -1
                e.rangos = e.tam > 0
            else:
                cl = r.headers.get("Content-Length", "")
                e.tam = int(cl) if cl.isdigit() else -1
                e.rangos = False
            e.nombre = _nombre_desde_cabeceras(cd, e.url_final)
            if tipo == "text/html" and "attachment" not in cd.lower():
                e.estado = "pagina"
                e.msg = "Página web, no un archivo directo: pulsa «Abrir web» y copia el enlace de descarga."
                return
            if "bittorrent" in tipo and not e.nombre.lower().endswith(".torrent"):
                e.nombre += ".torrent"

    def _ruta_libre(self, e: Enlace) -> None:
        """Evita pisar archivos existentes (solo cuando no hay una descarga a medias)."""
        base = Path(e.carpeta) / e.nombre
        if Path(str(base) + ".twpart").exists():
            return
        if not base.exists():
            return
        i = 1
        while True:
            alt = base.with_name(f"{base.stem} ({i}){base.suffix}")
            if not alt.exists() and not Path(str(alt) + ".twpart").exists():
                e.nombre = alt.name
                return
            i += 1

    def _trabajo(self, e: Enlace) -> None:
        try:
            if not e.url_final:
                self._sondear(e)
            if e.estado == "pagina":
                return
            if e.parar.is_set():
                e.estado = "pausada"
                return
            self._ruta_libre(e)
            Path(e.carpeta).mkdir(parents=True, exist_ok=True)
            part = Path(str(e.ruta) + ".twpart")
            meta = Path(str(part) + ".json")
            e.estado = "descargando"
            errores: list[str] = []
            hilos: list[threading.Thread] = []

            if e.rangos and e.tam > 0:
                segs = self._cargar_segmentos(e, part, meta)
                e.segmentos = segs
                e.hecho = sum(min(s[2], s[1] + 1) - s[0] for s in segs)
                for s in segs:
                    if s[2] <= s[1]:
                        t = threading.Thread(target=self._segmento, args=(e, part, s, errores), daemon=True)
                        hilos.append(t)
                        t.start()
                self._guardar_segmentos(e, meta)
                ultimo = time.time()
                while any(t.is_alive() for t in hilos):
                    time.sleep(0.25)
                    e.conexiones_activas = sum(1 for t in hilos if t.is_alive())
                    if time.time() - ultimo > 2:
                        self._guardar_segmentos(e, meta)
                        ultimo = time.time()
                e.conexiones_activas = 0
                completo = all(s[2] > s[1] for s in e.segmentos)
            else:
                e.segmentos = []
                e.hecho = 0
                e.conexiones_activas = 1
                completo = self._flujo_unico(e, part, errores)
                e.conexiones_activas = 0

            if e.parar.is_set() and not completo:
                e.estado = "pausada"
                self._guardar_segmentos(e, meta)
                return
            if not completo:
                e.estado = "error"
                e.msg = errores[0] if errores else "La descarga no se completó."
                self._guardar_segmentos(e, meta)
                return
            os.replace(part, e.ruta)
            try:
                meta.unlink()
            except OSError:
                pass
            e.hecho = e.tam if e.tam > 0 else e.hecho
            self._al_completar(e)
        except Exception as ex:  # nunca romper el hilo
            if e.parar.is_set():
                e.estado = "pausada"
            else:
                e.estado = "error"
                e.msg = _explicar(ex)

    def _cargar_segmentos(self, e: Enlace, part: Path, meta: Path) -> list[list[int]]:
        if part.exists() and meta.exists():
            try:
                d = json.loads(meta.read_text(encoding="utf-8"))
                if d.get("tam") == e.tam and d.get("url") == e.url and part.stat().st_size == e.tam:
                    return [list(map(int, s)) for s in d["segmentos"]]
            except Exception:
                pass
        with open(part, "wb") as f:
            f.truncate(e.tam)
        n = max(1, min(self.conexiones, e.tam // (512 * 1024) or 1))
        paso = e.tam // n
        segs = []
        for i in range(n):
            ini = i * paso
            fin = e.tam - 1 if i == n - 1 else (i + 1) * paso - 1
            segs.append([ini, fin, ini])
        return segs

    def _guardar_segmentos(self, e: Enlace, meta: Path) -> None:
        if e.segmentos:
            try:
                meta.write_text(json.dumps({"url": e.url, "tam": e.tam, "segmentos": e.segmentos}), encoding="utf-8")
            except OSError:
                pass

    def _segmento(self, e: Enlace, part: Path, seg: list[int], errores: list[str]) -> None:
        intentos = 0
        ctx = _contexto_ssl()
        while not e.parar.is_set() and seg[2] <= seg[1]:
            try:
                req = _peticion(e.url_final, {"Range": f"bytes={seg[2]}-{seg[1]}"})
                with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
                    if r.status != 206:
                        raise OSError("El servidor ha dejado de aceptar descargas por trozos.")
                    with open(part, "r+b") as f:
                        f.seek(seg[2])
                        while not e.parar.is_set():
                            datos = r.read(TROZO)
                            if not datos:
                                break
                            restante = seg[1] - seg[2] + 1
                            if len(datos) > restante:
                                datos = datos[:restante]
                            f.write(datos)
                            seg[2] += len(datos)
                            with e.lock:
                                e.hecho += len(datos)
                            if seg[2] > seg[1]:
                                break
                if seg[2] <= seg[1] and not e.parar.is_set():
                    intentos += 1  # la conexión se cerró antes de tiempo: reintentar desde donde iba
                    if intentos > 6:
                        errores.append("La conexión se cortó una y otra vez.")
                        return
                    time.sleep(min(2 ** intentos, 8))
                else:
                    intentos = 0
            except Exception as ex:
                if e.parar.is_set():
                    return
                intentos += 1
                if intentos > 6:
                    errores.append(_explicar(ex))
                    return
                time.sleep(min(2 ** intentos, 8))

    def _flujo_unico(self, e: Enlace, part: Path, errores: list[str]) -> bool:
        try:
            with urllib.request.urlopen(_peticion(e.url_final), timeout=30, context=_contexto_ssl()) as r, \
                    open(part, "wb") as f:
                while not e.parar.is_set():
                    datos = r.read(TROZO)
                    if not datos:
                        return True
                    f.write(datos)
                    with e.lock:
                        e.hecho += len(datos)
            return False
        except Exception as ex:
            if not e.parar.is_set():
                errores.append(_explicar(ex))
            return False

    # ------------------------------------------------------------ antivirus
    def _al_completar(self, e: Enlace) -> None:
        if e.nombre.lower().endswith(".torrent"):
            try:
                self.motor.añadir_torrent(str(e.ruta))
                e.torrent_enviado = True
                e.estado = "completa"
                e.msg = "Archivo .torrent añadido a la lista de descargas."
                return
            except Exception as ex:
                e.msg = f"No se pudo abrir el .torrent: {ex}"
        e.estado = "analizando"
        if not self.motor.config.get("av_activo", True):
            e.estado = "completa"
            return
        res = self.motor.av.escanear(e.ruta)
        if res.limpio or e.permitido:
            e.estado = "completa"
            return
        e.estado = "amenaza"
        from .engine import EventoAmenaza
        host = urllib.parse.urlparse(e.url).netloc or e.url
        self.motor._eventos.put(EventoAmenaza(
            id="enlace:" + e.id, torrent=f"Enlace directo · {host}", indice=0, ruta_relativa=e.nombre,
            ruta_completa=str(e.ruta), amenaza=res.amenaza, motor=res.motor, nivel=res.nivel))

    def accion(self, ev, que: str) -> bool:
        tid = ev.id.split(":", 1)[1]
        e = self.enlaces.get(tid)
        if not e:
            return False
        if que == "cuarentena":
            if self.motor._mover_a_cuarentena(ev):
                e.estado = "cuarentena"
                e.msg = "Archivo aislado en la cuarentena."
                self.motor.al_info(f"En cuarentena: {e.nombre}")
            else:
                e.estado = "error"
                e.msg = "No se pudo mover a cuarentena."
        elif que == "permitir":
            e.permitido = True
            e.estado = "completa"
            self.motor.al_info(f"Permitido: {e.nombre}")
        else:
            try:
                Path(ev.ruta_completa).unlink()
            except FileNotFoundError:
                pass
            except OSError:
                time.sleep(0.5)
                try:
                    Path(ev.ruta_completa).unlink()
                except OSError:
                    pass
            e.estado = "detenida"
            e.msg = f"Detenida: {ev.amenaza}"
            self.motor.al_info(f"Eliminado: {e.nombre}")
        self._guardar()
        return True

    # ----------------------------------------------------------------- poll
    def poll(self) -> list[dict]:
        ahora = time.time()
        with self._lock:
            lista = list(self.enlaces.values())
        activos = sum(1 for e in lista if e.estado in ("analizando", "descargando"))
        for e in lista:
            if e.estado == "cola" and activos < self.simultaneas and not (e.hilo and e.hilo.is_alive()):
                e.parar.clear()
                e.hilo = threading.Thread(target=self._trabajo, args=(e,), daemon=True, name="enlace-" + e.id)
                e.estado = "analizando"
                e.hilo.start()
                activos += 1
        filas = []
        for e in lista:
            dt = ahora - e._t
            if dt >= 0.9:
                inst = max(0, e.hecho - e._b) / dt
                e.velocidad = inst if e.velocidad == 0 else 0.6 * e.velocidad + 0.4 * inst
                e._t, e._b = ahora, e.hecho
            if e.estado != "descargando":
                e.velocidad = 0.0
            filas.append(self._fila(e))
        if ahora - self._ultimo_guardado > 10:
            self._guardar()
        return filas

    _TEXTOS = {
        "cola": ("En cola", "cola"), "analizando": ("Analizando el enlace…", "meta"),
        "descargando": ("Descargando", "bajando"), "pausada": ("Pausada", "pausada"),
        "completa": ("Completada", "completa"), "error": ("Error", "error"),
        "pagina": ("Es una página web, no un archivo directo", "pagina"),
        "amenaza": ("⚠ Amenaza detectada: esperando tu decisión", "alerta"),
        "cuarentena": ("En cuarentena", "detenida"), "detenida": ("Detenida por el antivirus", "detenida"),
    }

    def _fila(self, e: Enlace) -> dict:
        texto, codigo = self._TEXTOS.get(e.estado, (e.estado, "otro"))
        if e.estado == "pagina":
            texto = e.msg
        elif e.estado in ("error", "cuarentena", "detenida") and e.msg:
            texto = (texto + " · " if e.estado == "error" else "") + e.msg
        elif e.estado == "completa" and e.msg:
            texto = e.msg
        tam = max(e.tam, 0)
        prog = (e.hecho / e.tam) if e.tam > 0 else (1.0 if e.estado == "completa" else 0.0)
        eta = int((e.tam - e.hecho) / e.velocidad) if e.velocidad > 1024 and e.tam > 0 else -1
        return {"id": e.id, "tipo": "enlace", "nombre": e.nombre or e.url, "progreso": min(1.0, prog), "tam": tam,
                "bajada": e.velocidad, "subida": 0, "seeds": 0, "peers": e.conexiones_activas, "eta": eta,
                "estado": texto, "codigo": codigo, "ruta": e.carpeta, "amenazas": 0, "url": e.url}

    # ---------------------------------------------------------- persistencia
    def _guardar(self) -> None:
        self._ultimo_guardado = time.time()
        datos = []
        with self._lock:
            for e in self.enlaces.values():
                datos.append({"id": e.id, "url": e.url, "url_final": e.url_final, "carpeta": e.carpeta,
                              "nombre": e.nombre, "tam": e.tam, "hecho": e.hecho, "estado": e.estado,
                              "msg": e.msg, "rangos": e.rangos, "permitido": e.permitido})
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
            e = Enlace(d["id"], d["url"], d.get("carpeta") or self.carpeta())
            e.url_final = d.get("url_final", "")
            e.nombre, e.tam, e.hecho = d.get("nombre", ""), d.get("tam", -1), d.get("hecho", 0)
            e.msg, e.rangos, e.permitido = d.get("msg", ""), d.get("rangos", False), d.get("permitido", False)
            est = d.get("estado", "pausada")
            e.estado = "pausada" if est in ("cola", "analizando", "descargando") else est
            if e.estado == "amenaza":  # la alerta se perdió al cerrar: volver a analizar al reanudar
                e.estado = "pausada"
            self.enlaces[e.id] = e

    def cerrar(self) -> None:
        for e in list(self.enlaces.values()):
            if e.estado in ("analizando", "descargando", "cola"):
                e.parar.set()
        for e in list(self.enlaces.values()):
            if e.hilo and e.hilo.is_alive():
                e.hilo.join(timeout=4)
        self._guardar()


def _explicar(ex: Exception) -> str:
    if isinstance(ex, urllib.error.HTTPError):
        base = {403: "El servidor ha rechazado el acceso (403): puede requerir iniciar sesión o venir desde su web.",
                404: "El archivo ya no existe en esa dirección (404).",
                410: "El archivo ha sido eliminado (410).",
                429: "Demasiadas peticiones (429): espera un poco y reanuda."}.get(ex.code)
        return base or f"El servidor respondió con el error {ex.code}."
    if isinstance(ex, urllib.error.URLError):
        return f"No se pudo conectar: {ex.reason}"
    if isinstance(ex, ssl.SSLError):
        return f"Error de seguridad SSL: {ex}"
    if isinstance(ex, TimeoutError):
        return "El servidor tardó demasiado en responder."
    return str(ex) or ex.__class__.__name__
