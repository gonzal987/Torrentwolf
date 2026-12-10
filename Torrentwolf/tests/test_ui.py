"""Prueba de la interfaz (necesita pantalla; en Linux: xvfb). Guarda capturas en la carpeta indicada."""
import os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import libtorrent as lt
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from torrentwolf.antivirus import EICAR
from torrentwolf.engine import Motor
from torrentwolf.ui import App
import customtkinter as ctk

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
OUT.mkdir(parents=True, exist_ok=True)
LOCAL = {"enable_dht": False, "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False,
         "allow_multiple_connections_per_ip": True}

def bombear(app, seg):
    fin = time.time() + seg
    while time.time() < fin:
        app.update(); time.sleep(0.03)

def captura(app, nombre):
    bombear(app, 0.6)
    subprocess.run(["import", "-window", "root", str(OUT / nombre)], check=False)

def buscar_boton(w, texto):
    for h in w.winfo_children():
        if isinstance(h, ctk.CTkButton) and h.cget("text") == texto:
            return h
        r = buscar_boton(h, texto)
        if r: return r

tmp = Path(tempfile.mkdtemp(prefix="tw_ui_"))
fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

cont = tmp / "c" / "Pack_Pelicula"; cont.mkdir(parents=True)
(cont / "pelicula.mkv").write_bytes(os.urandom(3_000_000))
(cont / "LEEME_virus_prueba.txt").write_bytes(EICAR)
(cont / "crack.exe").write_bytes(b"MZ" + os.urandom(30_000))
fs = lt.file_storage(); lt.add_files(fs, str(cont))
t = lt.create_torrent(fs, piece_size=16384); lt.set_piece_hashes(t, str(cont.parent))
(tmp / "p.torrent").write_bytes(lt.bencode(t.generate()))
seeder = lt.session({"listen_interfaces": "127.0.0.1:47881", **LOCAL})
p = lt.add_torrent_params(); p.ti = lt.torrent_info(str(tmp / "p.torrent")); p.save_path = str(cont.parent)
seeder.add_torrent(p)

motor = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={**LOCAL, "listen_interfaces": "127.0.0.1:47882",
              "download_rate_limit": 1_200_000})
motor.config["carpeta_descargas"] = str(tmp / "dl")
app = App(motor)
app.geometry("1120x720+0+0")
bombear(app, 1.0)
captura(app, "01_vacio_oscuro.png")

tid = motor.añadir_torrent(str(tmp / "p.torrent"), str(tmp / "dl"))
motor.descargas[tid].handle.connect_peer(("127.0.0.1", 47881))
bombear(app, 2.0)
captura(app, "02_descargando.png")

# --- esperar alertas y resolverlas pulsando los botones reales
decisiones = ["Poner en cuarentena", "Permitir la descarga", "Eliminar archivo malicioso y detener la descarga"]
vistas = []
fin = time.time() + 60
primera = True
while time.time() < fin and decisiones:
    bombear(app, 0.3)
    d = app._alerta_abierta
    if d is not None and d.winfo_exists():
        if primera:
            captura(app, "03_alerta.png"); primera = False
        vistas.append(d.ev.ruta_relativa)
        txt = decisiones.pop(0) if len(vistas) <= 3 else None
        b = buscar_boton(d, txt)
        check(f"botón '{txt}' existe", b is not None)
        b.invoke()
        bombear(app, 1.5)
check("aparecieron las alertas (>=2)", len(vistas) >= 2)
print("   archivos con alerta:", vistas)
bombear(app, 3)
captura(app, "04_tras_decidir.png")
fila = [f for f in motor.poll() if f["id"] == tid][0]
check("el torrent terminó de decidirse (detenida o en marcha)", fila["codigo"] in ("detenida", "completa", "bajando", "pausada"))

app.mostrar("cuarentena"); captura(app, "05_cuarentena.png")
app.mostrar("antivirus"); captura(app, "06_antivirus.png")
app.mostrar("ajustes"); captura(app, "07_ajustes.png")
app.cambiar_tema("claro")
app.mostrar("descargas"); captura(app, "08_claro_descargas.png")
app.mostrar("antivirus"); captura(app, "09_claro_antivirus.png")
app.mostrar("ajustes"); captura(app, "10_claro_ajustes.png")
app._cola_alertas.append(motor.probar_antivirus()); bombear(app, 2.0); captura(app, "11_claro_alerta.png")
d = app._alerta_abierta
check("la alerta de prueba aparece en modo claro", d is not None and d.winfo_exists())
if d: buscar_boton(d, "Poner en cuarentena").invoke()
bombear(app, 1.0)
check("tema claro guardado en config", motor.config["tema"] == "claro")
app.cerrar() if False else None
motor.cerrar(); app.destroy()
shutil.rmtree(tmp, ignore_errors=True)
print("RESULTADO:", "TODO CORRECTO" if not fallos else fallos)
sys.exit(1 if fallos else 0)
