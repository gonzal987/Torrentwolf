"""Buscador de las redes eD2K y Kad dentro de la pestaña eMule (barra de búsqueda + lista de resultados)."""
from __future__ import annotations

import customtkinter as ctk

from . import i18n
from .emule import TIPOS_ARCHIVO

REDES = {"eD2K": "ed2k", "Kad": "kad"}
MAX_FILAS = 100


class BusquedaEmule:
    def __init__(self, app):
        from . import ui as U                        # paleta y utilidades (import tardío: evita el ciclo)
        self.U, self.app = U, app
        self.g = app.motor.emule
        self._firma = None
        self._vista = "descargas"

    # ------------------------------------------------------------ cabecera
    def construir_cabecera(self, barra):
        """Se añade a la derecha de la barra superior, a la izquierda del botón «Pegar enlaces ed2k»."""
        U = self.U
        self.menu_red = ctk.CTkOptionMenu(barra, values=list(REDES), width=84, height=40, corner_radius=U.R_BOTON,
                                          fg_color=U.GRIS, button_color=U.GRIS_HOVER, button_hover_color=U.VERDE_OSC,
                                          text_color=U.TEXTO, font=U.f(12, "bold"), dropdown_fg_color=U.PANEL,
                                          dropdown_text_color=U.TEXTO)
        self.b_buscar = U.boton(barra, "Buscar", self.buscar, ancho=80, alto=40)
        self.e_buscar = ctk.CTkEntry(barra, placeholder_text="Buscar en eD2K / Kad…", width=230, height=40,
                                     corner_radius=U.R_BOTON, fg_color=U.FONDO, border_color=U.VERDE_OSC,
                                     text_color=U.TEXTO, font=U.f(13), placeholder_text_color=U.APAGADO)
        self.e_buscar.bind("<Return>", lambda _e: self.buscar())
        return [self.menu_red, self.b_buscar, self.e_buscar]      # ya en el orden en que se empaquetan (derecha→izq.)

    # --------------------------------------------------------------- cuerpo
    def construir_cuerpo(self, v, fila_tabs, fila_lista, lista_descargas):
        U = self.U
        self.lista_descargas = lista_descargas
        tabs = ctk.CTkFrame(v, fg_color="transparent")
        tabs.grid(row=fila_tabs, column=0, sticky="ew", padx=16, pady=(0, 4))
        self.b_tab_d = ctk.CTkButton(tabs, text="Descargas", height=32, corner_radius=U.R_BOTON, font=U.f(12, "bold"),
                                     command=lambda: self.ver("descargas"))
        self.b_tab_d.pack(side="left", padx=(0, 8))
        self.b_tab_r = ctk.CTkButton(tabs, text="Resultados de búsqueda", height=32, corner_radius=U.R_BOTON,
                                     font=U.f(12, "bold"), command=lambda: self.ver("resultados"))
        self.b_tab_r.pack(side="left")
        self.menu_tipo = ctk.CTkOptionMenu(tabs, values=[i18n.tr(k) for k in TIPOS_ARCHIVO], width=130, height=32,
                                           corner_radius=U.R_BOTON, fg_color=U.GRIS, button_color=U.GRIS_HOVER,
                                           button_hover_color=U.VERDE_OSC, text_color=U.TEXTO, font=U.f(12),
                                           dropdown_fg_color=U.PANEL, dropdown_text_color=U.TEXTO)
        self.menu_tipo.pack(side="right")
        ctk.CTkLabel(tabs, text="Tipo:", font=U.f(12), text_color=U.APAGADO).pack(side="right", padx=(0, 6))
        self.b_parar = U.boton_suave(tabs, "Parar", self.parar, ancho=70, alto=32)
        self.l_estado = ctk.CTkLabel(tabs, text="", font=U.f(12), text_color=U.APAGADO)
        self.l_estado.pack(side="left", padx=14)
        self.lista = ctk.CTkScrollableFrame(v, fg_color="transparent", scrollbar_button_color=U.VERDE_SUAVE,
                                            scrollbar_button_hover_color=U.VERDE_OSC)
        self.lista.columnconfigure(0, weight=1)
        self.fila_lista = fila_lista
        self.l_aviso = ctk.CTkLabel(self.lista, font=U.f(14), text_color=U.APAGADO, justify="center", wraplength=600,
                                    text="Escribe lo que buscas arriba, elige la red (eD2K o Kad) y pulsa Buscar.\n\n"
                                         "eD2K pregunta a los servidores; Kad busca entre los usuarios, sin servidores. "
                                         "Los resultados se ordenan por número de fuentes: cuantas más, más rápida "
                                         "será la descarga.")
        self.l_aviso.grid(row=0, column=0, pady=40)
        self._marcar_tabs()

    def idioma_cambiado(self):
        """Los menús desplegables no se retraducen solos: se vuelven a rellenar."""
        self.menu_tipo.configure(values=[i18n.tr(k) for k in TIPOS_ARCHIVO])
        self.menu_tipo.set(i18n.tr("Cualquiera"))
        self._firma = None

    # ------------------------------------------------------------ acciones
    def ver(self, cual: str):
        self._vista = cual
        if cual == "resultados":
            self.lista_descargas.grid_remove()
            self.lista.grid(row=self.fila_lista, column=0, sticky="nsew", padx=10, pady=(0, 10))
        else:
            self.lista.grid_remove()
            self.lista_descargas.grid()
        self._marcar_tabs()

    def _marcar_tabs(self):
        U = self.U
        for b, k in ((self.b_tab_d, "descargas"), (self.b_tab_r, "resultados")):
            b.configure(fg_color=U.VERDE if self._vista == k else U.GRIS,
                        hover_color=U.VERDE_OSC if self._vista == k else U.GRIS_HOVER,
                        text_color=U.INK if self._vista == k else U.TEXTO)

    def buscar(self):
        texto = self.e_buscar.get().strip()
        try:
            self.g.buscar(texto, REDES[self.menu_red.get()], TIPOS_ARCHIVO[i18n.original(self.menu_tipo.get())])
        except ValueError as e:
            self.app.info(str(e))
            return
        self._firma = None
        self.ver("resultados")
        self.refrescar()

    def parar(self):
        self.g.parar_busqueda()
        self.refrescar()

    def descargar(self, r: dict):
        try:
            self.g.añadir(r["enlace"])
        except ValueError as e:
            self.app.info(str(e))
            return
        self.app.info("Añadido a las descargas de eMule")
        self._firma = None
        self.refrescar()

    # --------------------------------------------------------------- pintar
    def refrescar(self):
        U = self.U
        b = self.g.estado_busqueda()
        fase = b["fase"]
        if fase == "buscando":
            self.b_parar.pack(side="left")
        else:
            self.b_parar.pack_forget()
        color = U.ROJO if fase == "error" else U.APAGADO
        texto_estado = "No se pudo buscar" if fase == "error" else (b["msg"] if fase != "inactiva" else "")
        self.l_estado.configure(text=texto_estado, text_color=color)
        n = len(b["resultados"])
        self.b_tab_r.configure(text="Resultados de búsqueda" + (f" ({n})" if n else ""))
        firma = (fase, b["texto"], tuple((r["hash"], r["estado"], r["fuentes"]) for r in b["resultados"][:MAX_FILAS]))
        if firma == self._firma:
            return
        self._firma = firma
        for w in self.lista.winfo_children():
            if w is not self.l_aviso:
                w.destroy()
        if not n:
            texto = {"buscando": "Buscando… los primeros resultados tardan unos segundos.",
                     "error": b["msg"],
                     "terminada": f"Sin resultados para «{b['texto']}». Prueba con otras palabras o con la otra red."
                     }.get(fase)
            if texto:
                self.l_aviso.configure(text=texto)
            self.l_aviso.grid(row=0, column=0, pady=40)
            return
        self.l_aviso.grid_remove()
        for i, r in enumerate(b["resultados"][:MAX_FILAS]):
            fr = ctk.CTkFrame(self.lista, fg_color=U.TARJETA, corner_radius=U.R_MEDIO)
            fr.grid(row=i, column=0, sticky="ew", pady=4, padx=4)
            fr.columnconfigure(0, weight=1)
            ctk.CTkLabel(fr, text=r["nombre"], font=U.f(13, "bold"), text_color=U.TEXTO, anchor="w", justify="left",
                         wraplength=560).grid(row=0, column=0, sticky="w", padx=14, pady=(10, 0))
            comp = f" ({r['completas']} completas)" if r["completas"] else ""
            ctk.CTkLabel(fr, text=f"{U.fmt_bytes(r['tam'])}   ·   Fuentes: {r['fuentes']}{comp}", font=U.f(12),
                         text_color=U.APAGADO, anchor="w").grid(row=1, column=0, sticky="w", padx=14, pady=(0, 10))
            if r["estado"] == "nuevo":
                U.boton(fr, "Descargar", lambda x=r: self.descargar(x), ancho=110, alto=34).grid(
                    row=0, column=1, rowspan=2, padx=14)
            else:
                ctk.CTkLabel(fr, text="En descargas" if r["estado"] == "descargando" else "Ya descargado",
                             font=U.f(12, "bold"), text_color=U.VERDE).grid(row=0, column=1, rowspan=2, padx=18)
        if len(b["resultados"]) > MAX_FILAS:
            ctk.CTkLabel(self.lista, text=f"Se muestran los {MAX_FILAS} con más fuentes de {len(b['resultados'])}.",
                         font=U.f(12), text_color=U.APAGADO).grid(row=MAX_FILAS + 1, column=0, pady=8)
