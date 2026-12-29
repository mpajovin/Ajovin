"""Ajovín: lee los blogs y prepara la web en _site/. Solo usa Python estándar."""
import html, json, re, shutil, sys, time, urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# Columnas de la web. Cada blog es (nombre, dirección). Tienen que ser blogs de Blogger.
COLUMNAS = [
    ("Arte", [
        ("Luz y artes", "https://www.luzyartes.com"),
        ("40por30", "https://www.40por30.com"),
        ("Arte Urbano", "https://www.arteurbano.net"),
    ]),
    ("Zaragoza", [
        ("El Zaragonés", "https://www.eszaragoza.eu"),
        ("Es Zaragoza Historias", "https://eszaragoza.blogspot.com"),
        ("Fogones del Ebro", "https://salmorrejo.blogspot.com"),
    ]),
    ("Política y Cultura", [
        ("Lectura Graduada", "https://lecturagraduada.blogspot.com"),
        ("Espacios Plurales", "https://www.espaciosplurales.net"),
        ("Virado en sepia", "https://www.viradoensepia.com"),
    ]),
]
POR_BLOG = 5  # entradas de cada blog: así ninguno desaparece aunque publique menos


def bajar(url):
    r = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; Ajovin/1.0; lector RSS personal)"})
    with urllib.request.urlopen(r, timeout=30) as f:
        return f.read(15_000_000)

def limpio(t, n):
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", t or "")
    t = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", t))).strip()
    t = re.sub(r"\s+([.,;:!?])", r"\1", t)
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:. ") + "…"

def foto(cuerpo, mini):
    m = re.search(r"""<img\b[^>]*\bsrc=["']([^"']+)""", cuerpo or "", re.I)
    u = html.unescape(m[1]) if m else mini
    if not u:
        return ""
    u = re.sub(r"^(http:)?//", "https://", u)
    if re.search(r"googleusercontent\.com|bp\.blogspot\.com", u):  # pide a Blogger un tamaño ligero
        u = re.sub(r"/[swh]\d+[^/]*/(?=[^/]*$)", "/w640/", u)
        u = re.sub(r"=[swh]\d+[^/]*$", "=w640", u)
    return u if u.startswith("https://") else ""

def fecha(t):
    t = (t or "").strip()
    for f in (parsedate_to_datetime, lambda x: datetime.fromisoformat(x.replace("Z", "+00:00"))):
        try:
            return f(t).astimezone(timezone.utc)
        except (ValueError, TypeError, IndexError):
            pass

def leer(datos):
    """Entiende los dos formatos que usa Blogger: RSS y Atom (este llega cuando el blog pasa por FeedBurner)."""
    salida = []
    for item in ET.fromstring(datos.strip()).iter():
        if item.tag.split("}")[-1] not in ("item", "entry"):
            continue
        c, enlace = {}, ""
        for h in item:
            k = h.tag.split("}")[-1]
            if k == "link":
                if h.get("rel", "alternate") == "alternate":
                    enlace = enlace or h.get("href") or (h.text or "").strip()
            else:
                c.setdefault(k, h)
        v = lambda *ks: next((c[k].text for k in ks if k in c and c[k].text), "")
        enlace = re.sub(r"^http://", "https://", v("origLink").strip() or enlace)
        f = fecha(v("pubDate", "published", "updated"))
        if not f or not enlace.startswith("https://"):
            continue
        cuerpo = v("encoded", "content", "description", "summary")
        mini = c["thumbnail"].get("url", "") if "thumbnail" in c else ""
        salida.append({"t": limpio(v("title"), 200) or "Sin título", "s": limpio(cuerpo, 170), "url": enlace,
                       "img": foto(cuerpo, mini), "f": f.isoformat()})
    return sorted(salida, key=lambda x: x["f"], reverse=True)

def blog(b):
    nombre, url = b
    for intento in range(3):
        try:
            e = leer(bajar(f"{url}/feeds/posts/default?alt=rss&max-results=12&redirect=false"))[:POR_BLOG]
            if not e:
                raise ValueError("no se ha encontrado ninguna entrada")
            print(f"OK {nombre}: {len(e)} entradas")
            return [{**x, "src": nombre} for x in e]
        except Exception as error:
            print(f"   {nombre}: intento {intento + 1} fallido ({error})")
            time.sleep(3 * (intento + 1))
    print(f"-- {nombre}: no disponible")
    return []

def main():
    with ThreadPoolExecutor(5) as ex:
        hechos = {b[0]: r for b, r in zip((b for _, bs in COLUMNAS for b in bs),
                                          ex.map(blog, [b for _, bs in COLUMNAS for b in bs]))}
    if sum(map(bool, hechos.values())) < 5:
        sys.exit("Fallan demasiados blogs: se mantiene la edición anterior.")
    cols = [{"n": n, "blogs": [{"n": a, "url": u} for a, u in bs],
             "items": sorted((x for a, _ in bs for x in hechos[a]), key=lambda x: x["f"], reverse=True)} for n, bs in COLUMNAS]
    sitio = Path("_site"); sitio.mkdir(exist_ok=True)
    (sitio / "entradas.json").write_text(json.dumps({"at": datetime.now(timezone.utc).isoformat(), "cols": cols}, ensure_ascii=False), "utf-8")
    for f in ("index.html", "icono.png"):
        shutil.copy(f, sitio / f)
    print("Edición lista:", sum(len(c["items"]) for c in cols), "entradas")

if __name__ == "__main__":
    main()
