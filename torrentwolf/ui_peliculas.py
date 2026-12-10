"""Apartado «Películas» de Torrentwolf: índice con carátula, fecha, nota de IMDb y buscador.

Es solo un índice para consultar: no tiene botones de descarga.
"""
from __future__ import annotations

import queue
import threading
import webbrowser
from concurrent.futures import ThreadPoolExecutor

import customtkinter as ctk
from PIL import Image, ImageDraw

from .peliculas import (Catalogo, ErrorCatalogo, Pelicula, WEB_OMDB_CLAVE, WEB_TMDB_CLAVE, fecha_corta,
                        titulo_con_fecha)

HORAS_FRESCA = 6          # una lista guardada de hace menos de esto no se vuelve a pedir
COLUMNAS = 4
TAM_MINI = (150, 225)
TAM_FICHA = (260, 390)
FILTROS = (("estrenos", "Estrenos"), ("populares", "Populares"), ("valoradas", "Mejor valoradas"))


def _redondear(img: Image.Image, tam: tuple[int, int], radio: int) -> Image.Image:
    img = img.convert("RGB").resize(tam, Image.LANCZOS)
    mascara = Image.new("L", tam, 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, tam[0] - 1, tam[1] - 1), radio, fill=255)
    img = img.convert("RGBA")
    img.putalpha(mascara)
    return img


def _imagen_ctk(ruta, tam, radio=14):
    """CTkImage con esquinas redondeadas; si no hay carátula, un recuadro gris."""
    try:
        base = Image.open(ruta) if ruta else Image.new("RGB", tam, (40, 48, 44))
    except Exception:
        base = Image.new("RGB", tam, (40, 48, 44))
    img = _redondear(base, tam, radio)
    return ctk.CTkImage(light_image=img, dark_image=img, size=tam)


