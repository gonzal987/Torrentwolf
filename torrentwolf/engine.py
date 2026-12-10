"""Motor de torrents de Torrentwolf (libtorrent) con antivirus integrado.

* Configurado para la máxima velocidad posible (sin límites, muchas conexiones,
  DHT/PEX/LSD/uTP/UPnP activos y trackers públicos extra para encontrar más peers).
* Cada archivo se escanea en cuanto termina de descargarse. Si se detecta una amenaza
  el torrent se PAUSA y se genera un evento para que la interfaz pregunte al usuario:
      - cuarentena
      - permitir
      - eliminar archivo y detener la descarga
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import libtorrent as lt

from .antivirus import Antivirus, Resultado, _sha256
from .peliculas import Catalogo
from .emule import GestorEmule
from .enlaces import GestorEnlaces
from .youtube import GestorYoutube

TRACKERS_EXTRA = [
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.tracker.cl:1337/announce",
    "udp://tracker.openbittorrent.com:6969/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.dler.org:6969/announce",
    "udp://tracker.tiny-vps.com:6969/announce",
    "udp://opentracker.io:6969/announce",
    "udp://explodie.org:6969/announce",
]

CONFIG_POR_DEFECTO = {
    "carpeta_descargas": "",
    "limite_bajada_kib": 0,   # 0 = sin límite
    "limite_subida_kib": 0,   # 0 = sin límite
    "puerto": 6881,
    "trackers_extra": True,
    "usar_defender": True,
    "idioma": "auto",            # auto = el del sistema | es | en | …
    "tema": "oscuro",            # oscuro | claro
    "max_conexiones": 1500,
    "max_descargas": 0,          # descargas simultáneas, 0 = sin límite
    "dht": True,
    "lsd": True,
    "upnp": True,
    "detener_al_completar": False,
    "av_activo": True,
    "av_ejecutables": True,      # marcar .exe/.bat/... como sospechosos
    "capturar_portapapeles": True,
    "enlaces_conexiones": 8,     # trozos simultáneos por archivo
    "enlaces_simultaneas": 3,    # archivos a la vez
    "enlaces_carpeta": "",
    "youtube_carpeta": "",
    "youtube_simultaneas": 2,
    "youtube_formato": "MP4",
    "youtube_calidad": "Mejor",
    # --- eMule (redes eD2K y Kad, mediante aMule)
    "emule_activo": True,       # arranca solo con el programa (aMule portátil, sin instalar)
    "emule_ruta": "",            # ruta de amuled(.exe); vacío = buscarlo solo
    "emule_host": "127.0.0.1",
    "emule_puerto_ec": 4712,     # puerto de control de aMule
    "emule_password": "",        # se genera sola
    "emule_puerto_tcp": 4662,
    "emule_puerto_udp": 4672,
    "emule_carpeta": "",
    "emule_ed2k": True,
    "emule_kad": True,
    "emule_bajada_kib": 0,       # 0 = sin límite
    "emule_subida_kib": 0,
    # --- películas (índice)
    "tmdb_clave": "",
    "omdb_clave": "",
    "peliculas_idioma": "es-ES",
    "peliculas_region": "ES",
}


@dataclass
class Descarga:
    id: str
    handle: "lt.torrent_handle | None"
    nombre: str = ""
    save_path: str = ""
    archivos: list = field(default_factory=list)       # [(ruta_relativa, tamaño)]
    escaneados: set = field(default_factory=set)       # índices de archivo ya analizados
    en_cola: set = field(default_factory=set)          # índices pendientes de analizar
    permitidos: set = field(default_factory=set)       # índices que el usuario permitió
    alerta_pendiente: set = field(default_factory=set)  # índices con alerta sin resolver
    pausada_usuario: bool = False
    detenida: bool = False
    motivo: str = ""
    amenazas: int = 0
    trackers_limpios: bool = False
    extras_añadidos: bool = False


@dataclass
class EventoAmenaza:
    id: str
    torrent: str
    indice: int
    ruta_relativa: str
    ruta_completa: str
    amenaza: str
    motor: str
    nivel: str


def carpeta_base() -> Path:
    return Path(__file__).resolve().parent.parent


class Motor:
    def __init__(self, carpeta_datos: Path | None = None, ajustes_sesion: dict | None = None,
                 al_info: Callable[[str], None] | None = None):
        base = carpeta_base()
        self.carpeta_datos = Path(carpeta_datos or base / "datos")
        self.carpeta_datos.mkdir(parents=True, exist_ok=True)
        self.carpeta_resume = self.carpeta_datos / "resume"
        self.carpeta_resume.mkdir(exist_ok=True)
        self.carpeta_cuarentena = self.carpeta_datos / "cuarentena"
        self.carpeta_cuarentena.mkdir(exist_ok=True)
        self.al_info = al_info or (lambda m: None)
        self._lock = threading.RLock()

        self.config = dict(CONFIG_POR_DEFECTO)
        self._archivo_config = self.carpeta_datos / "config.json"
        if self._archivo_config.exists():
            try:
                self.config.update(json.loads(self._archivo_config.read_text(encoding="utf-8")))
            except Exception:
                pass
        if not self.config["carpeta_descargas"]:
            self.config["carpeta_descargas"] = str(base / "Descargas")
        Path(self.config["carpeta_descargas"]).mkdir(parents=True, exist_ok=True)

        self.av = Antivirus(self.carpeta_datos)
        self.av.usar_defender = bool(self.config["usar_defender"])
        self.av.marcar_ejecutables = bool(self.config["av_ejecutables"])

        self.ajustes_sesion = ajustes_sesion or {}
        self.ses = self._crear_sesion()
        self.descargas: dict[str, Descarga] = {}
        self._eventos: "queue.Queue[EventoAmenaza]" = queue.Queue()
        self._cola_scan: "queue.Queue[tuple[str,int]|None]" = queue.Queue()
        self._resume_buffers: dict[str, bytes] = {}
        self._ultimo_guardado = time.time()
        self._cerrando = False

        self._hilo_scan = threading.Thread(target=self._bucle_scan, daemon=True, name="antivirus")
        self._hilo_scan.start()

        self._cargar_estado()
        self.enlaces = GestorEnlaces(self)
        self.youtube = GestorYoutube(self)
        if os.environ.get("TORRENTWOLF_PRUEBAS"):      # las pruebas automáticas no arrancan aMule solas
            self.config["emule_activo"] = False
        self.catalogo = Catalogo(self.config, self.carpeta_datos / "cache_peliculas")
        self.emule = GestorEmule(self)

    # ------------------------------------------------------------------ sesión
    def _crear_sesion(self) -> "lt.session":
        puerto = int(self.config["puerto"])
        ajustes = {
            "user_agent": "Torrentwolf/1.0 libtorrent/" + lt.__version__,
            "listen_interfaces": f"0.0.0.0:{puerto},[::]:{puerto}",
            "alert_mask": lt.alert.category_t.status_notification | lt.alert.category_t.error_notification,
            # --- velocidad máxima ---
            "download_rate_limit": int(self.config["limite_bajada_kib"]) * 1024,
            "upload_rate_limit": int(self.config["limite_subida_kib"]) * 1024,
            "connections_limit": int(self.config["max_conexiones"]),
            "active_downloads": int(self.config["max_descargas"]) or -1,
            "active_seeds": -1,
            "active_limit": -1,
            "active_checking": 4,
            "max_out_request_queue": 1500,
            "max_allowed_in_request_queue": 2000,
            "whole_pieces_threshold": 20,
            "unchoke_slots_limit": 64,
            "send_buffer_watermark": 1024 * 1024,
            "send_buffer_low_watermark": 128 * 1024,
            "send_buffer_watermark_factor": 100,
            "request_timeout": 20,
            "peer_connect_timeout": 10,
            "connection_speed": 100,
            "max_queued_disk_bytes": 8 * 1024 * 1024,
            "aio_threads": 8,
            "mixed_mode_algorithm": 0,
            "allow_multiple_connections_per_ip": False,
            "close_redundant_connections": True,
            # --- descubrimiento de peers ---
            "enable_dht": bool(self.config["dht"]),
            "enable_lsd": bool(self.config["lsd"]),
            "enable_upnp": bool(self.config["upnp"]),
            "enable_natpmp": bool(self.config["upnp"]),
            "enable_incoming_utp": True,
            "enable_outgoing_utp": True,
            "enable_incoming_tcp": True,
            "enable_outgoing_tcp": True,
            "dht_bootstrap_nodes": "router.bittorrent.com:6881,router.utorrent.com:6881,"
                                   "dht.transmissionbt.com:6881,dht.libtorrent.org:25401",
        }
        ajustes.update(self.ajustes_sesion)
        return lt.session(ajustes)

    def aplicar_limites(self, bajada_kib: int, subida_kib: int) -> None:
        self.config["limite_bajada_kib"] = int(bajada_kib)
        self.config["limite_subida_kib"] = int(subida_kib)
        self.ses.apply_settings({
            "download_rate_limit": int(bajada_kib) * 1024,
            "upload_rate_limit": int(subida_kib) * 1024,
        })
        self.guardar_config()

    def aplicar_red(self) -> None:
        """Aplica en caliente los ajustes de conexión guardados en self.config."""
        puerto = int(self.config["puerto"])
        self.ses.apply_settings({
            "listen_interfaces": f"0.0.0.0:{puerto},[::]:{puerto}",
            "connections_limit": int(self.config["max_conexiones"]),
            "active_downloads": int(self.config["max_descargas"]) or -1,
            "enable_dht": bool(self.config["dht"]),
            "enable_lsd": bool(self.config["lsd"]),
            "enable_upnp": bool(self.config["upnp"]),
            "enable_natpmp": bool(self.config["upnp"]),
        })
        self.guardar_config()

    def set_antivirus(self, activo=None, defender=None, ejecutables=None) -> None:
        if activo is not None:
            self.config["av_activo"] = bool(activo)
        if defender is not None:
            self.config["usar_defender"] = bool(defender)
            self.av.usar_defender = bool(defender)
        if ejecutables is not None:
            self.config["av_ejecutables"] = bool(ejecutables)
            self.av.marcar_ejecutables = bool(ejecutables)
        self.guardar_config()

    def guardar_config(self) -> None:
        self._archivo_config.write_text(json.dumps(self.config, indent=2, ensure_ascii=False), encoding="utf-8")

    def set_defender(self, activo: bool) -> None:
        self.config["usar_defender"] = bool(activo)
        self.av.usar_defender = bool(activo)
        self.guardar_config()

    # ------------------------------------------------------------------ añadir
    def añadir_magnet(self, enlace: str, carpeta: str | None = None) -> str:
        enlace = enlace.strip()
        if not enlace.lower().startswith("magnet:"):
            raise ValueError("Eso no parece un enlace magnet (debe empezar por 'magnet:').")
        params = lt.parse_magnet_uri(enlace)
        return self._añadir(params, carpeta, es_magnet=True)

    def añadir_torrent(self, ruta: str, carpeta: str | None = None) -> str:
        params = lt.add_torrent_params()
        params.ti = lt.torrent_info(str(ruta))
        return self._añadir(params, carpeta, es_magnet=False)

    def _añadir(self, params, carpeta, es_magnet: bool) -> str:
        params.save_path = str(carpeta or self.config["carpeta_descargas"])
        Path(params.save_path).mkdir(parents=True, exist_ok=True)
        privado = (not es_magnet) and params.ti is not None and params.ti.priv()
        extras = bool(self.config["trackers_extra"]) and not privado
        if extras:
            conocidos = set(params.trackers)
            params.trackers = list(params.trackers) + [t for t in TRACKERS_EXTRA if t not in conocidos]
        h = self.ses.add_torrent(params)
        tid = str(h.info_hash())
        with self._lock:
            if tid in self.descargas and self.descargas[tid].handle is not None:
                return tid
            d = Descarga(id=tid, handle=h, nombre=h.status().name or tid[:12],
                         save_path=params.save_path, extras_añadidos=extras)
            self.descargas[tid] = d
        self._guardar_estado()
        return tid

    # ---------------------------------------------------------------- control
    def pausar(self, tid: str) -> None:
        d = self.descargas.get(tid)
        if d and d.handle:
            d.pausada_usuario = True
            d.handle.unset_flags(lt.torrent_flags.auto_managed)
            d.handle.pause()

    def reanudar(self, tid: str) -> None:
        d = self.descargas.get(tid)
        if d and d.handle and not d.alerta_pendiente:
            d.pausada_usuario = False
            d.handle.set_flags(lt.torrent_flags.auto_managed)
            d.handle.resume()

    def quitar(self, tid: str, borrar_archivos: bool = False) -> None:
        with self._lock:
            d = self.descargas.pop(tid, None)
        if not d:
            return
        if d.handle:
            try:
                self.ses.remove_torrent(d.handle, lt.session.delete_files if borrar_archivos else 0)
            except Exception:
                pass
        rf = self.carpeta_resume / f"{tid}.resume"
        if rf.exists():
            rf.unlink()
        self._guardar_estado()

    # -------------------------------------------------------------- antivirus
    def _bucle_scan(self) -> None:
        while True:
            item = self._cola_scan.get()
            if item is None:
                return
            tid, idx = item
            d = self.descargas.get(tid)
            if not d or not d.handle or d.detenida:
                continue
            if not self.config.get("av_activo", True):
                d.en_cola.discard(idx)
                d.escaneados.add(idx)
                continue
            try:
                time.sleep(0.8)  # dejar que libtorrent termine de escribir
                try:
                    d.handle.flush_cache()
                except Exception:
                    pass
                rel = d.archivos[idx][0]
                ruta = Path(d.save_path) / rel
                res: Resultado = self.av.escanear(ruta)
            except Exception as e:  # nunca romper el hilo del antivirus
                self.al_info(f"Error en el análisis: {e}")
                d.en_cola.discard(idx)
                continue
            d.en_cola.discard(idx)
            if res.limpio:
                d.escaneados.add(idx)
                continue
            self._amenaza_detectada(d, idx, ruta, res)

    def _amenaza_detectada(self, d: Descarga, idx: int, ruta: Path, res: Resultado) -> None:
        with self._lock:
            if idx in d.alerta_pendiente or idx in d.permitidos:
                return
            d.alerta_pendiente.add(idx)
            d.amenazas += 1
        # Pausar de inmediato para no seguir bajando mientras el usuario decide.
        try:
            d.handle.unset_flags(lt.torrent_flags.auto_managed)
            d.handle.pause()
        except Exception:
            pass
        self._eventos.put(EventoAmenaza(
            id=d.id, torrent=d.nombre, indice=idx, ruta_relativa=d.archivos[idx][0],
            ruta_completa=str(ruta), amenaza=res.amenaza, motor=res.motor, nivel=res.nivel,
        ))

    def eventos_pendientes(self) -> list[EventoAmenaza]:
        out = []
        while True:
            try:
                out.append(self._eventos.get_nowait())
            except queue.Empty:
                return out


    def _mover_a_cuarentena(self, ev: "EventoAmenaza") -> bool:
        origen = Path(ev.ruta_completa)
        marca = time.strftime("%Y%m%d-%H%M%S")
        destino = self.carpeta_cuarentena / f"{marca}_{origen.name}.quar"
        for _ in range(30):
            try:
                if origen.exists():
                    try:
                        sha = _sha256(origen)
                    except Exception:
                        sha = ""
                    shutil.move(str(origen), str(destino))
                    meta = {"origen": str(origen), "amenaza": ev.amenaza, "motor": ev.motor,
                            "torrent": ev.torrent, "sha256": sha,
                            "fecha": time.strftime("%Y-%m-%d %H:%M:%S")}
                    (destino.with_suffix(".quar.json")).write_text(
                        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
                return True
            except (PermissionError, OSError):
                time.sleep(0.5)
        return False

    def probar_antivirus(self) -> "EventoAmenaza":
        """Crea un archivo EICAR de prueba y devuelve el evento de alerta correspondiente."""
        from .antivirus import crear_archivo_eicar
        carpeta = self.carpeta_datos / "prueba"
        carpeta.mkdir(exist_ok=True)
        f = crear_archivo_eicar(carpeta / "eicar_prueba.txt")
        res = self.av.escanear(f)
        return EventoAmenaza(id="__prueba__", torrent="(prueba del antivirus)", indice=0,
                             ruta_relativa=f.name, ruta_completa=str(f),
                             amenaza=res.amenaza or "EICAR-Test-File", motor=res.motor or "Firmas Torrentwolf",
                             nivel="malware")

    # --- las tres acciones de la alerta ---------------------------------------
    def accion_cuarentena(self, ev: EventoAmenaza, bloquear: bool = False) -> bool:
        """Mueve el archivo a la cuarentena y deja que el torrent continúe sin él."""
        if ev.id.startswith("enlace:"):
            return self.enlaces.accion(ev, "cuarentena")
        if ev.id.startswith("youtube:"):
            return self.youtube.accion(ev, "cuarentena")
        if ev.id.startswith("emule:"):
            return self.emule.accion(ev, "cuarentena")
        if ev.id == "__prueba__":
            ok = self._mover_a_cuarentena(ev)
            self.al_info("Prueba: archivo movido a cuarentena" if ok else "Prueba: no se pudo mover")
            return ok
        d = self.descargas.get(ev.id)
        if not d or not d.handle:
            return False

        def tarea():
            h = d.handle
            try:
                h.unset_flags(lt.torrent_flags.auto_managed)
                h.pause()
                h.file_priority(ev.indice, 0)  # que no vuelva a bajarlo
            except Exception:
                pass
            origen = Path(ev.ruta_completa)
            ok = self._mover_a_cuarentena(ev)
            with self._lock:
                d.alerta_pendiente.discard(ev.indice)
                d.escaneados.add(ev.indice)
            if ok:
                self.al_info(f"En cuarentena: {origen.name}")
                try:
                    h.force_recheck()  # el archivo ya no está: que libtorrent lo sepa
                except Exception:
                    pass
            else:
                self.al_info(f"No se pudo mover a cuarentena: {origen.name}")
            if not d.pausada_usuario and not d.alerta_pendiente:
                try:
                    h.set_flags(lt.torrent_flags.auto_managed)
                    h.resume()
                except Exception:
                    pass
            self._guardar_estado()

        threading.Thread(target=tarea, daemon=True).start()
        return True

    def accion_permitir(self, ev: EventoAmenaza) -> bool:
        if ev.id.startswith("enlace:"):
            return self.enlaces.accion(ev, "permitir")
        if ev.id.startswith("youtube:"):
            return self.youtube.accion(ev, "permitir")
        if ev.id.startswith("emule:"):
            return self.emule.accion(ev, "permitir")
        if ev.id == "__prueba__":
            self.al_info("Prueba: descarga permitida")
            return True
        d = self.descargas.get(ev.id)
        if not d:
            return False
        with self._lock:
            d.permitidos.add(ev.indice)
            d.escaneados.add(ev.indice)
            d.alerta_pendiente.discard(ev.indice)
        if d.handle and not d.pausada_usuario and not d.alerta_pendiente:
            d.handle.set_flags(lt.torrent_flags.auto_managed)
            d.handle.resume()
        self.al_info(f"Permitido: {Path(ev.ruta_completa).name}")
        self._guardar_estado()
        return True

    def accion_eliminar_y_detener(self, ev: EventoAmenaza) -> bool:
        """Elimina el archivo malicioso y detiene (y retira de la sesión) la descarga."""
        if ev.id.startswith("enlace:"):
            return self.enlaces.accion(ev, "eliminar")
        if ev.id.startswith("youtube:"):
            return self.youtube.accion(ev, "eliminar")
        if ev.id.startswith("emule:"):
            return self.emule.accion(ev, "eliminar")
        if ev.id == "__prueba__":
            try:
                Path(ev.ruta_completa).unlink()
            except FileNotFoundError:
                pass
            self.al_info("Prueba: archivo eliminado")
            return True
        d = self.descargas.get(ev.id)
        if not d:
            return False

        def tarea():
            h = d.handle
            if h:
                try:
                    h.pause()
                    self.ses.remove_torrent(h)  # sin borrar el resto de archivos
                except Exception:
                    pass
            with self._lock:
                d.handle = None
                d.detenida = True
                d.motivo = f"Detenida: {ev.amenaza}"
                d.alerta_pendiente.clear()
            origen = Path(ev.ruta_completa)
            borrado = False
            for _ in range(30):
                try:
                    if origen.exists():
                        os.remove(origen)
                    borrado = True
                    break
                except (PermissionError, OSError):
                    time.sleep(0.5)
            rf = self.carpeta_resume / f"{ev.id}.resume"
            if rf.exists():
                rf.unlink()
            self.al_info(("Eliminado y descarga detenida: " if borrado else "No se pudo eliminar: ") + origen.name)
            self._guardar_estado()

        threading.Thread(target=tarea, daemon=True).start()
        return True

    # ------------------------------------------------------------- cuarentena
    def listar_cuarentena(self) -> list[dict]:
        out = []
        for f in sorted(self.carpeta_cuarentena.glob("*.quar")):
            meta = {}
            mj = f.with_suffix(".quar.json")
            if mj.exists():
                try:
                    meta = json.loads(mj.read_text(encoding="utf-8"))
                except Exception:
                    pass
            out.append({"archivo": str(f), "nombre": f.name, "tam": f.stat().st_size, **meta})
        return out

    def eliminar_de_cuarentena(self, archivo: str) -> None:
        f = Path(archivo)
        for p in (f, f.with_suffix(".quar.json")):
            try:
                p.unlink()
            except FileNotFoundError:
                pass

    def restaurar_de_cuarentena(self, archivo: str) -> str:
        f = Path(archivo)
        meta = {}
        mj = f.with_suffix(".quar.json")
        if mj.exists():
            meta = json.loads(mj.read_text(encoding="utf-8"))
        destino = Path(meta.get("origen") or (Path(self.config["carpeta_descargas"]) / f.name[16:-5]))
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(destino))
        if mj.exists():
            mj.unlink()
        return str(destino)

    # ------------------------------------------------------------------- poll
    def _cargar_archivos(self, d: Descarga, st) -> None:
        h = d.handle
        ti = h.torrent_file()
        if ti is None:
            return
        fs = ti.files()
        d.archivos = [(fs.file_path(i), fs.file_size(i)) for i in range(fs.num_files())]
        d.nombre = st.name or d.nombre

    def poll(self) -> list[dict]:
        """Llamar cada ~1 s desde la interfaz. Devuelve el estado de todas las descargas."""
        for a in self.ses.pop_alerts():
            nombre = type(a).__name__
            if nombre == "save_resume_data_alert":
                try:
                    self._resume_buffers[str(a.handle.info_hash())] = lt.write_resume_data_buf(a.params)
                except Exception:
                    pass
        ahora = time.time()
        instantanea = []
        with self._lock:
            lista = list(self.descargas.values())
        for d in lista:
            if d.detenida or d.handle is None:
                instantanea.append(self._fila_detenida(d))
                continue
            try:
                st = d.handle.status()
            except Exception:
                continue
            if st.has_metadata and not d.archivos:
                self._cargar_archivos(d, st)
            d.nombre = st.name or d.nombre
            # torrents privados: quitar los trackers públicos extra
            if st.has_metadata and d.extras_añadidos and not d.trackers_limpios:
                d.trackers_limpios = True
                try:
                    if d.handle.torrent_file().priv():
                        orig = [t for t in d.handle.trackers() if t["url"] not in TRACKERS_EXTRA]
                        d.handle.replace_trackers(orig)
                except Exception:
                    pass
            if d.archivos:
                self._buscar_archivos_completos(d)
            if (self.config.get("detener_al_completar") and st.is_finished and not d.alerta_pendiente
                    and not (st.flags & lt.torrent_flags.paused) and not d.en_cola):
                d.handle.unset_flags(lt.torrent_flags.auto_managed)
                d.handle.pause()
            instantanea.append(self._fila(d, st))
        if ahora - self._ultimo_guardado > 60:
            self.guardar_sesion()
        return instantanea

    def _buscar_archivos_completos(self, d: Descarga) -> None:
        try:
            progreso = d.handle.file_progress()
            prios = d.handle.get_file_priorities()
        except Exception:
            return
        for i, (rel, tam) in enumerate(d.archivos):
            if tam <= 0 or i in d.escaneados or i in d.en_cola or i in d.alerta_pendiente:
                continue
            if i < len(prios) and prios[i] == 0:
                continue
            if i < len(progreso) and progreso[i] >= tam:
                d.en_cola.add(i)
                self._cola_scan.put((d.id, i))

    def _fila_detenida(self, d: Descarga) -> dict:
        return {"id": d.id, "nombre": d.nombre, "progreso": 0.0, "tam": 0, "bajada": 0, "subida": 0,
                "seeds": 0, "peers": 0, "eta": -1, "estado": d.motivo or "Detenida",
                "codigo": "detenida", "ruta": d.save_path, "amenazas": d.amenazas}

    def _fila(self, d: Descarga, st) -> dict:
        S = lt.torrent_status
        pausado = bool(st.flags & lt.torrent_flags.paused)
        if d.alerta_pendiente:
            texto, codigo = "⚠ Amenaza detectada: esperando tu decisión", "alerta"
        elif st.errc.value() != 0:
            texto, codigo = f"Error: {st.errc.message()}", "error"
        elif pausado and st.is_finished:
            texto, codigo = "Completada", "completa"
        elif pausado:
            texto, codigo = "Pausada", "pausada"
        elif st.state == S.downloading_metadata:
            texto, codigo = "Obteniendo metadatos…", "meta"
        elif st.state in (S.checking_files, S.checking_resume_data, S.allocating):
            texto, codigo = f"Comprobando archivos… {st.progress * 100:.0f}%", "check"
        elif st.state == S.downloading:
            texto, codigo = "Descargando", "bajando"
        elif st.state in (S.finished, S.seeding):
            texto, codigo = ("Completada · compartiendo" if st.state == S.seeding else "Completada"), "completa"
        else:
            texto, codigo = "…", "otro"
        faltan = max(0, st.total_wanted - st.total_wanted_done)
        eta = int(faltan / st.download_payload_rate) if st.download_payload_rate > 1024 and faltan else -1
        if d.en_cola and codigo in ("completa", "bajando"):
            texto += " · analizando…"
        return {"id": d.id, "nombre": d.nombre or st.name, "progreso": st.progress, "tam": st.total_wanted,
                "bajada": st.download_payload_rate, "subida": st.upload_payload_rate,
                "seeds": st.num_seeds, "peers": st.num_peers, "eta": eta, "estado": texto,
                "codigo": codigo, "ruta": d.save_path, "amenazas": d.amenazas}

    def total_amenazas(self) -> int:
        return sum(d.amenazas for d in self.descargas.values())

    def estadisticas(self) -> dict:
        s = self.ses.status()
        return {"bajada": s.payload_download_rate, "subida": s.payload_upload_rate,
                "dht": s.dht_nodes, "peers": s.num_peers}

    # ------------------------------------------------------------ persistencia
    def _guardar_estado(self) -> None:
        datos = {}
        with self._lock:
            for tid, d in self.descargas.items():
                datos[tid] = {
                    "nombre": d.nombre, "save_path": d.save_path,
                    "escaneados": sorted(d.escaneados), "permitidos": sorted(d.permitidos),
                    "detenida": d.detenida, "motivo": d.motivo, "amenazas": d.amenazas,
                    "pausada_usuario": d.pausada_usuario,
                }
        (self.carpeta_datos / "estado.json").write_text(json.dumps(datos, indent=2, ensure_ascii=False),
                                                        encoding="utf-8")

    def _cargar_estado(self) -> None:
        estado = {}
        f = self.carpeta_datos / "estado.json"
        if f.exists():
            try:
                estado = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                estado = {}
        for tid, e in estado.items():
            d = Descarga(id=tid, handle=None, nombre=e.get("nombre", ""), save_path=e.get("save_path", ""),
                         escaneados=set(e.get("escaneados", [])), permitidos=set(e.get("permitidos", [])),
                         detenida=e.get("detenida", False), motivo=e.get("motivo", ""),
                         amenazas=e.get("amenazas", 0), pausada_usuario=e.get("pausada_usuario", False))
            if not d.detenida:
                rf = self.carpeta_resume / f"{tid}.resume"
                if not rf.exists():
                    continue
                try:
                    params = lt.read_resume_data(rf.read_bytes())
                    if not params.save_path:
                        params.save_path = d.save_path
                    d.handle = self.ses.add_torrent(params)
                    if d.pausada_usuario:
                        d.handle.unset_flags(lt.torrent_flags.auto_managed)
                        d.handle.pause()
                except Exception as ex:
                    self.al_info(f"No se pudo restaurar {d.nombre}: {ex}")
                    continue
            self.descargas[tid] = d

    def guardar_sesion(self, esperar: float = 0.0) -> None:
        self._ultimo_guardado = time.time()
        pendientes = 0
        for d in list(self.descargas.values()):
            if d.handle and not d.detenida:
                try:
                    if d.handle.status().has_metadata:
                        d.handle.save_resume_data(lt.torrent_handle.save_info_dict)
                        pendientes += 1
                except Exception:
                    pass
        limite = time.time() + esperar
        while esperar and pendientes and time.time() < limite:
            for a in self.ses.pop_alerts():
                if type(a).__name__ == "save_resume_data_alert":
                    try:
                        self._resume_buffers[str(a.handle.info_hash())] = lt.write_resume_data_buf(a.params)
                    except Exception:
                        pass
                    pendientes -= 1
            time.sleep(0.1)
        for tid, buf in list(self._resume_buffers.items()):
            (self.carpeta_resume / f"{tid}.resume").write_bytes(buf)
        self._guardar_estado()

    def cerrar(self) -> None:
        if self._cerrando:
            return
        self._cerrando = True
        try:
            self.enlaces.cerrar()
            self.youtube.cerrar()
            self.emule.cerrar()
            self.guardar_sesion(esperar=5.0)
        finally:
            self._cola_scan.put(None)
