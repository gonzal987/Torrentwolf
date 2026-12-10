"""Prueba de la sección YouTube sin Internet: servidor HTTP local + yt-dlp (extractor genérico) + ffmpeg."""
import json, os, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
os.environ["TORRENTWOLF_PRUEBAS"] = "1"          # permite 127.0.0.1 como "YouTube" y no baja Deno
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from torrentwolf import youtube as Y
from torrentwolf.antivirus import crear_archivo_eicar
from torrentwolf.engine import Motor

ARCHIVOS: dict[str, bytes] = {}
LENTO = {"on": False}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a): pass

    def do_HEAD(self): self.do_GET(True)

    def do_GET(self, head=False):
        ruta = self.path.split("?")[0]
        if ruta not in ARCHIVOS:
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        datos = ARCHIVOS[ruta]
        ini, fin, estado = 0, len(datos) - 1, 200
        rango = self.headers.get("Range")
        if rango:
            a, b = rango.replace("bytes=", "").split("-")
            ini = int(a); fin = int(b) if b else len(datos) - 1; estado = 206
        trozo = datos[ini:fin + 1]
        self.send_response(estado)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        if estado == 206:
            self.send_header("Content-Range", f"bytes {ini}-{fin}/{len(datos)}")
        self.send_header("Content-Length", str(len(trozo))); self.end_headers()
        if head: return
        try:
            for i in range(0, len(trozo), 32768):
                self.wfile.write(trozo[i:i + 32768])
                if LENTO["on"] and ruta == "/grande.mp4": time.sleep(0.2)
        except (BrokenPipeError, ConnectionResetError): pass


class Servidor(ThreadingHTTPServer):
    def handle_error(self, request, client_address): pass       # yt-dlp cierra conexiones a mitad: no es un fallo


def hacer_video(destino: Path, segundos: int, kbps: int):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=size=320x240:rate=15:duration={segundos}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={segundos}", "-c:v", "libx264", "-b:v", f"{kbps}k",
                    "-c:a", "aac", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(destino)], check=True)


def esperar(cond, t, motor):
    fin = time.time() + t
    while time.time() < fin:
        motor.youtube.poll()
        if cond(): return True
        time.sleep(0.2)
    return False


