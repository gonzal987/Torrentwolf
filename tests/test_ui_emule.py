"""Prueba de la interfaz de eMule con un aMule real (pantalla virtual).
Uso: DISPLAY=:99 python tests/test_ui_emule.py CARPETA_CAPTURAS"""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import customtkinter as ctk
from torrentwolf.antivirus import EICAR
from torrentwolf.engine import Motor
from torrentwolf.ui import App

OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
def bombear(app, s):
    fin = time.time() + s
    while time.time() < fin: app.update(); time.sleep(0.03)
def cap(app, n): bombear(app, 0.7); subprocess.run(["import", "-window", "root", str(OUT / n)], check=False)
def boton(w, texto):
    for h in w.winfo_children():
        if isinstance(h, ctk.CTkButton) and h.cget("text") == texto: return h
        r = boton(h, texto)
        if r: return r
def esperar(app, cond, t=30):
    fin = time.time() + t
    while time.time() < fin:
        bombear(app, 0.25)
        if cond(): return True
    return False
fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

H = "31D6CFE0D16AE931B73C59D7E0C089C0"
tmp = Path(tempfile.mkdtemp(prefix="tw_uim_"))
m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={"listen_interfaces": "127.0.0.1:46980", "enable_dht": False,
          "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False})
m.config.update(carpeta_descargas=str(tmp / "dl"), emule_puerto_ec=14812, emule_puerto_tcp=14762, emule_puerto_udp=14772)
app = App(m); app.geometry("1120x720+0+0"); bombear(app, 1.5)
try:
    print("1) Estado apagado")
    app.mostrar("emule"); cap(app, "m01_apagado.png")
    check("título: eMule está apagado", "apagado" in app.l_em_titulo.cget("text"))
    check("el botón ofrece activarlo", app.b_em_activar.cget("text") == "Activar eMule")
    check("aMule NO se ha arrancado sin permiso", m.emule.proc is None)

    print("2) Copiar un enlace ed2k → aviso → descargar")
    app.clipboard_clear(); app.clipboard_append(f"ed2k://|file|Linux%20Libre%202024.iso|734003200|{H}|/"); bombear(app, 2.5)
    check("aparece el aviso del portapapeles", hasattr(app, "banner") and app.banner.winfo_ismapped())
    cap(app, "m02_aviso.png")
    boton(app.banner, "Descargar").invoke()
    check("eMule se activó al pedir un ed2k", m.config["emule_activo"] is True)
    check("aMule conectado", esperar(app, lambda: m.emule.estado["proceso"] == "conectado", 45))
    check("aparece la tarjeta de descarga", esperar(app, lambda: len(app.tarjetas_m) == 1, 20))
    cap(app, "m03_descargando.png")
    check("el estado muestra las redes", "eD2K" in app.l_em_redes.cget("text") and "Kad" in app.l_em_redes.cget("text"))
    t = list(app.tarjetas_m.values())[0]
    check("la tarjeta muestra el nombre", t.l_nombre.cget("text") == "Linux Libre 2024.iso")
    boton(t, "Pausar").invoke()
    check("pausa desde la tarjeta", esperar(app, lambda: t._codigo == "pausada", 10))
    cap(app, "m04_pausada.png")
    boton(t, "Reanudar").invoke()
    check("reanuda desde la tarjeta", esperar(app, lambda: t._codigo != "pausada", 10))

    print("3) Pegar varios enlaces (ed2k + http)")
    app.clipboard_clear()
    app.clipboard_append(f"ed2k://|file|Libro.epub|2097152|{'E'*32}|/\nhttp://127.0.0.1:1/x.bin\ned2k://|file|Musica.flac|52428800|{'F'*32}|/")
    bombear(app, 0.5); app.pegar_enlaces(); bombear(app, 0.8)
    d = [w for w in app.winfo_children() if w.winfo_class() == "Toplevel"][-1]
    check("el diálogo detecta 3 enlaces", "3 enlaces" in d.l_cuenta.cget("text"))
    d.aceptar(); bombear(app, 2.5)
    check("hay 3 descargas de eMule", esperar(app, lambda: len(app.tarjetas_m) == 3, 20))
    check("el enlace http fue al capturador de enlaces", len(m.enlaces.enlaces) == 1)
    app.mostrar("emule"); cap(app, "m05_lista.png")

    print("4) Archivo completado con virus → alerta de 3 opciones")
    g = m.emule; entrada = g.carpeta_entrada(); entrada.mkdir(parents=True, exist_ok=True)
    (entrada / "Pelicula.avi").write_bytes(EICAR)
    g._vistos["A" * 32] = {"hash": "A" * 32, "nombre": "Pelicula.avi", "tam": len(EICAR), "hecho": len(EICAR), "velocidad": 0,
                           "estado": 8, "parado": False, "fuentes": 1, "fuentes_activas": 0, "enlace": ""}
    g._posible_completado("A" * 32, g._vistos.pop("A" * 32))
    check("sale la alerta", esperar(app, lambda: app._alerta_abierta is not None and app._alerta_abierta.winfo_exists(), 30))
    a = app._alerta_abierta
    if a:
        cap(app, "m06_alerta.png")
        check("la alerta indica eMule", "eMule" in a.ev.torrent)
        boton(a, "Poner en cuarentena").invoke(); bombear(app, 2)
    check("archivo en cuarentena", len(m.listar_cuarentena()) == 1 and not (entrada / "Pelicula.avi").exists())
    app.mostrar("emule"); cap(app, "m07_tras_alerta.png")

    print("4b) Búsqueda eD2K / Kad")
    app.mostrar("emule"); bombear(app, 0.5)
    B = app.busq
    check("la barra de búsqueda está entre el título y el botón de enlaces",
          B.e_buscar.winfo_x() > 200 and B.e_buscar.winfo_x() < boton(app.vistas["emule"], "+  Pegar enlaces ed2k").winfo_x())
    check("hay selector de red eD2K / Kad", B.menu_red.cget("values") == ["eD2K", "Kad"])
    B.e_buscar.insert(0, "a"); B.buscar()
    check("una letra no busca (avisa)", m.emule.busqueda["fase"] == "inactiva")
    B.e_buscar.delete(0, "end"); B.e_buscar.insert(0, "ubuntu"); B.menu_red.set("eD2K"); B.buscar()
    check("al buscar pasa a Resultados", B._vista == "resultados" and B.lista.winfo_ismapped())
    check("sin conexión eD2K sale un aviso claro", esperar(app, lambda: any("servidor eD2K" in w.cget("text")
          for w in B.lista.winfo_children() if isinstance(w, ctk.CTkLabel)), 15))
    cap(app, "m04b_aviso.png")
    m.emule.busqueda = {"fase": "terminada", "texto": "ubuntu", "red": "ed2k", "msg": "3 resultados", "t": 0, "resultados": [
        {"hash": "1" * 32, "nombre": "ubuntu-24.04-desktop-amd64.iso", "tam": 6_100_000_000, "fuentes": 120, "completas": 15},
        {"hash": "2" * 32, "nombre": "ubuntu server (2024) con un nombre muy largo para ver cómo se parte en dos líneas.iso",
         "tam": 1_500_000_000, "fuentes": 7, "completas": 0},
        {"hash": H, "nombre": "ya-descargado.iso", "tam": 1000, "fuentes": 2, "completas": 0}]}
    m.emule.completados[H] = {"nombre": "ya-descargado.iso", "tam": 1000, "ruta": "x", "estado": "completa"}
    B._firma = None; bombear(app, 1.2)
    check("la pestaña cuenta los resultados", "(3)" in B.b_tab_r.cget("text"))
    check("hay botones Descargar solo para lo nuevo", len([1 for h in B.lista.winfo_children() for x in h.winfo_children()
          if isinstance(x, ctk.CTkButton) and x.cget("text") == "Descargar"]) == 2)
    cap(app, "m04c_resultados.png")
    primero = [x for h in B.lista.winfo_children() for x in h.winfo_children()
               if isinstance(x, ctk.CTkButton) and x.cget("text") == "Descargar"][0]
    primero.invoke(); bombear(app, 1.5)
    check("Descargar lo manda a las descargas de eMule", "1" * 32 in m.emule._provisionales or "1" * 32 in m.emule._vistos)
    check("y el resultado pasa a «En descargas»", any(isinstance(x, ctk.CTkLabel) and x.cget("text") == "En descargas"
          for h in B.lista.winfo_children() for x in h.winfo_children()))
    B.ver("descargas"); bombear(app, 0.5)
    check("la pestaña Descargas vuelve a verse", B.lista_descargas.winfo_ismapped() and not B.lista.winfo_ismapped())
    m.emule.busqueda = {**m.emule.busqueda, "fase": "inactiva", "resultados": []}
    m.emule.completados.pop(H, None); B._firma = None

    print("5) Ajustes")
    app.mostrar("ajustes"); app.vistas["ajustes"]._parent_canvas.yview_moveto(1.0); cap(app, "m08_ajustes.png")
    app.e_em_baj.delete(0, "end"); app.e_em_baj.insert(0, "400")
    app.e_em_tcp.delete(0, "end"); app.e_em_tcp.insert(0, "14762")
    app.aplicar_emule(); bombear(app, 1)
    check("guarda el límite", m.config["emule_bajada_kib"] == 400)
    check("reconecta tras aplicar", esperar(app, lambda: m.emule.estado["proceso"] == "conectado", 45))
    app.e_em_tcp.delete(0, "end"); app.e_em_tcp.insert(0, "14812")  # igual que el de control → inválido
    app.aplicar_emule(); bombear(app, 0.8)
    check("puertos repetidos se rechazan", m.config["emule_puerto_tcp"] == 14762)
    for w in app.winfo_children():
        if w.winfo_class() == "Toplevel": w.destroy()

    print("6) Modo claro")
    app.cambiar_tema("claro"); app.mostrar("emule"); cap(app, "m09_claro.png")
    app.mostrar("ajustes"); app.vistas["ajustes"]._parent_canvas.yview_moveto(1.0); cap(app, "m10_claro_ajustes.png")

    print("7) Sin aMule instalado")
    app.cambiar_tema("oscuro")
    g.activar(False); esperar(app, lambda: g.estado["proceso"] == "apagado", 20)
    m.config["emule_ruta"] = "/no/existe/amuled"
    real = g.buscar_ejecutable
    g.buscar_ejecutable = lambda: None
    g.activar(True)
    check("detecta que falta aMule", esperar(app, lambda: g.estado["proceso"] == "sin_amule", 20))
    app.mostrar("emule"); app.refrescar_emule(); cap(app, "m11_sin_amule.png")
    check("ofrece descargar aMule y elegir la ruta", app.b_em_web.winfo_ismapped() and app.b_em_ruta.winfo_ismapped())
    g.buscar_ejecutable = real; m.config["emule_ruta"] = ""
    g.reintentar()
    check("al instalarlo, reintentar conecta", esperar(app, lambda: g.estado["proceso"] == "conectado", 45))
finally:
    proc = m.emule.proc
    m.cerrar(); app.destroy()
    check("al cerrar, aMule se cierra", proc is None or proc.poll() is not None)
    subprocess.run(["pkill", "amuled"], check=False)
    shutil.rmtree(tmp, ignore_errors=True)
print("RESULTADO:", "TODO CORRECTO" if not fallos else fallos); sys.exit(1 if fallos else 0)
