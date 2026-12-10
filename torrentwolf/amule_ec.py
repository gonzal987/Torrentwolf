"""Cliente mínimo del protocolo EC («External Connection») de aMule.

Es el mismo protocolo que usan amulecmd, amuleweb y amulegui para controlar un aMule/amuled:
TCP, paquetes binarios con etiquetas (tags). Aquí solo se implementa lo necesario para Torrentwolf:
iniciar sesión, leer el estado de las redes eD2K/Kad, listar/gestionar descargas y añadir enlaces ed2k://.

Definiciones tomadas de ECCodes.h y ECSocket.cpp de aMule 2.3.x.
"""
from __future__ import annotations

import hashlib
import socket
import struct
import zlib

# ---- códigos de operación
OP_AUTH_REQ, OP_AUTH_FAIL, OP_AUTH_OK, OP_FAILED, OP_STRINGS = 0x02, 0x03, 0x04, 0x05, 0x06
OP_ADD_LINK, OP_STAT_REQ, OP_STATS, OP_GET_DLOAD_QUEUE = 0x09, 0x0A, 0x0C, 0x0D
OP_PARTFILE_PAUSE, OP_PARTFILE_RESUME, OP_PARTFILE_DELETE, OP_DLOAD_QUEUE = 0x19, 0x1A, 0x1D, 0x1F
OP_SERVER_CONNECT = 0x2F
OP_KAD_START, OP_KAD_STOP, OP_CONNECT, OP_DISCONNECT = 0x48, 0x49, 0x4A, 0x4B
OP_AUTH_SALT, OP_AUTH_PASSWD, OP_SHUTDOWN = 0x4F, 0x50, 0x08
OP_MISC_DATA, OP_NOOP = 0x07, 0x01
OP_SEARCH_START, OP_SEARCH_STOP, OP_SEARCH_RESULTS, OP_SEARCH_PROGRESS = 0x26, 0x27, 0x28, 0x29

# ---- etiquetas
T_STRING, T_PASSWD_HASH, T_PROTOCOL_VERSION, T_DETAIL_LEVEL, T_CONNSTATE = 0x0000, 0x0001, 0x0002, 0x0004, 0x0005
T_ED2K_ID, T_PASSWD_SALT, T_KAD_ID = 0x0006, 0x000B, 0x0010
T_CLIENT_NAME, T_CLIENT_VERSION = 0x0100, 0x0101
T_STATS_UL_SPEED, T_STATS_DL_SPEED = 0x0200, 0x0201
T_STATS_TOTAL_SRC_COUNT, T_STATS_UL_QUEUE_LEN = 0x0206, 0x0208
T_STATS_ED2K_USERS, T_STATS_KAD_USERS = 0x0209, 0x020A
T_STATS_KAD_NODES = 0x021B
T_PARTFILE, T_PARTFILE_NAME = 0x0300, 0x0301
T_PARTFILE_SIZE_FULL, T_PARTFILE_SIZE_XFER, T_PARTFILE_SIZE_DONE = 0x0303, 0x0304, 0x0306
T_PARTFILE_SPEED, T_PARTFILE_STATUS, T_PARTFILE_PRIO = 0x0307, 0x0308, 0x0309
T_PARTFILE_SOURCE_COUNT, T_PARTFILE_SOURCE_COUNT_XFER = 0x030A, 0x030D
T_PARTFILE_ED2K_LINK, T_PARTFILE_STOPPED, T_PARTFILE_HASH = 0x030E, 0x0317, 0x031E
T_SERVER_NAME, T_SERVER_ADDRESS = 0x0501, 0x0503
T_SEARCHFILE, T_SEARCH_TYPE, T_SEARCH_NAME = 0x0700, 0x0701, 0x0702
T_SEARCH_MIN_SIZE, T_SEARCH_MAX_SIZE, T_SEARCH_FILE_TYPE = 0x0703, 0x0704, 0x0705
T_SEARCH_EXTENSION, T_SEARCH_AVAILABILITY, T_SEARCH_STATUS, T_SEARCH_PARENT = 0x0706, 0x0707, 0x0708, 0x0709
BUSQUEDA_LOCAL, BUSQUEDA_ED2K, BUSQUEDA_KAD = 0, 1, 2
BUSQUEDA_KAD_FIN, BUSQUEDA_LOCAL_FIN = 0xFFFE, 0xFFFF

