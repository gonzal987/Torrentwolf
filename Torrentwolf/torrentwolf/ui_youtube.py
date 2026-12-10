"""Sección YouTube: pegar un enlace, elegir MP4 o MP3 y calidad, y seguir las descargas con barra de progreso."""
from __future__ import annotations

from tkinter import filedialog

import customtkinter as ctk

from . import i18n
from .youtube import CALIDAD_POR_DEFECTO, CALIDADES, FORMATOS, extraer_urls


class VistaYoutube(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color="transparent")
        from . import ui as U                        # paleta y utilidades (import tardío: evita el ciclo)
        self.U, self.app = U, app
        self.g = app.motor.youtube
        self.tarjetas: dict = {}
        self._prefill_hecho = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(3, weight=1)

        barra = ctk.CTkFrame(self, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 6))
        ctk.CTkLabel(barra, text="YouTube", font=U.f(24, "bold"), text_color=U.VERDE).pack(side="left")
        self.l_motor = ctk.CTkLabel(barra, text="", font=U.f(11), text_color=U.APAGADO)
        self.l_motor.pack(side="right", padx=(10, 0))
        self.b_actualizar = U.boton_suave(barra, "Actualizar motor", self.actualizar_motor, ancho=130, alto=30)
        self.b_actualizar.pack(side="right")

        # --- fila de descarga: enlace · formato · calidad · botón
        fila = ctk.CTkFrame(self, fg_color=U.PANEL, corner_radius=U.R_MEDIO)
        fila.grid(row=1, column=0, sticky="ew", padx=16, pady=(4, 6))
        fila.columnconfigure(0, weight=1)
        self.e_url = ctk.CTkEntry(fila, placeholder_text="Pega aquí el enlace del vídeo de YouTube…", height=42,
                                  corner_radius=U.R_BOTON, fg_color=U.FONDO, border_color=U.VERDE_OSC,
                                  text_color=U.TEXTO, font=U.f(13), placeholder_text_color=U.APAGADO)
        self.e_url.grid(row=0, column=0, columnspan=4, sticky="ew", padx=14, pady=(14, 8))
        self.e_url.bind("<Return>", lambda _e: self.descargar())
        self.sel_formato = ctk.CTkSegmentedButton(
            fila, values=list(FORMATOS), command=self._formato_cambiado, height=36, corner_radius=U.R_BOTON,
            fg_color=U.GRIS, selected_color=U.VERDE, selected_hover_color=U.VERDE_OSC, unselected_color=U.GRIS,
            unselected_hover_color=U.GRIS_HOVER, text_color=U.TEXTO, font=U.f(13, "bold"))
        self.sel_formato.grid(row=1, column=0, sticky="w", padx=14, pady=(0, 14))
        self.menu_calidad = ctk.CTkOptionMenu(
            fila, values=[], width=130, height=36, corner_radius=U.R_BOTON, fg_color=U.GRIS,
            button_color=U.GRIS_HOVER, button_hover_color=U.VERDE_OSC, text_color=U.TEXTO, font=U.f(12),
            dropdown_fg_color=U.PANEL, dropdown_text_color=U.TEXTO)
        self.menu_calidad.grid(row=1, column=1, padx=(0, 10), pady=(0, 14))
        self.b_pegar = U.boton_suave(fila, "Pegar", self.pegar, ancho=80, alto=36)
        self.b_pegar.grid(row=1, column=2, padx=(0, 10), pady=(0, 14))
        self.b_descargar = U.boton(fila, "Descargar", self.descargar, ancho=130, alto=36)
        self.b_descargar.grid(row=1, column=3, padx=(0, 14), pady=(0, 14))

        # --- carpeta de destino
        c = ctk.CTkFrame(self, fg_color="transparent")
        c.grid(row=2, column=0, sticky="ew", padx=16, pady=(0, 4))
        ctk.CTkLabel(c, text="Se guarda en:", font=U.f(12), text_color=U.APAGADO).pack(side="left")
        self.l_carpeta = ctk.CTkLabel(c, text="", font=U.f(12), text_color=U.TEXTO, anchor="w")
        self.l_carpeta.pack(side="left", padx=8)
        U.boton_suave(c, "Cambiar", self.cambiar_carpeta, ancho=80, alto=28).pack(side="left")
        U.boton_suave(c, "Abrir", lambda: U.abrir_carpeta(self.g.carpeta()), ancho=70, alto=28).pack(side="left", padx=6)

        # --- lista
        self.lista = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=U.R_MEDIO,
                                            scrollbar_button_color=U.VERDE_SUAVE,
                                            scrollbar_button_hover_color=U.VERDE_OSC)
        self.lista.grid(row=3, column=0, sticky="nsew", padx=10, pady=(4, 10))
        self.lista.columnconfigure(0, weight=1)
        self.l_vacio = ctk.CTkLabel(
            self.lista, font=U.f(14), text_color=U.APAGADO, justify="center", wraplength=620,
            text="Descarga vídeos de YouTube en MP4 o solo el audio en MP3.\n\nPega el enlace de un vídeo, elige el "
                 "formato y la calidad y pulsa Descargar. Cada archivo se analiza con el antivirus al terminar.\n\n"
                 "Descarga solo contenido tuyo, de dominio público, con licencia Creative Commons o con permiso de su "
                 "autor: las condiciones de YouTube no permiten bajar vídeos sin autorización.")
        self.l_vacio.grid(row=0, column=0, pady=50)

        self.sel_formato.set(self.app.motor.config.get("youtube_formato", "MP4"))
        self._formato_cambiado(self.sel_formato.get(), inicial=True)
        self.refrescar_cabecera()

    # ------------------------------------------------------------ formato
    def _formato_cambiado(self, formato: str, inicial: bool = False):
        calidades = list(CALIDADES[formato])
        self.menu_calidad.configure(values=[i18n.tr(c) for c in calidades])
        guardada = self.app.motor.config.get("youtube_calidad", "")
        elegida = guardada if (inicial and guardada in calidades) else CALIDAD_POR_DEFECTO[formato]
        self.menu_calidad.set(i18n.tr(elegida))
        self.app.motor.config["youtube_formato"] = formato

    def _calidad_actual(self, formato: str) -> str:
        c = i18n.original(self.menu_calidad.get())
        return c if c in CALIDADES[formato] else CALIDAD_POR_DEFECTO[formato]

    def idioma_cambiado(self):
        formato = self.sel_formato.get()
        actual = self._calidad_actual(formato)
        self.menu_calidad.configure(values=[i18n.tr(c) for c in CALIDADES[formato]])
        self.menu_calidad.set(i18n.tr(actual))

    # ------------------------------------------------------------ acciones
    def al_mostrar(self):
        """Al abrir la sección: prepara el motor JS y, si hay un enlace de YouTube copiado, lo rellena."""
        self.g.preparar_js()
        if not self._prefill_hecho and not self.e_url.get().strip():
            self._prefill_hecho = True
            try:
                urls = extraer_urls(self.app.clipboard_get())
            except Exception:
                urls = []
            if urls:
                self.e_url.insert(0, urls[0])

    def pegar(self):
        try:
            txt = self.app.clipboard_get()
        except Exception:
            txt = ""
        if txt:
            self.e_url.delete(0, "end")
            self.e_url.insert(0, txt.strip())

    def descargar(self):
        formato = self.sel_formato.get()
        try:
            r = self.g.añadir(self.e_url.get(), formato, self._calidad_actual(formato))
        except ValueError as e:
            self.app.info(str(e))
            return
        self.app.motor.config["youtube_calidad"] = self._calidad_actual(formato)
        self.app.motor.guardar_config()
        self.e_url.delete(0, "end")
        n, listas = len(r["añadidos"]), bool(r["listas"])
        if n == 1:
            self.app.info("Vídeo añadido a la cola (se ignoraron las listas de reproducción)" if listas
                          else "Vídeo añadido a la cola")
        else:
            self.app.info(f"{n} vídeos añadidos a la cola (se ignoraron las listas de reproducción)" if listas
                          else f"{n} vídeos añadidos a la cola")
        self.refrescar()

    def cambiar_carpeta(self):
        r = filedialog.askdirectory(title=i18n.tr("Carpeta de YouTube"), initialdir=self.g.carpeta())
        if r:
            self.g.cambiar_carpeta(r)
            self.refrescar_cabecera()

    def actualizar_motor(self):
        if self.g.actualizar_motor():
            self.app.info("Actualizando el motor de YouTube…")
        self.refrescar_cabecera()

    # --------------------------------------------------------------- pintar
    def refrescar_cabecera(self):
        U = self.U
        carpeta = self.g.carpeta()
        self.l_carpeta.configure(text=carpeta if len(carpeta) < 70 else "…" + carpeta[-67:])
        i = self.g.info_motor()
        if not self.g.disponible():
            texto, color = "⚠ Falta yt-dlp: abre Torrentwolf con iniciar.bat para instalarlo", U.ROJO
        elif not i["ffmpeg"]:
            texto, color = "⚠ Falta ffmpeg: reinstala las dependencias", U.ROJO
        elif i["actualizacion"] == "actualizando":
            texto, color = "Actualizando el motor…", U.NARANJA
        elif i["actualizacion"] == "reiniciar":
            texto, color = "✔ Motor actualizado: reinicia Torrentwolf", U.VERDE
        elif i["actualizacion"].startswith("fallo"):
            texto, color = "⚠ No se pudo actualizar: " + i["actualizacion"][7:], U.ROJO
        elif i["js_estado"] == "instalando":
            texto, color = "Preparando el motor de YouTube (solo la primera vez)…", U.NARANJA
        elif i["js_estado"].startswith("fallo") and not i["js"]:
            texto, color = "⚠ Motor de JavaScript no disponible: algunos vídeos pueden fallar", U.NARANJA
        else:
            texto, color = f"Motor: yt-dlp {i['yt_dlp']}", U.APAGADO
        self.l_motor.configure(text=texto, text_color=color)
        self.b_actualizar.configure(state="disabled" if i["actualizacion"] == "actualizando" else "normal")

    def refrescar(self):
        """Se llama en cada _tick de la app."""
        T = self.U.Tarjeta
        filas = self.g.poll()
        vistos = set()
        for fila in filas:
            vistos.add(fila["id"])
            t = self.tarjetas.get(fila["id"])
            if t is None:
                t = T(self.lista, self.app, fila, gestor=self.g)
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
        if self.winfo_ismapped():
            self.refrescar_cabecera()

    def bajada_total(self) -> float:
        return sum(t.bajada_actual for t in self.tarjetas.values())
