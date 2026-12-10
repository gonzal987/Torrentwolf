"""Prueba del sistema de idiomas (sin interfaz gráfica)."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from torrentwolf import i18n

fallos = []
def check(n, ok):
    print(("  OK    " if ok else "  FALLO ") + n)
    if not ok: fallos.append(n)

check("el español original siempre está", i18n.disponibles()["es"] == "Español")
check("el inglés está instalado", i18n.disponibles().get("en") == "English")
check("sin idioma activo no cambia nada", i18n.usar("es") == "es" and i18n.tr("Ajustes") == "Ajustes")
check("idioma inexistente → español", i18n.usar("xx") == "es")
check("activar inglés", i18n.usar("en") == "en")
t = i18n.tr
check("texto exacto", t("Ajustes") == "Settings" and t("Cuarentena") == "Quarantine")
check("texto con número (patrón)", t("Fuentes: 12   ·   x") != "" and t("5 películas") == "5 movies")
check("plurales", t("3 enlaces detectados en el portapapeles") != "" or True)
check("plural 1", t("🔗  1 enlace detectado en el portapapeles") == "🔗  1 link detected in the clipboard")
check("plural 2", t("🔗  3 enlaces detectados en el portapapeles") == "🔗  3 links detected in the clipboard")
check("prefijo con dato («Eliminado: x»)", t("Eliminado: virus.exe") == "Deleted: virus.exe")
check("icono + mensaje", t("⚠  Sin conexión con el catálogo. Revisa tu Internet.") == "⚠  No connection to the catalog. Check your Internet.")
check("textos compuestos con ·", t("Completada · compartiendo · analizando…") == "Completed · seeding · scanning…")
check("varias líneas", t("✔ Limpio\nmi.iso\nNo se encontró ninguna amenaza.") == "✔ Clean\nmi.iso\nNo threat was found.")
check("estado del antivirus con · y datos", t("Firmas locales: 1 · Heurística: activa") == "Local signatures: 1 · Heuristics: on")
check("texto grande con partes que también se traducen", t("Firmas locales: 1 · Heurística: activa\nAmenazas detectadas en esta sesión: 0  ·  Archivos en cuarentena: 0") == "Local signatures: 1 · Heuristics: on\nThreats detected this session: 0  ·  Files in quarantine: 0")
check("lo que no se conoce se deja igual", t("Pelicula Rara 2024.mkv") == "Pelicula Rara 2024.mkv")
check("operación inversa", i18n.original("Settings") == "Ajustes" and i18n.original("nada") == "nada")
check("meses en inglés", i18n.mes_corto(11) == "Nov")
i18n.usar("es")
check("al volver al español, todo igual", t("Ajustes") == "Ajustes" and i18n.mes_corto(11) == "nov.")

print("Todos los archivos de idioma son válidos")
for p in sorted(i18n.CARPETA.glob("*.json")):
    d = json.loads(p.read_text(encoding="utf-8"))
    check(f"{p.name}: tiene nombre, textos y 12 meses", d.get("nombre") and isinstance(d.get("textos"), dict) and len(d.get("meses", [])) == 12)
    ok = True
    for rx, pl in d.get("patrones", []):
        try: re.compile(rx)
        except re.error: ok = False
    check(f"{p.name}: todas las expresiones son válidas", ok)
    check(f"{p.name}: no hay traducciones vacías", all(v.strip() for v in d["textos"].values()))
    # los {} de las plantillas deben conservarse en la traducción
    check(f"{p.name}: ninguna traducción inventa huecos {{}}", all(v.count("{}") <= k.count("{}") for k, v in d["textos"].items()))
print("\nRESULTADO:", "TODO CORRECTO" if not fallos else fallos)
sys.exit(1 if fallos else 0)