# ---- tipos de dato
TT_CUSTOM, TT_UINT8, TT_UINT16, TT_UINT32, TT_UINT64, TT_STRING = 1, 2, 3, 4, 5, 6
TT_DOUBLE, TT_IPV4, TT_HASH16, TT_UINT128 = 7, 8, 9, 10

EC_PROTOCOL_VERSION = 0x0204
EC_FLAG_ZLIB, EC_FLAG_UTF8_NUMBERS, EC_FLAG_LARGE_TAG_COUNT = 0x01, 0x02, 0x10

# estados de un archivo parcial (PS_*)
PS_READY, PS_EMPTY, PS_WAITING_FOR_HASH, PS_HASHING, PS_ERROR, PS_INSUFFICIENT = 0, 1, 2, 3, 4, 5
PS_UNKNOWN, PS_PAUSED, PS_COMPLETING, PS_COMPLETE, PS_ALLOCATING = 6, 7, 8, 9, 10


class ECError(Exception):
    pass


class Tag:
    __slots__ = ("name", "type", "data", "children", "taglen")

    def __init__(self, name: int, type_: int, data: bytes = b"", children: list["Tag"] | None = None):
        self.name = name
        self.type = type_
        self.data = data
        self.children = children or []
        self.taglen = 0

    # ---- construcción
    @staticmethod
    def string(name: int, texto: str) -> "Tag":
        return Tag(name, TT_STRING, texto.encode("utf-8") + b"\x00")

    @staticmethod
    def uint(name: int, valor: int) -> "Tag":
        if valor < 0x100:
            return Tag(name, TT_UINT8, struct.pack(">B", valor))
        if valor < 0x10000:
            return Tag(name, TT_UINT16, struct.pack(">H", valor))
        if valor < 0x100000000:
            return Tag(name, TT_UINT32, struct.pack(">I", valor))
        return Tag(name, TT_UINT64, struct.pack(">Q", valor))

    @staticmethod
    def hash16(name: int, hex_: str) -> "Tag":
        return Tag(name, TT_HASH16, bytes.fromhex(hex_))

    # ---- lectura
    @property
    def int(self) -> int:
        if self.type in (TT_UINT8, TT_UINT16, TT_UINT32, TT_UINT64) or (self.type == TT_CUSTOM and len(self.data) <= 8):
            return int.from_bytes(self.data, "big") if self.data else 0
        return 0

    @property
    def str(self) -> str:
        return self.data.split(b"\x00", 1)[0].decode("utf-8", "replace")

    @property
    def hex(self) -> str:
        return self.data.hex().upper()

    def hijo(self, nombre: int) -> "Tag | None":
        for c in self.children:
            if c.name == nombre:
                return c
        return None

    def hijo_int(self, nombre: int, defecto: int = 0) -> int:
        c = self.hijo(nombre)
        return c.int if c is not None else defecto

    def hijo_str(self, nombre: int, defecto: str = "") -> str:
        c = self.hijo(nombre)
        return c.str if c is not None else defecto

    # ---- serialización (números en formato fijo, sin UTF-8)
    def _len_hijos(self) -> int:
        total = 0
        for c in self.children:
            total += 7 + (2 if c.children else 0) + c._calc_taglen()
        return total

    def _calc_taglen(self) -> int:
        return len(self.data) + self._len_hijos()

    def pack(self) -> bytes:
        cabecera = struct.pack(">HBI", (self.name << 1) | (1 if self.children else 0), self.type, self._calc_taglen())
        if self.children:
            cabecera += struct.pack(">H", len(self.children)) + b"".join(c.pack() for c in self.children)
        return cabecera + self.data