class VistaPeliculas(ctk.CTkFrame):
    def __init__(self, master, app, catalogo: Catalogo):
        super().__init__(master, fg_color="transparent")
        from . import ui as U                      # paleta y utilidades (import tardío: evita el ciclo)
        self.U, self.app, self.cat = U, app, catalogo
        self._cola: "queue.Queue" = queue.Queue()
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="caratulas")
        self._token = 0
        self._modo = "estrenos"
        self._peliculas: list[Pelicula] = []
        self._imgs: dict[int, ctk.CTkImage] = {}
        self._mini: dict[int, ctk.CTkLabel] = {}
        self._cargado = False
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        # ---- cabecera: título + buscador
        cab = ctk.CTkFrame(self, fg_color="transparent")
        cab.grid(row=0, column=0, sticky="ew", padx=16, pady=(16, 6))
        ctk.CTkLabel(cab, text="Películas", font=U.f(24, "bold"), text_color=U.VERDE).pack(side="left")
        self.b_buscar = U.boton(cab, "Buscar", self.buscar, ancho=90, alto=40)
        self.b_buscar.pack(side="right")
        self.e_buscar = ctk.CTkEntry(cab, placeholder_text="Buscar película…", width=280, height=40,
                                     corner_radius=U.R_BOTON, fg_color=U.FONDO, border_color=U.VERDE_OSC,
                                     text_color=U.TEXTO, font=U.f(13), placeholder_text_color=U.APAGADO)
        self.e_buscar.pack(side="right", padx=8)
        self.e_buscar.bind("<Return>", lambda _e: self.buscar())

        # ---- filtros + estado
        fil = self.fil = ctk.CTkFrame(self, fg_color="transparent")
        fil.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 4))
        self.b_filtros = {}
        for clave, texto in FILTROS:
            b = ctk.CTkButton(fil, text=texto, height=32, corner_radius=U.R_BOTON, font=U.f(12, "bold"),
                              fg_color=U.GRIS, hover_color=U.GRIS_HOVER, text_color=U.TEXTO,
                              command=lambda k=clave: self.mostrar_lista(k))
            b.pack(side="left", padx=(0, 8))
            self.b_filtros[clave] = b
        self.l_estado = ctk.CTkLabel(fil, text="", font=U.f(12), text_color=U.APAGADO, anchor="e")
        self.l_estado.pack(side="right")

        # ---- cuadrícula
        self.rejilla = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=U.VERDE_SUAVE,
                                              scrollbar_button_hover_color=U.VERDE_OSC)
        self.rejilla.grid(row=2, column=0, sticky="nsew", padx=10, pady=(4, 10))
        for c in range(COLUMNAS):
            self.rejilla.columnconfigure(c, weight=1, uniform="pel")
        self.l_aviso = ctk.CTkLabel(self.rejilla, text="", font=U.f(14), text_color=U.APAGADO, justify="center",
                                    wraplength=560)

        # ---- ficha (detalle)
        self.ficha = ctk.CTkScrollableFrame(self, fg_color="transparent", scrollbar_button_color=U.VERDE_SUAVE,
                                            scrollbar_button_hover_color=U.VERDE_OSC)
        self.ficha.columnconfigure(1, weight=1)
        self._marcar_filtro()
        self.after(150, self._sondear)

    # ------------------------------------------------------------ hilos
    def _en_hilo(self, token, trabajo, final):
        def run():
            try:
                self._cola.put((token, final, trabajo(), None))
            except ErrorCatalogo as e:
                self._cola.put((token, final, None, str(e)))
            except Exception as e:                       # nunca dejar el hilo mudo
                self._cola.put((token, final, None, f"Error inesperado: {e}"))
        threading.Thread(target=run, daemon=True, name="catalogo").start()

    def _sondear(self):
        try:
            while True:
                token, final, res, err = self._cola.get_nowait()
                if token is None or token == self._token:
                    try:
                        final(res, err)
                    except Exception as e:               # nunca dejar «Cargando…» para siempre
                        if self.rejilla.winfo_ismapped():
                            self._aviso(f"⚠  No se pudo mostrar el resultado ({e}).")
        except queue.Empty:
            pass
        except Exception:
            pass
        try:
            self.after(150, self._sondear)
        except Exception:
            pass

    # ----------------------------------------------------------- acciones
    def al_mostrar(self):
        """Se llama cada vez que se abre la pestaña."""
        if not self._cargado:
            self.mostrar_lista("estrenos")
            threading.Thread(target=self.cat.preparar_notas, daemon=True, name="notas-imdb").start()

    def idioma_cambiado(self):
        """Las listas y fichas están en el idioma anterior: se vuelven a pedir la próxima vez que se abra."""
        self._cargado = False
        self._imgs.clear()
        if self.winfo_ismapped():
            self.mostrar_lista(self._modo if self._modo in dict(FILTROS) else "estrenos")

    def _marcar_filtro(self):
        U = self.U
        for k, b in self.b_filtros.items():
            activo = (k == self._modo)
            b.configure(fg_color=U.VERDE if activo else U.GRIS, text_color=U.INK if activo else U.TEXTO)

    def mostrar_lista(self, cual: str):
        self._modo = cual
        self._marcar_filtro()
        self.e_buscar.delete(0, "end")
        self._cerrar_ficha()
        self._token += 1
        guardada = self.cat.lista_guardada(cual)
        if guardada:                                    # sale al instante lo de la última vez
            self._lista_lista(guardada[0], None)
            if guardada[1] < HORAS_FRESCA * 3600:
                return                                  # todavía es reciente: no hace falta volver a pedirla
        else:
            self._aviso("Cargando…")

        def trabajo():
            pelis = self.cat.lista(cual)
            self.cat.guardar_lista(cual, pelis)
            return pelis

        def final(pelis, err):
            if err and guardada:
                self.l_estado.configure(text=f"{len(guardada[0])} películas (guardadas, sin conexión)")
            elif self._modo == cual:
                self._lista_lista(pelis, err)
        self._en_hilo(self._token, trabajo, final)

    def buscar(self):
        texto = self.e_buscar.get().strip()
        if not texto:
            self.mostrar_lista(self._modo if self._modo in dict(FILTROS) else "estrenos")
            return
        self._modo = "busqueda"
        self._marcar_filtro()
        self._cerrar_ficha()
        self._token += 1
        self._aviso(f"Buscando «{texto}»…")
        self._en_hilo(self._token, lambda: self.cat.buscar(texto), lambda r, e: self._lista_lista(r, e, texto))

    def _aviso(self, texto: str):
        for w in self.rejilla.winfo_children():
            if w is not self.l_aviso:
                w.destroy()
        self._mini.clear()
        self.l_aviso.configure(text=texto)
        self.l_aviso.grid(row=0, column=0, columnspan=COLUMNAS, pady=70)
        self.l_estado.configure(text="")

    def _lista_lista(self, peliculas, err, texto=None):
        if err:
            if "clave" in err.lower():
                self._aviso(f"⚠  {err}\n\nLa clave de TMDb es gratis: se pide en themoviedb.org → Ajustes → API.\n"
                            "Pégala en Ajustes → Películas.")
            else:
                self._aviso("⚠  " + err)
            return
        self._cargado = True
        self._peliculas = peliculas
        if not peliculas:
            self._aviso(f"No hay resultados para «{texto}»." if texto else "No hay películas para mostrar.")
            return
        self.l_aviso.grid_remove()
        self.l_estado.configure(text=f"{len(peliculas)} películas")
        self._mini.clear()
        for w in self.rejilla.winfo_children():
            if w is not self.l_aviso:
                w.destroy()
        U = self.U
        for i, p in enumerate(peliculas):
            marco = ctk.CTkFrame(self.rejilla, fg_color=U.TARJETA, corner_radius=U.R_MEDIO)
            marco.grid(row=i // COLUMNAS, column=i % COLUMNAS, padx=6, pady=6, sticky="n")
            img = self._imgs.get(p.id) or _imagen_ctk(None, TAM_MINI)
            lb = ctk.CTkLabel(marco, text="", image=img, cursor="hand2")
            lb.grid(row=0, column=0, padx=8, pady=(8, 4))
            tx = ctk.CTkLabel(marco, text=titulo_con_fecha(p), font=U.f(12, "bold"), text_color=U.TEXTO,
                              wraplength=TAM_MINI[0], justify="center", cursor="hand2")
            tx.grid(row=1, column=0, padx=8, pady=(0, 10))
            for w in (marco, lb, tx):
                w.bind("<Button-1>", lambda _e, pid=p.id: self.abrir_ficha(pid))
            self._mini[p.id] = lb
        token = self._token
        for p in peliculas:
            if p.id not in self._imgs and p.caratula:
                self._pool.submit(self._bajar_caratula, token, p, TAM_MINI)

    def _bajar_caratula(self, token, p: Pelicula, tam):
        ruta = self.cat.caratula(p.caratula)
        if ruta:
            self._cola.put((None, self._poner_caratula, (p.id, str(ruta), tam), None))

    def _poner_caratula(self, datos, _err):
        pid, ruta, tam = datos
        img = _imagen_ctk(ruta, tam)
        if tam == TAM_MINI:
            self._imgs[pid] = img
            lb = self._mini.get(pid)
            if lb is not None and lb.winfo_exists():
                lb.configure(image=img)
        elif getattr(self, "_lb_ficha", None) is not None and self._pid_ficha == pid and self._lb_ficha.winfo_exists():
            self._lb_ficha.configure(image=img)
            self._img_ficha = img

    # --------------------------------------------------------------- ficha
    def abrir_ficha(self, pid: int):
        U = self.U
        self.rejilla.grid_remove()
        self.fil.grid_remove()
        self.ficha.grid(row=1, column=0, rowspan=2, sticky="nsew", padx=10, pady=(4, 10))
        for w in self.ficha.winfo_children():
            w.destroy()
        self._pid_ficha = pid
        base = next((p for p in self._peliculas if p.id == pid), None)
        ctk.CTkButton(self.ficha, text="←  Volver", width=110, height=34, corner_radius=U.R_BOTON,
                      font=U.f(12, "bold"), fg_color=U.GRIS, hover_color=U.GRIS_HOVER, text_color=U.TEXTO,
                      command=self._cerrar_ficha).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 10))
        self._img_ficha = _imagen_ctk(None, TAM_FICHA)
        self._lb_ficha = ctk.CTkLabel(self.ficha, text="", image=self._img_ficha)
        self._lb_ficha.grid(row=1, column=0, rowspan=6, sticky="n", padx=(8, 20), pady=4)
        self.l_f_titulo = ctk.CTkLabel(self.ficha, text=titulo_con_fecha(base) if base else "Cargando…",
                                       font=U.f(22, "bold"), text_color=U.TEXTO, wraplength=420, justify="left",
                                       anchor="w")
        self.l_f_titulo.grid(row=1, column=1, sticky="w", pady=(4, 6))
        self.l_f_nota = ctk.CTkLabel(self.ficha, text="IMDb: …", font=U.f(18, "bold"), text_color=U.VERDE,
                                     anchor="w")
        self.l_f_nota.grid(row=2, column=1, sticky="w", pady=(0, 6))
        self.l_f_datos = ctk.CTkLabel(self.ficha, text="", font=U.f(12), text_color=U.APAGADO, anchor="w",
                                      justify="left", wraplength=420)
        self.l_f_datos.grid(row=3, column=1, sticky="w", pady=(0, 10))
        self.l_f_sinopsis = ctk.CTkLabel(self.ficha, text=(base.sinopsis if base else ""), font=U.f(13),
                                         text_color=U.TEXTO, wraplength=420, justify="left", anchor="nw")
        self.l_f_sinopsis.grid(row=4, column=1, sticky="nw")
        self.l_f_imdb = U.boton_suave(self.ficha, "Abrir en IMDb", lambda: None, ancho=150)
        self.l_f_imdb.grid(row=5, column=1, sticky="w", pady=(16, 0))
        self.l_f_imdb.grid_remove()
        if base and base.caratula:
            self._pool.submit(self._bajar_caratula, self._token, base, TAM_FICHA)
        self._token += 1
        token = self._token

        self._en_hilo(token, lambda: self.cat.detalle(pid), self._ficha_lista)

    def _ficha_lista(self, res, err):
        if getattr(self, "_lb_ficha", None) is None:
            return                                   # la ficha se cerró mientras llegaban los datos
        if err:
            self.l_f_nota.configure(text="⚠  " + err, text_color=self.U.ROJO)
            return
        d = res
        self.l_f_titulo.configure(text=titulo_con_fecha(d))
        self.l_f_sinopsis.configure(text=d.sinopsis or "Sin sinopsis disponible.")
        self._pelicula_ficha = d
        self.l_f_nota.configure(text="IMDb: buscando la nota…", text_color=self.U.APAGADO)
        self._en_hilo(self._token, lambda: self.cat.nota_imdb(d.imdb_id) if d.imdb_id else None, self._nota_lista)
        datos = []
        if d.generos:
            datos.append(" · ".join(d.generos))
        if d.duracion:
            datos.append(f"{d.duracion // 60} h {d.duracion % 60:02d} min" if d.duracion >= 60 else f"{d.duracion} min")
        if datos:
            self.l_f_datos.configure(text="   |   ".join(datos))
        if d.imdb_id:
            self.l_f_imdb.configure(command=lambda i=d.imdb_id: webbrowser.open(f"https://www.imdb.com/title/{i}/"))
            self.l_f_imdb.grid()

    def _nota_lista(self, nota, err):
        if getattr(self, "_lb_ficha", None) is None:
            return
        d = self._pelicula_ficha
        if nota:
            votos = f"   ({nota[1]} votos)" if nota[1] else ""
            self.l_f_nota.configure(text=f"★ {nota[0]:.1f} / 10  IMDb{votos}", text_color=self.U.VERDE)
        else:
            extra = f"   (TMDb: {d.nota_tmdb:.1f} / 10)" if d.nota_tmdb else ""
            self.l_f_nota.configure(text="IMDb: sin nota todavía" + extra, text_color=self.U.APAGADO)

    def _cerrar_ficha(self):
        self._token += 1
        self._lb_ficha = None
        if self.ficha.winfo_manager():
            self.ficha.grid_forget()
            self.fil.grid()
            self.rejilla.grid(row=2, column=0, sticky="nsew", padx=10, pady=(4, 10))
