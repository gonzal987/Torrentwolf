"""Descargas de la red eMule (eD2K y Kad) para Torrentwolf.

Torrentwolf NO reimplementa los protocolos eD2K/Kad: arranca en segundo plano aMule (cliente libre
y de código abierto, https://www.amule.org) y lo controla por su interfaz EC. Así se usan las redes
reales con un cliente maduro, y desde Torrentwolf se ve y se maneja todo, con el mismo antivirus.

* Acepta enlaces  ed2k://|file|nombre|tamaño|hash|/   (y server / serverlist / nodeslist).
* Estado de las redes eD2K y Kad, velocidades, fuentes, pausar / reanudar / cancelar.
* Al terminar cada archivo se analiza; si hay amenaza sale la alerta de 3 opciones.
* eMule solo descarga mientras Torrentwolf está abierto (aMule se cierra con él si lo arrancó Torrentwolf).
"""
from __future__ import annotations

import hashlib
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from . import amule_portatil
from .amule_ec import BUSQUEDA_ED2K, BUSQUEDA_KAD, BUSQUEDA_KAD_FIN, BUSQUEDA_LOCAL_FIN
from .amule_ec import (ClienteEC, ECError, PS_COMPLETING, PS_ERROR, PS_HASHING, PS_INSUFFICIENT, PS_PAUSED,
                       PS_WAITING_FOR_HASH, PS_ALLOCATING)

ENLACE_WEB_AMULE = "https://www.amule.org/"


# ------------------------------------------------------------------ enlaces
def enlace_ed2k(nombre: str, tam: int, hash_hex: str) -> str:
    """Construye el enlace ed2k://|file|nombre|tamaño|hash|/ de un resultado de búsqueda."""
    limpio = nombre.replace("|", "_").replace("/", "_").replace("\\", "_")
    return f"ed2k://|file|{urllib.parse.quote(limpio, safe='')}|{int(tam)}|{hash_hex.upper()}|/"


MENSAJES_BUSQUEDA = (("ed2k search can't be done if ed2k is not connected",
                      "Todavía no estás conectado a un servidor eD2K. Espera unos segundos a que se conecte."),
                     ("kad search can't be done if kad is not running",
                      "Kad todavía no está en marcha. Espera unos segundos a que se conecte."),
                     ("no keyword for kad search", "Escribe una palabra más larga (Kad necesita al menos 3 letras)."))
TIPOS_ARCHIVO = {"Cualquiera": "", "Vídeo": "Video", "Audio": "Audio", "Imagen": "Image", "Documento": "Doc",
                 "Programa": "Pro", "Comprimido": "Arc"}
BUSQUEDA_MAX_SEGUNDOS = {"ed2k": 75, "kad": 90}


def analizar_ed2k(enlace: str) -> dict | None:
    """Valida un enlace ed2k://. Devuelve {tipo, ...} o None si no es válido."""
    enlace = (enlace or "").strip()
    if not enlace.lower().startswith("ed2k://|"):
        return None
    partes = enlace[8:].split("|")
    tipo = partes[0].lower()
    try:
        if tipo == "file":
            nombre, tam, h = urllib.parse.unquote(partes[1]), partes[2], partes[3]
            if not nombre or not tam.isdigit() or int(tam) <= 0 or len(h) != 32:
                return None
            int(h, 16)
            return {"tipo": "file", "nombre": nombre, "tam": int(tam), "hash": h.upper(), "enlace": enlace}
        if tipo == "server":
            ip, puerto = partes[1], partes[2]
            if not ip or not puerto.isdigit() or not (0 < int(puerto) < 65536):
                return None
            return {"tipo": "server", "enlace": enlace, "nombre": f"{ip}:{puerto}"}
        if tipo in ("serverlist", "nodeslist"):
            url = urllib.parse.unquote(partes[1])
            if not url.lower().startswith(("http://", "https://")):
                return None
            return {"tipo": tipo, "enlace": enlace, "nombre": url}
    except (IndexError, ValueError):
        return None
    return None