class Paquete:
    def __init__(self, opcode: int, tags: list[Tag] | None = None):
        self.opcode = opcode
        self.tags = tags or []

    def pack(self) -> bytes:
        cuerpo = struct.pack(">BH", self.opcode, len(self.tags)) + b"".join(t.pack() for t in self.tags)
        return struct.pack(">II", 0x20, len(cuerpo)) + cuerpo

    def tag(self, nombre: int) -> Tag | None:
        for t in self.tags:
            if t.name == nombre:
                return t
        return None


class _Lector:
    def __init__(self, datos: bytes, flags: int):
        self.d = datos
        self.p = 0
        self.grande = bool(flags & EC_FLAG_LARGE_TAG_COUNT)

    def leer(self, n: int) -> bytes:
        if self.p + n > len(self.d):
            raise ECError("Paquete truncado")
        b = self.d[self.p:self.p + n]
        self.p += n
        return b

    def cuenta(self) -> int:
        n = struct.unpack(">H", self.leer(2))[0]
        if self.grande and n == 0xFFFF:
            n = struct.unpack(">I", self.leer(4))[0]
        return n

    def tag(self) -> Tag:
        nombre, tipo, taglen = struct.unpack(">HBI", self.leer(7))
        hijos: list[Tag] = []
        if nombre & 1:
            n = self.cuenta()
            for _ in range(n):
                hijos.append(self.tag())
        consumido = sum(7 + (2 if c.children else 0) + c.taglen for c in hijos)
        if taglen < consumido:
            raise ECError("Etiqueta mal formada")
        datos = self.leer(taglen - consumido)
        t = Tag(nombre >> 1, tipo, datos, hijos)
        t.taglen = taglen
        return t


def _md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


