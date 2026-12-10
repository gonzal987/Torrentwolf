"""Cambio de idioma con el programa abierto (pantalla virtual).
Uso: DISPLAY=:99 TORRENTWOLF_PRUEBAS=1 TORRENTWOLF_IDIOMA=es python tests/test_ui_idiomas.py CARPETA_CAPTURAS"""
import shutil, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import customtkinter as ctk
from torrentwolf.engine import Motor
from torrentwolf.ui import App
from torrentwolf import i18n

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
def bombear(app, s):
    fin = time.time() + s
    while time.time() < fin: app.update(); time.sleep(0.03)
def cap(app, n): bombear(app, 0.8); subprocess.run(["import", "-window", "root", str(OUT / n)], check=False)
def textos(w):
    for h in w.winfo_children():
        if isinstance(h, (ctk.CTkLabel, ctk.CTkButton)) and h.cget("text"): yield h.cget("text")
        yield from textos(h)
fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

tmp = Path(tempfile.mkdtemp(prefix="tw_uiid_"))
m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46990", "enable_dht": False,
          "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
m.config["carpeta_descargas"] = str(tmp / "dl")
app = App(m); app.geometry("1120x720+0+0"); bombear(app, 1.5)
try:
    nav = lambda: [app.navegacion[k].cget("text") for k in app.navegacion]
    check("arranca en español", nav()[:3] == ["Torrents", "Películas", "YouTube"] and "Ajustes" in nav())
    check("el logo dice solo Torrentwolf", "Torrentwolf" in list(textos(app)) and not any("antivirus" in t.lower() and "descargas" in t.lower() for t in textos(app)))
    app.mostrar("ajustes"); bombear(app, 0.5)
    check("hay selector de idioma con Español e English", {"Español", "English"} <= set(app.menu_idioma.cget("values")))
    cap(app, "i01_es_ajustes.png")
    app.menu_idioma.set("English"); app.cambiar_idioma("English"); bombear(app, 1)
    check("la navegación cambia a inglés", "Settings" in nav() and "Movies" in nav() and "Quarantine" in nav() and "YouTube" in nav())
    check("se guarda el idioma", m.config["idioma"] == "en")
    check("las películas piden el catálogo en inglés", m.catalogo.config["peliculas_idioma"] == "en-US")
    for vista in ("descargas", "peliculas", "enlaces", "emule", "cuarentena", "antivirus", "ajustes"):
        app.mostrar(vista); bombear(app, 0.6)
        cap(app, f"i02_en_{vista}.png")
    esp = [t for t in textos(app.vistas["ajustes"]) if any(x in t for x in ("Carpeta de", "Velocidad", "Conexión", "Puerto"))]
    check("Ajustes ya no tiene textos en español", not esp)
    app.mostrar("emule")
    check("eMule en inglés", "Search" in list(textos(app.vistas["emule"])) and "Buscar" not in list(textos(app.vistas["emule"])))
    app.cambiar_idioma("Español"); bombear(app, 1)
    check("vuelve a español", "Ajustes" in nav() and "Settings" not in nav() and m.config["idioma"] == "es")
    app.mostrar("ajustes"); cap(app, "i03_vuelta_es.png")
finally:
    m.cerrar(); app.destroy(); shutil.rmtree(tmp, ignore_errors=True)
print("RESULTADO:", "TODO CORRECTO" if not fallos else fallos); sys.exit(1 if fallos else 0)
