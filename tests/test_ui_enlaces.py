"""Prueba de la interfaz del capturador (pantalla virtual). Uso: DISPLAY=:99 python tests/test_ui_enlaces.py CARPETA_CAPTURAS"""
import shutil, subprocess, sys, tempfile, threading, time
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import test_enlaces as T
import customtkinter as ctk
from torrentwolf.engine import Motor
from torrentwolf.ui import App

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
def bombear(app, s):
    fin = time.time() + s
    while time.time() < fin: app.update(); time.sleep(0.03)
def cap(app, n): bombear(app, 0.6); subprocess.run(["import", "-window", "root", str(OUT / n)], check=False)
def boton(w, texto):
    for h in w.winfo_children():
        if isinstance(h, ctk.CTkButton) and h.cget("text") == texto: return h
        r = boton(h, texto)
        if r: return r
fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

srv = ThreadingHTTPServer(("127.0.0.1", 0), T.H); base = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = Path(tempfile.mkdtemp(prefix="tw_uie_"))
m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46995", "enable_dht": False,
          "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
m.config["carpeta_descargas"] = str(tmp / "dl")
app = App(m); app.geometry("1120x720+0+0"); bombear(app, 1.5)
app.mostrar("enlaces"); cap(app, "e01_vacio.png")

print("1) Vigilante del portapapeles")
T.LENTO["on"] = True
app.clipboard_clear(); app.clipboard_append(f"Mira este archivo: {base}/grande.bin gracias"); bombear(app, 2.5)
check("aparece el aviso de enlace detectado", hasattr(app, "banner") and app.banner.winfo_ismapped())
cap(app, "e02_banner.png")
boton(app.banner, "Descargar").invoke(); bombear(app, 2.5)
check("el enlace se añadió y aparece una tarjeta", len(app.tarjetas_e) == 1)
cap(app, "e03_descargando.png")
check("el aviso desaparece", not app.banner.winfo_ismapped())
app.clipboard_clear(); app.clipboard_append(f"Mira este archivo: {base}/grande.bin gracias"); bombear(app, 2.5)
check("un enlace ya añadido no vuelve a avisar", not app.banner.winfo_ismapped())

print("2) Pegar varios enlaces (virus, página, magnet)")
app.clipboard_clear(); app.clipboard_append(f"{base}/virus.txt\n{base}/pagina\nmagnet:?xt=urn:btih:{'b'*40}&dn=prueba"); bombear(app, 0.5)
app.pegar_enlaces(); bombear(app, 0.8)
d = [w for w in app.winfo_children() if w.winfo_class() == "Toplevel"][-1]
check("el diálogo detecta 3 enlaces", "3 enlaces" in d.l_cuenta.cget("text"))
cap(app, "e04_dialogo.png")
d.aceptar(); bombear(app, 3)
check("el magnet pasó a la sección de torrents", len(m.descargas) == 1)
check("los 2 enlaces directos se añadieron (+grande.bin = 3)", len(app.tarjetas_e) == 3)
cap(app, "e05_lista.png")

print("3) Alerta del antivirus para un enlace directo")
fin = time.time() + 30
while time.time() < fin and not (app._alerta_abierta and app._alerta_abierta.winfo_exists()): bombear(app, 0.3)
a = app._alerta_abierta
check("sale la alerta de 3 opciones", a is not None and a.winfo_exists())
if a:
    cap(app, "e06_alerta.png")
    check("la alerta menciona el enlace", "Enlace directo" in a.ev.torrent)
    boton(a, "Poner en cuarentena").invoke(); bombear(app, 2)
check("el archivo EICAR está en cuarentena", len(m.listar_cuarentena()) == 1)

T.LENTO["on"] = False
bombear(app, 6)
app.mostrar("enlaces"); cap(app, "e07_final.png")
app.mostrar("ajustes")
app._vistas_scroll = None
cap(app, "e08_ajustes_top.png")
v = app.vistas["ajustes"]; v._parent_canvas.yview_moveto(1.0); cap(app, "e09_ajustes_enlaces.png")
app.cambiar_tema("claro"); app.mostrar("enlaces"); cap(app, "e10_claro.png")
m.cerrar(); app.destroy(); srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
print("RESULTADO:", "TODO CORRECTO" if not fallos else fallos); sys.exit(1 if fallos else 0)
