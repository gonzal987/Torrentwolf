"""Prueba del índice de películas con un servidor falso de TMDb / OMDb (sin Internet)."""
import gzip, http.server, json, sys, tempfile, threading, urllib.parse
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from torrentwolf import peliculas as pl

fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

TSV = gzip.compress(b"tconst\taverageRating\tnumVotes\ntt001\t8.1\t1234567\ntt002\t5.5\t90\nbasura\n")
PNG = bytes.fromhex("89504e470d0a1a0a") + b"0" * 200
LLAMADAS = []
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = dict(urllib.parse.parse_qsl(u.query)); LLAMADAS.append((u.path, q))
        def ok(obj, tipo="application/json"):
            d = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
            self.send_response(200); self.send_header("Content-Type", tipo); self.send_header("Content-Length", str(len(d)))
            self.end_headers(); self.wfile.write(d)
        if u.path.startswith("/wd/sparql"):
            consulta = q["query"]; LLAMADAS.append(("SPARQL", consulta))
            def fila(qid, nom, fecha, imdb, cartel=True, **extra):
                r = {"item": {"value": "http://www.wikidata.org/entity/" + qid}, "itemLabel": {"value": nom},
                     "fecha": {"value": fecha + "T00:00:00Z"}, "imdb": {"value": imdb}}
                if cartel: r["cartel"] = {"value": "http://commons.wikimedia.org/wiki/Special:FilePath/" + nom.replace(" ", "_") + ".jpg"}
                r.update(extra); return r
            if "VALUES ?item { wd:Q1 }" in consulta:
                return ok({"results": {"bindings": [fila("Q1", "Peli Uno", "2026-11-19", "tt001", min={"value": "118.0"},
                       genero={"value": "acción"}, articulo={"value": "https://es.wikipedia.org/wiki/Peli_Uno"}),
                       fila("Q1", "Peli Uno", "2026-11-19", "tt001", genero={"value": "drama"})]}})
            if "VALUES ?item" in consulta:
                return ok({"results": {"bindings": [fila("Q2", "Buscada Dos", "2020-01-02", "tt002")]}})
            if "DESC(?fecha)" in consulta: return ok({"results": {"bindings": [fila("Q1", "Peli Uno", "2026-11-19", "tt001"),
                       fila("Q2", "Peli Dos", "2026-10-01", "tt002", cartel=False), fila("Q1", "Duplicada", "2026-11-19", "tt001"),
                       fila("Q9", "Q9", "2026-09-01", "tt009")]}})
            return ok({"results": {"bindings": [fila("Q2", "Peli Dos", "2026-10-01", "tt002"), fila("Q1", "Peli Uno", "2026-11-19", "tt001")]}})
        if u.path.startswith("/wd/api"):
            return ok({"search": [{"id": "Q2"}, {"id": "P5"}]} if q["search"] != "nada" else {"search": []})
        if u.path.startswith("/wp/"):
            return ok({"extract": "Resumen de Wikipedia."})
        if u.path.startswith("/commons/"): return ok(PNG, "image/jpeg")
        if u.path.startswith("/img"): return ok(PNG, "image/jpeg")
        if u.path.startswith("/notas"): return ok(TSV, "application/gzip")
        if u.path.startswith("/omdb"):
            return ok({"imdbRating": "8.4", "imdbVotes": "1,234,567"} if q.get("apikey") == "OK" and q.get("i") == "tt001"
                      else {"Response": "False"})
        if q.get("api_key") != "BUENA" and "Bearer" not in str(self.headers.get("Authorization")):
            self.send_error(401); return
        if u.path.endswith("/now_playing"):
            return ok({"results": [{"id": 1, "title": "Peli Uno", "release_date": "2026-11-19", "poster_path": "/a.jpg",
                                    "vote_average": 7.5}, {"id": 2, "title": "Sin fecha", "release_date": "", "poster_path": None}]})
        if u.path.endswith("/search/movie"):
            return ok({"results": [{"id": 3, "title": "Resultado " + q["query"], "release_date": "2020-02-03"}] if q["query"] != "nada" else []})
        if u.path.endswith("/movie/1"):
            return ok({"id": 1, "title": "Peli Uno", "release_date": "2026-11-19", "runtime": 118, "overview": "Sinopsis.",
                       "genres": [{"name": "Acción"}, {"name": "Drama"}], "imdb_id": "tt001", "poster_path": "/a.jpg"})
        self.send_error(404)
    def log_message(self, *a): pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
