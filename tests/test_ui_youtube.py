"""Prueba de la interfaz de YouTube (pantalla virtual). Uso: DISPLAY=:99 python tests/test_ui_youtube.py CARPETA_CAPTURAS"""
import os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
os.environ["TORRENTWOLF_PRUEBAS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import test_youtube as T
import customtkinter as ctk
from torrentwolf.engine import Motor
from torrentwolf.ui import App
from torrentwolf.i18n import tr as ctk_tr

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="tw_uiy_cap_")); OUT.mkdir(parents=True, exist_ok=True)
def bombear(app, s):
    fin = time.time() + s
    while time.time() < fin: app.update(); time.sleep(0.03)
def cap(app, n): bombear(app, 0.6); subprocess.run(["import", "-window", "root", str(OUT / n)], check=False)
def boton(w, texto):
    for h in w.winfo_children():
        if isinstance(h, ctk.CTkButton) and h.cget("text") == texto: return h
        r = boton(h, texto)
        if r: return r
def esperar(app, cond, t):
    fin = time.time() + t
    while time.time() < fin:
        app.update()
        if cond(): return True
        time.sleep(0.05)
    return False
fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

tmp = Path(tempfile.mkdtemp(prefix="tw_uiy_"))
corto, grande = tmp / "corto.mp4", tmp / "grande.mp4"
T.hacer_video(corto, 3, 300); T.hacer_video(grande, 40, 900)
T.ARCHIVOS["/corto.mp4"] = corto.read_bytes(); T.ARCHIVOS["/grande.mp4"] = grande.read_bytes()
srv = T.Servidor(("127.0.0.1", 0), T.H); base = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46994", "enable_dht": False,
          "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
