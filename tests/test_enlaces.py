"""Prueba del capturador/gestor de enlaces con un servidor HTTP local (sin Internet)."""
import hashlib, os, shutil, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from torrentwolf.antivirus import EICAR
from torrentwolf.enlaces import extraer_enlaces
from torrentwolf.engine import Motor

DATOS = os.urandom(6_000_000)
ARCHIVOS = {"/grande.bin": DATOS, "/virus.txt": EICAR, "/falso.mp4": b"MZ" + os.urandom(40_000), "/virus2.txt": EICAR}
LENTO = {"on": False}

class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/pagina":
            cuerpo = b"<html><body>Espera 30 s y resuelve el captcha</body></html>"
            self.send_response(200); self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(cuerpo))); self.end_headers(); self.wfile.write(cuerpo); return
        if self.path == "/redir":
            self.send_response(302); self.send_header("Location", "/con_cd"); self.send_header("Content-Length", "0"); self.end_headers(); return
        if self.path == "/norango":
            datos = ARCHIVOS["/grande.bin"][:800_000]
        elif self.path == "/con_cd":
            datos = ARCHIVOS["/grande.bin"][:300_000]
        elif self.path in ARCHIVOS:
            datos = ARCHIVOS[self.path]
        else:
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        rango = self.headers.get("Range") if self.path != "/norango" else None
        ini, fin, estado = 0, len(datos) - 1, 200
        if rango:
            a, b = rango.replace("bytes=", "").split("-")
            ini = int(a); fin = int(b) if b else len(datos) - 1; estado = 206
        trozo = datos[ini:fin + 1]
        self.send_response(estado)
        self.send_header("Content-Type", "application/octet-stream")
        if self.path in ("/con_cd",):
            self.send_header("Content-Disposition", 'attachment; filename="Mi Pelicula (2024).bin"')
        if estado == 206:
            self.send_header("Content-Range", f"bytes {ini}-{fin}/{len(datos)}")
        self.send_header("Content-Length", str(len(trozo))); self.end_headers()
        try:
            for i in range(0, len(trozo), 65536):
                self.wfile.write(trozo[i:i + 65536])
                if LENTO["on"]: time.sleep(0.25)
        except (BrokenPipeError, ConnectionResetError): pass

def esperar(cond, t=30, motor=None):
    fin = time.time() + t
    while time.time() < fin:
        motor.enlaces.poll()
        if cond(): return True
        time.sleep(0.2)
    return False

