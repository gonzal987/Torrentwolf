"""Prueba de la descarga de aMule portátil y de las listas server.met / nodes.dat (servidor local, sin Internet)."""
import http.server, io, os, sys, tempfile, threading, time, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["TORRENTWOLF_PRUEBAS"] = "1"
from torrentwolf import amule_portatil as ap
from torrentwolf.engine import Motor

fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

def zip_bytes(nombres):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n in nombres: z.writestr(n, b"x" * 100)
    return b.getvalue()

CONTENIDO = {"/ok.zip": zip_bytes(["amule-portable-x64/bin/amuled.exe", "amule-portable-x64/bin/amule.exe"]),
             "/sin.zip": zip_bytes(["otra/cosa.txt"]),
             "/mal.zip": zip_bytes(["../fuera.txt", "bin/amuled.exe"]),
             "/roto.zip": b"esto no es un zip",
             "/server.met": b"\x0e" + b"s" * 40, "/nodes.dat": b"n" * 200, "/corto.dat": b"n"}

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        d = CONTENIDO.get(self.path.split("?")[0])
        if d is None: self.send_error(404); return
        self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
U = f"http://127.0.0.1:{srv.server_port}"
tmp = Path(tempfile.mkdtemp(prefix="tw_port_"))

print("1) Zip portátil")
check("nombre del zip según el procesador", ap.nombre_zip().startswith("aMule-") and ap.nombre_zip().endswith(".zip"))
avance = []
exe = ap.instalar_portatil(tmp / "a", lambda h, t: avance.append((h, t)), url=U + "/ok.zip")
check("encuentra amuled.exe dentro del zip", exe.endswith("amuled.exe") and Path(exe).is_file())
check("informa del progreso", bool(avance) and avance[-1][0] == avance[-1][1])
check("no deja el zip temporal", not (tmp / "a" / "descarga.zip.tmp").exists())
check("buscar_demonio lo vuelve a encontrar", ap.buscar_demonio(tmp / "a") == exe)
for ruta, texto in (("/sin.zip", "no contiene"), ("/mal.zip", "no permitidas"), ("/roto.zip", "dañado"), ("/no.zip", "No se pudo")):
    try:
        ap.instalar_portatil(tmp / "b", url=U + ruta); ok = False
    except Exception as e:
        ok = texto in str(e)
    check(f"error legible: {ruta}", ok)
check("un zip con rutas peligrosas no escribe fuera", not (tmp / "fuera.txt").exists() and not (tmp / "b" / ".." / "fuera.txt").exists())

print("2) Listas de servidores y nodos")
ap.URLS_SERVIDORES[:] = [U + "/server.met"]; ap.URLS_NODOS[:] = [U + "/nodes.dat"]
r = ap.preparar_listas(tmp / "cfg")
check("baja server.met y nodes.dat", r == {"servidores": True, "nodos": True} and (tmp / "cfg" / "nodes.dat").stat().st_size == 200)
t0 = (tmp / "cfg" / "nodes.dat").stat().st_mtime
CONTENIDO["/nodes.dat"] = b"z" * 300; time.sleep(0.05)
ap.preparar_listas(tmp / "cfg")
check("si están recientes no se vuelven a bajar", (tmp / "cfg" / "nodes.dat").stat().st_size == 200)
old = time.time() - 9 * 86400; os.utime(tmp / "cfg" / "nodes.dat", (old, old))
ap.preparar_listas(tmp / "cfg")
check("si son viejas se actualizan", (tmp / "cfg" / "nodes.dat").stat().st_size == 300)
ap.URLS_NODOS[:] = [U + "/corto.dat"]; os.utime(tmp / "cfg" / "nodes.dat", (old, old))
r = ap.preparar_listas(tmp / "cfg")
check("una lista corrupta no sustituye a la buena", r["nodos"] and (tmp / "cfg" / "nodes.dat").stat().st_size == 300)
ap.URLS_NODOS[:] = [U + "/nada.dat"]
check("sin Internet no rompe nada", ap.preparar_listas(tmp / "cfg2") == {"servidores": True, "nodos": False})

print("3) Gestor: descarga automática")
m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46971", "enable_dht": False,
          "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
try:
    g = m.emule
    check("las pruebas no arrancan aMule solas", g.estado["proceso"] == "apagado")
    g.activar(False)
    ap.url_zip = lambda: U + "/ok.zip"
    g._instalar_en_segundo_plano()
    ok = False
    for _ in range(60):
        if g.buscar_ejecutable() and not g._instalando: ok = True; break
        time.sleep(0.1)
    check("tras bajar aMule el gestor lo encuentra solo", ok and "aMule_portatil" in g.buscar_ejecutable())
    ap.url_zip = lambda: U + "/roto.zip"
    shutil_target = g.carpeta_portatil()
    import shutil; shutil.rmtree(shutil_target)
    g._instalar_en_segundo_plano()
    for _ in range(60):
        if not g._instalando: break
        time.sleep(0.1)
    check("si falla, guarda el motivo", "dañado" in g._fallo_instalacion)
    g.reintentar()
    check("reintentar limpia el fallo", g._fallo_instalacion == "")
finally:
    m.cerrar()
print("4) Siempre en segundo plano")
from torrentwolf.emule import GestorEmule
d = tmp / "bin"; d.mkdir(); (d / "amule.exe").write_text("x"); (d / "amuled.exe").write_text("x")
check("si eligen amule.exe usa amuled.exe", GestorEmule.preferir_demonio(str(d / "amule.exe")) == str(d / "amuled.exe"))
check("amuled.exe se queda igual", GestorEmule.preferir_demonio(str(d / "amuled.exe")) == str(d / "amuled.exe"))
(d / "amuled.exe").unlink()
check("sin amuled.exe no cambia nada", GestorEmule.preferir_demonio(str(d / "amule.exe")) == str(d / "amule.exe"))
print("\nRESULTADO:", "TODO CORRECTO" if not fallos else f"{len(fallos)} FALLOS: {fallos}")
sys.exit(1 if fallos else 0)
