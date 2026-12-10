"""Prueba de extremo a extremo del motor, sin Internet.

Crea un torrent con un archivo normal + un archivo EICAR + un 'vídeo' que en realidad es un .exe,
lo siembra desde una sesión local y lo descarga con el Motor de Torrentwolf. Comprueba que:
  1. se detectan las amenazas y se pausa la descarga,
  2. 'cuarentena' mueve el archivo,
  3. 'permitir' deja el archivo y reanuda,
  4. 'eliminar y detener' borra el archivo y detiene la descarga.
Uso:  python -m tests.test_motor
"""
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

import libtorrent as lt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from torrentwolf.antivirus import EICAR  # noqa: E402
from torrentwolf.engine import Motor  # noqa: E402

AJUSTES_LOCAL = {
    "enable_dht": False, "enable_lsd": False, "enable_upnp": False, "enable_natpmp": False,
    "allow_multiple_connections_per_ip": True,
}


def crear_torrent(carpeta_contenido: Path, destino_torrent: Path) -> None:
    fs = lt.file_storage()
    lt.add_files(fs, str(carpeta_contenido))
    t = lt.create_torrent(fs, piece_size=16384)
    lt.set_piece_hashes(t, str(carpeta_contenido.parent))
    destino_torrent.write_bytes(lt.bencode(t.generate()))


def esperar(cond, tiempo=30, paso=0.3, motor=None):
    fin = time.time() + tiempo
    while time.time() < fin:
        if motor:
            motor.poll()
        if cond():
            return True
        time.sleep(paso)
    return False


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tw_test_"))
    fallos = []

    def check(nombre, ok):
        print(("  OK    " if ok else "  FALLO ") + nombre)
        if not ok:
            fallos.append(nombre)

    try:
        # ---- contenido del torrent
        cont = tmp / "contenido" / "Paquete"
        cont.mkdir(parents=True)
        (cont / "normal.bin").write_bytes(os.urandom(300_000))
        (cont / "virus_prueba.txt").write_bytes(EICAR)
        (cont / "pelicula.mp4").write_bytes(b"MZ" + os.urandom(50_000))      # exe disfrazado
        (cont / "otro.mkv").write_bytes(os.urandom(100_000))
        torrent = tmp / "paquete.torrent"
        crear_torrent(cont, torrent)

        # ---- sembrador local
        seeder = lt.session({"listen_interfaces": "127.0.0.1:46881", "enable_dht": False, "enable_lsd": False,
                             "enable_upnp": False, "enable_natpmp": False, "allow_multiple_connections_per_ip": True})
        p = lt.add_torrent_params()
        p.ti = lt.torrent_info(str(torrent))
        p.save_path = str(cont.parent)
        hs = seeder.add_torrent(p)

        # ---- descargador (Motor de Torrentwolf)
        datos = tmp / "datos"
        descargas = tmp / "descargas"
        ajustes = dict(AJUSTES_LOCAL, listen_interfaces="127.0.0.1:46882")
        motor = Motor(carpeta_datos=datos, ajustes_sesion=ajustes, al_info=lambda m: print("   [info]", m))
        motor.config["carpeta_descargas"] = str(descargas)
        tid = motor.añadir_torrent(str(torrent), str(descargas))
        motor.descargas[tid].handle.connect_peer(("127.0.0.1", 46881))

        print("1) Descarga + detección")
        eventos = []

        def recoger():
            eventos.extend(motor.eventos_pendientes())
            return len({e.ruta_relativa for e in eventos}) >= 2

        ok = esperar(recoger, 40, motor=motor)
        check("se detectaron 2 amenazas (EICAR + exe disfrazado)", ok)
        nombres = {Path(e.ruta_relativa).name: e for e in eventos}
        check("EICAR detectado", "virus_prueba.txt" in nombres)
        check("exe disfrazado de .mp4 detectado", "pelicula.mp4" in nombres)
        check("'normal.bin' NO marcado", "normal.bin" not in nombres and "otro.mkv" not in nombres)
        fila = [f for f in motor.poll() if f["id"] == tid][0]
        check("torrent pausado esperando decisión", fila["codigo"] == "alerta")

        # ---- acción 1: cuarentena (EICAR)
        print("2) Cuarentena")
        ev = nombres["virus_prueba.txt"]
        ruta = Path(ev.ruta_completa)
        check("el archivo existe antes", ruta.exists())
        motor.accion_cuarentena(ev)
        ok = esperar(lambda: not ruta.exists() and len(motor.listar_cuarentena()) == 1, 15, motor=motor)
        check("archivo movido a cuarentena", ok)
        q = motor.listar_cuarentena()
        check("metadatos de cuarentena guardados", bool(q) and "EICAR" in q[0].get("amenaza", ""))

        # ---- acción 2: permitir (exe disfrazado)
        print("3) Permitir")
        ev2 = nombres["pelicula.mp4"]
        motor.accion_permitir(ev2)
        check("el archivo permitido sigue en disco", Path(ev2.ruta_completa).exists())
        esperar(lambda: False, 2, motor=motor)
        extra = motor.eventos_pendientes()
        check("no vuelve a avisar del archivo permitido", all(e.ruta_relativa != ev2.ruta_relativa for e in extra))

        # ---- acción 3: eliminar y detener (segundo torrent para no mezclar)
        print("4) Eliminar y detener")
        cont2 = tmp / "contenido2" / "Malo"
        cont2.mkdir(parents=True)
        (cont2 / "setup.exe").write_bytes(b"MZ" + os.urandom(20_000))
        (cont2 / "grande.bin").write_bytes(os.urandom(2_000_000))
        t2 = tmp / "malo.torrent"
        crear_torrent(cont2, t2)
        p2 = lt.add_torrent_params()
        p2.ti = lt.torrent_info(str(t2))
        p2.save_path = str(cont2.parent)
        seeder.add_torrent(p2)
        tid2 = motor.añadir_torrent(str(t2), str(descargas))
        motor.descargas[tid2].handle.connect_peer(("127.0.0.1", 46881))
        ev3 = []
        esperar(lambda: ev3.extend(motor.eventos_pendientes()) or bool(ev3), 40, motor=motor)
        check("amenaza detectada (setup.exe)", bool(ev3))
        if ev3:
            e3 = ev3[0]
            motor.accion_eliminar_y_detener(e3)
            ok = esperar(lambda: not Path(e3.ruta_completa).exists() and motor.descargas[tid2].detenida, 15, motor=motor)
            check("archivo eliminado y descarga detenida", ok)
            f2 = [f for f in motor.poll() if f["id"] == tid2][0]
            check("la fila aparece como detenida", f2["codigo"] == "detenida")

        # ---- persistencia
        print("5) Guardar / restaurar sesión")
        motor.cerrar()
        check("estado.json escrito", (datos / "estado.json").exists())
        check("resume data escrito", any((datos / "resume").glob("*.resume")))
        motor2 = Motor(carpeta_datos=datos, ajustes_sesion=dict(AJUSTES_LOCAL, listen_interfaces="127.0.0.1:46883"))
        check("sesión restaurada (2 descargas)", len(motor2.descargas) == 2)
        check("lo permitido se recuerda", ev2.indice in motor2.descargas[tid].permitidos)
        motor2.cerrar()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\nRESULTADO:", "TODO CORRECTO" if not fallos else f"{len(fallos)} fallo(s): {fallos}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
