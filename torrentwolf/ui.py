"""Interfaz de Torrentwolf: negro y verde, con todo redondeado (customtkinter)."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from tkinter import filedialog

import customtkinter as ctk

from . import i18n
from .emule import ENLACE_WEB_AMULE, analizar_ed2k
from .enlaces import extraer_enlaces, id_enlace
from .engine import EventoAmenaza, Motor
from .peliculas import WEB_OMDB_CLAVE, WEB_TMDB_CLAVE
from .ui_busqueda import BusquedaEmule
from .ui_peliculas import VistaPeliculas
from .ui_youtube import VistaYoutube
from .youtube import es_youtube_real

i18n.instalar()
tr = i18n.tr

# ------------------------------------------------------------------ estilo
# Cada color es (modo claro, modo oscuro): customtkinter cambia solo al alternar el tema.
INK = "#050805"        # texto sobre botones de acento (verde/naranja)
BLANCO = "#ffffff"
NEGRO = ("#e4efe8", "#050805")
FONDO = ("#f4faf6", "#0a100b")
PANEL = ("#ffffff", "#111b13")
TARJETA = ("#e6f2ea", "#16241a")
TARJETA_HOVER = ("#d9ece0", "#1c2f21")
VERDE = ("#0e9a42", "#1ed760")
VERDE_OSC = ("#0b7d35", "#14a84a")
VERDE_SUAVE = ("#c8e9d3", "#0f3a1f")
TEXTO = ("#0b1f12", "#e6fff0")
APAGADO = ("#4d6a57", "#7ea08a")
ROJO = "#ff4d4f"
ROJO_OSC = "#c92a2d"
NARANJA = "#ffb020"
GRIS = ("#c3d3c8", "#3a4a3f")
GRIS_HOVER = ("#aebfb3", "#4a5f52")
ROJO_SUAVE = ("#f6d3d4", "#3b1f20")

R_GRANDE = 22
R_MEDIO = 16
R_BOTON = 14

FUENTE = "Segoe UI" if os.name == "nt" else "DejaVu Sans"


def f(tam=13, peso="normal"):
    return ctk.CTkFont(family=FUENTE, size=tam, weight=peso)


def fmt_bytes(n: float) -> str:
    n = float(n)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return "?"


def fmt_vel(n: float) -> str:
    return fmt_bytes(n) + "/s"


def fmt_eta(s: int) -> str:
    if s < 0:
        return "∞"
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m {s % 60:02d}s"
    if s < 86400:
        return f"{s // 3600}h {(s % 3600) // 60:02d}m"
    return f"{s // 86400}d {(s % 86400) // 3600}h"


def abrir_carpeta(ruta: str) -> None:
    try:
        if os.name == "nt":
            os.startfile(ruta)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", ruta])
        else:
            subprocess.Popen(["xdg-open", ruta])
    except Exception:
        pass


def boton(master, texto, comando, color=VERDE, hover=VERDE_OSC, txt=INK, ancho=0, alto=38, tam=13):
    return ctk.CTkButton(master, text=texto, command=comando, fg_color=color, hover_color=hover,
                         text_color=txt, corner_radius=R_BOTON, height=alto, width=ancho, font=f(tam, "bold"))


def boton_suave(master, texto, comando, ancho=0, alto=34):
    return ctk.CTkButton(master, text=texto, command=comando, fg_color=GRIS, hover_color=GRIS_HOVER,
                         text_color=TEXTO, corner_radius=R_BOTON, height=alto, width=ancho, font=f(12, "bold"))


# =================================================================== diálogos
class DialogoBase(ctk.CTkToplevel):
    def __init__(self, app, titulo: str, ancho: int, alto: int):
        super().__init__(app)
        self.app = app
        self.title(tr(titulo))
        self.configure(fg_color=FONDO)
        self.resizable(False, False)
        x = app.winfo_x() + max(0, (app.winfo_width() - ancho) // 2)
        y = app.winfo_y() + max(0, (app.winfo_height() - alto) // 3)
        self.geometry(f"{ancho}x{alto}+{x}+{y}")
        self.transient(app)
        self.after(120, self._modal)

    def _modal(self):
        try:
            self.lift()
            self.focus_force()
            self.grab_set()
        except Exception:
            pass


class DialogoMagnet(DialogoBase):
    def __init__(self, app, al_aceptar):
        super().__init__(app, "Añadir enlace magnet", 600, 230)
        self.al_aceptar = al_aceptar
        marco = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=R_GRANDE)
        marco.pack(fill="both", expand=True, padx=14, pady=14)
        ctk.CTkLabel(marco, text="Enlace magnet", font=f(18, "bold"), text_color=VERDE).pack(
            anchor="w", padx=22, pady=(18, 2))
        ctk.CTkLabel(marco, text="Pega aquí el enlace que empieza por  magnet:?xt=…",
                     font=f(12), text_color=APAGADO).pack(anchor="w", padx=22)
        self.entrada = ctk.CTkEntry(marco, height=42, corner_radius=R_BOTON, fg_color=NEGRO,
                                    border_color=VERDE_OSC, border_width=2, text_color=TEXTO, font=f(13),
                                    placeholder_text="magnet:?xt=urn:btih:…")
        self.entrada.pack(fill="x", padx=22, pady=14)
        self.entrada.bind("<Return>", lambda e: self.aceptar())
        fila = ctk.CTkFrame(marco, fg_color="transparent")
        fila.pack(fill="x", padx=22)
        boton(fila, "Añadir", self.aceptar, ancho=130).pack(side="right")
        boton_suave(fila, "Cancelar", self.destroy, ancho=110, alto=38).pack(side="right", padx=8)
        try:
            portapapeles = self.clipboard_get()
            if portapapeles.strip().lower().startswith("magnet:"):
                self.entrada.insert(0, portapapeles.strip())
        except Exception:
            pass
        self.after(200, self.entrada.focus_set)

    def aceptar(self):
        texto = self.entrada.get().strip()
        if texto:
            self.destroy()
            self.al_aceptar(texto)


class DialogoEnlaces(DialogoBase):
    """Pega cualquier texto y Torrentwolf encuentra los enlaces que haya dentro."""

    def __init__(self, app, al_aceptar):
        super().__init__(app, "Pegar enlaces", 680, 420)
        self.al_aceptar = al_aceptar
        marco = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=R_GRANDE)
        marco.pack(fill="both", expand=True, padx=14, pady=14)
        ctk.CTkLabel(marco, text="Capturador de enlaces", font=f(18, "bold"), text_color=VERDE).pack(
            anchor="w", padx=22, pady=(18, 2))
        ctk.CTkLabel(marco, text="Pega aquí uno o varios enlaces (http, magnet, ed2k…) o un texto que los contenga. Se detectan solos.",
                     font=f(12), text_color=APAGADO).pack(anchor="w", padx=22)
        self.caja = ctk.CTkTextbox(marco, height=190, corner_radius=R_MEDIO, fg_color=NEGRO, border_color=VERDE_OSC,
                                   border_width=2, text_color=TEXTO, font=f(12))
        self.caja.pack(fill="both", expand=True, padx=22, pady=12)
        self.caja.bind("<KeyRelease>", lambda e: self._contar())
        self.caja.bind("<<Paste>>", lambda e: self.after(80, self._contar))
        self.l_cuenta = ctk.CTkLabel(marco, text="0 enlaces detectados", font=f(12, "bold"), text_color=APAGADO)
        self.l_cuenta.pack(anchor="w", padx=22)
        fila = ctk.CTkFrame(marco, fg_color="transparent")
        fila.pack(fill="x", padx=22, pady=14)
        boton(fila, "Añadir a la cola", self.aceptar, ancho=170).pack(side="right")
        boton_suave(fila, "Cancelar", self.destroy, ancho=110, alto=38).pack(side="right", padx=8)
        try:
            txt = self.clipboard_get()
            if extraer_enlaces(txt):
                self.caja.insert("1.0", txt)
        except Exception:
            pass
        self._contar()

    def _contar(self):
        n = len(extraer_enlaces(self.caja.get("1.0", "end")))
        self.l_cuenta.configure(text=f"{n} enlace{'s' if n != 1 else ''} detectado{'s' if n != 1 else ''}",
                                text_color=VERDE if n else APAGADO)

    def aceptar(self):
        enlaces = extraer_enlaces(self.caja.get("1.0", "end"))
        if enlaces:
            self.destroy()
            self.al_aceptar(enlaces)


class DialogoConfirmar(DialogoBase):
    """Diálogo con una pregunta y hasta 3 botones: [(texto, color, hover, valor)]."""

    def __init__(self, app, titulo, mensaje, botones, al_elegir):
        super().__init__(app, titulo, 520, 230)
        marco = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=R_GRANDE)
        marco.pack(fill="both", expand=True, padx=14, pady=14)
        ctk.CTkLabel(marco, text=titulo, font=f(17, "bold"), text_color=VERDE).pack(anchor="w", padx=22, pady=(18, 4))
        ctk.CTkLabel(marco, text=mensaje, font=f(13), text_color=TEXTO, wraplength=440,
                     justify="left").pack(anchor="w", padx=22)
        fila = ctk.CTkFrame(marco, fg_color="transparent")
        fila.pack(side="bottom", fill="x", padx=22, pady=18)
        for texto, color, hover, valor in reversed(botones):
            boton(fila, texto, lambda v=valor: (self.destroy(), al_elegir(v)), color=color, hover=hover,
                  txt=INK if color in (VERDE, NARANJA) else (BLANCO if color == ROJO else TEXTO)).pack(side="right", padx=4)


class DialogoAmenaza(DialogoBase):
    """La alerta del antivirus con las tres opciones pedidas."""

    def __init__(self, app, ev: EventoAmenaza, al_decidir):
        super().__init__(app, "Torrentwolf · Antivirus", 640, 600)
        self.ev = ev
        self.al_decidir = al_decidir
        self.protocol("WM_DELETE_WINDOW", lambda: None)  # hay que elegir una opción
        grave = ev.nivel == "malware"
        color = ROJO if grave else NARANJA

        marco = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=R_GRANDE, border_width=2, border_color=color)
        marco.pack(fill="both", expand=True, padx=12, pady=12)

        cab = ctk.CTkFrame(marco, fg_color=color, corner_radius=R_MEDIO)
        cab.pack(fill="x", padx=16, pady=(16, 10))
        ctk.CTkLabel(cab, text=("⚠  AMENAZA DETECTADA" if grave else "⚠  ARCHIVO SOSPECHOSO"),
                     font=f(22, "bold"), text_color=INK).pack(pady=(12, 0))
        ctk.CTkLabel(cab, text="La descarga está en pausa hasta que decidas qué hacer",
                     font=f(12), text_color=INK).pack(pady=(0, 12))

        datos = ctk.CTkFrame(marco, fg_color=TARJETA, corner_radius=R_MEDIO)
        datos.pack(fill="x", padx=16, pady=6)
        filas = [("Amenaza", ev.amenaza), ("Archivo", ev.ruta_relativa), ("Descarga", ev.torrent),
                 ("Detectado por", ev.motor)]
        for i, (k, v) in enumerate(filas):
            ctk.CTkLabel(datos, text=k, font=f(12, "bold"), text_color=APAGADO, anchor="w", width=110).grid(
                row=i, column=0, sticky="nw", padx=(16, 4), pady=(10 if i == 0 else 3, 3 if i < len(filas) - 1 else 10))
            ctk.CTkLabel(datos, text=v, font=f(12, "bold" if i == 0 else "normal"),
                         text_color=color if i == 0 else TEXTO, anchor="w", justify="left",
                         wraplength=420).grid(row=i, column=1, sticky="nw", padx=4,
                                              pady=(10 if i == 0 else 3, 3 if i < len(filas) - 1 else 10))

        ctk.CTkLabel(marco, text="¿Qué quieres hacer?", font=f(14, "bold"), text_color=TEXTO).pack(
            anchor="w", padx=20, pady=(14, 4))

        def opcion(texto, pista, color_btn, hover, txt, valor):
            boton(marco, texto, lambda: self._elegir(valor), color=color_btn, hover=hover, txt=txt,
                  alto=44, tam=14).pack(fill="x", padx=16)
            ctk.CTkLabel(marco, text=pista, font=f(11), text_color=APAGADO, anchor="w").pack(
                fill="x", padx=24, pady=(2, 8))

        opcion("Poner en cuarentena", "Aísla el archivo en un lugar seguro. La descarga continúa con el resto. (Recomendado)",
               VERDE, VERDE_OSC, INK, "cuarentena")
        opcion("Permitir la descarga", "Conservar el archivo tal cual. Solo si estás seguro de que es de fiar.",
               NARANJA, "#d98f00", INK, "permitir")
        opcion("Eliminar archivo malicioso y detener la descarga", "Borra el archivo y cancela esta descarga.",
               ROJO, ROJO_OSC, BLANCO, "eliminar")
        try:
            self.bell()
        except Exception:
            pass

    def _elegir(self, valor: str):
        self.destroy()
        self.al_decidir(self.ev, valor)


# ===================================================================== tarjeta
class Tarjeta(ctk.CTkFrame):
    def __init__(self, master, app, fila: dict, gestor=None):
        super().__init__(master, fg_color=TARJETA, corner_radius=R_MEDIO)
        self.app = app
        self.gestor = gestor or app.motor      # motor de torrents o gestor de enlaces directos
        self.es_enlace = fila.get("tipo") == "enlace"
        self.es_emule = fila.get("tipo") == "emule"
        self.es_youtube = fila.get("tipo") == "youtube"
        self.externo = self.es_enlace or self.es_emule or self.es_youtube
        self.url = fila.get("url", "")
        self.tid = fila["id"]
        self.ruta = fila["ruta"]
        self.columnconfigure(0, weight=1)

        self.l_nombre = ctk.CTkLabel(self, text="", font=f(15, "bold"), text_color=TEXTO, anchor="w")
        self.l_nombre.grid(row=0, column=0, sticky="ew", padx=(18, 8), pady=(14, 0))
        self.l_estado = ctk.CTkLabel(self, text="", font=f(12), text_color=VERDE, anchor="w")
        self.l_estado.grid(row=1, column=0, sticky="ew", padx=18)
        self.barra = ctk.CTkProgressBar(self, height=14, corner_radius=8, fg_color=NEGRO, progress_color=VERDE)
        self.barra.grid(row=2, column=0, sticky="ew", padx=18, pady=(8, 6))
        self.barra.set(0)
        self.l_info = ctk.CTkLabel(self, text="", font=f(12), text_color=APAGADO, anchor="w")
        self.l_info.grid(row=3, column=0, sticky="ew", padx=18, pady=(0, 14))

        botones = ctk.CTkFrame(self, fg_color="transparent")
        botones.grid(row=0, column=1, rowspan=4, padx=(0, 14), pady=12, sticky="e")
        self.b_pausa = boton_suave(botones, "Pausar", self._pausa, ancho=96)
        self.b_pausa.pack(pady=3)
        boton_suave(botones, "Carpeta", lambda: abrir_carpeta(self.ruta or str(self.app.motor.emule.carpeta_entrada())),
                    ancho=96).pack(pady=3)
        ctk.CTkButton(botones, text="Quitar", width=96, height=34, corner_radius=R_BOTON, fg_color=ROJO_SUAVE,
                      hover_color=ROJO_OSC, text_color=TEXTO, font=f(12, "bold"), command=self._quitar).pack(pady=3)
        self._codigo = ""
        self.bajada_actual = 0.0
        self.actualizar(fila)

    def _pausa(self):
        if self._codigo == "pagina":
            webbrowser.open(self.url)
        elif self._codigo == "pausada" or ((self.es_enlace or self.es_youtube) and self._codigo == "error"):
            self.gestor.reanudar(self.tid)
        else:
            self.gestor.pausar(self.tid)

    def _quitar(self):
        DialogoConfirmar(
            self.app, "Quitar descarga", "¿Quitar esta descarga de la lista?\nPuedes conservar o borrar los archivos descargados.",
            [("Cancelar", GRIS, GRIS_HOVER, None), ("Quitar y conservar archivos", VERDE, VERDE_OSC, "quitar"),
             ("Quitar y borrar archivos", ROJO, ROJO_OSC, "borrar")],
            lambda v: self.app.quitar(self.tid, v == "borrar", self.gestor if self.externo else None) if v else None)

    def actualizar(self, fila: dict):
        self._codigo = fila["codigo"]
        self.bajada_actual = fila["bajada"]
        self.ruta = fila["ruta"]
        self.l_nombre.configure(text=fila["nombre"] or "Obteniendo información…")
        color = {"alerta": ROJO, "error": ROJO, "detenida": ROJO, "pausada": NARANJA, "pagina": NARANJA,
                 "cola": APAGADO}.get(fila["codigo"], VERDE)
        self.l_estado.configure(text=fila["estado"], text_color=color)
        self.barra.configure(progress_color=color if fila["codigo"] != "detenida" else GRIS)
        self.barra.set(min(1.0, max(0.0, fila["progreso"])))
        if fila["codigo"] == "detenida":
            self.l_info.configure(text="Esta descarga fue detenida por el antivirus.")
        elif self.es_youtube:
            fmt = f"{fila['formato']} · {i18n.tr(fila['calidad'])}"
            if fila["codigo"] == "completa":
                self.l_info.configure(text=f"{fmt}   ·   {fmt_bytes(fila['tam'])}")
            elif fila["codigo"] in ("error", "pausada", "cola"):
                self.l_info.configure(text=f"{fmt}   ·   {fila['progreso'] * 100:.0f}%")
            else:
                self.l_info.configure(
                    text=f"{fmt}   ·   {fila['progreso'] * 100:.1f}%   ·   {fmt_bytes(fila['tam'])}   ·   "
                         f"↓ {fmt_vel(fila['bajada'])}   ·   Falta {fmt_eta(fila['eta'])}")
        elif self.es_emule:
            if fila["codigo"] == "completa":
                self.l_info.configure(text=f"100%   ·   {fmt_bytes(fila['tam'])}")
            else:
                self.l_info.configure(
                    text=f"{fila['progreso'] * 100:.1f}%   ·   {fmt_bytes(fila['tam'])}   ·   ↓ {fmt_vel(fila['bajada'])}   ·   "
                         f"Fuentes {fila['seeds']} ({fila['peers']} activas)   ·   Falta {fmt_eta(fila['eta'])}")
        elif self.es_enlace:
            if fila["codigo"] == "pagina":
                self.l_info.configure(text=self.url if len(self.url) < 90 else self.url[:87] + "…")
            elif fila["codigo"] == "completa":
                self.l_info.configure(text=f"100%   ·   {fmt_bytes(fila['tam'])}")
            else:
                tam = fmt_bytes(fila["tam"]) if fila["tam"] else "tamaño desconocido"
                self.l_info.configure(
                    text=f"{fila['progreso'] * 100:.1f}%   ·   {tam}   ·   ↓ {fmt_vel(fila['bajada'])}   ·   "
                         f"Conexiones {fila['peers']}   ·   Falta {fmt_eta(fila['eta'])}")
        else:
            self.l_info.configure(
                text=f"{fila['progreso'] * 100:.1f}%   ·   {fmt_bytes(fila['tam'])}   ·   ↓ {fmt_vel(fila['bajada'])}   "
                     f"↑ {fmt_vel(fila['subida'])}   ·   Semillas {fila['seeds']}   Pares {fila['peers']}   ·   "
                     f"Falta {fmt_eta(fila['eta'])}")
        if fila["codigo"] == "pagina":
            texto_b = "Abrir web"
        elif fila["codigo"] == "pausada" or ((self.es_enlace or self.es_youtube) and fila["codigo"] == "error"):
            texto_b = "Reanudar"
        else:
            texto_b = "Pausar"
        apagado = fila["codigo"] in ("detenida", "alerta") or (self.externo and fila["codigo"] == "completa")
        self.b_pausa.configure(text=texto_b, state="disabled" if apagado else "normal")


# ======================================================================== app
class App(ctk.CTk):
    def __init__(self, motor: Motor | None = None):
        self.motor = motor or Motor()
        i18n.usar(os.environ.get("TORRENTWOLF_IDIOMA") or self.motor.config.get("idioma", "auto"))
        self.motor.catalogo.config["peliculas_idioma"] = self._codigo_peliculas()
        ctk.set_appearance_mode("light" if self.motor.config.get("tema") == "claro" else "dark")
        super().__init__(fg_color=NEGRO)
        self.title("Torrentwolf")
        self.geometry("1120x720")
        self.minsize(920, 600)
        self.motor.al_info = self._info_desde_hilo
        self._mensajes: "queue.Queue[str]" = queue.Queue()
        self._resultados_scan: "queue.Queue" = queue.Queue()
        self.tarjetas: dict[str, Tarjeta] = {}
        self.tarjetas_e: dict[str, Tarjeta] = {}
        self.tarjetas_m: dict[str, Tarjeta] = {}
        self._clip_previo = None
        self._banner_enlaces: list[str] = []
        self._banner_after = None
        self._cola_alertas: list[EventoAmenaza] = []
        self._alerta_abierta: DialogoAmenaza | None = None

        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        self._construir_lateral()
        self._construir_contenido()
        self._construir_barra_estado()
        self.mostrar("descargas")
        self.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.after(300, self._poner_icono)
        self.after(500, self._tick)

    # ------------------------------------------------------------- estructura
    def _construir_lateral(self):
        lat = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=R_GRANDE, width=210)
        lat.grid(row=0, column=0, rowspan=2, sticky="ns", padx=(12, 6), pady=12)
        lat.grid_propagate(False)
        logo = ctk.CTkFrame(lat, fg_color=VERDE, corner_radius=R_MEDIO, height=52)
        logo.pack(fill="x", padx=14, pady=(16, 10))
        ctk.CTkLabel(logo, text="Torrentwolf", font=f(18, "bold"), text_color=INK).pack(pady=12)
        self.navegacion = {}
        for clave, texto in (("descargas", "Torrents"), ("peliculas", "Películas"), ("youtube", "YouTube"), ("enlaces", "Enlaces"), ("emule", "eMule"), ("cuarentena", "Cuarentena"), ("antivirus", "Antivirus"), ("ajustes", "Ajustes")):
            b = ctk.CTkButton(lat, text=texto, height=42, corner_radius=R_BOTON, anchor="w", font=f(14, "bold"),
                              fg_color="transparent", hover_color=VERDE_SUAVE, text_color=TEXTO,
                              command=lambda k=clave: self.mostrar(k))
            b.pack(fill="x", padx=14, pady=4)
            self.navegacion[clave] = b
        self.l_escudo = ctk.CTkLabel(lat, text="", font=f(11), text_color=APAGADO, wraplength=170, justify="left")
        self.l_escudo.pack(side="bottom", padx=14, pady=(0, 16), anchor="w")
        self.l_escudo_titulo = ctk.CTkLabel(lat, text="🛡  Antivirus activo", font=f(13, "bold"), text_color=VERDE)
        self.l_escudo_titulo.pack(side="bottom", padx=14, pady=(0, 4), anchor="w")
        self.l_escudo.configure(text=self.motor.av.info_motor())

    def _construir_contenido(self):
        self.contenedor = ctk.CTkFrame(self, fg_color=FONDO, corner_radius=R_GRANDE)
        self.contenedor.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=(12, 6))
        self.contenedor.columnconfigure(0, weight=1)
        self.contenedor.rowconfigure(0, weight=1)
        self.vistas = {}

        # --- descargas
        v = ctk.CTkFrame(self.contenedor, fg_color="transparent")
        v.columnconfigure(0, weight=1)
        v.rowconfigure(1, weight=1)
        barra = ctk.CTkFrame(v, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 6))
        ctk.CTkLabel(barra, text="Torrents", font=f(24, "bold"), text_color=VERDE).pack(side="left")
        boton(barra, "+  Archivo .torrent", self.añadir_archivo, color=GRIS, hover=GRIS_HOVER, txt=TEXTO,
              ancho=160, alto=40).pack(side="right", padx=(8, 0))
        boton(barra, "+  Enlace magnet", self.añadir_magnet, ancho=160, alto=40).pack(side="right")
        self.lista = ctk.CTkScrollableFrame(v, fg_color="transparent", corner_radius=R_MEDIO,
                                            scrollbar_button_color=VERDE_SUAVE, scrollbar_button_hover_color=VERDE_OSC)
        self.lista.grid(row=1, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self.lista.columnconfigure(0, weight=1)
        self.l_vacio = ctk.CTkLabel(
            self.lista, font=f(14), text_color=APAGADO, justify="center",
            text="Aún no hay torrents.\n\nPulsa «Enlace magnet» o «Archivo .torrent» para empezar.\n"
                 "Cada archivo se analiza con el antivirus en cuanto termina de bajarse.")
        self.l_vacio.grid(row=0, column=0, pady=80)
        self.vistas["descargas"] = v

        # --- películas (índice)
        self.vistas["peliculas"] = VistaPeliculas(self.contenedor, self, self.motor.catalogo)

        # --- YouTube (mp4 / mp3)
        self.vistas["youtube"] = VistaYoutube(self.contenedor, self)

        # --- enlaces directos
        v = ctk.CTkFrame(self.contenedor, fg_color="transparent")
        v.columnconfigure(0, weight=1)
        v.rowconfigure(1, weight=1)
        barra = ctk.CTkFrame(v, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 6))
        ctk.CTkLabel(barra, text="Enlaces directos", font=f(24, "bold"), text_color=VERDE).pack(side="left")
        boton(barra, "+  Pegar enlaces", self.pegar_enlaces, ancho=160, alto=40).pack(side="right")
        self.sw_clip = ctk.CTkSwitch(barra, text="Vigilar portapapeles", progress_color=VERDE, button_color=TEXTO,
                                     button_hover_color=TEXTO, fg_color=GRIS, font=f(12, "bold"),
                                     command=self._cambiar_clip)
        if self.motor.config.get("capturar_portapapeles", True):
            self.sw_clip.select()
        self.sw_clip.pack(side="right", padx=18)
        self.lista_e = ctk.CTkScrollableFrame(v, fg_color="transparent", scrollbar_button_color=VERDE_SUAVE,
                                              scrollbar_button_hover_color=VERDE_OSC)
        self.lista_e.grid(row=1, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self.lista_e.columnconfigure(0, weight=1)
        self.l_vacio_e = ctk.CTkLabel(
            self.lista_e, font=f(14), text_color=APAGADO, justify="center", wraplength=620,
            text="Capturador de enlaces.\n\nCopia cualquier enlace de descarga (o pega una lista con «Pegar enlaces») y "
                 "Torrentwolf lo baja en varios trozos a la vez, con reanudación y antivirus. Los enlaces magnet y los "
                 ".torrent pasan solos a la sección Torrents.\n\nSi un enlace lleva a una página con temporizador o "
                 "captcha, te avisaré para que abras la página, consigas el enlace directo y lo copies.")
        self.l_vacio_e.grid(row=0, column=0, pady=60)
        self.vistas["enlaces"] = v

        # --- eMule (eD2K / Kad)
        v = ctk.CTkFrame(self.contenedor, fg_color="transparent")
        v.columnconfigure(0, weight=1)
        v.rowconfigure(3, weight=1)
        barra = ctk.CTkFrame(v, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 6))
        ctk.CTkLabel(barra, text="eMule · eD2K y Kad", font=f(24, "bold"), text_color=VERDE).pack(side="left")
        boton(barra, "+  Pegar enlaces ed2k", self.pegar_enlaces, ancho=190, alto=40).pack(side="right")
        self.busq = BusquedaEmule(self)                      # barra de búsqueda eD2K / Kad
        menu_red, b_buscar, e_buscar = self.busq.construir_cabecera(barra)
        b_buscar.pack(side="right", padx=(8, 8))
        menu_red.pack(side="right")
        e_buscar.pack(side="right", padx=8)
        c = ctk.CTkFrame(v, fg_color=TARJETA, corner_radius=R_MEDIO)
        c.grid(row=1, column=0, sticky="ew", padx=16, pady=(4, 8))
        c.columnconfigure(0, weight=1)
        self.l_em_titulo = ctk.CTkLabel(c, text="", font=f(16, "bold"), text_color=TEXTO, anchor="w")
        self.l_em_titulo.grid(row=0, column=0, sticky="w", padx=18, pady=(14, 0))
        self.l_em_redes = ctk.CTkLabel(c, text="", font=f(13, "bold"), text_color=VERDE, anchor="w", justify="left")
        self.l_em_redes.grid(row=1, column=0, sticky="w", padx=18, pady=(2, 0))
        self.l_em_msg = ctk.CTkLabel(c, text="", font=f(12), text_color=APAGADO, anchor="w", justify="left",
                                     wraplength=470)
        self.l_em_msg.grid(row=2, column=0, sticky="w", padx=18, pady=(2, 14))
        fb = ctk.CTkFrame(c, fg_color="transparent")
        fb.grid(row=0, column=1, rowspan=3, padx=14, pady=12, sticky="e")
        self.b_em_activar = boton(fb, "Activar eMule", self._em_activar, ancho=180, alto=36)
        self.b_em_activar.grid(row=0, column=0, pady=3)
        self.b_em_redes = boton_suave(fb, "Conectar a las redes", self._em_redes, ancho=180)
        self.b_em_redes.grid(row=1, column=0, pady=3)
        self.b_em_web = boton_suave(fb, "Descargar aMule", lambda: webbrowser.open(ENLACE_WEB_AMULE), ancho=180)
        self.b_em_web.grid(row=2, column=0, pady=3)
        self.b_em_ruta = boton_suave(fb, "Elegir amuled…", self._em_elegir_ruta, ancho=180)
        self.b_em_ruta.grid(row=3, column=0, pady=3)
        self.lista_m = ctk.CTkScrollableFrame(v, fg_color="transparent", scrollbar_button_color=VERDE_SUAVE,
                                              scrollbar_button_hover_color=VERDE_OSC)
        self.lista_m.grid(row=3, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.lista_m.columnconfigure(0, weight=1)
        self.l_vacio_m = ctk.CTkLabel(
            self.lista_m, font=f(14), text_color=APAGADO, justify="center", wraplength=620,
            text="Descargas de las redes eD2K y Kad.\n\nCopia un enlace  ed2k://|file|…  o pégalo con «Pegar enlaces "
                 "ed2k». Torrentwolf maneja aMule por ti en segundo plano y analiza cada archivo al terminar.\n\n"
                 "Estas redes son lentas al principio: puede tardar unos minutos en encontrar fuentes.")
        self.l_vacio_m.grid(row=0, column=0, pady=40)
        self.busq.construir_cuerpo(v, 2, 3, self.lista_m)
        self.vistas["emule"] = v

        # --- cuarentena
        v = ctk.CTkFrame(self.contenedor, fg_color="transparent")
        v.columnconfigure(0, weight=1)
        v.rowconfigure(1, weight=1)
        barra = ctk.CTkFrame(v, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 6))
        ctk.CTkLabel(barra, text="Cuarentena", font=f(24, "bold"), text_color=VERDE).pack(side="left")
        boton_suave(barra, "Abrir carpeta", lambda: abrir_carpeta(str(self.motor.carpeta_cuarentena)),
                    ancho=130, alto=40).pack(side="right")
        self.lista_q = ctk.CTkScrollableFrame(v, fg_color="transparent", scrollbar_button_color=VERDE_SUAVE,
                                              scrollbar_button_hover_color=VERDE_OSC)
        self.lista_q.grid(row=1, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self.lista_q.columnconfigure(0, weight=1)
        self.vistas["cuarentena"] = v

        # --- antivirus
        v = ctk.CTkScrollableFrame(self.contenedor, fg_color="transparent", scrollbar_button_color=VERDE_SUAVE)
        v.columnconfigure(0, weight=1)
        ctk.CTkLabel(v, text="Antivirus", font=f(24, "bold"), text_color=VERDE).grid(
            row=0, column=0, sticky="w", padx=16, pady=(16, 8))
        self._construir_antivirus(v)
        self.vistas["antivirus"] = v

        # --- ajustes
        v = ctk.CTkScrollableFrame(self.contenedor, fg_color="transparent", scrollbar_button_color=VERDE_SUAVE)
        v.columnconfigure(0, weight=1)
        ctk.CTkLabel(v, text="Ajustes", font=f(24, "bold"), text_color=VERDE).grid(
            row=0, column=0, sticky="w", padx=16, pady=(16, 8))
        self._construir_ajustes(v)
        self.vistas["ajustes"] = v

    def _tarjeta_ajuste(self, padre, fila, titulo, detalle):
        c = ctk.CTkFrame(padre, fg_color=TARJETA, corner_radius=R_MEDIO)
        c.grid(row=fila, column=0, sticky="ew", padx=12, pady=6)
        c.columnconfigure(0, weight=1)
        ctk.CTkLabel(c, text=titulo, font=f(15, "bold"), text_color=TEXTO, anchor="w").grid(
            row=0, column=0, sticky="w", padx=18, pady=(14, 0))
        if detalle:
            ctk.CTkLabel(c, text=detalle, font=f(12), text_color=APAGADO, anchor="w", justify="left",
                         wraplength=560).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 12))
        else:
            c.grid_rowconfigure(1, minsize=4)
        return c

    def _interruptor(self, padre, fila, texto, clave, al_cambiar):
        sw = ctk.CTkSwitch(padre, text=texto, progress_color=VERDE, button_color=TEXTO, button_hover_color=TEXTO,
                           fg_color=GRIS, font=f(13), command=lambda: al_cambiar(bool(sw.get())))
        if self.motor.config.get(clave):
            sw.select()
        sw.grid(row=fila, column=0, sticky="w", padx=18, pady=(0, 10))
        return sw

    def _construir_ajustes(self, v):
        m = self.motor
        # apariencia
        c = self._tarjeta_ajuste(v, 1, "Apariencia e idioma", "Elige entre el modo oscuro (negro y verde) y el modo claro, y el idioma del programa.")
        fila_tema = ctk.CTkFrame(c, fg_color="transparent")
        fila_tema.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 14))
        self.b_tema = {}
        for clave, texto in (("oscuro", "Modo oscuro"), ("claro", "Modo claro")):
            b = ctk.CTkButton(fila_tema, text=texto, width=140, height=38, corner_radius=R_BOTON, font=f(13, "bold"),
                              command=lambda k=clave: self.cambiar_tema(k))
            b.pack(side="left", padx=(0, 8))
            self.b_tema[clave] = b
        self._marcar_tema()
        fila_id = ctk.CTkFrame(c, fg_color="transparent")
        fila_id.grid(row=3, column=0, sticky="w", padx=18, pady=(0, 14))
        ctk.CTkLabel(fila_id, text="Idioma / Language", font=f(13, "bold"), text_color=TEXTO, width=150,
                     anchor="w").pack(side="left")
        self._idiomas = i18n.disponibles()
        self.menu_idioma = ctk.CTkOptionMenu(fila_id, values=list(self._idiomas.values()), width=170, height=36,
                                             corner_radius=R_BOTON, fg_color=GRIS, button_color=GRIS_HOVER,
                                             button_hover_color=VERDE_OSC, text_color=TEXTO, font=f(13),
                                             dropdown_fg_color=PANEL, dropdown_text_color=TEXTO,
                                             command=self.cambiar_idioma)
        self.menu_idioma.set(self._idiomas.get(i18n.codigo(), "Español"))
        self.menu_idioma.pack(side="left")
        # carpeta
        c = self._tarjeta_ajuste(v, 2, "Carpeta de descargas", "Donde se guardan los archivos nuevos.")
        self.l_carpeta = ctk.CTkLabel(c, text=m.config["carpeta_descargas"], font=f(12, "bold"), text_color=VERDE,
                                      wraplength=500, justify="left")
        self.l_carpeta.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 14))
        boton_suave(c, "Cambiar…", self.cambiar_carpeta, ancho=110).grid(row=0, column=1, rowspan=2, padx=16)
        # velocidad
        c = self._tarjeta_ajuste(v, 3, "Velocidad (KiB/s)",
                                 "0 = sin límite: máxima velocidad (lo recomendado). Pon un límite si necesitas "
                                 "dejar ancho de banda libre para otras cosas.")
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 14))
        self.e_bajada = self._entrada_num(fila, "Bajada máx.", m.config["limite_bajada_kib"])
        self.e_subida = self._entrada_num(fila, "Subida máx.", m.config["limite_subida_kib"])
        boton(fila, "Aplicar", self.aplicar_limites, ancho=100, alto=34).pack(side="left", padx=10)
        # conexión
        c = self._tarjeta_ajuste(v, 4, "Conexión",
                                 "Puerto de escucha (ábrelo en el router si puedes) y límites de conexiones. "
                                 "Más conexiones = más velocidad si tu equipo y tu router lo aguantan.")
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 6))
        self.e_puerto = self._entrada_num(fila, "Puerto", m.config["puerto"])
        self.e_conex = self._entrada_num(fila, "Conexiones máx.", m.config["max_conexiones"])
        self.e_simul = self._entrada_num(fila, "Descargas simultáneas (0 = todas)", m.config["max_descargas"])
        boton(c, "Aplicar conexión", self.aplicar_conexion, ancho=150, alto=34).grid(
            row=3, column=0, sticky="w", padx=18, pady=(4, 14))
        # descubrimiento de pares
        c = self._tarjeta_ajuste(v, 5, "Encontrar más pares",
                                 "Cuantos más pares encuentres, más rápido descargas. Recomendado: todo activado. "
                                 "En torrents privados se desactivan solos.")
        self._interruptor(c, 2, "DHT (red descentralizada)", "dht", lambda x: self._guardar_red("dht", x))
        self._interruptor(c, 3, "Descubrimiento en la red local (LSD)", "lsd", lambda x: self._guardar_red("lsd", x))
        self._interruptor(c, 4, "Abrir puertos automáticamente (UPnP / NAT-PMP)", "upnp",
                          lambda x: self._guardar_red("upnp", x))
        self._interruptor(c, 5, "Añadir trackers públicos extra", "trackers_extra", self._cambiar_trackers)
        # compartir
        c = self._tarjeta_ajuste(v, 6, "Al completar", "Qué hacer cuando termina una descarga.")
        self._interruptor(c, 2, "Dejar de compartir al terminar (no subir más)", "detener_al_completar",
                          lambda x: self._guardar_red("detener_al_completar", x, aplicar=False))
        # enlaces directos
        c = self._tarjeta_ajuste(v, 7, "Enlaces directos (capturador)",
                                 "Cuántos trozos baja a la vez cada archivo (más = más rápido, hasta que el servidor "
                                 "te limite) y cuántos archivos descarga a la vez.")
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 8))
        self.e_trozos = self._entrada_num(fila, "Conexiones por archivo (1-32)", m.config["enlaces_conexiones"])
        self.e_simult_e = self._entrada_num(fila, "Archivos a la vez", m.config["enlaces_simultaneas"])
        boton(fila, "Aplicar", self.aplicar_enlaces, ancho=100, alto=34).pack(side="left", padx=6)
        self._interruptor(c, 3, "Vigilar el portapapeles y ofrecer descargar los enlaces que copies",
                          "capturar_portapapeles", self._guardar_clip)
        self.l_carpeta_e = ctk.CTkLabel(c, text=self.motor.enlaces.carpeta(), font=f(12, "bold"), text_color=VERDE,
                                        wraplength=500, justify="left")
        self.l_carpeta_e.grid(row=4, column=0, sticky="w", padx=18, pady=(0, 6))
        boton_suave(c, "Cambiar carpeta de enlaces…", self.cambiar_carpeta_enlaces, ancho=220).grid(
            row=5, column=0, sticky="w", padx=18, pady=(0, 14))
        # eMule
        c = self._tarjeta_ajuste(v, 8, "eMule (redes eD2K y Kad)",
                                 "No hay que instalar nada: Torrentwolf trae aMule por dentro (se descarga solo la primera vez) y se "
                                 "conecta solo a eD2K y Kad. Los cambios se aplican al reiniciar eMule. Para más velocidad, "
                                 "abre en el router los puertos TCP y UDP.")
        self.l_em_ruta = ctk.CTkLabel(c, text="", font=f(12, "bold"), text_color=VERDE, anchor="w", wraplength=480,
                                      justify="left")
        self.l_em_ruta.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 6))
        boton_suave(c, "Elegir amuled…", self._em_elegir_ruta, ancho=140).grid(row=0, column=1, rowspan=2, padx=16)
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=3, column=0, sticky="w", padx=18, pady=(0, 6))
        self.e_em_tcp = self._entrada_num(fila, "Puerto TCP", m.config["emule_puerto_tcp"])
        self.e_em_udp = self._entrada_num(fila, "Puerto UDP", m.config["emule_puerto_udp"])
        self.e_em_ec = self._entrada_num(fila, "Puerto de control", m.config["emule_puerto_ec"])
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=4, column=0, sticky="w", padx=18, pady=(0, 8))
        self.e_em_baj = self._entrada_num(fila, "Bajada máx. (KiB/s, 0 = sin límite)", m.config["emule_bajada_kib"])
        self.e_em_sub = self._entrada_num(fila, "Subida máx.", m.config["emule_subida_kib"])
        self._interruptor(c, 5, "Conectar a la red eD2K (servidores)", "emule_ed2k",
                          lambda x: self._guardar_red("emule_ed2k", x, aplicar=False))
        self._interruptor(c, 6, "Conectar a la red Kad (sin servidores)", "emule_kad",
                          lambda x: self._guardar_red("emule_kad", x, aplicar=False))
        self.l_em_carpeta = ctk.CTkLabel(c, text=str(self.motor.emule.carpeta_base()), font=f(12, "bold"),
                                         text_color=VERDE, wraplength=500, justify="left")
        self.l_em_carpeta.grid(row=7, column=0, sticky="w", padx=18, pady=(0, 6))
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=8, column=0, sticky="w", padx=18, pady=(0, 14))
        boton_suave(fila, "Cambiar carpeta de eMule…", self.cambiar_carpeta_emule, ancho=210).pack(side="left")
        boton(fila, "Aplicar y reiniciar eMule", self.aplicar_emule, ancho=210, alto=34).pack(side="left", padx=8)

        # Películas
        c = self._tarjeta_ajuste(v, 9, "Películas (índice)",
                                 "No necesitas ninguna clave: el catálogo sale de Wikidata y la nota de IMDb de sus datos públicos. "
                                 "Si quieres mejores carátulas y estrenos, puedes poner una clave gratuita de TMDb (opcional).")
        self.e_tmdb = self._entrada_texto(c, 2, "Clave de TMDb (opcional)", m.config.get("tmdb_clave", ""))
        self.e_omdb = self._entrada_texto(c, 3, "Clave de OMDb (opcional, no hace falta)", m.config.get("omdb_clave", ""))
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=4, column=0, sticky="w", padx=18, pady=(4, 14))
        boton(fila, "Guardar claves", self.guardar_claves_peliculas, ancho=150, alto=34).pack(side="left")
        boton_suave(fila, "Conseguir clave TMDb", lambda: webbrowser.open(WEB_TMDB_CLAVE), ancho=170).pack(side="left", padx=8)
        boton_suave(fila, "Conseguir clave OMDb", lambda: webbrowser.open(WEB_OMDB_CLAVE), ancho=170).pack(side="left")

    def _entrada_texto(self, padre, fila, titulo, valor):
        fr = ctk.CTkFrame(padre, fg_color="transparent")
        fr.grid(row=fila, column=0, sticky="w", padx=18, pady=(0, 6))
        ctk.CTkLabel(fr, text=titulo, font=f(12), text_color=APAGADO, width=250, anchor="w").pack(side="left")
        e = ctk.CTkEntry(fr, width=300, height=34, corner_radius=R_BOTON, fg_color=NEGRO, border_color=VERDE_OSC,
                         text_color=TEXTO, font=f(13), show="•")
        e.insert(0, valor)
        e.pack(side="left")
        return e

    def guardar_claves_peliculas(self):
        self.motor.config["tmdb_clave"] = self.e_tmdb.get().strip()
        self.motor.config["omdb_clave"] = self.e_omdb.get().strip()
        self.motor.guardar_config()
        self.vistas["peliculas"]._cargado = False
        self.info("Claves guardadas")

    def _guardar_red(self, clave: str, valor, aplicar: bool = True):
        self.motor.config[clave] = valor
        if aplicar:
            self.motor.aplicar_red()
        else:
            self.motor.guardar_config()

    def aplicar_conexion(self):
        try:
            puerto, conex, simul = int(self.e_puerto.get()), int(self.e_conex.get()), int(self.e_simul.get() or 0)
            if not (1024 <= puerto <= 65535) or conex < 10 or simul < 0:
                raise ValueError
        except ValueError:
            self._error("Datos no válidos.\nPuerto: 1024–65535 · Conexiones: 10 o más · Simultáneas: 0 o más.")
            return
        self.motor.config.update(puerto=puerto, max_conexiones=conex, max_descargas=simul)
        self.motor.aplicar_red()
        self.info("Ajustes de conexión aplicados")

    @staticmethod
    def _codigo_peliculas() -> str:
        return {"es": "es-ES", "en": "en-US"}.get(i18n.codigo(), f"{i18n.codigo()}-{i18n.codigo().upper()}")

    def cambiar_idioma(self, nombre: str):
        """Cambia el idioma con el programa abierto (nombre = el que sale en el selector)."""
        cod = next((c for c, n in self._idiomas.items() if n == nombre), "es")
        self.motor.config["idioma"] = cod
        self.motor.guardar_config()
        i18n.usar(cod)
        self.motor.catalogo.config["peliculas_idioma"] = self._codigo_peliculas()
        i18n.retraducir(self)
        self.title("Torrentwolf")
        self.busq.idioma_cambiado()
        self.vistas["peliculas"].idioma_cambiado()
        self.vistas["youtube"].idioma_cambiado()
        self.refrescar_emule()

    def _marcar_tema(self):
        actual = self.motor.config["tema"]
        for k, b in self.b_tema.items():
            sel = k == actual
            b.configure(fg_color=VERDE if sel else GRIS, hover_color=VERDE_OSC if sel else GRIS_HOVER,
                        text_color=INK if sel else TEXTO)

    def cambiar_tema(self, valor: str):
        valor = "claro" if valor.lower().startswith("claro") else "oscuro"
        self.motor.config["tema"] = valor
        self.motor.guardar_config()
        ctk.set_appearance_mode("light" if valor == "claro" else "dark")
        self._marcar_tema()

    def _construir_antivirus(self, v):
        m = self.motor
        c = self._tarjeta_ajuste(v, 1, "Estado de la protección", "")
        self.l_av_estado = ctk.CTkLabel(c, text="", font=f(16, "bold"), anchor="w")
        self.l_av_estado.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 4))
        self.l_av_detalle = ctk.CTkLabel(c, text="", font=f(12), text_color=APAGADO, anchor="w", justify="left",
                                         wraplength=560)
        self.l_av_detalle.grid(row=3, column=0, sticky="w", padx=18, pady=(0, 14))
        c = self._tarjeta_ajuste(v, 2, "Protección",
                                 "Cada archivo se analiza en cuanto termina de descargarse. Si hay una amenaza, la "
                                 "descarga se pausa y te pregunta qué hacer.")
        self.sw_av = self._interruptor(c, 2, "Antivirus activado", "av_activo", lambda x: self._cambiar_av(activo=x))
        self.sw_defender = self._interruptor(c, 3, "Usar también Microsoft Defender (solo Windows)", "usar_defender",
                                             lambda x: self._cambiar_av(defender=x))
        self.sw_exe = self._interruptor(c, 4, "Avisar de ejecutables (.exe, .bat, .msi, .js…) dentro de las descargas",
                                        "av_ejecutables", lambda x: self._cambiar_av(ejecutables=x))
        c = self._tarjeta_ajuste(v, 3, "Herramientas", "Prueba la alerta o analiza cualquier archivo a mano.")
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 14))
        boton(fila, "Probar la alerta", self.probar_alerta, ancho=150, alto=36).pack(side="left", padx=(0, 8))
        boton_suave(fila, "Analizar un archivo…", self.analizar_manual, ancho=170, alto=36).pack(side="left", padx=4)
        boton_suave(fila, "Ver cuarentena", lambda: self.mostrar("cuarentena"), ancho=140, alto=36).pack(side="left", padx=4)
        c = self._tarjeta_ajuste(v, 4, "Base de firmas",
                                 "Puedes añadir hashes SHA-256 de malware conocido, uno por línea con su nombre.")
        self.l_firmas = ctk.CTkLabel(c, text="", font=f(12, "bold"), text_color=VERDE, anchor="w")
        self.l_firmas.grid(row=2, column=0, sticky="w", padx=18, pady=(0, 6))
        fila = ctk.CTkFrame(c, fg_color="transparent")
        fila.grid(row=3, column=0, sticky="w", padx=18, pady=(0, 14))
        boton_suave(fila, "Abrir archivo de firmas", lambda: abrir_carpeta(str(m.av.archivo_firmas)),
                    ancho=190, alto=34).pack(side="left", padx=(0, 8))
        boton_suave(fila, "Recargar firmas", self._recargar_firmas, ancho=150, alto=34).pack(side="left")
        self.refrescar_antivirus()

    def _cambiar_av(self, **kw):
        self.motor.set_antivirus(**kw)
        self.refrescar_antivirus()

    def _recargar_firmas(self):
        self.motor.av.recargar_firmas()
        self.refrescar_antivirus()
        self.info("Firmas recargadas")

    def refrescar_antivirus(self):
        m = self.motor
        activo = m.config["av_activo"]
        self.l_av_estado.configure(text="🛡  Protegido" if activo else "⚠  Antivirus DESACTIVADO",
                                   text_color=VERDE if activo else ROJO)
        self.l_av_detalle.configure(
            text=f"{m.av.info_motor()}\nAmenazas detectadas en esta sesión: {m.total_amenazas()}"
                 f"  ·  Archivos en cuarentena: {len(m.listar_cuarentena())}")
        self.l_firmas.configure(text=f"{len(m.av.firmas) + 1} firmas cargadas (incluye EICAR)")
        self.l_escudo.configure(text=m.av.info_motor())
        self.l_escudo_titulo.configure(text="🛡  Antivirus activo" if activo else "⚠  Antivirus apagado",
                                       text_color=VERDE if activo else ROJO)

    def analizar_manual(self):
        r = filedialog.askopenfilename(title=tr("Elige un archivo para analizar"))
        if not r:
            return

        def tarea():
            res = self.motor.av.escanear(r)
            self._resultados_scan.put((r, res))
        threading.Thread(target=tarea, daemon=True).start()
        self.info("Analizando…")

    def _entrada_num(self, padre, titulo, valor):
        ctk.CTkLabel(padre, text=titulo, font=f(12), text_color=APAGADO).pack(side="left", padx=(0, 6))
        e = ctk.CTkEntry(padre, width=90, height=34, corner_radius=R_BOTON, fg_color=NEGRO, border_color=VERDE_OSC,
                         text_color=TEXTO, font=f(13))
        e.insert(0, str(valor))
        e.pack(side="left", padx=(0, 14))
        return e

    def _construir_barra_estado(self):
        b = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=R_MEDIO, height=44)
        b.grid(row=1, column=1, sticky="ew", padx=(6, 12), pady=(0, 12))
        self.l_vel = ctk.CTkLabel(b, text="↓ 0 B/s     ↑ 0 B/s", font=f(13, "bold"), text_color=VERDE)
        self.l_vel.pack(side="left", padx=18, pady=10)
        self.l_msg = ctk.CTkLabel(b, text="", font=f(12), text_color=APAGADO)
        self.l_msg.pack(side="right", padx=18)
        self.l_dht = ctk.CTkLabel(b, text="", font=f(12), text_color=APAGADO)
        self.l_dht.pack(side="right", padx=8)

    # ---------------------------------------------------------------- acciones
    def mostrar(self, clave: str):
        for k, v in self.vistas.items():
            v.grid_forget()
        self.vistas[clave].grid(row=0, column=0, sticky="nsew")
        for k, b in self.navegacion.items():
            b.configure(fg_color=VERDE if k == clave else "transparent",
                        text_color=INK if k == clave else TEXTO)
        if clave == "cuarentena":
            self.refrescar_cuarentena()
        elif clave == "emule":
            self.refrescar_emule()
        elif clave == "peliculas":
            self.vistas["peliculas"].al_mostrar()
        elif clave == "youtube":
            self.vistas["youtube"].al_mostrar()

    def añadir_magnet(self):
        DialogoMagnet(self, self._procesar_magnet)

    def _procesar_magnet(self, enlace: str):
        try:
            self.motor.añadir_magnet(enlace)
            self.info("Enlace magnet añadido")
            self.mostrar("descargas")
        except Exception as e:
            self._error(f"No se pudo añadir el enlace:\n{e}")

    def añadir_archivo(self):
        rutas = filedialog.askopenfilenames(title=tr("Elige archivos .torrent"),
                                            filetypes=[("Torrent", "*.torrent"), ("Todos", "*.*")])
        for r in rutas:
            self.abrir_externo(r)

    def abrir_externo(self, valor: str):
        """Abre un .torrent o un enlace magnet (también desde la línea de comandos)."""
        try:
            if valor.lower().startswith("magnet:"):
                self.motor.añadir_magnet(valor)
            else:
                self.motor.añadir_torrent(valor)
            self.info("Descarga añadida")
        except Exception as e:
            self._error(f"No se pudo añadir «{valor}»:\n{e}")

    # ------------------------------------------------------------------ eMule
    def _em_activar(self):
        g = self.motor.emule
        p = g.estado["proceso"]
        if p in ("error", "sin_amule"):
            g.reintentar()
        elif p == "apagado" or not self.motor.config.get("emule_activo"):
            g.activar(True)
        else:
            g.activar(False)

    def _em_redes(self):
        e = self.motor.emule.estado
        if e["ed2k"] in ("conectado", "conectando") or e["kad"] in ("conectado", "firewalled", "iniciando"):
            self.motor.emule.desconectar_redes()
        else:
            self.motor.emule.conectar_redes()

    def _em_elegir_ruta(self):
        r = filedialog.askopenfilename(title=tr("Elige amuled.exe (o amule.exe)"),
                                       filetypes=[("aMule", "amuled.exe amule.exe amuled"), ("Todos", "*.*")])
        if r:
            self.motor.config["emule_ruta"] = r
            self.motor.guardar_config()
            self.motor.emule.reintentar()
            self.info("Ruta de aMule guardada")

    def cambiar_carpeta_emule(self):
        r = filedialog.askdirectory(title=tr("Carpeta de eMule"), initialdir=str(self.motor.emule.carpeta_base()))
        if r:
            self.motor.config["emule_carpeta"] = r
            self.motor.guardar_config()
            self.l_em_carpeta.configure(text=r)

    def aplicar_emule(self):
        try:
            tcp, udp, ec = int(self.e_em_tcp.get()), int(self.e_em_udp.get()), int(self.e_em_ec.get())
            baj, sub = int(self.e_em_baj.get() or 0), int(self.e_em_sub.get() or 0)
            if not all(1024 <= x <= 65535 for x in (tcp, udp, ec)) or len({tcp, udp, ec}) < 3 or baj < 0 or sub < 0:
                raise ValueError
        except ValueError:
            self._error("Datos no válidos.\nLos tres puertos deben ser distintos y estar entre 1024 y 65535. "
                        "Los límites, 0 o más.")
            return
        self.motor.config.update(emule_puerto_tcp=tcp, emule_puerto_udp=udp, emule_puerto_ec=ec,
                                 emule_bajada_kib=baj, emule_subida_kib=sub)
        self.motor.guardar_config()
        g = self.motor.emule
        if g.estado["proceso"] == "conectado":
            g.reiniciar()
        else:
            g.reintentar()
        self.info("Ajustes de eMule guardados: aplicando…")

    def refrescar_emule(self):
        g = self.motor.emule
        e = g.estado
        p = e["proceso"]
        activo = bool(self.motor.config.get("emule_activo"))
        redes, msg = "", e.get("msg", "")
        if p == "apagado":
            titulo = "eMule está apagado"
            msg = ("Actívalo para descargar enlaces ed2k:// de las redes eD2K y Kad. No hay que instalar nada: "
                   "Torrentwolf se encarga de todo y se conecta solo a los servidores y a Kad.")
        elif p == "instalando":
            titulo = "Preparando eMule…"
            msg = msg or "Descargando aMule portátil."
        elif p == "iniciando":
            titulo = "Arrancando aMule…"
            msg = msg or "Un momento."
        elif p == "sin_amule":
            titulo = "⚠  No se encontró aMule"
        elif p == "error":
            titulo = "⚠  Problema con eMule"
        else:
            titulo = "✔  aMule listo"
            ed = {"conectado": "Conectado" + (" (ID alto)" if e["alto_id"] else " (ID bajo)"),
                  "conectando": "Conectando…", "desconectado": "Desconectado"}[e["ed2k"]]
            if e["ed2k"] == "conectado" and e["servidor"]:
                ed += f" · {e['servidor']}"
            kad = {"conectado": "Conectado", "firewalled": "Conectado (cortafuegos)", "iniciando": "Buscando nodos…",
                   "desconectado": "Desconectado"}[e["kad"]]
            if e["kad"] in ("conectado", "firewalled") and e["kad_nodos"]:
                kad += f" · {e['kad_nodos']} nodos"
            redes = f"eD2K: {ed}        Kad: {kad}"
            if e["ed2k"] == "conectado" and not e["alto_id"]:
                msg = "ID bajo: abre los puertos TCP y UDP de eMule en tu router para descargar más rápido."
            elif e["ed2k"] == "desconectado" and e["kad"] == "desconectado":
                msg = "Sin conexión a las redes. Pulsa «Conectar a las redes»."
            else:
                msg = ""
        self.l_em_titulo.configure(text=titulo, text_color=ROJO if p in ("error", "sin_amule") else TEXTO)
        self.l_em_redes.configure(text=redes)
        self.l_em_msg.configure(text=msg)
        self.b_em_activar.configure(text="Reintentar" if p in ("error", "sin_amule")
                                    else ("Activar eMule" if (p == "apagado" or not activo) else "Apagar eMule"))
        for b, visible in ((self.b_em_redes, p == "conectado"), (self.b_em_web, p == "sin_amule"),
                           (self.b_em_ruta, p == "sin_amule")):
            if visible:
                b.grid()
            else:
                b.grid_remove()
        if p == "conectado":
            activas = e["ed2k"] in ("conectado", "conectando") or e["kad"] in ("conectado", "firewalled", "iniciando")
            self.b_em_redes.configure(text="Desconectar de las redes" if activas else "Conectar a las redes")
        ruta = self.motor.config.get("emule_ruta") or g.buscar_ejecutable()
        self.l_em_ruta.configure(text=f"aMule: {ruta}" if ruta else "aMule: se descarga solo la primera vez")

    def quitar(self, tid: str, borrar: bool, gestor=None):
        if gestor is not None:
            gestor.quitar(tid, borrar)
            if gestor is self.motor.youtube:
                t = self.vistas["youtube"].tarjetas.pop(tid, None)
            else:
                t = (self.tarjetas_m if gestor is self.motor.emule else self.tarjetas_e).pop(tid, None)
        else:
            self.motor.quitar(tid, borrar)
            t = self.tarjetas.pop(tid, None)
        if t:
            t.destroy()

    # ------------------------------------------------------ capturador de enlaces
    def pegar_enlaces(self):
        DialogoEnlaces(self, self._añadir_enlaces)

    def _añadir_enlaces(self, lista: list[str]):
        if not lista:
            return
        self._ocultar_banner()
        res = self.motor.enlaces.añadir(lista)
        partes = []
        if res["enlaces"]:
            partes.append(f"{res['enlaces']} enlace(s)")
        if res["magnets"]:
            partes.append(f"{res['magnets']} magnet(s)")
        if res["ed2k"]:
            partes.append(f"{res['ed2k']} ed2k")
        if res["repetidos"]:
            partes.append(f"{res['repetidos']} ya estaban")
        self.info("Añadido: " + ", ".join(partes) if partes else "No se añadió nada")
        if res["errores"]:
            self._error("Algunos enlaces no se pudieron añadir:\n" + "\n".join(res["errores"][:5]))
        self.mostrar("emule" if res["ed2k"] else ("enlaces" if res["enlaces"] else "descargas"))

    def _cambiar_clip(self):
        self._guardar_clip(bool(self.sw_clip.get()))

    def _guardar_clip(self, valor: bool):
        self.motor.config["capturar_portapapeles"] = bool(valor)
        self.motor.guardar_config()
        if valor:
            self.sw_clip.select()
        else:
            self.sw_clip.deselect()

    def aplicar_enlaces(self):
        try:
            t, s = int(self.e_trozos.get()), int(self.e_simult_e.get())
            if not (1 <= t <= 32) or s < 1:
                raise ValueError
        except ValueError:
            self._error("Datos no válidos.\nConexiones por archivo: 1–32 · Archivos a la vez: 1 o más.")
            return
        self.motor.config.update(enlaces_conexiones=t, enlaces_simultaneas=s)
        self.motor.guardar_config()
        self.info("Ajustes de enlaces aplicados")

    def cambiar_carpeta_enlaces(self):
        r = filedialog.askdirectory(title=tr("Carpeta para enlaces directos"), initialdir=self.motor.enlaces.carpeta())
        if r:
            self.motor.config["enlaces_carpeta"] = r
            self.motor.guardar_config()
            self.l_carpeta_e.configure(text=r)

    def _ya_añadido(self, u: str) -> bool:
        if u.lower().startswith("ed2k://"):
            info = analizar_ed2k(u)
            if info is None:
                return True  # enlace roto: no molestar
            h, g = info.get("hash"), self.motor.emule
            return bool(h) and (h in g._vistos or h in g.completados or h in g._provisionales)
        return (not u.lower().startswith("magnet:")) and id_enlace(u) in self.motor.enlaces.enlaces

    def _vigilar_portapapeles(self):
        if not self.motor.config.get("capturar_portapapeles", True):
            return
        try:
            txt = self.clipboard_get()
        except Exception:
            txt = ""
        if txt == self._clip_previo:
            return
        primera = self._clip_previo is None
        self._clip_previo = txt
        if primera:  # lo que ya había copiado al abrir el programa no se ofrece
            return
        nuevos = [u for u in extraer_enlaces(txt) if not es_youtube_real(u) and not self._ya_añadido(u)]
        if nuevos:
            self._mostrar_banner(nuevos)

    def _mostrar_banner(self, enlaces: list[str]):
        self._banner_enlaces = enlaces
        if not hasattr(self, "banner"):
            self.banner = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=R_MEDIO, border_width=2, border_color=VERDE)
            self.l_banner = ctk.CTkLabel(self.banner, text="", font=f(13, "bold"), text_color=TEXTO, justify="left")
            self.l_banner.grid(row=0, column=0, columnspan=2, padx=18, pady=(14, 4), sticky="w")
            self.l_banner_sub = ctk.CTkLabel(self.banner, text="", font=f(11), text_color=APAGADO, justify="left",
                                             wraplength=360)
            self.l_banner_sub.grid(row=1, column=0, columnspan=2, padx=18, sticky="w")
            boton(self.banner, "Descargar", self._banner_aceptar, ancho=130, alto=36).grid(
                row=2, column=0, padx=(18, 6), pady=14, sticky="w")
            boton_suave(self.banner, "Ignorar", self._ocultar_banner, ancho=100, alto=36).grid(
                row=2, column=1, padx=6, pady=14, sticky="w")
        n = len(enlaces)
        self.l_banner.configure(text=f"🔗  {n} enlace{'s' if n != 1 else ''} detectado{'s' if n != 1 else ''} en el portapapeles")
        primero = enlaces[0] if len(enlaces[0]) < 60 else enlaces[0][:57] + "…"
        self.l_banner_sub.configure(text=primero + (f"  (+{n - 1} más)" if n > 1 else ""))
        self.banner.place(relx=1.0, rely=1.0, x=-28, y=-70, anchor="se")
        self.banner.lift()
        if self._banner_after:
            self.after_cancel(self._banner_after)
        self._banner_after = self.after(20000, self._ocultar_banner)

    def _ocultar_banner(self):
        if hasattr(self, "banner"):
            self.banner.place_forget()
        if self._banner_after:
            try:
                self.after_cancel(self._banner_after)
            except Exception:
                pass
            self._banner_after = None

    def _banner_aceptar(self):
        enlaces = list(self._banner_enlaces)
        self._ocultar_banner()
        self._añadir_enlaces(enlaces)

    def cambiar_carpeta(self):
        r = filedialog.askdirectory(title=tr("Carpeta de descargas"), initialdir=self.motor.config["carpeta_descargas"])
        if r:
            self.motor.config["carpeta_descargas"] = r
            self.motor.guardar_config()
            self.l_carpeta.configure(text=r)

    def aplicar_limites(self):
        try:
            b, s = int(self.e_bajada.get() or 0), int(self.e_subida.get() or 0)
            if b < 0 or s < 0:
                raise ValueError
        except ValueError:
            self._error("Los límites deben ser números enteros (0 = sin límite).")
            return
        self.motor.aplicar_limites(b, s)
        self.info("Límites aplicados")

    def _cambiar_trackers(self, valor: bool):
        self.motor.config["trackers_extra"] = bool(valor)
        self.motor.guardar_config()

    def probar_alerta(self):
        self._cola_alertas.append(self.motor.probar_antivirus())

    def _error(self, texto: str):
        DialogoConfirmar(self, "Torrentwolf", texto, [("Aceptar", VERDE, VERDE_OSC, None)], lambda v: None)

    # --------------------------------------------------------------- cuarentena
    def refrescar_cuarentena(self):
        for w in self.lista_q.winfo_children():
            w.destroy()
        items = self.motor.listar_cuarentena()
        if not items:
            ctk.CTkLabel(self.lista_q, text="La cuarentena está vacía. 🎉", font=f(14), text_color=APAGADO).grid(
                row=0, column=0, pady=80)
            return
        for i, it in enumerate(items):
            c = ctk.CTkFrame(self.lista_q, fg_color=TARJETA, corner_radius=R_MEDIO)
            c.grid(row=i, column=0, sticky="ew", pady=5, padx=4)
            c.columnconfigure(0, weight=1)
            nombre = Path(it.get("origen", it["nombre"])).name
            ctk.CTkLabel(c, text=nombre, font=f(14, "bold"), text_color=TEXTO, anchor="w").grid(
                row=0, column=0, sticky="w", padx=16, pady=(12, 0))
            ctk.CTkLabel(c, text=f"{it.get('amenaza', 'Amenaza')}  ·  {it.get('motor', '')}  ·  "
                                 f"{it.get('fecha', '')}  ·  {fmt_bytes(it['tam'])}",
                         font=f(12), text_color=ROJO, anchor="w").grid(row=1, column=0, sticky="w", padx=16, pady=(0, 12))
            fb = ctk.CTkFrame(c, fg_color="transparent")
            fb.grid(row=0, column=1, rowspan=2, padx=12)
            boton_suave(fb, "Restaurar", lambda a=it["archivo"]: self._restaurar(a), ancho=100).pack(side="left", padx=3)
            ctk.CTkButton(fb, text="Eliminar", width=100, height=34, corner_radius=R_BOTON, fg_color=ROJO,
                          hover_color=ROJO_OSC, text_color=BLANCO, font=f(12, "bold"),
                          command=lambda a=it["archivo"]: self._eliminar_q(a)).pack(side="left", padx=3)

    def _restaurar(self, archivo: str):
        DialogoConfirmar(
            self, "Restaurar archivo", "Este archivo fue marcado como peligroso. ¿Seguro que quieres restaurarlo?",
            [("Cancelar", GRIS, GRIS_HOVER, None), ("Restaurar", NARANJA, "#d98f00", "ok")],
            lambda v: (self.motor.restaurar_de_cuarentena(archivo), self.refrescar_cuarentena()) if v else None)

    def _eliminar_q(self, archivo: str):
        self.motor.eliminar_de_cuarentena(archivo)
        self.refrescar_cuarentena()

    # ------------------------------------------------------------------ alertas
    def _decidir(self, ev: EventoAmenaza, valor: str):
        self._alerta_abierta = None
        if valor == "cuarentena":
            self.motor.accion_cuarentena(ev)
        elif valor == "permitir":
            self.motor.accion_permitir(ev)
        else:
            self.motor.accion_eliminar_y_detener(ev)
        self.after(1500, lambda: self.refrescar_cuarentena() if self.vistas["cuarentena"].winfo_ismapped() else None)

    def _mostrar_siguiente_alerta(self):
        if self._alerta_abierta is not None and self._alerta_abierta.winfo_exists():
            return
        if not self._cola_alertas:
            return
        ev = self._cola_alertas.pop(0)
        self._alerta_abierta = DialogoAmenaza(self, ev, self._decidir)

    # -------------------------------------------------------------------- bucle
    def _info_desde_hilo(self, texto: str):
        self._mensajes.put(texto)

    def info(self, texto: str):
        self.l_msg.configure(text=texto)

    def _tick(self):
        try:
            filas = self.motor.poll()
            vistos = set()
            for fila in filas:
                vistos.add(fila["id"])
                t = self.tarjetas.get(fila["id"])
                if t is None:
                    t = Tarjeta(self.lista, self, fila)
                    t.grid(row=len(self.tarjetas) + 1, column=0, sticky="ew", pady=5, padx=4)
                    self.tarjetas[fila["id"]] = t
                else:
                    t.actualizar(fila)
            for tid in list(self.tarjetas):
                if tid not in vistos:
                    self.tarjetas.pop(tid).destroy()
            if self.tarjetas:
                self.l_vacio.grid_remove()
            else:
                self.l_vacio.grid()
            vistos_e = set()
            for fila in self.motor.enlaces.poll():
                vistos_e.add(fila["id"])
                t = self.tarjetas_e.get(fila["id"])
                if t is None:
                    t = Tarjeta(self.lista_e, self, fila, gestor=self.motor.enlaces)
                    t.grid(row=len(self.tarjetas_e) + 1, column=0, sticky="ew", pady=5, padx=4)
                    self.tarjetas_e[fila["id"]] = t
                else:
                    t.actualizar(fila)
            for tid in list(self.tarjetas_e):
                if tid not in vistos_e:
                    self.tarjetas_e.pop(tid).destroy()
            if self.tarjetas_e:
                self.l_vacio_e.grid_remove()
            else:
                self.l_vacio_e.grid()
            vistos_m = set()
            for fila in self.motor.emule.poll():
                vistos_m.add(fila["id"])
                t = self.tarjetas_m.get(fila["id"])
                if t is None:
                    t = Tarjeta(self.lista_m, self, fila, gestor=self.motor.emule)
                    t.grid(row=len(self.tarjetas_m) + 1, column=0, sticky="ew", pady=5, padx=4)
                    self.tarjetas_m[fila["id"]] = t
                else:
                    t.actualizar(fila)
            for tid in list(self.tarjetas_m):
                if tid not in vistos_m:
                    self.tarjetas_m.pop(tid).destroy()
            if self.tarjetas_m:
                self.l_vacio_m.grid_remove()
            else:
                self.l_vacio_m.grid()
            self.refrescar_emule()
            self.busq.refrescar()
            self.vistas["youtube"].refrescar()
            self._vigilar_portapapeles()
            e = self.motor.estadisticas()
            bajada_total = (e["bajada"] + sum(t.bajada_actual for t in self.tarjetas_e.values())
                            + self.motor.emule.bajada() + self.vistas["youtube"].bajada_total())
            self.l_vel.configure(text=f"↓ {fmt_vel(bajada_total)}     ↑ {fmt_vel(e['subida'])}")
            self.l_dht.configure(text=f"Nodos DHT: {e['dht']}   ·   Pares: {e['peers']}")
            for ev in self.motor.eventos_pendientes():
                self._cola_alertas.append(ev)
            while True:
                try:
                    self.info(self._mensajes.get_nowait())
                except queue.Empty:
                    break
            while True:
                try:
                    ruta, res = self._resultados_scan.get_nowait()
                except queue.Empty:
                    break
                if res.limpio:
                    self._error(f"✔ Limpio\n{Path(ruta).name}\nNo se encontró ninguna amenaza.")
                else:
                    self._error(f"⚠ {res.amenaza}\n{Path(ruta).name}\nDetectado por: {res.motor}")
            if self.vistas["antivirus"].winfo_ismapped():
                self.refrescar_antivirus()
            self._mostrar_siguiente_alerta()
        except Exception as ex:  # la interfaz nunca debe morir por un error puntual
            print("Error en el bucle de la interfaz:", ex, file=sys.stderr)
        self.after(1000, self._tick)

    # ------------------------------------------------------------------- varios
    def _poner_icono(self):
        try:
            from PIL import Image, ImageDraw
            ruta = self.motor.carpeta_datos / "icono.ico"
            if not ruta.exists():
                im = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
                d = ImageDraw.Draw(im)
                d.rounded_rectangle((8, 8, 248, 248), radius=60, fill=(30, 215, 96, 255))
                d.polygon([(60, 190), (60, 70), (100, 110), (128, 80), (156, 110), (196, 70), (196, 190), (128, 220)],
                          fill=(5, 8, 5, 255))
                im.save(ruta, sizes=[(256, 256), (64, 64), (32, 32)])
            if os.name == "nt":
                self.iconbitmap(str(ruta))
        except Exception:
            pass

    def cerrar(self):
        try:
            self.motor.cerrar()
        finally:
            self.destroy()


def ejecutar(argumentos: list[str] | None = None) -> None:
    app = App()
    for a in (argumentos or []):
        if a.lower().startswith("magnet:") or a.lower().endswith(".torrent"):
            app.after(800, lambda x=a: app.abrir_externo(x))
    app.mainloop()
