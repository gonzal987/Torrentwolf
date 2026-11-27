"""Prueba de la interfaz de Películas con TMDb/OMDb falsos (pantalla virtual).
Uso: DISPLAY=:99 TORRENTWOLF_PRUEBAS=1 python tests/test_ui_peliculas.py CARPETA_CAPTURAS"""
import gzip, http.server, io, json, subprocess, sys, tempfile, threading, time, urllib.parse, shutil
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import customtkinter as ctk
from PIL import Image, ImageDraw
from torrentwolf import peliculas as pl
from torrentwolf.engine import Motor
from torrentwolf.ui import App

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
def bombear(app, s):
    fin = time.time() + s
    while time.time() < fin: app.update(); time.sleep(0.03)
def cap(app, n): bombear(app, 0.8); subprocess.run(["import", "-window", "root", str(OUT / n)], check=False)
def esperar(app, cond, t=15):
    fin = time.time() + t
    while time.time() < fin:
        bombear(app, 0.2)
        if cond(): return True
    return False
def hijos(w):
    for h in w.winfo_children():
        yield h; yield from hijos(h)
def textos(w): return [h.cget("text") for h in hijos(w) if isinstance(h, ctk.CTkLabel) and h.cget("text")]
def boton(w, texto):
    for h in hijos(w):
        if isinstance(h, ctk.CTkButton) and h.cget("text") == texto: return h
fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

def jpg(color):
    im = Image.new("RGB", (342, 513), color); d = ImageDraw.Draw(im); d.rectangle((30, 30, 312, 120), fill=(240, 240, 240))
    b = io.BytesIO(); im.save(b, "JPEG"); return b.getvalue()
PELIS = [(i, t, f, c) for i, (t, f, c) in enumerate([
    ("El lobo de Torrent", "2026-11-19", (30, 160, 80)), ("Noche negra", "2026-11-05", (20, 20, 40)),
    ("Verde esperanza", "2026-10-30", (20, 110, 60)), ("Sin carátula", "2026-10-01", None),
    ("Una película con un título bastante largo de verdad", "2026-09-12", (150, 60, 60)),
    ("Última", "", (60, 60, 150))], start=1)]
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = dict(urllib.parse.parse_qsl(u.query))
        def ok(o, t="application/json"):
            d = o if isinstance(o, bytes) else json.dumps(o).encode()
            self.send_response(200); self.send_header("Content-Type", t); self.send_header("Content-Length", str(len(d)))
            self.end_headers(); self.wfile.write(d)
        if u.path.startswith("/img/"):
            n = int(u.path.split("/")[-1].split(".")[0]); return ok(jpg(PELIS[n - 1][3]), "image/jpeg")
        if u.path.startswith("/notas"): return ok(gzip.compress(b"tconst\taverageRating\tnumVotes\ntt001\t8.2\t5000\n"), "application/gzip")
        if u.path.startswith("/omdb"): return ok({"imdbRating": "7.9", "imdbVotes": "88,001"})
        if q.get("api_key") != "BUENA": self.send_error(401); return
        mk = lambda p: {"id": p[0], "title": p[1], "release_date": p[2], "poster_path": f"/{p[0]}.jpg" if p[3] else None,
                        "vote_average": 6.5, "overview": "Sinopsis de " + p[1]}
        if u.path.endswith("/search/movie"): return ok({"results": [mk(p) for p in PELIS if q["query"].lower() in p[1].lower()]})
        if u.path.endswith("/now_playing"): return ok({"results": [mk(p) for p in PELIS]})
        if u.path.endswith("/top_rated"): return ok({"results": [mk(p) for p in PELIS[:2]]})
        if "/movie/" in u.path:
            p = PELIS[int(u.path.split("/")[-1]) - 1]; j = mk(p)
            j.update(runtime=125, genres=[{"name": "Acción"}, {"name": "Aventuras"}], imdb_id="tt00" + str(p[0])); return ok(j)
        self.send_error(404)
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_port}"
pl.API_TMDB, pl.API_OMDB, pl.API_IMAGEN = B + "/3", B + "/omdb", B + "/img"
pl.URL_NOTAS_IMDB = B + "/notas.tsv.gz"; pl.ARCHIVO_CLAVE = Path("/nonexistent/clave")

tmp = Path(tempfile.mkdtemp(prefix="tw_uipel_"))
m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46985", "enable_dht": False,
          "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