# ---------------------------------------------------------------------- ini
def _actualizar_ini(ruta: Path, valores: dict[tuple[str, str], str]) -> None:
    """Cambia/añade claves en un .ini conservando el resto de lo que ya hubiera."""
    lineas = ruta.read_text(encoding="utf-8", errors="replace").splitlines() if ruta.exists() else []
    pendientes = dict(valores)
    seccion = ""
    salida: list[str] = []
    ultimo_de_seccion: dict[str, int] = {}
    for ln in lineas:
        s = ln.strip()
        if s.startswith("[") and s.endswith("]"):
            seccion = s[1:-1]
            salida.append(ln)
            ultimo_de_seccion[seccion] = len(salida) - 1
            continue
        if "=" in s and not s.startswith(("#", ";")):
            k = s.split("=", 1)[0].strip()
            if (seccion, k) in pendientes:
                salida.append(f"{k}={pendientes.pop((seccion, k))}")
                ultimo_de_seccion[seccion] = len(salida) - 1
                continue
        salida.append(ln)
        if s:
            ultimo_de_seccion[seccion] = len(salida) - 1
    for (sec, k), v in pendientes.items():
        if sec in ultimo_de_seccion:
            salida.insert(ultimo_de_seccion[sec] + 1, f"{k}={v}")
            for s2, i in ultimo_de_seccion.items():
                if i > ultimo_de_seccion[sec]:
                    ultimo_de_seccion[s2] = i + 1
            ultimo_de_seccion[sec] += 1
        else:
            salida += ["", f"[{sec}]", f"{k}={v}"]
            ultimo_de_seccion[sec] = len(salida) - 1
    ruta.write_text("\n".join(salida) + "\n", encoding="utf-8")


