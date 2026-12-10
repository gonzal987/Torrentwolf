"""Idiomas de Torrentwolf / Torrentwolf languages.

El texto original del programa está en español. Cada idioma es un archivo `idiomas/<código>.json`:

    {
      "nombre": "English",                 # cómo se muestra en el selector
      "textos": {"Ajustes": "Settings"},   # texto exacto en español → traducción
      "patrones": [["^Fuentes (\\d+)$", "Sources \\1"]],   # textos con números/nombres: regex → plantilla
      "meses": ["Jan", ...12 abreviaturas...]
    }

Para añadir un idioma basta copiar `en.json`, cambiar el nombre del archivo y traducir los valores.
To add a language, copy `en.json`, rename it (e.g. `fr.json`) and translate the values.

Las traducciones se aplican en la frontera de los widgets (etiquetas, botones, interruptores, campos de texto),
así que no hay que tocar el resto del código y el idioma se puede cambiar con el programa abierto.
"""
from __future__ import annotations

import json
import locale
import os
import re
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent / "idiomas"
ORIGINAL = "es"
MESES_ES = ["ene.", "feb.", "mar.", "abr.", "may.", "jun.", "jul.", "ago.", "sep.", "oct.", "nov.", "dic."]

_codigo = ORIGINAL
_textos: dict[str, str] = {}
_inversa: dict[str, str] = {}
_patrones: list[tuple[re.Pattern, str]] = []
_meses = MESES_ES
_cache: dict[str, str] = {}
_registro: set[str] = set()                 # solo para pruebas: textos vistos sin traducir


def _volcar_registro() -> None:
    ruta = os.environ.get("TORRENTWOLF_I18N_REGISTRO")
    if ruta and _registro:
        Path(ruta).write_text(json.dumps(sorted(_registro), ensure_ascii=False, indent=0), encoding="utf-8")


import atexit as _atexit
_atexit.register(_volcar_registro)


def disponibles() -> dict[str, str]:
    """{código: nombre} de los idiomas instalados (el español original siempre está)."""
    res = {ORIGINAL: "Español"}
    if CARPETA.is_dir():
        for p in sorted(CARPETA.glob("*.json")):
            try:
                res[p.stem] = json.loads(p.read_text(encoding="utf-8")).get("nombre", p.stem)
            except (OSError, ValueError):
                continue
    return res


def detectar() -> str:
    """Idioma del sistema si hay traducción; si no, inglés (el más universal)."""
    try:
        cod = (locale.getlocale()[0] or os.environ.get("LANG", "") or "").lower()[:2]
    except Exception:
        cod = ""
    libres = disponibles()
    if cod in libres:
        return cod
    return "en" if "en" in libres else ORIGINAL


def codigo() -> str:
    return _codigo