m.config["carpeta_descargas"] = str(tmp / "dl")
app = App(m); app.geometry("1120x720+0+0"); bombear(app, 1.5)
v = app.vistas["youtube"]
try:
    print("1) Entrada en el menú y vista vacía")
    check("botón YouTube en el menú lateral", "youtube" in app.navegacion)
    app.clipboard_clear(); app.clipboard_append(f"copiado: {base}/corto.mp4"); bombear(app, 0.3)
    app.navegacion["youtube"].invoke(); bombear(app, 0.8)
    check("la vista se muestra", v.winfo_ismapped())
    check("el enlace copiado se rellena solo", v.e_url.get() == f"{base}/corto.mp4")
    check("hay aviso inicial visible", v.l_vacio.winfo_ismapped())
    check("formato por defecto MP4", v.sel_formato.get() == "MP4")
    check("calidades de MP4", ctk_tr("Mejor") in v.menu_calidad.cget("values") and "720p" in v.menu_calidad.cget("values"))
    cap(app, "y01_vacio.png")

    print("2) Cambiar a MP3")
    v.sel_formato.set("MP3"); v._formato_cambiado("MP3"); bombear(app, 0.3)
    check("las calidades pasan a kbps", "192 kbps" in v.menu_calidad.cget("values") and v.menu_calidad.get() == "192 kbps")
    v.menu_calidad.set("128 kbps")

    print("3) Descargar MP3")
    boton(v, "Descargar").invoke(); bombear(app, 0.5)
    check("el campo se vacía", v.e_url.get() == "")
    check("aparece la tarjeta", len(v.tarjetas) == 1)
    t = list(v.tarjetas.values())[0]
    check("la tarjeta se completa", esperar(app, lambda: t._codigo in ("completa", "error"), 60) and t._codigo == "completa")
    bombear(app, 0.6)
    check("la tarjeta dice MP3 · 128 kbps", "MP3" in t.l_info.cget("text") and "128 kbps" in t.l_info.cget("text"))
    check("el aviso inicial desaparece", not v.l_vacio.winfo_ismapped())
    check("botón de pausa apagado al terminar", t.b_pausa.cget("state") == "disabled")
    check("archivo creado en la carpeta YouTube", any(Path(m.youtube.carpeta()).glob("*.mp3")))
    cap(app, "y02_mp3.png")

    print("4) Descargar MP4 lento: progreso, pausa y reanudar")
    T.LENTO["on"] = True
    v.sel_formato.set("MP4"); v._formato_cambiado("MP4"); v.menu_calidad.set("480p")
    v.e_url.insert(0, f"{base}/grande.mp4"); v.e_url.event_generate("<Return>"); v.descargar(); bombear(app, 0.4)
    check("segunda tarjeta", len(v.tarjetas) == 2)
    t2 = [x for x in v.tarjetas.values() if x is not t][0]
    check("se ve el progreso", esperar(app, lambda: t2._codigo == "bajando" and t2.barra.get() > 0.05, 40))
    check("la info muestra MP4 · 480p y velocidad", "MP4" in t2.l_info.cget("text") and "480p" in t2.l_info.cget("text") and "↓" in t2.l_info.cget("text"))
    cap(app, "y03_progreso.png")
    t2.b_pausa.invoke(); check("pausa", esperar(app, lambda: t2._codigo == "pausada", 20))
    check("el botón pasa a Reanudar", t2.b_pausa.cget("text") == "Reanudar")
    cap(app, "y04_pausada.png")
    T.LENTO["on"] = False
    t2.b_pausa.invoke(); check("reanuda y completa", esperar(app, lambda: t2._codigo in ("completa", "error"), 60) and t2._codigo == "completa")

    print("5) Errores y enlaces no válidos")
    v.e_url.insert(0, "esto no es un enlace"); v.descargar(); bombear(app, 0.4)
    check("avisa y no crea tarjeta", len(v.tarjetas) == 2)
    v.e_url.insert(0, f"{base}/nada.mp4"); v.descargar()
    check("tarjeta con error", esperar(app, lambda: len(v.tarjetas) == 3 and any(x._codigo == "error" for x in v.tarjetas.values()), 40))
    bombear(app, 0.6)
    te = [x for x in v.tarjetas.values() if x._codigo == "error"][0]
    check("el error se lee en la tarjeta", "Error" in te.l_estado.cget("text") and len(te.l_estado.cget("text")) > 10)
    check("el botón dice Reanudar (reintentar)", te.b_pausa.cget("text") == "Reanudar")
    cap(app, "y05_error.png")

    print("6) Quitar una tarjeta")
    app.quitar(te.tid, False, m.youtube); bombear(app, 0.5)
    check("la tarjeta desaparece", te.tid not in v.tarjetas and te.tid not in m.youtube.videos)

    print("7) El vigilante del portapapeles no ofrece enlaces de YouTube como descarga directa")
    if hasattr(app, "banner"): app._ocultar_banner()      # el de 127.0.0.1 de los pasos anteriores (no es YouTube real)
    app.clipboard_clear(); app.clipboard_append("https://www.youtube.com/watch?v=jNQXAC9IVRw"); bombear(app, 2.5)
    check("sin aviso de enlace directo", not (hasattr(app, "banner") and app.banner.winfo_ismapped()))

    print("8) Carpeta y motor")
    check("la carpeta se muestra", "YouTube" in v.l_carpeta.cget("text"))
    check("estado del motor visible", "yt-dlp" in v.l_motor.cget("text"))
    v.g.cambiar_carpeta(str(tmp / "otra")); v.refrescar_cabecera()
    check("cambiar carpeta se guarda en la configuración", m.config["youtube_carpeta"] == str(tmp / "otra"))
    check("velocidad total incluye YouTube", isinstance(v.bajada_total(), float))
    for k in ("descargas", "peliculas", "enlaces", "emule", "ajustes"):
        app.mostrar(k); bombear(app, 0.2)
    app.mostrar("youtube"); cap(app, "y06_final.png")
finally:
    try: app.cerrar()
    except Exception: pass
    srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
print("\nRESULTADO:", "TODO CORRECTO" if not fallos else fallos)
sys.exit(1 if fallos else 0)
