"""Índice de películas (solo consulta: ficha, carátula, fecha y nota; no descarga nada).

Los datos salen de las API oficiales y gratuitas de The Movie Database (TMDb: catálogo, carátulas, fechas)
y de OMDb (nota de IMDb). Cada usuario pone sus propias claves gratuitas en Ajustes.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from . import i18n
from dataclasses import asdict, dataclass, field
from pathlib import Path

API_TMDB = "https://api.themoviedb.org/3"
API_OMDB = "https://www.omdbapi.com/"
API_IMAGEN = "https://image.tmdb.org/t/p/w342"
URL_NOTAS_IMDB = "https://datasets.imdbws.com/title.ratings.tsv.gz"   # datos públicos de IMDb (uso personal)
API_SPARQL = "https://query.wikidata.org/sparql"
API_WIKIDATA = "https://www.wikidata.org/w/api.php"
API_WIKIPEDIA = "https://es.wikipedia.org/api/rest_v1/page/summary/"
ARCHIVO_CLAVE = Path(__file__).resolve().parent.parent / "clave_tmdb.txt"
WEB_TMDB_CLAVE = "https://www.themoviedb.org/settings/api"
WEB_OMDB_CLAVE = "https://www.omdbapi.com/apikey.aspx"
_UA = {"User-Agent": "Torrentwolf/1.0 (aplicacion personal de escritorio)", "Accept": "application/json"}
MESES = ["ene.", "feb.", "mar.", "abr.", "may.", "jun.", "jul.", "ago.", "sep.", "oct.", "nov.", "dic."]

LISTAS = {"estrenos": "movie/now_playing", "populares": "movie/popular", "valoradas": "movie/top_rated"}


class ErrorCatalogo(Exception):
    """Error con un mensaje listo para enseñar al usuario."""


@dataclass
class Pelicula:
    id: int | str
    titulo: str
    fecha: str = ""            # AAAA-MM-DD (puede venir vacía)
    caratula: str = ""         # ruta relativa de la imagen en TMDb
    sinopsis: str = ""
    nota_tmdb: float = 0.0
    imdb_id: str = ""
    generos: list[str] = field(default_factory=list)
    duracion: int = 0          # minutos
    titulo_original: str = ""


def fecha_corta(iso: str) -> str:
    """'2026-11-19' → '19 nov. 2026'. Vacío si no hay fecha válida."""
    try:
        a, m, d = (int(x) for x in iso.split("-"))
        if not (1 <= m <= 12 and 1 <= d <= 31):
            raise ValueError
        return f"{d} {i18n.mes_corto(m)} {a}"
    except (ValueError, AttributeError):
        return ""


def titulo_con_fecha(p: Pelicula) -> str:
    f = fecha_corta(p.fecha)
    return f"{p.titulo} ({f})" if f else p.titulo


def _desde_json(j: dict) -> Pelicula:
    return Pelicula(id=int(j["id"]), titulo=j.get("title") or j.get("original_title") or "Sin título",
                    fecha=j.get("release_date") or "", caratula=j.get("poster_path") or "",
                    sinopsis=j.get("overview") or "", nota_tmdb=float(j.get("vote_average") or 0),
                    titulo_original=j.get("original_title") or "")


class Catalogo:
    def __init__(self, config: dict, carpeta_cache: Path):
        self.config = config
        self.cache = carpeta_cache
        self.cache.mkdir(parents=True, exist_ok=True)
        self._notas: dict[str, tuple[float, str]] = {}
        self._cerrojo_notas = threading.Lock()
        self._fallo_notas = 0.0

    def clave_tmdb(self) -> str:
        """Clave de Ajustes; si no hay, la del archivo clave_tmdb.txt que va junto al programa."""
        c = (self.config.get("tmdb_clave") or "").strip()
        if c:
            return c
        try:
            return ARCHIVO_CLAVE.read_text(encoding="utf-8").strip().splitlines()[0].strip()
        except (OSError, IndexError):
            return ""

    # ------------------------------------------------------------------ red
    def _get(self, url: str, timeout: int = 15) -> bytes:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=_UA), timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise ErrorCatalogo("La clave no es válida. Revísala en Ajustes → Películas.") from e
            if e.code == 429:
                raise ErrorCatalogo("Demasiadas consultas seguidas. Espera un momento.") from e
            raise ErrorCatalogo(f"El servidor respondió con error {e.code}.") from e
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise ErrorCatalogo("Sin conexión con el catálogo. Revisa tu Internet.") from e

    def _tmdb(self, ruta: str, **params) -> dict:
        clave = self.clave_tmdb()
        if not clave:
            raise ErrorCatalogo("Falta la clave gratuita de TMDb. Pégala en Ajustes → Películas.")
        q = {"language": self.config.get("peliculas_idioma", "es-ES"), **params}
        if len(clave) > 40:                                   # token «de lectura» (v4)
            url = f"{API_TMDB}/{ruta}?{urllib.parse.urlencode(q)}"
            req = urllib.request.Request(url, headers={**_UA, "Authorization": f"Bearer {clave}"})
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    return json.loads(r.read())
            except urllib.error.HTTPError as e:
                raise ErrorCatalogo("La clave no es válida. Revísala en Ajustes → Películas."
                                    if e.code in (401, 403) else f"El servidor respondió con error {e.code}.") from e
            except (urllib.error.URLError, OSError, TimeoutError) as e:
                raise ErrorCatalogo("Sin conexión con el catálogo. Revisa tu Internet.") from e
        q["api_key"] = clave
        try:
            return json.loads(self._get(f"{API_TMDB}/{ruta}?{urllib.parse.urlencode(q)}"))
        except json.JSONDecodeError as e:
            raise ErrorCatalogo("Respuesta no válida del catálogo.") from e

    # ---------------------------------------------- listas guardadas (para abrir al instante)
    def _archivo_lista(self, cual: str) -> Path:
        origen = "tmdb" if self.clave_tmdb() else "wd"
        return self.cache / f"lista_{origen}_{cual}.json"

    def guardar_lista(self, cual: str, pelis: list[Pelicula]) -> None:
        try:
            self._archivo_lista(cual).write_text(json.dumps([asdict(p) for p in pelis], ensure_ascii=False),
                                                 encoding="utf-8")
        except OSError:
            pass

    def lista_guardada(self, cual: str) -> tuple[list[Pelicula], float] | None:
        """(películas, edad en segundos) de la última lista guardada, o None."""
        ruta = self._archivo_lista(cual)
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            pelis = [Pelicula(**d) for d in datos]
            return (pelis, time.time() - ruta.stat().st_mtime) if pelis else None
        except (OSError, ValueError, TypeError):
            return None

    # ------------------------------------------------------------- consultas
    def lista(self, cual: str = "estrenos", pagina: int = 1) -> list[Pelicula]:
        ruta = LISTAS.get(cual)
        if ruta is None:
            raise ValueError(cual)
        if not self.clave_tmdb():
            return self._wd_lista(cual)
        datos = self._tmdb(ruta, page=max(1, pagina), region=self.config.get("peliculas_region", "ES"))
        return [_desde_json(j) for j in datos.get("results", []) if j.get("id")]

    def buscar(self, texto: str, pagina: int = 1) -> list[Pelicula]:
        texto = (texto or "").strip()
        if not texto:
            return []
        if not self.clave_tmdb():
            return self._wd_buscar(texto)
        datos = self._tmdb("search/movie", query=texto, page=max(1, pagina), include_adult="false")
        return [_desde_json(j) for j in datos.get("results", []) if j.get("id")]

    def detalle(self, pid) -> Pelicula:
        if isinstance(pid, str) and pid.startswith("Q"):
            return self._wd_detalle(pid)
        j = self._tmdb(f"movie/{int(pid)}", append_to_response="external_ids")
        p = _desde_json(j)
        p.generos = [g.get("name", "") for g in j.get("genres", []) if g.get("name")]
        p.duracion = int(j.get("runtime") or 0)
        p.imdb_id = j.get("imdb_id") or (j.get("external_ids") or {}).get("imdb_id") or ""
        return p

    def nota_imdb(self, imdb_id: str) -> tuple[float, str] | None:
        """(nota, votos) de IMDb o None. Usa los ficheros públicos de IMDb (sin clave); si hay clave de OMDb, esa."""
        if not imdb_id:
            return None
        clave = (self.config.get("omdb_clave") or "").strip()
        if clave:
            v = self._notas.get(imdb_id)
            if v and time.time() - v[0] < 86400:
                return v[1]
            try:
                j = json.loads(self._get(f"{API_OMDB}?{urllib.parse.urlencode({'i': imdb_id, 'apikey': clave})}"))
                res = (float(j.get("imdbRating")), j.get("imdbVotes") or "")
                self._notas[imdb_id] = (time.time(), res)
                return res
            except (json.JSONDecodeError, TypeError, ValueError, ErrorCatalogo):
                pass                                       # si OMDb falla, se prueba con los ficheros de IMDb
        return self._nota_local(imdb_id)

    # ---- notas desde los ficheros públicos de IMDb (se bajan una vez y se renuevan cada semana)
    def _db_notas(self) -> Path:
        return self.cache / "notas_imdb.sqlite"

    def preparar_notas(self, dias: float = 7.0) -> bool:
        """Baja title.ratings.tsv.gz y lo guarda en SQLite. True si hay base utilizable."""
        with self._cerrojo_notas:                           # solo una descarga a la vez
            return self._preparar_notas(dias)

    def _preparar_notas(self, dias: float) -> bool:
        db = self._db_notas()
        if db.is_file() and time.time() - db.stat().st_mtime < dias * 86400:
            return True
        if time.time() - self._fallo_notas < 300:          # falló hace poco: no bloquear de nuevo
            return db.is_file()
        tmp_gz, tmp_db = self.cache / "notas.tsv.gz", self.cache / "notas.tmp"
        try:
            datos = self._get(URL_NOTAS_IMDB, timeout=40)
            tmp_gz.write_bytes(datos)
            if tmp_db.exists():
                tmp_db.unlink()
            con = sqlite3.connect(tmp_db)
            con.execute("CREATE TABLE n (id TEXT PRIMARY KEY, nota REAL, votos INTEGER)")
            def filas():
                with gzip.open(tmp_gz, "rt", encoding="utf-8") as f:
                    next(f, None)
                    for ln in f:
                        t = ln.rstrip("\n").split("\t")
                        if len(t) == 3:
                            try:
                                yield t[0], float(t[1]), int(t[2])
                            except ValueError:
                                continue
            con.executemany("INSERT OR REPLACE INTO n VALUES (?,?,?)", filas())
            con.commit()
            con.close()
            os.replace(tmp_db, db)
            return True
        except (ErrorCatalogo, OSError, EOFError, sqlite3.Error):
            self._fallo_notas = time.time()
            return db.is_file()                            # si falla, se queda la base vieja (si la hay)
        finally:
            for t in (tmp_gz, tmp_db):
                try:
                    t.unlink()
                except OSError:
                    pass

    def _nota_local(self, imdb_id: str) -> tuple[float, str] | None:
        if not self.preparar_notas():
            return None
        try:
            con = sqlite3.connect(self._db_notas())
            try:
                r = con.execute("SELECT nota, votos FROM n WHERE id=?", (imdb_id,)).fetchone()
            finally:
                con.close()
        except sqlite3.Error:
            return None
        return (r[0], f"{r[1]:,}".replace(",", ".")) if r else None


    # ------------------------------------------------- modo sin clave: Wikidata + Wikipedia
    def _sparql(self, consulta: str) -> list[dict]:
        url = f"{API_SPARQL}?{urllib.parse.urlencode({'query': consulta, 'format': 'json'})}"
        try:
            j = json.loads(self._get(url, timeout=60))
        except json.JSONDecodeError as e:
            raise ErrorCatalogo("Respuesta no válida de Wikidata.") from e
        return j.get("results", {}).get("bindings", [])

    @staticmethod
    def _v(fila: dict, clave: str) -> str:
        return (fila.get(clave) or {}).get("value", "")

    @staticmethod
    def _url_imagen(valor: str) -> str:
        """Wikidata da http://commons.wikimedia.org/wiki/Special:FilePath/Nombre.jpg → versión pequeña https."""
        if not valor:
            return ""
        nombre = valor.rsplit("/", 1)[-1]
        return f"https://commons.wikimedia.org/wiki/Special:FilePath/{nombre}?width=342" \
            if "Special:FilePath" in valor else ""

    def _wd_pelis(self, filas: list[dict]) -> list[Pelicula]:
        vistos, res = set(), []
        for r in filas:
            qid = self._v(r, "item").rsplit("/", 1)[-1]
            if not qid.startswith("Q") or qid in vistos:
                continue
            vistos.add(qid)
            titulo = self._v(r, "itemLabel")
            if titulo == qid:                               # sin etiqueta en es/en: no se enseña
                continue
            res.append(Pelicula(id=qid, titulo=titulo, fecha=self._v(r, "fecha")[:10],
                                caratula=self._url_imagen(self._v(r, "cartel") or self._v(r, "imagen")),
                                imdb_id=self._v(r, "imdb"), sinopsis=self._v(r, "itemDescription")))
        return res

    def _wd_lista(self, cual: str) -> list[Pelicula]:
        hoy = time.strftime("%Y-%m-%d")
        base = """
          ?item wdt:P31 wd:Q11424; wdt:P577 ?fecha; wdt:P345 ?imdb.
          OPTIONAL {{ ?item wdt:P3383 ?cartel. }} OPTIONAL {{ ?item wdt:P18 ?imagen. }}
          FILTER(?fecha >= "{desde}T00:00:00Z"^^xsd:dateTime && ?fecha <= "{hasta}T00:00:00Z"^^xsd:dateTime)
          ?item wikibase:sitelinks ?enlaces.
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "es,en". }}"""
        anio = 365 * 86400
        ahora = time.time()
        f = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))
        if cual == "estrenos":
            where, orden, lim = base.format(desde=f(ahora - 120 * 86400), hasta=hoy), "DESC(?fecha)", 60
            where += " FILTER(?enlaces >= 3)"
        elif cual == "populares":
            where, orden, lim = base.format(desde=f(ahora - 3 * anio), hasta=hoy), "DESC(?enlaces)", 60
        else:                                               # valoradas: se piden más y se ordena por la nota de IMDb
            where, orden, lim = base.format(desde=f(ahora - 15 * anio), hasta=hoy), "DESC(?enlaces)", 150
        q = ("SELECT ?item ?itemLabel ?itemDescription ?fecha ?imdb ?cartel ?imagen ?enlaces WHERE {"
             + where + "} ORDER BY " + orden + f" LIMIT {lim}")
        pelis = self._wd_pelis(self._sparql(q))
        if cual == "valoradas":
            con_nota = []
            for p in pelis:
                n = self.nota_imdb(p.imdb_id)
                if n and int(n[1].replace(".", "") or 0) >= 20000:
                    p.nota_tmdb = n[0]
                    con_nota.append(p)
            pelis = sorted(con_nota, key=lambda p: -p.nota_tmdb)[:60]
        return pelis

    def _wd_buscar(self, texto: str) -> list[Pelicula]:
        q = urllib.parse.urlencode({"action": "wbsearchentities", "search": texto, "language": "es", "uselang": "es",
                                    "type": "item", "limit": 40, "format": "json"})
        try:
            ids = [x["id"] for x in json.loads(self._get(f"{API_WIKIDATA}?{q}")).get("search", []) if x.get("id")]
        except (json.JSONDecodeError, KeyError) as e:
            raise ErrorCatalogo("Respuesta no válida de Wikidata.") from e
        if not ids:
            return []
        valores = " ".join(f"wd:{i}" for i in ids if i.startswith("Q"))
        consulta = ("SELECT ?item ?itemLabel ?itemDescription ?fecha ?imdb ?cartel ?imagen WHERE { VALUES ?item { "
                    + valores + " } ?item wdt:P31 wd:Q11424. OPTIONAL { ?item wdt:P577 ?fecha. } "
                    "OPTIONAL { ?item wdt:P345 ?imdb. } OPTIONAL { ?item wdt:P3383 ?cartel. } "
                    "OPTIONAL { ?item wdt:P18 ?imagen. } SERVICE wikibase:label { bd:serviceParam wikibase:language "
                    "\"es,en\". } }")
        orden = {i: n for n, i in enumerate(ids)}
        pelis = self._wd_pelis(self._sparql(consulta))
        return sorted(pelis, key=lambda p: orden.get(str(p.id), 99))

    def _wd_detalle(self, qid: str) -> Pelicula:
        if not qid[1:].isdigit():
            raise ValueError(qid)
        q = ("SELECT ?item ?itemLabel ?itemDescription ?fecha ?imdb ?cartel ?imagen ?min ?genero ?articulo WHERE { "
             f"VALUES ?item {{ wd:{qid} }} OPTIONAL {{ ?item wdt:P577 ?fecha. }} OPTIONAL {{ ?item wdt:P345 ?imdb. }} "
             "OPTIONAL { ?item wdt:P3383 ?cartel. } OPTIONAL { ?item wdt:P18 ?imagen. } "
             "OPTIONAL { ?item p:P2047/psn:P2047/wikibase:quantityAmount ?seg. BIND(?seg/60 AS ?min) } "
             "OPTIONAL { ?item wdt:P136 ?g. ?g rdfs:label ?genero. FILTER(LANG(?genero)=\"es\") } "
             "OPTIONAL { ?articulo schema:about ?item; schema:isPartOf <https://es.wikipedia.org/>. } "
             "SERVICE wikibase:label { bd:serviceParam wikibase:language \"es,en\". } }")
        filas = self._sparql(q)
        if not filas:
            raise ErrorCatalogo("No se encontró esa película.")
        base = self._wd_pelis(filas[:1])
        p = base[0] if base else Pelicula(id=qid, titulo="Sin título")
        p.id = qid
        for r in filas:
            g = self._v(r, "genero")
            if g and g.capitalize() not in p.generos:
                p.generos.append(g.capitalize())
            if not p.fecha and self._v(r, "fecha"):
                p.fecha = self._v(r, "fecha")[:10]
        try:
            p.duracion = int(float(self._v(filas[0], "min") or 0))
        except ValueError:
            p.duracion = 0
        art = next((self._v(r, "articulo") for r in filas if self._v(r, "articulo")), "")
        if art:                                             # sinopsis: resumen de Wikipedia en español
            try:
                titulo = urllib.parse.unquote(art.rsplit("/", 1)[-1])
                j = json.loads(self._get(API_WIKIPEDIA + urllib.parse.quote(titulo, safe="")))
                if j.get("extract"):
                    p.sinopsis = j["extract"]
            except (ErrorCatalogo, json.JSONDecodeError):
                pass
        return p

    # ---------------------------------------------------------- carátulas
    def caratula(self, ruta: str) -> Path | None:
        """Descarga (y guarda en caché) la carátula. None si no hay o falla."""
        if not ruta or not (ruta.startswith("/") or ruta.startswith("http")):
            return None
        destino = self.cache / (hashlib.sha1(ruta.encode()).hexdigest() + ".jpg")
        if destino.is_file() and destino.stat().st_size > 0:
            return destino
        try:
            datos = self._get(ruta if ruta.startswith("http") else API_IMAGEN + ruta, timeout=30)
        except ErrorCatalogo:
            return None
        if len(datos) < 100:
            return None
        destino.write_bytes(datos)
        return destino