def sonda(ruta: Path) -> dict:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(ruta)], capture_output=True, text=True)
    return {"stderr": r.stderr}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="tw_yt_")); fallos = []
    def check(n, ok):
        print(("  OK    " if ok else "  FALLO ") + n)
        if not ok: fallos.append(n)
    try:
        print("1) Enlaces y selectores")
        check("youtube.com válido", Y.es_url_youtube("https://www.youtube.com/watch?v=jNQXAC9IVRw"))
        check("youtu.be válido", Y.es_url_youtube("https://youtu.be/jNQXAC9IVRw?t=3"))
        check("music.youtube.com válido", Y.es_url_youtube("https://music.youtube.com/watch?v=abc"))
        check("otro dominio rechazado", not Y.es_url_youtube("https://youtube.com.evil.example/watch?v=1"))
        check("sin esquema rechazado", not Y.es_url_youtube("javascript:alert(1)"))
        check("el vigilante no cuenta 127.0.0.1", not Y.es_youtube_real("http://127.0.0.1:80/x") and Y.es_youtube_real("https://youtu.be/x"))
        l = Y.extraer_urls("mira https://youtu.be/AAA, y (https://www.youtube.com/watch?v=BBB) https://youtu.be/AAA https://otra.com/x")
        check("extrae 2 enlaces sin repetir ni comas", l == ["https://youtu.be/AAA", "https://www.youtube.com/watch?v=BBB"])
        check("lista pura detectada", Y.es_lista("https://www.youtube.com/playlist?list=PL123"))
        check("vídeo dentro de lista no es lista pura", not Y.es_lista("https://www.youtube.com/watch?v=abc&list=PL1"))
        check("selector mp3", Y.selector_formato("MP3", "192 kbps") == "bestaudio/best")
        check("selector 720p limita la altura", "height<=720" in Y.selector_formato("MP4", "720p"))
        check("selector mejor sin límite", "height" not in Y.selector_formato("MP4", "Mejor"))
        check("ids distintos por formato", Y.id_video("u", "MP4", "Mejor") != Y.id_video("u", "MP3", "Mejor"))

        print("2) Mensajes de error")
        for crudo, esperado in (("ERROR: [youtube] abc: Private video. Sign in if you've been granted access", "privado"),
                                ("ERROR: [youtube] abc: Sign in to confirm your age", "edad"),
                                ("ERROR: [youtube] abc: Video unavailable", "no está disponible"),
                                ("ERROR: Unable to download webpage: <urlopen error [Errno -3] Temporary failure>", "Internet"),
                                ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "403"),
                                ("ERROR: [youtube] x: Sign in to confirm you’re not a bot", "robot"),
                                ("\x1b[0;31mERROR:\x1b[0m rareza total", "rareza")):
            t, act = Y.explicar(crudo)
            check(f"«{esperado}» → {t[:50]}", esperado in t)
        check("403 sugiere actualizar", Y.explicar("HTTP Error 403: Forbidden")[1] is True)
        check("privado no sugiere actualizar", Y.explicar("Private video")[1] is False)

        print("3) Servidor local con un vídeo de prueba")
        corto, grande = tmp / "corto.mp4", tmp / "grande.mp4"
        hacer_video(corto, 3, 300); hacer_video(grande, 40, 900)
        ARCHIVOS["/corto.mp4"] = corto.read_bytes(); ARCHIVOS["/grande.mp4"] = grande.read_bytes()
        srv = Servidor(("127.0.0.1", 0), H); puerto = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{puerto}"
        ajustes = {"listen_interfaces": "127.0.0.1:46995", "enable_dht": False, "enable_lsd": False,
                   "enable_upnp": False, "enable_natpmp": False}
        m = Motor(carpeta_datos=tmp / "datos", ajustes_sesion=ajustes)
        m.config["carpeta_descargas"] = str(tmp / "dl")
        g = m.youtube
        check("carpeta por defecto …/YouTube", Path(g.carpeta()) == tmp / "dl" / "YouTube")
        i = g.info_motor()
        check("yt-dlp y ffmpeg detectados", bool(i["yt_dlp"]) and i["ffmpeg"])

        print("4) Descargar en MP4")
        r = g.añadir(f"{base}/corto.mp4", "MP4", "720p")
        check("añadido", len(r["añadidos"]) == 1)
        v = g.videos[r["añadidos"][0]]
        check("completa", esperar(lambda: v.estado in ("completa", "error"), 60, m) and v.estado == "completa")
        if v.estado == "error": print("     ", v.msg)
        check("archivo .mp4 existe", v.ruta.endswith(".mp4") and Path(v.ruta).is_file())
        info = sonda(Path(v.ruta))["stderr"]
        check("contiene vídeo h264 y audio aac", "h264" in info and "aac" in info)
        check("tamaño y progreso coherentes", v.tam == Path(v.ruta).stat().st_size and g._fila(v)["progreso"] == 1.0)
        check("fila para la interfaz", g._fila(v)["tipo"] == "youtube" and g._fila(v)["formato"] == "MP4")

        print("5) Descargar en MP3 (conversión con ffmpeg)")
        r = g.añadir(f"{base}/corto.mp4", "MP3", "128 kbps")
        v3 = g.videos[r["añadidos"][0]]
        check("completa", esperar(lambda: v3.estado in ("completa", "error"), 60, m) and v3.estado == "completa")
        if v3.estado == "error": print("     ", v3.msg)
        check("archivo .mp3 existe", v3.ruta.endswith(".mp3") and Path(v3.ruta).is_file())
        info = sonda(Path(v3.ruta))["stderr"]
        check("es MP3 de solo audio", "mp3" in info and "Video:" not in info)
        check("el mp4 sigue ahí", Path(v.ruta).is_file())

        print("6) Repetidos y entradas no válidas")
        for entrada, esperado in ((f"{base}/corto.mp4", "ya está"), ("hola", "Pega un enlace"),
                                  ("https://www.youtube.com/playlist?list=PL1", "listas de reproducción")):
            try:
                g.añadir(entrada, "MP4", "720p"); ok = False
            except ValueError as e:
                ok = esperado in str(e)
            check(f"rechaza «{entrada[:30]}»", ok)
        try:
            g.añadir(f"{base}/corto.mp4", "AVI"); ok = False
        except ValueError: ok = True
        check("formato desconocido rechazado", ok)

        print("7) Error de red / vídeo inexistente")
        r = g.añadir(f"{base}/no_existe.mp4", "MP4", "Mejor")
        ve = g.videos[r["añadidos"][0]]
        check("termina en error con mensaje", esperar(lambda: ve.estado == "error", 40, m) and bool(ve.msg))
        print("     mensaje:", ve.msg)
        check("la fila lo muestra", "Error" in g._fila(ve)["estado"])

        print("8) Pausar y reanudar")
        LENTO["on"] = True
        r = g.añadir(f"{base}/grande.mp4", "MP4", "Mejor")
        vg = g.videos[r["añadidos"][0]]
        check("empieza a descargar", esperar(lambda: vg.estado == "descargando" and vg.hecho > 100_000, 40, m))
        g.pausar(vg.id)
        check("se pausa", esperar(lambda: vg.estado == "pausada", 20, m))
        hecho = vg.hecho
        time.sleep(0.8)
        check("no avanza en pausa", vg.hecho == hecho)
        LENTO["on"] = False
        g.reanudar(vg.id)
        check("se reanuda y completa", esperar(lambda: vg.estado in ("completa", "error"), 60, m) and vg.estado == "completa")
        if vg.estado == "error": print("     ", vg.msg)
        check("archivo íntegro", Path(vg.ruta).is_file() and abs(Path(vg.ruta).stat().st_size - len(ARCHIVOS["/grande.mp4"])) < 4096)
        check("sin restos .part ni carpeta de trabajo", not list(Path(vg.carpeta).rglob("*.part")) and not (Path(vg.carpeta) / ".torrentwolf" / vg.id).exists())

        print("9) Antivirus: archivo malicioso → alerta de 3 opciones")
        falso = Path(g.carpeta()) / "virus.mp4"
        crear_archivo_eicar(falso)
        for que, estado_final in (("cuarentena", "cuarentena"), ("permitir", "completa"), ("eliminar", "detenida")):
            vv = Y.Video(f"yprueba_{que}", "http://x/" + que, "MP4", "Mejor", g.carpeta())
            vv.nombre, vv.ruta = "Vídeo " + que, str(falso)
            g.videos[vv.id] = vv
            if not falso.exists(): crear_archivo_eicar(falso)
            g._al_completar(vv)
            check(f"[{que}] genera alerta", vv.estado == "amenaza")
            evs = [e for e in m.eventos_pendientes() if e.id == "youtube:" + vv.id]
            check(f"[{que}] evento youtube: recibido", len(evs) == 1)
            ok = {"cuarentena": m.accion_cuarentena, "permitir": m.accion_permitir,
                  "eliminar": m.accion_eliminar_y_detener}[que](evs[0])
            check(f"[{que}] estado «{estado_final}»", ok and vv.estado == estado_final)
            if que == "cuarentena": check("[cuarentena] el archivo ya no está", not falso.exists())
            if que == "permitir": check("[permitir] el archivo se conserva", falso.exists())
            if que == "eliminar": check("[eliminar] el archivo se borra", not falso.exists())

        print("10) Quitar y borrar")
        ruta3 = Path(v3.ruta)
        g.quitar(v3.id, borrar_archivos=True)
        check("fuera de la lista y archivo borrado", v3.id not in g.videos and not ruta3.exists())
        g.quitar(v.id, borrar_archivos=False)
        check("quitar y conservar deja el archivo", Path(v.ruta).is_file())

        print("11) Guardar y restaurar")
        n = len(g.videos)
        m.cerrar()
        m2 = Motor(carpeta_datos=tmp / "datos", ajustes_sesion={**ajustes, "listen_interfaces": "127.0.0.1:46996"})
        check("la lista se restaura", len(m2.youtube.videos) == n)
        check("lo completado sigue completado", m2.youtube.videos[vg.id].estado == "completa")
        m2.cerrar()

        print("12) ffmpeg con nombre raro y sin ffprobe (como el de imageio-ffmpeg en Windows)")
        raro = tmp / "bin" / "ffmpeg-win-x86_64-v7.1.exe"
        raro.parent.mkdir()
        shutil.copy(shutil.which("ffmpeg"), raro)
        original = Y.buscar_ffmpeg
        Y.buscar_ffmpeg = lambda: str(raro)
        try:
            m3 = Motor(carpeta_datos=tmp / "datos3", ajustes_sesion={**ajustes, "listen_interfaces": "127.0.0.1:46997"})
            m3.config["carpeta_descargas"] = str(tmp / "dl3")
            r = m3.youtube.añadir(f"{base}/corto.mp4", "MP3", "192 kbps")
            v4 = m3.youtube.videos[r["añadidos"][0]]
            check("MP3 con ffmpeg renombrado", esperar(lambda: v4.estado in ("completa", "error"), 60, m3) and v4.estado == "completa")
            if v4.estado == "error": print("     ", v4.msg)
            r = m3.youtube.añadir(f"{base}/corto.mp4", "MP4", "Mejor")
            v5 = m3.youtube.videos[r["añadidos"][0]]
            check("MP4 con ffmpeg renombrado", esperar(lambda: v5.estado in ("completa", "error"), 60, m3) and v5.estado == "completa")
            m3.cerrar()
        finally:
            Y.buscar_ffmpeg = original

        print("13) Motor JavaScript portátil (Deno): descarga, descompresión y detección")
        import io, zipfile
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z: z.writestr("deno.exe" if os.name == "nt" else "deno", "#!/bin/sh\necho deno 2.5.0\n")
        ARCHIVOS["/deno.zip"] = b.getvalue()
        mal = io.BytesIO()
        with zipfile.ZipFile(mal, "w") as z: z.writestr("../fuera.txt", "x")
        ARCHIVOS["/malo.zip"] = mal.getvalue()
        d = tmp / "herr" / "deno"
        check("sin Deno todavía", Y.buscar_deno(d) is None)
        exe = Y.instalar_deno(d, url=f"{base}/deno.zip")
        check("instalado y encontrado", Path(exe).is_file() and Y.buscar_deno(d) == exe)
        check("motores_js lo ofrece a yt-dlp", Y.motores_js(d).get("deno", {}).get("path") == exe)
        if os.name != "nt": check("es ejecutable", os.access(exe, os.X_OK))
        try:
            Y.instalar_deno(tmp / "herr2", url=f"{base}/malo.zip"); ok = False
        except ValueError: ok = True
        check("un zip con rutas fuera de la carpeta se rechaza", ok and not (tmp / "fuera.txt").exists())
        try:
            Y.instalar_deno(tmp / "herr3", url=f"{base}/no_hay.zip"); ok = False
        except RuntimeError as e: ok = "JavaScript" in str(e)
        check("fallo de descarga con mensaje legible", ok)
        check("URL oficial de Deno para esta plataforma", (Y.url_deno() or "").startswith("https://github.com/denoland/deno/releases/"))
        check("preparar_js no descarga nada en las pruebas", (m2.youtube.preparar_js() or True) and m2.youtube.estado_js == "")
        srv.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nRESULTADO:", "TODO CORRECTO" if not fallos else fallos)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