def usar(cod: str) -> str:
    """Activa un idioma ('auto' = el del sistema). Devuelve el código realmente activado."""
    global _codigo, _textos, _inversa, _patrones, _meses
    if cod == "auto":
        cod = detectar()
    _cache.clear()
    _textos, _inversa, _patrones, _meses = {}, {}, [], MESES_ES
    _codigo = ORIGINAL
    if cod == ORIGINAL or cod not in disponibles():
        return _codigo
    try:
        datos = json.loads((CARPETA / f"{cod}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _codigo
    todos = {k: v for k, v in datos.get("textos", {}).items() if isinstance(v, str)}
    _textos = {k: v for k, v in todos.items() if "{}" not in k}
    _inversa = {v: k for k, v in _textos.items()}
    candidatos = [(rx, pl) for rx, pl in datos.get("patrones", []) if isinstance(rx, str) and isinstance(pl, str)]
    for k, v in todos.items():
        if "{}" in k:                       # «{} resultados» → «{} results»: cada {} es un hueco (número o nombre)
            candidatos.append(_plantilla_a_patron(k, v))
        elif k.endswith(": "):              # fragmento al que el programa pega un dato: «Eliminado: » + nombre
            candidatos.append(("^" + re.escape(k) + "(.*)$", v.replace("\\", "\\\\") + "\\1"))
    candidatos.sort(key=lambda c: -len(c[0]))        # los más específicos primero
    for rx, plantilla in candidatos:
        try:
            _patrones.append((re.compile(rx, re.S), plantilla))
        except re.error:
            continue
    m = datos.get("meses")
    _meses = m if isinstance(m, list) and len(m) == 12 else MESES_ES
    _codigo = cod
    return _codigo


def _plantilla_a_patron(origen: str, destino: str) -> tuple[str, str]:
    """('{} enlaces', '{} links') → (regex '^(.*?) enlaces$', plantilla '\\1 links')."""
    rx = "^" + "(.*?)".join(re.escape(p) for p in origen.split("{}")) + "$"
    n = [0]

    def num(_m):
        n[0] += 1
        return f"\\{n[0]}"
    return rx, re.sub(r"\{\}", num, destino.replace("\\", "\\\\"))


def tr(texto):
    """Traduce un texto en español al idioma activo (si no hay traducción, lo devuelve igual)."""
    if _codigo == ORIGINAL or not isinstance(texto, str) or not texto.strip():
        return texto
    r = _cache.get(texto)
    if r is not None:
        return r
    r = _traducir(texto)
    if len(_cache) < 5000:
        _cache[texto] = r
    return r


def _traducir(texto: str) -> str:
    if texto in _textos:
        return _textos[texto]
    if " · " in texto and "\n" not in texto:  # «a · b · c»: se traduce cada parte (antes que los patrones, que son voraces)
        r = " · ".join(_traducir(p) for p in texto.split(" · "))
        if r != texto:
            return r
    for rx, plantilla in _patrones:
        m = rx.match(texto)
        if m:
            try:
                # los trozos capturados también se traducen (p. ej. una línea de estado dentro de un texto mayor)
                grupos = [g if (not g or g.strip().isdigit()) else _traducir(g) for g in m.groups("")]
                return re.sub(r"\\(\d)", lambda x: grupos[int(x.group(1)) - 1], plantilla)
            except (re.error, IndexError):
                break
    # prefijos de icono («⚠  mensaje») y textos compuestos «a · b · c»: se traduce cada parte
    for pref in ("⚠  ", "⚠ ", "✔  ", "✔ "):
        if texto.startswith(pref) and len(texto) > len(pref):
            return pref + _traducir(texto[len(pref):])
    # texto con varias líneas: se traduce cada línea / párrafo por separado
    if "\n" in texto:
        return "\n".join(_traducir(linea) if linea.strip() else linea for linea in texto.split("\n"))
    if os.environ.get("TORRENTWOLF_I18N_REGISTRO") and re.search(r"[A-Za-zÁÉÍÓÚáéíóúñÑ]{3}", texto):
        _registro.add(texto)
    return texto


def original(texto: str) -> str:
    """Operación inversa: del texto mostrado al español original (para elegir valores internos)."""
    return _inversa.get(texto, texto)


def mes_corto(n: int) -> str:
    return _meses[n - 1]


def registro() -> set[str]:
    return set(_registro)


# --------------------------------------------------------------------------- widgets de customtkinter
_CLAVES = {"CTkLabel": ("text",), "CTkButton": ("text",), "CTkSwitch": ("text",), "CTkCheckBox": ("text",),
           "CTkRadioButton": ("text",), "CTkEntry": ("placeholder_text",)}
_instalado = False


def instalar() -> None:
    """Envuelve __init__ y configure de los widgets con texto para traducirlo al vuelo (una sola vez)."""
    global _instalado
    if _instalado:
        return
    import customtkinter as ctk
    for nombre, claves in _CLAVES.items():
        cls = getattr(ctk, nombre)
        _envolver(cls, claves)
    _instalado = True


def _envolver(cls, claves) -> None:
    init, conf = cls.__init__, cls.configure

    def __init__(self, *a, **kw):
        self._tw_orig = {}
        for k in claves:
            if isinstance(kw.get(k), str):
                self._tw_orig[k] = kw[k]
                kw[k] = tr(kw[k])
        init(self, *a, **kw)

    def configure(self, *a, **kw):
        orig = self.__dict__.setdefault("_tw_orig", {})
        for k in claves:
            if isinstance(kw.get(k), str):
                orig[k] = kw[k]
                kw[k] = tr(kw[k])
        return conf(self, *a, **kw)

    cls.__init__, cls.configure = __init__, configure
    cls._tw_configure_original = conf


def retraducir(raiz) -> None:
    """Vuelve a traducir todos los textos ya creados (al cambiar de idioma con el programa abierto)."""
    pila = [raiz]
    while pila:
        w = pila.pop()
        try:
            pila.extend(w.winfo_children())
        except Exception:
            continue
        orig = getattr(w, "_tw_orig", None)
        if not orig:
            continue
        conf = getattr(type(w), "_tw_configure_original", None)
        for k, v in orig.items():
            try:
                if conf:
                    conf(w, **{k: tr(v)})
                else:
                    w.configure(**{k: tr(v)})
            except Exception:
                pass