class ClienteEC:
    """Conexión síncrona con aMule. Usar siempre desde un único hilo."""

    def __init__(self, host: str = "127.0.0.1", puerto: int = 4712, password: str = "", timeout: float = 10.0):
        self.host, self.puerto, self.password, self.timeout = host, puerto, password, timeout
        self.sock: socket.socket | None = None
        self.version = ""

    # ------------------------------------------------------------ conexión
    def conectar(self) -> None:
        self.cerrar()
        s = socket.create_connection((self.host, self.puerto), timeout=self.timeout)
        s.settimeout(self.timeout)
        self.sock = s
        try:
            r = self.peticion(Paquete(OP_AUTH_REQ, [
                Tag.string(T_CLIENT_NAME, "Torrentwolf"),
                Tag.string(T_CLIENT_VERSION, "1.0"),
                Tag.uint(T_PROTOCOL_VERSION, EC_PROTOCOL_VERSION),
            ]))
            if r.opcode == OP_AUTH_FAIL:
                raise ECError("aMule ha rechazado la conexión (versión del protocolo no compatible).")
            if r.opcode != OP_AUTH_SALT:
                raise ECError(f"Respuesta inesperada al iniciar sesión (0x{r.opcode:02X}).")
            sal = r.tag(T_PASSWD_SALT)
            if sal is None:
                raise ECError("aMule no envió la sal de la contraseña.")
            sal_hash = _md5(("%X" % sal.int).encode())
            final = _md5((_md5(self.password.encode("utf-8")) + sal_hash).encode())
            r = self.peticion(Paquete(OP_AUTH_PASSWD, [Tag.hash16(T_PASSWD_HASH, final)]))
            if r.opcode != OP_AUTH_OK:
                raise ECError("Contraseña de control de aMule incorrecta.")
            v = r.tag(T_STRING)
            self.version = v.str if v is not None else ""
        except Exception:
            self.cerrar()
            raise

    def cerrar(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    # ------------------------------------------------------------ transporte
    def _recibir_exacto(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            trozo = self.sock.recv(n - len(buf))  # type: ignore[union-attr]
            if not trozo:
                raise ECError("aMule cerró la conexión.")
            buf += trozo
        return bytes(buf)

    def peticion(self, paquete: Paquete) -> Paquete:
        if self.sock is None:
            raise ECError("No hay conexión con aMule.")
        try:
            self.sock.sendall(paquete.pack())
            flags, longitud = struct.unpack(">II", self._recibir_exacto(8))
            if longitud > 256 * 1024 * 1024:
                raise ECError("Respuesta demasiado grande.")
            cuerpo = self._recibir_exacto(longitud)
        except (OSError, struct.error) as e:
            self.cerrar()
            raise ECError(f"Error de comunicación con aMule: {e}") from e
        if (flags & 0x60) != 0x20:
            raise ECError("Paquete con indicadores no válidos.")
        if flags & EC_FLAG_UTF8_NUMBERS:
            raise ECError("aMule usó números UTF-8 (no se anunció esa capacidad).")
        if flags & EC_FLAG_ZLIB:
            cuerpo = zlib.decompress(cuerpo)
        lector = _Lector(cuerpo, flags)
        opcode = lector.leer(1)[0]
        n = lector.cuenta()
        return Paquete(opcode, [lector.tag() for _ in range(n)])

    # ------------------------------------------------------------ operaciones
    def estado(self) -> dict:
        """Velocidades y estado de conexión eD2K / Kad."""
        r = self.peticion(Paquete(OP_STAT_REQ, [Tag.uint(T_DETAIL_LEVEL, 0)]))
        out = {"bajada": 0, "subida": 0, "ed2k": "desconectado", "kad": "desconectado", "alto_id": False,
               "servidor": "", "kad_nodos": 0, "fuentes": 0, "cola_subida": 0, "usuarios_ed2k": 0, "usuarios_kad": 0}
        t = r.tag(T_STATS_DL_SPEED)
        out["bajada"] = t.int if t else 0
        t = r.tag(T_STATS_UL_SPEED)
        out["subida"] = t.int if t else 0
        t = r.tag(T_STATS_TOTAL_SRC_COUNT)
        out["fuentes"] = t.int if t else 0
        t = r.tag(T_STATS_UL_QUEUE_LEN)
        out["cola_subida"] = t.int if t else 0
        t = r.tag(T_STATS_KAD_NODES)
        out["kad_nodos"] = t.int if t else 0
        t = r.tag(T_STATS_ED2K_USERS)
        out["usuarios_ed2k"] = t.int if t else 0
        t = r.tag(T_STATS_KAD_USERS)
        out["usuarios_kad"] = t.int if t else 0
        c = r.tag(T_CONNSTATE)
        if c is not None:
            v = c.int
            if v & 0x01:
                out["ed2k"] = "conectado"
            elif v & 0x02:
                out["ed2k"] = "conectando"
            if v & 0x04:
                out["kad"] = "firewalled" if v & 0x08 else "conectado"
            elif v & 0x10:
                out["kad"] = "iniciando"
            ident = c.hijo_int(T_ED2K_ID)
            out["alto_id"] = ident >= 0x1000000
            srv = c.hijo(0x0500)  # EC_TAG_SERVER
            if srv is not None:
                out["servidor"] = srv.hijo_str(T_SERVER_NAME) or srv.hijo_str(T_SERVER_ADDRESS)
        return out

    def descargas(self) -> list[dict]:
        r = self.peticion(Paquete(OP_GET_DLOAD_QUEUE))
        lista = []
        for t in r.tags:
            if t.name != T_PARTFILE:
                continue
            h = t.hijo(T_PARTFILE_HASH)
            lista.append({
                "hash": h.hex if h is not None else "",
                "nombre": t.hijo_str(T_PARTFILE_NAME),
                "tam": t.hijo_int(T_PARTFILE_SIZE_FULL),
                "hecho": t.hijo_int(T_PARTFILE_SIZE_DONE),
                "velocidad": t.hijo_int(T_PARTFILE_SPEED),
                "estado": t.hijo_int(T_PARTFILE_STATUS),
                "parado": t.hijo_int(T_PARTFILE_STOPPED) != 0,
                "fuentes": t.hijo_int(T_PARTFILE_SOURCE_COUNT),
                "fuentes_activas": t.hijo_int(T_PARTFILE_SOURCE_COUNT_XFER),
                "enlace": t.hijo_str(T_PARTFILE_ED2K_LINK),
            })
        return lista

    def _comando(self, paquete: Paquete) -> tuple[bool, str]:
        r = self.peticion(paquete)
        msg = ""
        for t in r.tags:
            if t.type == TT_STRING:
                msg = t.str
                break
        return r.opcode != OP_FAILED, msg

    def añadir_enlace(self, enlace: str) -> tuple[bool, str]:
        return self._comando(Paquete(OP_ADD_LINK, [Tag.string(T_STRING, enlace)]))

    def _con_hash(self, opcode: int, hash_hex: str) -> tuple[bool, str]:
        return self._comando(Paquete(opcode, [Tag.hash16(T_PARTFILE, hash_hex)]))

    def pausar(self, hash_hex: str):
        return self._con_hash(OP_PARTFILE_PAUSE, hash_hex)

    def reanudar(self, hash_hex: str):
        return self._con_hash(OP_PARTFILE_RESUME, hash_hex)

    def cancelar(self, hash_hex: str):
        return self._con_hash(OP_PARTFILE_DELETE, hash_hex)

    def conectar_redes(self):
        return self._comando(Paquete(OP_CONNECT))

    def desconectar_redes(self):
        return self._comando(Paquete(OP_DISCONNECT))

    def apagar(self):
        try:
            self._comando(Paquete(OP_SHUTDOWN))
        except ECError:
            pass

    # ------------------------------------------------------------- búsqueda
    def buscar(self, texto: str, red: int = BUSQUEDA_ED2K, tipo_archivo: str = "", min_tam: int = 0,
               max_tam: int = 0, min_fuentes: int = 0) -> tuple[bool, str]:
        """Inicia una búsqueda (sustituye a la anterior). red: BUSQUEDA_ED2K (servidores) o BUSQUEDA_KAD."""
        hijos = [Tag.string(T_SEARCH_NAME, texto), Tag.string(T_SEARCH_FILE_TYPE, tipo_archivo)]
        if min_fuentes:
            hijos.append(Tag.uint(T_SEARCH_AVAILABILITY, min_fuentes))
        if min_tam:
            hijos.append(Tag.uint(T_SEARCH_MIN_SIZE, min_tam))
        if max_tam:
            hijos.append(Tag.uint(T_SEARCH_MAX_SIZE, max_tam))
        t = Tag.uint(T_SEARCH_TYPE, red)
        t.children = hijos
        return self._comando(Paquete(OP_SEARCH_START, [t]))

    def parar_busqueda(self) -> None:
        self.peticion(Paquete(OP_SEARCH_STOP))

    def progreso_busqueda(self) -> int:
        r = self.peticion(Paquete(OP_SEARCH_PROGRESS))
        t = r.tag(T_SEARCH_STATUS)
        return t.int if t is not None else 0

    def resultados_busqueda(self) -> list[dict]:
        r = self.peticion(Paquete(OP_SEARCH_RESULTS))
        vistos: dict[str, dict] = {}
        for t in r.tags:
            if t.name != T_SEARCHFILE or t.hijo(T_SEARCH_PARENT) is not None:
                continue
            h = t.hijo(T_PARTFILE_HASH)
            nombre = t.hijo_str(T_PARTFILE_NAME)
            if h is None or not nombre:
                continue
            fila = {"hash": h.hex, "nombre": nombre, "tam": t.hijo_int(T_PARTFILE_SIZE_FULL),
                    "fuentes": t.hijo_int(T_PARTFILE_SOURCE_COUNT),
                    "completas": t.hijo_int(T_PARTFILE_SOURCE_COUNT_XFER)}
            if fila["hash"] not in vistos or fila["fuentes"] > vistos[fila["hash"]]["fuentes"]:
                vistos[fila["hash"]] = fila
        return sorted(vistos.values(), key=lambda f: (-f["fuentes"], f["nombre"].lower()))