def main():
    tmp = Path(tempfile.mkdtemp(prefix="tw_enl_")); fallos = []
    def check(n, ok):
        print(("  OK    " if ok else "  FALLO ") + n)
        if not ok: fallos.append(n)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); puerto = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{puerto}"
    try:
        print("1) Extraer enlaces de un texto")
        txt = f"mira esto: {base}/a.zip, y también (https://mega.nz/file/abc#key). magnet:?xt=urn:btih:{'a'*40}&dn=x\n{base}/a.zip"
        l = extraer_enlaces(txt)
        check("encuentra 3 enlaces sin repetir", len(l) == 3)
        check("no se queda con la coma final", l[0] == f"{base}/a.zip")
        check("detecta el magnet", l[2].startswith("magnet:?xt=urn:btih:"))

        m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46990",
                  "enable_dht": False, "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
        m.config["carpeta_descargas"] = str(tmp / "dl"); m.config["enlaces_conexiones"] = 8
        m.config["av_ejecutables"] = True
        g = m.enlaces

        print("2) Descarga en 8 trozos")
        r = g.añadir([f"{base}/grande.bin"])
        check("enlace añadido", r["enlaces"] == 1)
        e = list(g.enlaces.values())[0]
        check("completa", esperar(lambda: e.estado == "completa", 40, m))
        check("archivo idéntico (sha256)", e.ruta.exists() and hashlib.sha256(e.ruta.read_bytes()).hexdigest() == hashlib.sha256(DATOS).hexdigest())
        check("usó varios trozos", len(e.segmentos) == 8)
        check("sin restos .twpart", not Path(str(e.ruta) + ".twpart").exists())

        print("3) Repetidos, nombre por cabecera y redirección")
        check("el mismo enlace no se duplica", g.añadir([f"{base}/grande.bin"])["repetidos"] == 1)
        g.añadir([f"{base}/redir"]); e2 = [x for x in g.enlaces.values() if x.url.endswith("/redir")][0]
        check("completa tras redirección", esperar(lambda: e2.estado == "completa", 20, m))
        check("nombre sacado de Content-Disposition", e2.nombre == "Mi Pelicula (2024).bin")

        print("4) Servidor sin rangos")
        g.añadir([f"{base}/norango"]); e3 = [x for x in g.enlaces.values() if x.url.endswith("/norango")][0]
        check("completa en una sola conexión", esperar(lambda: e3.estado == "completa", 20, m) and e3.ruta.stat().st_size == 800_000)

        print("5) Página web (no archivo directo)")
        g.añadir([f"{base}/pagina"]); e4 = [x for x in g.enlaces.values() if x.url.endswith("/pagina")][0]
        check("se detecta como página y no se descarga", esperar(lambda: e4.estado == "pagina", 15, m))
        check("404 da un error claro", (g.añadir([f"{base}/nada"]), [x for x in g.enlaces.values() if x.url.endswith("/nada")][0])[1] is not None
              and esperar(lambda: [x for x in g.enlaces.values() if x.url.endswith("/nada")][0].estado == "error", 15, m))

        print("6) Pausar y reanudar")
        LENTO["on"] = True
        shutil.rmtree(e.carpeta, ignore_errors=True); g.quitar(e.id)
        g.añadir([f"{base}/grande.bin"]); e5 = [x for x in g.enlaces.values() if x.url.endswith("/grande.bin")][0]
        esperar(lambda: e5.hecho > 600_000, 20, m)
        g.pausar(e5.id)
        check("queda pausada", esperar(lambda: e5.estado == "pausada", 15, m))
        hecho_pausa = e5.hecho
        check("hay progreso parcial guardado", 0 < hecho_pausa < len(DATOS) and Path(str(e5.ruta) + ".twpart.json").exists())
        LENTO["on"] = False
        g.reanudar(e5.id)
        check("reanuda y termina", esperar(lambda: e5.estado == "completa", 40, m))
        check("archivo reanudado idéntico", hashlib.sha256(e5.ruta.read_bytes()).hexdigest() == hashlib.sha256(DATOS).hexdigest())

        print("7) Antivirus: EICAR y ejecutable disfrazado, con las 3 acciones")
        g.añadir([f"{base}/virus.txt", f"{base}/falso.mp4"])
        evs = []
        esperar(lambda: (evs.extend(m.eventos_pendientes()) or len(evs) >= 2), 20, m)
        check("dos alertas generadas", len(evs) == 2)
        por = {Path(x.ruta_relativa).name: x for x in evs}
        check("alertas con id de enlace", all(x.id.startswith("enlace:") for x in evs))
        v = por["virus.txt"]
        m.accion_cuarentena(v)
        check("EICAR a cuarentena", not Path(v.ruta_completa).exists() and len(m.listar_cuarentena()) == 1)
        f = por["falso.mp4"]
        m.accion_permitir(f)
        check("permitido: el archivo se queda", Path(f.ruta_completa).exists())
        g.añadir([f"{base}/virus2.txt"])
        evs2 = []
        esperar(lambda: (evs2.extend(m.eventos_pendientes()) or len(evs2) >= 1), 20, m)
        check("nueva alerta para otro enlace con EICAR", len(evs2) == 1)
        m.accion_eliminar_y_detener(evs2[0])
        e6 = g.enlaces["enlace_dummy"] if False else [x for x in g.enlaces.values() if x.url.endswith("virus2.txt")][0]
        check("eliminado y detenido", not Path(evs2[0].ruta_completa).exists() and e6.estado == "detenida")

        print("8) Guardar y restaurar")
        m.cerrar()
        m2 = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46991", "enable_dht": False,
                   "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
        check("la lista de enlaces se restaura", len(m2.enlaces.enlaces) >= 6)
        m2.cerrar()
    finally:
        srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    print("\nRESULTADO:", "TODO CORRECTO" if not fallos else fallos)
    return 1 if fallos else 0

if __name__ == "__main__":
    sys.exit(main())