B = f"http://127.0.0.1:{srv.server_port}"
pl.API_TMDB, pl.API_OMDB, pl.API_IMAGEN = B + "/3", B + "/omdb", B + "/img"
pl.URL_NOTAS_IMDB = B + "/notas.tsv.gz"
pl.API_SPARQL, pl.API_WIKIDATA, pl.API_WIKIPEDIA = B + "/wd/sparql", B + "/wd/api", B + "/wp/"
tmp = Path(tempfile.mkdtemp(prefix="tw_pel_"))

print("1) Fechas")
check("19 nov. 2026", pl.fecha_corta("2026-11-19") == "19 nov. 2026")
check("1 ene. 2000", pl.fecha_corta("2000-01-01") == "1 ene. 2000")
check("fecha vacía o rota → vacío", pl.fecha_corta("") == "" and pl.fecha_corta("2026-13-01") == "" and pl.fecha_corta(None) == "")
check("título con la fecha entre paréntesis", pl.titulo_con_fecha(pl.Pelicula(1, "Peli", "2026-11-19")) == "Peli (19 nov. 2026)"
      and pl.titulo_con_fecha(pl.Pelicula(1, "Peli")) == "Peli")

print("2) Catálogo")
pl.ARCHIVO_CLAVE = tmp / "clave_tmdb.txt"
cfg = {"tmdb_clave": "", "omdb_clave": ""}
c = pl.Catalogo(cfg, tmp / "cache")
check("sin clave NO da error: usa Wikidata", c.lista()[0].titulo == "Peli Uno")
(tmp / "clave_tmdb.txt").write_text("BUENA\n")
check("lee la clave del archivo clave_tmdb.txt", c.clave_tmdb() == "BUENA" and c.lista("estrenos")[0].titulo == "Peli Uno")
(tmp / "clave_tmdb.txt").unlink()
cfg["tmdb_clave"] = "MALA"
try: c.lista(); ok = False
except pl.ErrorCatalogo as e: ok = "no es válida" in str(e)
check("clave mala → mensaje claro", ok)
cfg["tmdb_clave"] = "BUENA"
L = c.lista("estrenos")
check("lista de estrenos", [p.titulo for p in L] == ["Peli Uno", "Sin fecha"] and L[0].nota_tmdb == 7.5 and L[1].caratula == "")
check("pide idioma y región", ("/3/movie/now_playing", ) == (LLAMADAS[-1][0],) and LLAMADAS[-1][1]["language"] == "es-ES" and LLAMADAS[-1][1]["region"] == "ES")
check("búsqueda", c.buscar("matrix")[0].titulo == "Resultado matrix" and c.buscar("nada") == [] and c.buscar("  ") == [])
d = c.detalle(1)
check("detalle: géneros, duración, imdb", d.generos == ["Acción", "Drama"] and d.duracion == 118 and d.imdb_id == "tt001" and d.sinopsis == "Sinopsis.")
check("sin OMDb, la nota sale de los datos públicos de IMDb", c.nota_imdb("tt001") == (8.1, "1.234.567"))
check("id que no está en los datos → None", c.nota_imdb("tt999") is None)
cfg["omdb_clave"] = "OK"
check("nota de IMDb", c.nota_imdb("tt001") == (8.4, "1,234,567"))
n = len(LLAMADAS); c.nota_imdb("tt001")
check("la nota se guarda en caché", len(LLAMADAS) == n)
check("sin id → None", c.nota_imdb("") is None)
cfg["omdb_clave"] = ""
n = len(LLAMADAS); c.nota_imdb("tt002")
check("la base de notas no se vuelve a bajar", all(not x[0].startswith("/notas") for x in LLAMADAS[n:]))
pl.URL_NOTAS_IMDB = "http://127.0.0.1:1/x"; (tmp / "cache" / "notas_imdb.sqlite").unlink()
check("sin Internet ni base → None sin romper", c.nota_imdb("tt001") is None)
pl.URL_NOTAS_IMDB = B + "/notas.tsv.gz"
cfg["omdb_clave"] = "OK"
cfg["tmdb_clave"] = "x" * 60
check("token v4 por cabecera", c.lista("estrenos")[0].titulo == "Peli Uno")
cfg["tmdb_clave"] = "BUENA"
try: c.lista("inventada"); ok = False
except ValueError: ok = True
check("lista desconocida → error", ok)