m.config["carpeta_descargas"] = str(tmp / "dl")
app = App(m); app.geometry("1120x720+0+0"); bombear(app, 1.5)
V = app.vistas["peliculas"]
try:
    print("1) Navegación")
    check("la pestaña se llama Torrents", app.navegacion["descargas"].cget("text") == "Torrents")
    check("existe la pestaña Películas", app.navegacion["peliculas"].cget("text") == "Películas")
    check("no hay botones de descarga en Películas", not any(t in ("Descargar", "Ver ahora") for t in
          [h.cget("text") for h in hijos(V) if isinstance(h, ctk.CTkButton)]))

    print("2) Sin clave (el servidor de pruebas no tiene Wikidata, así que sale aviso de conexión)")
    app.mostrar("peliculas"); bombear(app, 1)
    check("ya no exige ninguna clave", esperar(app, lambda: not any("Cargando" in t for t in textos(V.rejilla)), 60)
          and not any("falta la clave" in t.lower() for t in textos(V.rejilla)))
    cap(app, "p01_sin_clave.png")

    print("3) Con clave")
    m.config["tmdb_clave"] = "BUENA"
    app.mostrar("ajustes"); cap(app, "p02_ajustes.png")
    check("hay campos de claves en Ajustes", hasattr(app, "e_tmdb") and hasattr(app, "e_omdb"))
    app.e_tmdb.delete(0, "end"); app.e_tmdb.insert(0, "BUENA"); app.e_omdb.insert(0, "OK"); app.guardar_claves_peliculas()
    check("las claves se guardan", m.config["tmdb_clave"] == "BUENA" and m.config["omdb_clave"] == "OK")
    app.mostrar("peliculas")
    check("aparecen las 6 películas", esperar(app, lambda: len(V._mini) == 6))
    check("título con la fecha entre paréntesis", "El lobo de Torrent (19 nov. 2026)" in textos(V.rejilla))
    check("sin fecha no lleva paréntesis", "Última" in textos(V.rejilla))
    check("llegan las carátulas", esperar(app, lambda: len(V._imgs) == 5))
    cap(app, "p03_catalogo.png")

    print("4) Búsqueda")
    V.e_buscar.insert(0, "verde"); V.buscar()
    check("filtra por el texto", esperar(app, lambda: len(V._mini) == 1) and "Verde esperanza (30 oct. 2026)" in textos(V.rejilla))
    cap(app, "p04_busqueda.png")
    V.e_buscar.delete(0, "end"); V.e_buscar.insert(0, "zzz"); V.buscar()
    check("sin resultados", esperar(app, lambda: any("No hay resultados" in t for t in textos(V.rejilla))))
    boton(V, "Mejor valoradas").invoke()
    check("filtro mejor valoradas", esperar(app, lambda: len(V._mini) == 2))

    print("5) Ficha")
    boton(V, "Estrenos").invoke(); esperar(app, lambda: len(V._mini) == 6)
    V.abrir_ficha(1)
    check("la ficha muestra título y fecha", esperar(app, lambda: "El lobo de Torrent (19 nov. 2026)" in textos(V.ficha)))
    check("muestra la nota de IMDb", esperar(app, lambda: any("7.9" in t and "IMDb" in t for t in textos(V.ficha))))
    check("muestra género y duración", esperar(app, lambda: any("Acción" in t and "2 h 05 min" in t for t in textos(V.ficha))))
    check("la ficha NO tiene botones de descarga", not any(t in ("Descargar", "Ver ahora") for t in
          [h.cget("text") for h in hijos(V.ficha) if isinstance(h, ctk.CTkButton)]))
    check("botón Abrir en IMDb", boton(V.ficha, "Abrir en IMDb") is not None)
    bombear(app, 1); cap(app, "p05_ficha.png")
    boton(V.ficha, "←  Volver").invoke(); bombear(app, 0.5)
    check("volver enseña el catálogo", V.rejilla.winfo_ismapped() and not V.ficha.winfo_ismapped())

    print("6) Sin OMDb")
    m.config["omdb_clave"] = ""
    V.abrir_ficha(2)
    check("sin clave de OMDb enseña la nota de TMDb y avisa", esperar(app, lambda: any("TMDb: 6.5" in t for t in textos(V.ficha)), 20))
    boton(V.ficha, "←  Volver").invoke()

    m.config["omdb_clave"] = ""
    V.abrir_ficha(1)
    check("sin clave de OMDb la nota sale de los datos de IMDb", esperar(app, lambda: any("8.2" in t and "IMDb" in t for t in textos(V.ficha)), 20))
    boton(V.ficha, "←  Volver").invoke()

    print("6b) Se abre al instante la segunda vez")
    V.mostrar_lista("estrenos"); esperar(app, lambda: len(V._mini) == 6)
    LLAM = []
    orig = m.catalogo.lista; m.catalogo.lista = lambda *a, **k: (LLAM.append(1), orig(*a, **k))[1]
    V.mostrar_lista("estrenos"); bombear(app, 0.1)
    check("con la lista guardada sale al momento, sin esperar a la red", len(V._mini) == 6)
    bombear(app, 1)
    check("y si es reciente no la vuelve a pedir", LLAM == [])
    m.catalogo.lista = orig

    print("7) Modo claro y clave mala")
    app.cambiar_tema("claro"); bombear(app, 0.5); cap(app, "p06_claro.png")
    app.cambiar_tema("oscuro")
    m.config["tmdb_clave"] = "MALA"; V.mostrar_lista("populares")
    check("clave mala → mensaje", esperar(app, lambda: any("no es válida" in t for t in textos(V.rejilla))))
finally:
    m.cerrar(); app.destroy(); shutil.rmtree(tmp, ignore_errors=True)
print("RESULTADO:", "TODO CORRECTO" if not fallos else fallos); sys.exit(1 if fallos else 0)
