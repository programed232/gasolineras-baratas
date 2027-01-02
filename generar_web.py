#!/usr/bin/env python3
"""Genera en docs/ una web estática con el precio de los carburantes por municipio."""
import json
import os
import re
import urllib.request
from collections import defaultdict
from datetime import datetime

RUTA = "/ServiciosRESTCarburantes/PreciosCarburantes/EstacionesTerrestres/"
# El host antiguo (minetur) puede devolver 503: queda como respaldo
APIS = ["https://energia.serviciosmin.gob.es" + RUTA,
        "https://sedeaplicaciones.minetur.gob.es" + RUTA]

def url_base():
    propia = os.environ.get("SITE_URL", "").strip()
    if propia:
        return propia.rstrip("/")
    usuario, _, repo = os.environ.get("GITHUB_REPOSITORY", "usuario/gasolineras").partition("/")
    raiz = f"https://{usuario.lower()}.github.io"
    return raiz if repo.lower() == f"{usuario.lower()}.github.io" else f"{raiz}/{repo}"

BASE = url_base()

def descargar():
    errores = []
    propia = os.environ.get("API_URL", "").strip()  # intermediario (Worker)
    for url in ([propia] if propia else []) * 3 + APIS:
        try:
            pet = urllib.request.Request(url, headers={"Accept": "application/json",
                                                       "User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(pet, timeout=120) as r:
                datos = json.loads(r.read().decode("utf-8-sig"))
            # Si llegan pocos datos, mejor fallar que borrar la web
            if len(datos.get("ListaEESSPrecio", [])) < 5000:
                raise ValueError("respuesta incompleta")
            return datos
        except Exception as e:
            errores.append(f"{url}: {e}")
    raise SystemExit("No se pudo descargar:\n" + "\n".join(errores))

def esc(t):
    return (str(t).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))

def slug(t):
    t = t.lower().translate(str.maketrans("áàäâéèëêíìïîóòöôúùüûñç", "aaaaeeeeiiiioooouuuunc"))
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")

def nombre(t):
    t = re.sub(r"^(.*?) \((.*?)\)$", r"\2 \1", t.strip())  # "Coruña (A)" -> "A Coruña"
    if t.isupper():
        menores = {"de", "del", "la", "las", "los", "y"}
        t = " ".join(p if i and p in menores else p.capitalize()
                     for i, p in enumerate(t.lower().split()))
        t = "/".join(p[:1].upper() + p[1:] for p in t.split("/"))
    return t

def precio(t):
    try:
        return float(t.replace(",", "."))
    except (ValueError, AttributeError):
        return None

def euros(v, dec=3):
    return "—" if v is None else f"{v:.{dec}f}".replace(".", ",") + " €"

def escribir(ruta, texto):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(texto)

CSS = """*{box-sizing:border-box}
body{margin:0;font:16px/1.55 system-ui,sans-serif;color:#14213d;background:#fff}
header{background:#14213d;padding:14px 16px}header a{color:#ffd60a;font-weight:800;text-decoration:none}
main{max-width:960px;margin:auto;padding:16px}
@media(min-width:1100px){main{padding-right:340px}}
h1{font-size:clamp(1.6rem,5vw,2.4rem);line-height:1.15}
h2{margin-top:28px;font-size:1.3rem}
.ahorro{background:#ffd60a;padding:16px;border-radius:6px;margin-bottom:16px}
.tabla{overflow-x:auto}table{width:100%;border-collapse:collapse;min-width:620px}
th,td{padding:10px 8px;border-bottom:1px solid #dde1ea;text-align:left;vertical-align:top}
.p{white-space:nowrap;font-weight:700;font-variant-numeric:tabular-nums}
button,input{font:inherit;padding:10px 14px;border:2px solid #14213d;border-radius:6px;background:#fff;color:inherit}
input{width:100%}ul{columns:14rem;padding-left:18px}a{color:#1d4ed8}
.anuncio{margin:20px 0}footer{font-size:.85rem;color:#555;margin-top:32px}"""


def pagina(titulo, desc, url, css, inicio, cuerpo):
    return f"""<!doctype html>
<html lang="es">
<head>
<meta name="google-site-verification" content="dcf3Dmb3SL_VvcMngaxdzKjgDhSdVAZfiJXdQJgBRbY" />
<meta name="monetag" content="2ce21981c4021bce7dd96175b07925be">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(titulo)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{esc(url)}">
<link rel="stylesheet" href="{css}">
<script>(function(s){{s.dataset.zone='12584471',s.src='https://nap5k.com/tag.min.js'}})([document.documentElement, document.body].filter(Boolean).pop().appendChild(document.createElement('script')))</script>
</head>
<body>
<header><a href="{inicio}">Gasolineras baratas en España</a></header>
<main>
{cuerpo}
<footer>Fuente: Ministerio para la Transición Ecológica. Precios comunicados por cada estación;
pueden haber cambiado. Confírmalos en el surtidor.</footer>
</main>
</body>
</html>
"""

ORDENAR = """<script>
function ordenar(c){const b=document.querySelector("tbody");
[...b.rows].sort((x,y)=>(+x.dataset[c]||99)-(+y.dataset[c]||99)).forEach(f=>b.appendChild(f))}
</script>"""

def bloque_ahorro(est, clave, etiqueta):
    con = sorted((e for e in est if e[clave]), key=lambda e: e[clave])
    if not con:
        return ""
    a, b = con[0], con[-1]
    t = f"<p><b>{etiqueta}:</b> desde {euros(a[clave])}/l en {esc(a['rotulo'])}."
    if len(con) > 1:
        t += (f" Llenar 50 litros allí ahorra <b>{euros((b[clave] - a[clave]) * 50, 2)}</b> "
              f"frente a la estación más cara del municipio ({euros(b[clave])}/l).")
    return t + "</p>"

def pagina_municipio(m, vecinos, fecha):
    mun, prov = m["municipio"], m["provincia"]
    titulo = f"Gasolineras más baratas hoy en {mun} ({prov})"
    desc = (f"Precios de Gasolina 95 y Gasóleo A en {mun} ({prov}) actualizados el {fecha[:10]}. "
            f"Compara {len(m['est'])} estaciones con horario y dirección.")
    est = sorted(m["est"], key=lambda e: (e["g95"] is None, e["g95"] or 0, e["goa"] or 99))
    filas = "".join(
        f'<tr data-g95="{e["g95"] or ""}" data-goa="{e["goa"] or ""}">'
        f'<td><b>{esc(e["rotulo"])}</b><br>{esc(e["direccion"])}<br>{esc(e["localidad"])}</td>'
        f'<td class="p">{euros(e["g95"])}</td><td class="p">{euros(e["goa"])}</td>'
        f'<td>{esc(e["horario"])}</td></tr>\n' for e in est)
    enlaces = "".join(f'<li><a href="{v["archivo"]}">{esc(v["municipio"])}</a></li>' for v in vecinos)
    cuerpo = f"""<h1>{esc(titulo)}</h1>
<p>Actualizado: {esc(fecha)}</p>
<div class="ahorro">{bloque_ahorro(est, "g95", "Gasolina 95 E5")}{bloque_ahorro(est, "goa", "Gasóleo A")}</div>
<div class="anuncio"><!-- ANUNCIO ADSENSE: ARRIBA DE LA TABLA --></div>
<p>Ordenar por: <button onclick="ordenar('g95')">Gasolina 95</button>
<button onclick="ordenar('goa')">Gasóleo A</button></p>
<div class="tabla"><table>
<thead><tr><th>Estación</th><th>Gasolina 95 E5</th><th>Gasóleo A</th><th>Horario</th></tr></thead>
<tbody>
{filas}</tbody></table></div>
<div class="anuncio"><!-- ANUNCIO ADSENSE: DEBAJO DE LA TABLA --></div>
<h2>Otros municipios de {esc(prov)}</h2>
<ul>{enlaces}</ul>
{ORDENAR}"""
    return pagina(titulo, desc, f"{BASE}/municipio/{m['archivo']}", "../estilo.css", "../index.html", cuerpo)

def pagina_indice(munis, fecha):
    datos = json.dumps([[m["municipio"], m["provincia"], m["archivo"]] for m in munis],
                       ensure_ascii=False).replace("<", "\\u003c")
    
    # Enlaces directos a capitales de provincia (donde municipio == provincia)
    capitales = [m for m in munis if slug(m["municipio"]) == slug(m["provincia"]) or "madrid" in slug(m["municipio"]) or "barcelona" in slug(m["municipio"]) or "valencia" in slug(m["municipio"]) or "sevilla" in slug(m["municipio"])]
    enlaces_cap = "".join(f'<li><a href="municipio/{m["archivo"]}">{esc(m["municipio"])}</a></li>' for m in sorted(capitales, key=lambda x: slug(x["municipio"])))

    # Top 10 gasolineras más baratas de España hoy en Gasóleo A
    todas = []
    for m in munis:
        for e in m["est"]:
            if e["goa"] and e["goa"] > 0.8:
                todas.append((e["goa"], e["g95"], e["rotulo"], m["municipio"], m["provincia"], m["archivo"]))
    todas.sort(key=lambda x: x[0])
    filas_top = "".join(
        f'<tr><td><a href="municipio/{t[5]}"><b>{esc(t[3])}</b> ({esc(t[4])})</a><br>{esc(t[2])}</td>'
        f'<td class="p">{euros(t[0])}</td><td class="p">{euros(t[1])}</td></tr>'
        for t in todas[:10]
    )

    cuerpo = f"""<h1>Encuentra la gasolinera más barata de tu municipio</h1>
<p>Precios actualizados: {esc(fecha)}. {len(munis)} municipios.</p>
<input id="q" type="search" placeholder="Escribe un municipio o provincia" aria-label="Buscar">
<ul id="r"></ul>

<h2>Gasolineras más baratas hoy en España (Top 10 Diésel)</h2>
<div class="tabla"><table>
<thead><tr><th>Municipio / Estación</th><th>Gasóleo A</th><th>Gasolina 95</th></tr></thead>
<tbody>{filas_top}</tbody>
</table></div>

<h2>Precios por capital de provincia</h2>
<ul>{enlaces_cap}</ul>

<script>
const D={datos};
const n=t=>t.normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").toLowerCase();
const I=D.map(d=>n(d[0]+" "+d[1]));
q.oninput=()=>{{const p=n(q.value.trim()).split(/\\s+/);r.textContent="";
if(q.value.trim().length<2)return;
D.filter((d,i)=>p.every(x=>I[i].includes(x))).slice(0,60).forEach(d=>{{
const li=document.createElement("li"),a=document.createElement("a");
a.href="municipio/"+d[2];a.textContent=d[0]+" ("+d[1]+")";li.append(a);r.append(li)}});
if(!r.children.length)r.textContent="No hay resultados. Prueba con otro nombre."}};
</script>"""
    return pagina("Gasolineras más baratas hoy en España por municipio",
                  "Compara el precio de la gasolina y el gasóleo en tu municipio. Datos oficiales diarios.",
                  f"{BASE}/", "estilo.css", "index.html", cuerpo)


def main():
    datos = descargar()
    fecha = datos.get("Fecha") or datetime.now().strftime("%d/%m/%Y %H:%M:%S")
    grupos = defaultdict(list)
    for x in datos["ListaEESSPrecio"]:
        if x.get("Tipo Venta") == "R":  # venta restringida a socios
            continue
        grupos[(nombre(x["Provincia"]), nombre(x["Municipio"]))].append({
            "rotulo": x.get("Rótulo", ""), "direccion": x.get("Dirección", ""),
            "localidad": x.get("Localidad", ""), "horario": x.get("Horario", ""),
            "g95": precio(x.get("Precio Gasolina 95 E5")),
            "goa": precio(x.get("Precio Gasoleo A"))})

    munis, usados, provincias = [], set(), defaultdict(list)
    for (prov, mun), est in sorted(grupos.items(), key=lambda g: (slug(g[0][0]), slug(g[0][1]))):
        base = f"{slug(mun)}-{slug(prov)}"
        s, i = base, 2
        while s in usados:
            s, i = f"{base}-{i}", i + 1
        usados.add(s)
        m = {"municipio": mun, "provincia": prov, "est": est, "archivo": s + ".html"}
        munis.append(m)
        provincias[prov].append(m)

    os.makedirs("docs/municipio", exist_ok=True)
    validos = {m["archivo"] for m in munis}
    for viejo in os.listdir("docs/municipio"):
        if viejo not in validos:
            os.remove(os.path.join("docs/municipio", viejo))

    for lista in provincias.values():
        total = len(lista)
        for i, m in enumerate(lista):
            vecinos = [lista[(i + k) % total] for k in range(1, min(25, total))]
            escribir("docs/municipio/" + m["archivo"], pagina_municipio(m, vecinos, fecha))

    escribir("docs/estilo.css", CSS)
    escribir("docs/index.html", pagina_indice(munis, fecha))
    hoy = datetime.now().strftime("%Y-%m-%d")
    urls = [f"{BASE}/"] + [f"{BASE}/municipio/{m['archivo']}" for m in munis]
    escribir("docs/sitemap.xml",
             '<?xml version="1.0" encoding="UTF-8"?>\n'
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
             + "".join(f"<url><loc>{esc(u)}</loc><lastmod>{hoy}</lastmod></url>\n" for u in urls)
             + "</urlset>\n")
    escribir("docs/robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
    escribir("docs/.nojekyll", "")
    print(f"Generadas {len(munis)} páginas de municipio.")

if __name__ == "__main__":
    main()
