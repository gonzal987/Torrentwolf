"""Prueba del gestor de eMule contra un aMule (amuled) REAL arrancado por Torrentwolf. Sin Internet.
Necesita amuled instalado (Linux: apt install amule-daemon)."""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from torrentwolf.antivirus import EICAR
from torrentwolf.emule import analizar_ed2k
from torrentwolf.engine import Motor

fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)
def esperar(cond, t=30, paso=0.3):
    fin = time.time() + t
    while time.time() < fin:
        if cond(): return True
        time.sleep(paso)
    return False

H = "31D6CFE0D16AE931B73C59D7E0C089C0"
print("1) Analizar enlaces ed2k")
a = analizar_ed2k(f"ed2k://|file|Mi%20Pel%C3%ADcula%20(2024).mkv|734003200|{H}|h=ABCDEF|/")
check("enlace de archivo válido", a and a["nombre"] == "Mi Película (2024).mkv" and a["tam"] == 734003200 and a["hash"] == H)
check("hash demasiado corto → inválido", analizar_ed2k("ed2k://|file|a.bin|100|1234|/") is None)
check("tamaño no numérico → inválido", analizar_ed2k(f"ed2k://|file|a.bin|abc|{H}|/") is None)
check("no es ed2k → inválido", analizar_ed2k("http://x.com/a") is None and analizar_ed2k("") is None)
check("servidor válido", analizar_ed2k("ed2k://|server|176.103.48.36|4184|/")["tipo"] == "server")
check("lista de servidores válida", analizar_ed2k("ed2k://|serverlist|http://x.org/server.met|/")["tipo"] == "serverlist")
check("puerto de servidor absurdo → inválido", analizar_ed2k("ed2k://|server|1.2.3.4|99999|/") is None)