class GestorEmule:
    def __init__(self, motor):
        self.motor = motor
        self.cli: ClienteEC | None = None
        self.proc: subprocess.Popen | None = None
        self.lanzado_por_nosotros = False
        self._lanzamientos = 0
        self._instalando = False
        self._fallo_instalacion = ""
        self._cmds: "queue.Queue[tuple]" = queue.Queue()
        self._parar = threading.Event()
        self._lock = threading.RLock()
        self.busqueda = {"fase": "inactiva", "texto": "", "red": "ed2k", "msg": "", "resultados": [], "t": 0.0}
        self.estado: dict = self._estado_base("apagado")
        self.filas: list[dict] = []
        self._vistos: dict[str, dict] = {}
        self._cancelados: set[str] = set()
        self._provisionales: dict[str, dict] = {}
        self.completados: dict[str, dict] = {}
        self._archivo = motor.carpeta_datos / "emule.json"
        self._cargar()
        self.hilo = threading.Thread(target=self._bucle, daemon=True, name="emule")
        self.hilo.start()

    # ---------------------------------------------------------------- ajustes
    @property
    def cfg(self) -> dict:
        return self.motor.config

    def carpeta_base(self) -> Path:
        c = self.cfg.get("emule_carpeta") or str(Path(self.cfg["carpeta_descargas"]) / "eMule")
        return Path(c)

    def carpeta_entrada(self) -> Path:
        return self.carpeta_base() / "Incoming"

    def carpeta_config(self) -> Path:
        return self.motor.carpeta_datos / "amule"

    @staticmethod
    def preferir_demonio(exe: str) -> str:
        """Si se eligió amule(.exe) (con ventana), usa su hermano amuled(.exe), que corre en segundo plano."""
        p = Path(exe)
        if p.stem.lower() == "amule":
            hermano = p.with_name("amuled" + p.suffix)
            if hermano.is_file():
                return str(hermano)
        return exe

    def carpeta_portatil(self) -> Path:
        return self.motor.carpeta_datos / "aMule_portatil"

    def _password(self) -> str:
        if not self.cfg.get("emule_password"):
            self.cfg["emule_password"] = secrets.token_hex(8)
            self.motor.guardar_config()
        return self.cfg["emule_password"]

    @staticmethod
    def _estado_base(proceso: str, msg: str = "") -> dict:
        return {"proceso": proceso, "msg": msg, "ed2k": "desconectado", "kad": "desconectado", "bajada": 0,
                "subida": 0, "alto_id": False, "servidor": "", "kad_nodos": 0, "fuentes": 0, "version": ""}

    def _set_estado(self, proceso: str, msg: str = "", **extra) -> None:
        e = self._estado_base(proceso, msg)
        e.update(extra)
        self.estado = e

    # ------------------------------------------------------------ localizar aMule
    def buscar_ejecutable(self) -> str | None:
        ruta = self.cfg.get("emule_ruta", "")
        if ruta and Path(ruta).is_file():
            return ruta
        propio = amule_portatil.buscar_demonio(self.carpeta_portatil())
        if propio:
            return propio
        nombres = ["amuled.exe", "amuled"] if os.name == "nt" else ["amuled"]
        for n in nombres:
            p = shutil.which(n)
            if p:
                return p
        candidatos: list[Path] = []
        if os.name == "nt":
            bases = [os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")]
            app = Path(__file__).resolve().parent.parent
            for b in bases:
                if b:
                    candidatos += [Path(b) / "aMule" / "amuled.exe", Path(b) / "aMule" / "amule.exe"]
            candidatos += [app / "aMule" / "amuled.exe", app / "amule" / "amuled.exe",
                           self.motor.carpeta_datos / "aMule" / "amuled.exe",
                           app / "aMule" / "amule.exe"]
        for c in candidatos:
            if c.is_file():
                return str(c)
        return None

    # ------------------------------------------------------------- API (hilo UI)
    def activar(self, activo: bool = True) -> None:
        self.cfg["emule_activo"] = bool(activo)
        self.motor.guardar_config()
        if not activo:
            self._cmds.put(("apagar",))

    def reiniciar(self) -> None:
        self._cmds.put(("reiniciar",))

    def reintentar(self) -> None:
        """Vuelve a intentar arrancar aMule tras un error (o tras instalarlo / cambiar la ruta)."""
        self._lanzamientos = 0
        self._fallo_instalacion = ""
        if self.estado.get("proceso") in ("error", "sin_amule"):
            self._set_estado("iniciando", "Reintentando…")

    def conectar_redes(self) -> None:
        self._cmds.put(("conectar",))

    def desconectar_redes(self) -> None:
        self._cmds.put(("desconectar",))

    def añadir(self, enlace: str) -> dict:
        """Añade un enlace ed2k://. Activa eMule si estaba apagado. Lanza ValueError si no es válido."""
        info = analizar_ed2k(enlace)
        if info is None:
            raise ValueError("No es un enlace ed2k:// válido.")
        if not self.cfg.get("emule_activo"):
            self.activar(True)
            self.motor.al_info("eMule activado")
        if info["tipo"] == "file":
            h = info["hash"]
            if h in self.completados:
                raise ValueError("Ese archivo ya está en la lista de completados.")
            self._provisionales[h] = {"nombre": info["nombre"], "tam": info["tam"], "enlace": info["enlace"],
                                      "t": time.time()}
        self._cmds.put(("enlace", info["enlace"], info.get("hash", "")))
        return info

    # ------------------------------------------------------------- búsqueda
    def buscar(self, texto: str, red: str = "ed2k", tipo: str = "") -> None:
        """Busca en la red eD2K (servidores) o Kad. El resultado se lee con estado_busqueda()."""
        texto = (texto or "").strip()
        if len(texto) < 2:
            raise ValueError("Escribe al menos 2 letras para buscar.")
        if red not in ("ed2k", "kad"):
            raise ValueError("Red desconocida.")
        if not self.cfg.get("emule_activo"):
            self.activar(True)
            self.motor.al_info("eMule activado")
        self.busqueda = {"fase": "buscando", "texto": texto, "red": red, "msg": "Enviando la búsqueda…",
                         "resultados": [], "t": time.time()}
        self._cmds.put(("buscar", texto, red, tipo))

    def parar_busqueda(self) -> None:
        self._cmds.put(("parar_busqueda",))
        if self.busqueda["fase"] == "buscando":
            self.busqueda = {**self.busqueda, "fase": "terminada", "msg": ""}

    def estado_busqueda(self) -> dict:
        """Copia del estado de la búsqueda; cada resultado lleva 'estado': nuevo / descargando / completo."""
        b = dict(self.busqueda)
        activos = {h.upper() for h in self._vistos} | {h.upper() for h in self._provisionales}
        hechos = {h.upper() for h in self.completados}
        res = []
        for r in b["resultados"]:
            h = r["hash"].upper()
            res.append({**r, "enlace": enlace_ed2k(r["nombre"], r["tam"], h),
                        "estado": "completo" if h in hechos else "descargando" if h in activos else "nuevo"})
        b["resultados"] = res
        return b

    def _cmd_buscar(self, texto: str, red: str, tipo: str) -> None:
        ok, msg = self.cli.buscar(texto, BUSQUEDA_KAD if red == "kad" else BUSQUEDA_ED2K, tipo)  # type: ignore[union-attr]
        if not ok:
            bajo = (msg or "").lower()
            amable = next((m for k, m in MENSAJES_BUSQUEDA if k in bajo), msg or "aMule no pudo iniciar la búsqueda.")
            self.busqueda = {**self.busqueda, "fase": "error", "msg": amable}
        else:
            self.busqueda = {**self.busqueda, "fase": "buscando", "msg": "Buscando…", "t": time.time()}

    def _actualizar_busqueda(self) -> None:
        b = self.busqueda
        if b["fase"] != "buscando":
            return
        progreso = self.cli.progreso_busqueda()                    # type: ignore[union-attr]
        res = self.cli.resultados_busqueda()                       # type: ignore[union-attr]
        transcurrido = time.time() - b["t"]
        if b["red"] == "kad":
            fin = progreso == BUSQUEDA_KAD_FIN
        else:                       # eD2K: 0 = «no hay búsqueda en curso» (también al terminar)
            fin = progreso == BUSQUEDA_LOCAL_FIN or progreso >= 100 or (progreso == 0 and transcurrido > 8)
        if transcurrido > BUSQUEDA_MAX_SEGUNDOS[b["red"]]:
            fin = True
        if fin:
            try:
                self.cli.parar_busqueda()                          # type: ignore[union-attr]
            except ECError:
                pass
        self.busqueda = {**b, "resultados": res[:400], "fase": "terminada" if fin else "buscando",
                         "msg": f"{len(res)} resultados" if fin else f"Buscando… {len(res)} resultados"}

    def pausar(self, tid: str) -> None:
        self._cmds.put(("pausar", tid))

    def reanudar(self, tid: str) -> None:
        self._cmds.put(("reanudar", tid))

    def quitar(self, tid: str, borrar_archivos: bool = False) -> None:
        comp = self.completados.pop(tid, None)
        if comp:
            if borrar_archivos:
                try:
                    Path(comp["ruta"]).unlink()
                except OSError:
                    pass
            self._guardar()
            return
        self._provisionales.pop(tid, None)
        self._cancelados.add(tid)
        self._cmds.put(("cancelar", tid))

    # ------------------------------------------------------------------ hilo
    def _bucle(self) -> None:
        ultimo = 0.0
        while not self._parar.is_set():
            try:
                if not self.cfg.get("emule_activo"):
                    self._soltar(apagar=self.lanzado_por_nosotros)
                    self._set_estado("apagado")
                    self._vaciar_comandos()
                    self._parar.wait(0.5)
                    continue
                if self.cli is None and not self._conectar():
                    self._parar.wait(1.5)
                    continue
                self._procesar_comandos()
                if self.cli is not None and time.time() - ultimo >= 1.0:
                    self._actualizar()
                    ultimo = time.time()
            except ECError as e:
                self._soltar(apagar=False)
                self._set_estado("iniciando", f"Reconectando con aMule… ({e})")
            except Exception as e:  # el hilo nunca debe morir
                self._set_estado("error", f"Error interno: {e}")
                self._parar.wait(2.0)
            self._parar.wait(0.2)

    def _vaciar_comandos(self) -> None:
        while True:
            try:
                self._cmds.get_nowait()
            except queue.Empty:
                return

    def _conectar(self) -> bool:
        cli = ClienteEC(self.cfg.get("emule_host", "127.0.0.1"), int(self.cfg.get("emule_puerto_ec", 4712)),
                        self._password(), timeout=8)
        try:
            cli.conectar()
        except ECError as e:
            if "Contraseña" in str(e):
                self._set_estado("error", "Ya hay un aMule usando el puerto de control y la contraseña no coincide. "
                                          "Cambia el puerto de control en Ajustes o cierra ese aMule.")
            else:
                self._set_estado("iniciando", str(e))
            return False
        except OSError:
            return self._lanzar_demonio()
        self.cli = cli
        self._set_estado("conectado", "", version=cli.version)
        self.motor.al_info("Conectado con aMule")
        return True

    def _lanzar_demonio(self) -> bool:
        if self.proc is not None and self.proc.poll() is None:
            self._set_estado("iniciando", "Arrancando aMule…")
            return False
        if self.proc is not None and self.proc.poll() is not None:
            self._lanzamientos += 1
            self.proc = None
        if self._lanzamientos >= 3:
            self._set_estado("error", "aMule se cierra nada más arrancar. Revisa los puertos en Ajustes "
                                      "(¿otro programa los usa?) o prueba con otra instalación de aMule.")
            return False
        exe = self.buscar_ejecutable()
        if not exe and self._instalando:
            return False
        if not exe and os.name == "nt" and not self._fallo_instalacion:
            self._instalar_en_segundo_plano()
            return False
        if not exe and self._fallo_instalacion:
            self._set_estado("sin_amule", self._fallo_instalacion + " También puedes elegir tu propio amuled.exe.")
            return False
        if not exe:
            self._set_estado("sin_amule", "No se encontró aMule. Instálalo (es gratis y libre) o indica dónde está "
                                          "amuled.exe en Ajustes.")
            return False
        try:
            self._preparar_config()
            exe = self.preferir_demonio(exe)
            flags, extra = 0, {}
            if os.name == "nt":                         # siempre en segundo plano: sin ventana ni icono
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                si = subprocess.STARTUPINFO()
                si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                si.wShowWindow = 0                      # SW_HIDE
                extra["startupinfo"] = si
            self.proc = subprocess.Popen([exe, "-c", str(self.carpeta_config())], stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=flags,
                                         **extra)
            self.lanzado_por_nosotros = True
            self._set_estado("iniciando", "Arrancando aMule…")
        except Exception as e:
            self._set_estado("error", f"No se pudo arrancar aMule: {e}")
        return False

    def _instalar_en_segundo_plano(self) -> None:
        """Descarga aMule portátil la primera vez (sin instalador, sin permisos de administrador)."""
        self._instalando = True
        self._set_estado("instalando", "Descargando aMule (solo la primera vez)… 0 %")

        def progreso(hecho: int, total: int) -> None:
            pct = f" {hecho * 100 // total} %" if total else f" {hecho // 1048576} MB"
            self._set_estado("instalando", "Descargando aMule (solo la primera vez)…" + pct)

        def trabajo() -> None:
            try:
                amule_portatil.instalar_portatil(self.carpeta_portatil(), progreso)
                self._fallo_instalacion = ""
                self._set_estado("iniciando", "aMule listo, arrancando…")
                self.motor.al_info("aMule descargado")
            except Exception as e:
                self._fallo_instalacion = str(e)
            finally:
                self._instalando = False

        threading.Thread(target=trabajo, daemon=True, name="amule-instalar").start()

    def _preparar_config(self) -> None:
        base = self.carpeta_base()
        entrada = self.carpeta_entrada()
        temp = base / "Temp"
        for d in (entrada, temp, self.carpeta_config()):
            d.mkdir(parents=True, exist_ok=True)
        self._set_estado("iniciando", "Preparando servidores eD2K y nodos Kad…")
        try:
            amule_portatil.preparar_listas(self.carpeta_config())
        except Exception:
            pass
        c = self.cfg
        valores = {
            ("eMule", "Nick"): "Torrentwolf",
            ("eMule", "IncomingDir"): str(entrada),
            ("eMule", "TempDir"): str(temp),
            ("eMule", "Port"): int(c.get("emule_puerto_tcp", 4662)),
            ("eMule", "UDPPort"): int(c.get("emule_puerto_udp", 4672)),
            ("eMule", "ConnectToKad"): int(bool(c.get("emule_kad", True))),
            ("eMule", "ConnectToED2K"): int(bool(c.get("emule_ed2k", True))),
            ("eMule", "Reconnect"): 1,
            ("eMule", "AutoConnect"): 1,
            ("eMule", "Serverlist"): 1,
            ("eMule", "AddServerListFromServer"): 1,
            ("eMule", "SafeServerConnect"): 0,
            ("eMule", "MaxDownload"): int(c.get("emule_bajada_kib", 0)),
            ("eMule", "MaxUpload"): int(c.get("emule_subida_kib", 0)),
            ("ExternalConnect", "AcceptExternalConnections"): 1,
            ("ExternalConnect", "ECAddress"): "127.0.0.1",
            ("ExternalConnect", "ECPort"): int(c.get("emule_puerto_ec", 4712)),
            ("ExternalConnect", "ECPassword"): hashlib.md5(self._password().encode()).hexdigest(),
        }
        _actualizar_ini(self.carpeta_config() / "amule.conf", {k: str(v) for k, v in valores.items()})

    def _soltar(self, apagar: bool) -> None:
        if self.busqueda["fase"] == "buscando":
            self.busqueda = {**self.busqueda, "fase": "error", "msg": "Se perdió la conexión con aMule."}
        cli, self.cli = self.cli, None
        if cli is not None:
            if apagar and self.lanzado_por_nosotros:
                cli.apagar()
            cli.cerrar()
        if apagar and self.proc is not None:
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
            self.proc = None
            self.lanzado_por_nosotros = False
        elif self.proc is not None and self.proc.poll() is not None:
            self.proc = None

    # ------------------------------------------------------------- comandos
    def _procesar_comandos(self) -> None:
        while self.cli is not None:
            try:
                cmd = self._cmds.get_nowait()
            except queue.Empty:
                return
            op = cmd[0]
            if op == "enlace":
                ok, msg = self.cli.añadir_enlace(cmd[1])
                if not ok:
                    self._provisionales.pop(cmd[2], None)
                    self.motor.al_info("aMule rechazó el enlace: " + (msg or "no válido o ya estaba en la lista"))
                elif not cmd[2]:
                    self.motor.al_info("Enlace enviado a aMule")
            elif op == "buscar":
                self._cmd_buscar(cmd[1], cmd[2], cmd[3])
            elif op == "parar_busqueda":
                self.cli.parar_busqueda()
            elif op == "pausar":
                self.cli.pausar(cmd[1])
            elif op == "reanudar":
                self.cli.reanudar(cmd[1])
            elif op == "cancelar":
                self.cli.cancelar(cmd[1])
            elif op == "conectar":
                self.cli.conectar_redes()
            elif op == "desconectar":
                self.cli.desconectar_redes()
            elif op == "apagar":
                self._soltar(apagar=True)
            elif op == "reiniciar":
                self._soltar(apagar=True)
                self._lanzamientos = 0

    # --------------------------------------------------------------- sondeo
    def _actualizar(self) -> None:
        est = self.cli.estado()                       # type: ignore[union-attr]
        lista = self.cli.descargas()                  # type: ignore[union-attr]
        actuales = {d["hash"] for d in lista}
        for h, info in list(self._vistos.items()):
            if h not in actuales:
                del self._vistos[h]
                if h in self._cancelados:
                    self._cancelados.discard(h)
                else:
                    self._posible_completado(h, info)
        for d in lista:
            self._vistos[d["hash"]] = d
            self._provisionales.pop(d["hash"], None)
        filas = [self._fila_descarga(d) for d in lista]
        for h, p in list(self._provisionales.items()):
            if h in actuales:
                continue
            if time.time() - p["t"] > 90:
                del self._provisionales[h]
                continue
            filas.append({"id": h, "tipo": "emule", "nombre": p["nombre"], "progreso": 0.0, "tam": p["tam"],
                          "bajada": 0, "subida": 0, "seeds": 0, "peers": 0, "eta": -1,
                          "estado": "Enviando a aMule…", "codigo": "cola", "ruta": str(self.carpeta_entrada()),
                          "amenazas": 0, "url": p["enlace"], "fuentes": 0})
        for h, c in self.completados.items():
            filas.append(self._fila_completada(h, c))
        self.filas = filas
        proceso = "conectado"
        self.estado = {**self._estado_base(proceso), **est, "version": self.cli.version}  # type: ignore[union-attr]
        self._actualizar_busqueda()

    @staticmethod
    def _fila_descarga(d: dict) -> dict:
        est, vel = d["estado"], d["velocidad"]
        if d["parado"] or est == PS_PAUSED:
            texto, codigo = "Pausada", "pausada"
        elif est in (PS_HASHING, PS_WAITING_FOR_HASH):
            texto, codigo = "Comprobando archivo…", "check"
        elif est == PS_COMPLETING:
            texto, codigo = "Completando…", "meta"
        elif est == PS_ALLOCATING:
            texto, codigo = "Reservando espacio en disco…", "meta"
        elif est == PS_ERROR:
            texto, codigo = "Error en el archivo", "error"
        elif est == PS_INSUFFICIENT:
            texto, codigo = "Sin espacio en disco", "error"
        elif vel > 0:
            texto, codigo = "Descargando", "bajando"
        elif d["fuentes"] == 0:
            texto, codigo = "Buscando fuentes en eD2K / Kad…", "cola"
        else:
            texto, codigo = f"En cola de espera ({d['fuentes']} fuentes)", "cola"
        tam, hecho = d["tam"], d["hecho"]
        eta = int((tam - hecho) / vel) if vel > 1024 and tam > hecho else -1
        return {"id": d["hash"], "tipo": "emule", "nombre": d["nombre"], "progreso": (hecho / tam) if tam else 0.0,
                "tam": tam, "bajada": vel, "subida": 0, "seeds": d["fuentes"], "peers": d["fuentes_activas"],
                "eta": eta, "estado": texto, "codigo": codigo, "ruta": "", "amenazas": 0, "url": d["enlace"],
                "fuentes": d["fuentes"]}

    def _fila_completada(self, h: str, c: dict) -> dict:
        est = c.get("estado", "completa")
        texto, codigo = {"completa": ("Completada", "completa"), "analizando": ("Completada · analizando…", "completa"),
                         "amenaza": ("⚠ Amenaza detectada: esperando tu decisión", "alerta"),
                         "cuarentena": (c.get("msg") or "En cuarentena", "detenida"),
                         "detenida": (c.get("msg") or "Eliminada por el antivirus", "detenida")}.get(est, (est, "otro"))
        return {"id": h, "tipo": "emule", "nombre": c["nombre"], "progreso": 1.0, "tam": c.get("tam", 0), "bajada": 0,
                "subida": 0, "seeds": 0, "peers": 0, "eta": -1, "estado": texto, "codigo": codigo,
                "ruta": str(Path(c["ruta"]).parent), "amenazas": 0, "url": "", "fuentes": 0}

    # ------------------------------------------------------- completados y antivirus
    def _posible_completado(self, h: str, info: dict) -> None:
        """Una descarga desapareció de la cola sin que la cancelásemos: ¿terminó?"""
        threading.Thread(target=self._comprobar_completado, args=(h, info), daemon=True).start()

    def _comprobar_completado(self, h: str, info: dict) -> None:
        ruta = self.carpeta_entrada() / info["nombre"]
        fin = time.time() + 60
        while time.time() < fin:
            if ruta.is_file() and ruta.stat().st_size == info["tam"]:
                break
            if self._parar.wait(1.0):
                return
        else:
            return  # nunca apareció: se canceló desde fuera
        self.completados[h] = {"nombre": info["nombre"], "tam": info["tam"], "ruta": str(ruta), "estado": "analizando",
                               "msg": ""}
        self._guardar()
        self.motor.al_info(f"eMule: completado {info['nombre']}")
        self._analizar(h)

    def _analizar(self, h: str) -> None:
        c = self.completados.get(h)
        if not c:
            return
        if not self.cfg.get("av_activo", True):
            c["estado"] = "completa"
            self._guardar()
            return
        res = self.motor.av.escanear(c["ruta"])
        if res.limpio or c.get("permitido"):
            c["estado"] = "completa"
            self._guardar()
            return
        c["estado"] = "amenaza"
        self._guardar()
        from .engine import EventoAmenaza
        self.motor._eventos.put(EventoAmenaza(
            id="emule:" + h, torrent="eMule (eD2K / Kad)", indice=0, ruta_relativa=c["nombre"],
            ruta_completa=c["ruta"], amenaza=res.amenaza, motor=res.motor, nivel=res.nivel))

    def accion(self, ev, que: str) -> bool:
        h = ev.id.split(":", 1)[1]
        c = self.completados.get(h)
        if not c:
            return False
        if que == "cuarentena":
            if self.motor._mover_a_cuarentena(ev):
                c.update(estado="cuarentena", msg="Archivo aislado en la cuarentena")
                self.motor.al_info(f"En cuarentena: {c['nombre']}")
            else:
                c.update(estado="completa", msg="No se pudo mover a cuarentena")
        elif que == "permitir":
            c.update(estado="completa", permitido=True)
            self.motor.al_info(f"Permitido: {c['nombre']}")
        else:
            borrado = False
            for _ in range(10):
                try:
                    Path(ev.ruta_completa).unlink()
                    borrado = True
                    break
                except FileNotFoundError:
                    borrado = True
                    break
                except OSError:
                    time.sleep(0.5)
            c.update(estado="detenida", msg=f"Eliminada: {ev.amenaza}" if borrado else "No se pudo eliminar")
            self.motor.al_info(("Eliminado: " if borrado else "No se pudo eliminar: ") + c["nombre"])
        self._guardar()
        return True

    # ---------------------------------------------------------------- poll / UI
    def poll(self) -> list[dict]:
        return list(self.filas)

    def bajada(self) -> float:
        return float(self.estado.get("bajada", 0))

    # ------------------------------------------------------------ persistencia
    def _guardar(self) -> None:
        try:
            self._archivo.write_text(json.dumps({"completados": self.completados}, indent=1, ensure_ascii=False),
                                     encoding="utf-8")
        except OSError:
            pass

    def _cargar(self) -> None:
        if not self._archivo.exists():
            return
        try:
            self.completados = json.loads(self._archivo.read_text(encoding="utf-8")).get("completados", {})
        except Exception:
            self.completados = {}
        for c in self.completados.values():
            if c.get("estado") in ("analizando", "amenaza"):
                c["estado"] = "completa"

    def cerrar(self) -> None:
        self._parar.set()
        self.hilo.join(timeout=3)
        self._soltar(apagar=True)
        self._guardar()