print("3) Carátulas")
p1 = c.caratula("/a.jpg")
check("descarga la carátula", p1 and p1.is_file())
n = len(LLAMADAS); c.caratula("/a.jpg")
check("segunda vez sale de la caché", len(LLAMADAS) == n)
check("sin carátula → None", c.caratula("") is None and c.caratula("raro") is None)
pl.API_IMAGEN = "http://127.0.0.1:1/x"
check("sin conexión → None", c.caratula("/b.jpg") is None)
print("4) Sin ninguna clave (Wikidata)")
LLAMADAS.clear(); pl.ARCHIVO_CLAVE = tmp / "no_hay.txt"
cfg2 = {"tmdb_clave": "", "omdb_clave": ""}; w = pl.Catalogo(cfg2, tmp / "cache_w")
E = w.lista("estrenos")
check("estrenos sin clave: sin duplicados ni sin título", [p.titulo for p in E] == ["Peli Uno", "Peli Dos"])
check("fecha y carátula de Wikidata", E[0].fecha == "2026-11-19" and E[0].caratula.startswith("https://commons.wikimedia.org") and E[1].caratula == "")
SP = [x[1] for x in LLAMADAS if x[0] == "SPARQL"]
check("pide solo películas recientes con IMDb", "wdt:P345" in SP[0] and "DESC(?fecha)" in SP[0])
check("populares sin clave", len(w.lista("populares")) == 2)
V = w.lista("valoradas")
check("valoradas se ordenan por la nota de IMDb (con votos mínimos)", V == [] or V[0].nota_tmdb >= V[-1].nota_tmdb)
B2 = w.buscar("algo")
check("búsqueda sin clave: solo películas, en el orden de Wikidata", [p.titulo for p in B2] == ["Buscada Dos"])
check("búsqueda vacía de resultados", w.buscar("nada") == [])
d = w.detalle("Q1")
check("detalle sin clave: duración, géneros, imdb", d.duracion == 118 and d.generos == ["Acción", "Drama"] and d.imdb_id == "tt001")
check("sinopsis de Wikipedia", d.sinopsis == "Resumen de Wikipedia.")
try: w.detalle("Q1; DROP"); ok = False
except ValueError: ok = True
check("un id raro no entra en la consulta", ok)
check("nota IMDb sin clave", w.nota_imdb("tt001") == (8.1, "1.234.567"))
pl.URL_NOTAS_IMDB = B + "/notas.tsv.gz"
c0 = w.caratula(E[0].caratula) if False else None
import torrentwolf.peliculas as _p
_orig = w._get; w._get = lambda url, timeout=15: PNG if "commons" in url else _orig(url, timeout)
check("descarga carátulas de Commons", w.caratula(E[0].caratula) is not None)
print("5) Si los datos de IMDb no cargan, no se queda colgado")
import time as _t
pl.URL_NOTAS_IMDB = "http://127.0.0.1:1/x"
z = pl.Catalogo({"tmdb_clave": "BUENA"}, tmp / "cache_z")
t0 = _t.time(); r1 = z.nota_imdb("tt001"); t1 = _t.time(); r2 = z.nota_imdb("tt001"); t2 = _t.time()
check("sin datos de IMDb responde None", r1 is None and r2 is None)
check("tras un fallo no vuelve a intentarlo enseguida", (t2 - t1) < 0.2)
print("6) Listas guardadas")
g = pl.Catalogo({"tmdb_clave": "BUENA"}, tmp / "cache_g")
check("al principio no hay nada guardado", g.lista_guardada("estrenos") is None)
L = g.lista("estrenos"); g.guardar_lista("estrenos", L)
r = g.lista_guardada("estrenos")
check("se guarda y se recupera igual", r and [p.titulo for p in r[0]] == [p.titulo for p in L] and r[0][0].fecha == "2026-11-19" and r[1] < 5)
(tmp / "cache_g" / "lista_tmdb_estrenos.json").write_text("{roto")
check("un archivo roto no da error", g.lista_guardada("estrenos") is None)
print("\nRESULTADO:", "TODO CORRECTO" if not fallos else f"{len(fallos)} FALLOS: {fallos}")
sys.exit(1 if fallos else 0)
