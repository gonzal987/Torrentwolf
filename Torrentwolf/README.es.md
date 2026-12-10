# Torrentwolf

🇬🇧 [English version](README.md)

Cliente de torrents con antivirus integrado. Interfaz negra y verde (con modo claro), todo redondeado.

## Instalar y abrir (Windows)
1. Descarga o clona el proyecto (por ejemplo en `W:\Torrentwolf`).
2. Necesitas Python 3.10 a 3.13 (https://www.python.org/downloads/ → marca "Add Python to PATH"). Con Python 3.14 o superior falla la instalación de libtorrent.
3. Doble clic en **iniciar.bat** (la primera vez instala las dependencias solo).

## Qué hace
- **Descargas** a máxima velocidad: sin límites por defecto, 1500 conexiones, DHT, LSD, UPnP/NAT-PMP,
  uTP y trackers públicos extra. Acepta enlaces magnet y archivos .torrent.
- **Antivirus**: analiza cada archivo en cuanto termina de bajarse. Si encuentra algo, pausa la descarga y
  muestra una alerta con tres opciones:
  - *Poner en cuarentena*
  - *Permitir la descarga*
  - *Eliminar archivo malicioso y detener la descarga*
  Detecta: firmas (EICAR + tus hashes en `datos\firmas.txt`), Microsoft Defender (Windows),
  ejecutables disfrazados (un .exe llamado .mp4), dobles extensiones y ejecutables dentro de la descarga.
- **Enlaces directos (capturador)**: copia cualquier enlace de descarga y aparece un aviso para bajarlo en
  8 trozos a la vez (configurable), con pausa/reanudación y antivirus. «Pegar enlaces» detecta todos los
  enlaces de un texto. Los magnet y .torrent pasan solos a Descargas.
  Si un enlace lleva a una página con temporizador o captcha, Torrentwolf lo avisa («Abrir web») en vez de
  saltarse esos pasos: consigue el enlace directo en el navegador y cópialo.
- **Torrents**: magnets y archivos .torrent (antes «Descargas»).
- **YouTube (MP4 / MP3)**: pega el enlace de un vídeo, elige **MP4** (Mejor, 1080p, 720p, 480p, 360p) o **MP3** (320/192/128 kbps) y pulsa «Descargar».
  Barra de progreso, pausa/reanudación, varios vídeos en cola y análisis antivirus al terminar (la misma alerta de tres
  opciones). Usa [yt-dlp](https://github.com/yt-dlp/yt-dlp); `ffmpeg` viene con el paquete `imageio-ffmpeg` y, si tu PC no
  tiene un motor de JavaScript, Torrentwolf baja solo uno portátil (Deno) la primera vez. Solo vídeos sueltos (sin listas
  de reproducción). Si YouTube cambia algo y las descargas empiezan a fallar, pulsa «Actualizar motor» y reinicia.
  Los archivos van a `Descargas\YouTube` (se cambia con «Cambiar»). Descarga solo contenido tuyo, de dominio público,
  con licencia Creative Commons o con permiso del autor: las condiciones de YouTube no permiten bajar vídeos sin autorización.
- **Películas**: índice para consultar (carátula, nombre con fecha, p. ej. «19 nov. 2026», nota de IMDb, sinopsis,
  género y duración) con buscador y filtros Estrenos / Populares / Mejor valoradas. No descarga nada.
  **No necesita ninguna clave**: el catálogo sale de Wikidata (carátulas de Wikimedia Commons, sinopsis de
  Wikipedia) y la nota de IMDb de los datos públicos oficiales de IMDb (se bajan solos, ~7 MB, cada semana).
  Opcional: con una clave gratuita de TMDb (en `clave_tmdb.txt` junto al programa o en Ajustes → Películas)
  salen mejores carátulas y estrenos.
- **eMule (eD2K y Kad)**: pega enlaces `ed2k://|file|...` (o cópialos) y se bajan con las redes eD2K y Kad.
  **No hay que instalar nada**: la primera vez Torrentwolf descarga solo el aMule portátil oficial (~48 MB) y
  después arranca con el programa, descarga la lista de servidores y los nodos de Kad y se conecta solo.
  **Buscador**: la barra de arriba busca en eD2K (servidores) o en Kad; elige red y tipo de archivo, y los
  resultados salen ordenados por fuentes con botón «Descargar». Hace falta estar conectado a la red elegida.
  Los archivos terminados pasan por el antivirus con la misma alerta de tres opciones.
  Ajustes → eMule: puertos, límites, eD2K/Kad. Abre en el router los puertos TCP 4662 y UDP 4672 para
  tener ID alta. Solo descarga mientras Torrentwolf está abierto.
- **Idiomas**: Ajustes → Apariencia e idioma. Español e inglés incluidos; cada idioma es un archivo `idiomas/<código>.json` (mira `TRANSLATING.md`).
- **Cuarentena**: ver, restaurar o eliminar definitivamente los archivos aislados.
- **Ajustes**: modo claro/oscuro, carpeta de descargas, límites de velocidad, puerto, conexiones,
  descargas simultáneas, DHT/LSD/UPnP, trackers extra, dejar de compartir al terminar.
- **Antivirus** (sección propia): activar/desactivar, Defender, aviso de ejecutables, probar la alerta,
  analizar un archivo a mano, base de firmas.

## Probar la alerta
Antivirus → «Probar la alerta» (crea un archivo EICAR inofensivo).

## Pruebas automáticas
`python tests/test_motor.py` (torrents) y `python tests/test_enlaces.py` (enlaces directos), sin Internet. Con `TORRENTWOLF_PRUEBAS=1` las pruebas no arrancan aMule solas; `tests/test_emule.py` y `tests/test_ui_emule.py` necesitan amuled instalado (Linux: apt install amule-daemon).

## Aviso legal
Torrentwolf es un cliente de descargas: solo descarga lo que tú le indicas. Eres responsable de respetar los derechos
de autor y las leyes de tu país. El proyecto no incluye ni enlaza catálogos de contenido protegido. La sección YouTube es para vídeos tuyos, de dominio público, con licencia Creative Commons o con permiso para guardarlos: las condiciones de YouTube no permiten descargar vídeos sin autorización. No salta protecciones DRM ni inicia sesión en ninguna cuenta.