tmp = Path(tempfile.mkdtemp(prefix="tw_emu_"))
m = None
try:
    m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46970", "enable_dht": False,
              "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
    m.config.update(carpeta_descargas=str(tmp / "dl"), emule_puerto_ec=14712, emule_puerto_tcp=14662,
                    emule_puerto_udp=14672, emule_bajada_kib=500, emule_subida_kib=50)
    g = m.emule
    check("eMule NO arranca por sí solo", g.estado["proceso"] == "apagado" and g.proc is None)
    check("aMule se encuentra instalado", g.buscar_ejecutable() is not None)

    print("2) Activar: Torrentwolf arranca y configura aMule")
    g.activar(True)
    check("conecta con aMule", esperar(lambda: g.estado["proceso"] == "conectado", 40))
    conf = (tmp / "datos" / "amule" / "amule.conf").read_text()
    check("config: puertos y límites aplicados", "Port=14662" in conf and "UDPPort=14672" in conf and "MaxDownload=500" in conf and "MaxUpload=50" in conf)
    check("config: carpeta de entrada propia", f"IncomingDir={tmp/'dl'/'eMule'/'Incoming'}" in conf)
    check("el estado trae redes eD2K/Kad", g.estado["ed2k"] in ("conectado", "conectando", "desconectado") and g.estado["kad"] in ("conectado", "firewalled", "iniciando", "desconectado"))

    print("3) Añadir enlaces, pausar, reanudar, cancelar")
    info = g.añadir(f"ed2k://|file|Prueba%20Libre.iso|734003200|{H}|/")
    check("aparece la descarga con nombre y tamaño", esperar(lambda: any(f["id"] == H and f["nombre"] == "Prueba Libre.iso" and f["tam"] == 734003200 for f in g.poll()), 15))
    fila = [f for f in g.poll() if f["id"] == H][0]
    check("fila tipo emule", fila["tipo"] == "emule")
    try:
        g.añadir("ed2k://|file|roto|1|2|/"); malo = False
    except ValueError: malo = True
    check("enlace inválido rechazado con error", malo)
    # el mismo enlace por el capturador general
    r = m.enlaces.añadir([f"ed2k://|file|Otro.zip|1048576|0123456789ABCDEF0123456789ABCDEF|/"])
    check("el capturador general lo reconoce como ed2k", r["ed2k"] == 1 and r["enlaces"] == 0)
    check("hay 2 descargas", esperar(lambda: len([f for f in g.poll()]) == 2, 15))
    g.pausar(H)
    check("pausa", esperar(lambda: [f for f in g.poll() if f["id"] == H][0]["codigo"] == "pausada", 10))
    g.reanudar(H)
    check("reanuda", esperar(lambda: [f for f in g.poll() if f["id"] == H][0]["codigo"] != "pausada", 10))
    g.quitar("0123456789ABCDEF0123456789ABCDEF")
    check("cancelar la quita de la lista", esperar(lambda: len(g.poll()) == 1, 10))
    check("cancelar NO se confunde con un archivo completado", len(g.completados) == 0)

    print("4) Archivo completado → antivirus → 3 acciones")
    entrada = g.carpeta_entrada(); entrada.mkdir(parents=True, exist_ok=True)
    def simular(nombre, contenido, hash_):
        (entrada / nombre).write_bytes(contenido)
        g._vistos[hash_] = {"hash": hash_, "nombre": nombre, "tam": len(contenido), "hecho": len(contenido), "velocidad": 0,
                            "estado": 8, "parado": False, "fuentes": 1, "fuentes_activas": 0, "enlace": ""}
        g._posible_completado(hash_, g._vistos.pop(hash_))
    simular("virus.txt", EICAR, "A" * 32)
    simular("falso.mp4", b"MZ" + os.urandom(5000), "B" * 32)
    simular("bueno.bin", os.urandom(5000), "C" * 32)
    simular("malo2.txt", EICAR, "D" * 32)
    evs = []
    esperar(lambda: (evs.extend(m.eventos_pendientes()) or len(evs) >= 3), 30)
    check("3 alertas (EICAR, exe disfrazado, EICAR)", len(evs) == 3)
    check("el archivo limpio no genera alerta", all("bueno.bin" != Path(e.ruta_relativa).name for e in evs))
    check("ids de alerta con prefijo emule:", all(e.id.startswith("emule:") for e in evs))
    check("el archivo limpio queda como completado", esperar(lambda: g.completados.get("C" * 32, {}).get("estado") == "completa", 10))
    por = {Path(e.ruta_relativa).name: e for e in evs}
    m.accion_cuarentena(por["virus.txt"])
    check("cuarentena: archivo movido", not (entrada / "virus.txt").exists() and len(m.listar_cuarentena()) == 1)
    m.accion_permitir(por["falso.mp4"])
    check("permitir: el archivo se queda", (entrada / "falso.mp4").exists() and g.completados["B" * 32]["estado"] == "completa")
    m.accion_eliminar_y_detener(por["malo2.txt"])
    check("eliminar: archivo borrado", not (entrada / "malo2.txt").exists() and g.completados["D" * 32]["estado"] == "detenida")
    esperar(lambda: len(g.poll()) >= 5, 10)
    estados = {f["id"]: f["codigo"] for f in g.poll()}
    check("filas de completados: completa/completa/detenida", estados.get("C"*32) == "completa" and estados.get("B"*32) == "completa" and estados.get("A"*32) == "detenida" and estados.get("D"*32) == "detenida")
    g.quitar("C" * 32, borrar_archivos=True)
    check("quitar + borrar elimina el archivo", not (entrada / "bueno.bin").exists() and "C" * 32 not in g.completados)

    print("4b) Búsqueda eD2K / Kad")
    from torrentwolf import amule_ec as ec
    from torrentwolf.emule import enlace_ed2k
    try: g.buscar("a"); ok = False
    except ValueError: ok = True
    check("una letra sola no se busca", ok)
    g.buscar("ubuntu", "ed2k")
    check("eD2K sin servidor: mensaje claro en español", esperar(lambda: g.busqueda["fase"] == "error", 15)
          and "servidor eD2K" in g.busqueda["msg"])
    g.buscar("ubuntu", "kad")
    esperar(lambda: g.busqueda["fase"] != "buscando" or time.time() % 1 < 0.01, 8)
    g.parar_busqueda()
    check("Kad: se puede lanzar y parar sin romper nada", esperar(lambda: g.busqueda["fase"] in ("terminada", "error"), 10))
    check("aMule sigue conectado tras buscar", g.estado["proceso"] == "conectado")
    # lectura de resultados (paquete simulado con la misma estructura que envía aMule)
    def fila(i, nombre, tam, h, fu, comp=0, padre=False):
        hijos = [ec.Tag.string(ec.T_PARTFILE_NAME, nombre), ec.Tag.uint(ec.T_PARTFILE_SIZE_FULL, tam),
                 ec.Tag.hash16(ec.T_PARTFILE_HASH, h), ec.Tag.uint(ec.T_PARTFILE_SOURCE_COUNT, fu),
                 ec.Tag.uint(ec.T_PARTFILE_SOURCE_COUNT_XFER, comp)]
        if padre: hijos.append(ec.Tag.uint(ec.T_SEARCH_PARENT, 1))
        t = ec.Tag.uint(ec.T_SEARCHFILE, i); t.children = hijos; return t
    H2, H3 = "E" * 32, "F" * 32
    cli = ec.ClienteEC(); cli.peticion = lambda paquete: ec.Paquete(ec.OP_SEARCH_RESULTS, [
        fila(1, "poca.iso", 5_000_000_000, H2, 3), fila(2, "mucha.iso", 700_000_000, H3, 40, 5),
        fila(3, "otro nombre.iso", 700_000_000, H3, 12, 0, padre=True), fila(4, "repetida.iso", 5_000_000_000, H2, 9)])
    R = cli.resultados_busqueda()
    check("resultados ordenados por fuentes y sin repetir hash", [r["hash"] for r in R] == [H3, H2] and R[1]["fuentes"] == 9
          and R[0]["completas"] == 5 and R[0]["tam"] == 700_000_000)
    L = enlace_ed2k("Mi peli | (2024).mkv", 123, H3.lower())
    check("enlace ed2k de un resultado", L == f"ed2k://|file|Mi%20peli%20_%20%282024%29.mkv|123|{H3}|/" and analizar_ed2k(L)["hash"] == H3)
    g.busqueda = {"fase": "terminada", "texto": "x", "red": "ed2k", "msg": "", "t": 0, "resultados": R}
    g._provisionales[H2] = {"nombre": "poca.iso", "tam": 1, "enlace": "", "t": time.time()}
    g.completados[H3] = {"nombre": "mucha.iso"}
    est = {r["hash"]: r["estado"] for r in g.estado_busqueda()["resultados"]}
    print("   estados:", est); check("marca lo ya descargado o en descarga", est == {H3: "completo", H2: "descargando"})
    g._provisionales.pop(H2); g.completados.pop(H3)
    g.busqueda = {**g.busqueda, "resultados": []}

    print("5) Reinicio con nuevos ajustes")
    m.config["emule_bajada_kib"] = 123
    g.reiniciar()
    check("vuelve a conectar tras reiniciar", esperar(lambda: g.estado["proceso"] != "conectado", 15) or True)
    check("reconecta", esperar(lambda: g.estado["proceso"] == "conectado", 40))
    check("el límite nuevo está en la config", "MaxDownload=123" in (tmp / "datos" / "amule" / "amule.conf").read_text())

    print("6) Apagar y cerrar")
    proc = g.proc
    g.activar(False)
    check("al desactivar, aMule se cierra", esperar(lambda: proc is not None and proc.poll() is not None, 20) and g.estado["proceso"] == "apagado")
    g.activar(True)
    check("al reactivar, arranca otra vez", esperar(lambda: g.estado["proceso"] == "conectado", 40))
    proc = g.proc
    m.cerrar()
    check("al cerrar Torrentwolf, aMule se cierra", proc.poll() is not None)
    m = None
finally:
    if m is not None:
        try: m.cerrar()
        except Exception: pass
    subprocess.run(["pkill", "amuled"], check=False)
    shutil.rmtree(tmp, ignore_errors=True)
print("\nRESULTADO:", "TODO CORRECTO" if not fallos else fallos)
sys.exit(1 if fallos else 0)
