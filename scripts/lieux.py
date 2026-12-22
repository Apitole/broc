"""Lieux permanents où chiner (Emmaüs, ressourceries, dépôts-vente, boutiques solidaires).

Sources : OpenStreetMap via l'API Overpass (© contributeurs OpenStreetMap, ODbL)
et « Que faire de mes objets & déchets » de l'ADEME (data.gouv.fr, Licence Ouverte 2.0).
Complété par les sites des enseignes (Au Vide Grenier, Troc.com), le Réseau National des Ressourceries,
l'Annuaire des entreprises (État) et data/manuels.json. Chaque source est gardée dans data/ en cas de panne.
Génère public/lieux.json. Lancé chaque semaine par .github/workflows/lieux.yml.
"""
import json, os, re, sys, time, datetime, pathlib, requests

SERVEURS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
REQUETE = r"""
[out:json][timeout:600];
area["ISO3166-1"="FR"][admin_level=2]->.fr;
(
  nwr["shop"~"^(second_hand|charity)$"](area.fr);
  nwr["name"~"emma[uü]s|ressourcerie|recyclerie|r[ée]emploi",i](area.fr);
  nwr["name"~"troc\\.?com|troc de l|trocante|stand.?buy.?me|happy troc|la trocante|troc'?occas|troc ?house|dépôt.?vente|depot.?vente",i](area.fr);
  nwr["brand"~"troc|stand.?buy.?me|trocante",i](area.fr);
);
out center tags;
"""
REQUETE_BROC = r"""
[out:json][timeout:600];
area["ISO3166-1"="FR"][admin_level=2]->.fr;
(
  nwr["shop"="antiques"](area.fr);
  nwr["shop"]["name"~"brocante|brocanteur|antiquit|antiquaire|vide.?grenier|puces|timicmac|occaz.?store",i](area.fr);
  nwr["amenity"="marketplace"]["name"~"puces|brocante|antiquaire",i](area.fr);
);
out center tags;
"""
EXCLURE = re.compile(r"confidentiel|immo\b|racing|[ée]lectrom[ée]nager|\bcash\b|easy ?cash|cash converters|cash express|happy cash|librairie|bouquin|d[ée]j[aà] lus|lire\b|fripe|v[eê]tement|kilo|pu[eé]riculture|b[eé]b[eé]|jeux vid[eé]o|t[eé]l[eé]phon|smartphone|informatique|v[eé]lo|auto|moto|pneu|livre|disque|vinyle", re.I)

PERMANENT = re.compile(r"vide.?greniers? permanent|^au vide.?grenier\b|timicmac|occaz.?store|brocante st[ée]phanoise|o.chineur\b|eccokaz|^comme au vide.?grenier", re.I)
BROCANTE = re.compile(r"brocant|antiqu|\bpuces\b|\bchineu[rs]", re.I)

PAS_UN_LIEU = re.compile(r"^(rue|impasse|mail|place|all[ée]e|chemin|avenue|boulevard|square|route|parking|arr[êe]t|navette)\b|^ancien|\bex[- ]emma|ferm[ée] d[ée]finit|disciples|emma[uü]s connect|(restos?|restaurants?) du c(oe|œ)ur|[ée]picerie|ca\$h", re.I)

def type_de(nom, t):
    n = nom.lower()
    if PERMANENT.search(n): return "permanent"
    if re.search(r"troc|stand.?buy.?me", n): return "depot-vente"
    if re.search(r"emma[uü]s", n): return "emmaus"
    if re.search(r"ressourcerie|recyclerie|r[ée]emploi", n): return "ressourcerie"
    if t.get("shop") == "charity" or re.search(r"croix.rouge|secours|vestiboutique|solidaire|caritati", n): return "solidaire"
    if re.search(r"d[ée]p[oô]t.?vente", n): return "depot-vente"
    if t.get("shop") == "antiques" or BROCANTE.search(n): return "brocante"
    if re.search(r"d[ée]p[oô]t|troc|occas|vide.?grenier", n): return "depot-vente"
    return "depot-vente" if t.get("shop") == "second_hand" else None

def adresse(t):
    rue = " ".join(x for x in [t.get("addr:housenumber"), t.get("addr:street")] if x)
    ville = " ".join(x for x in [t.get("addr:postcode"), t.get("addr:city")] if x)
    return ", ".join(x for x in [rue, ville] if x)

ADEME_CSV = "https://www.data.gouv.fr/api/1/datasets/r/0e864a1c-b147-4549-a2dd-0b918e70c53c"
OBJETS = re.compile(r"decoration|meuble|vaisselle|luminaire|bibelot|objet|jouet|livre|disque|tableau", re.I)

def ademe(deja):
    """Lieux où l'on peut ACHETER d'occasion des objets (déco, meubles, vaisselle…), hors doublons OSM (< 150 m)."""
    import csv, io, math
    csv.field_size_limit(10**9)
    grille = {}
    for l in deja: grille.setdefault((round(l["lat"], 2), round(l["lon"], 2)), []).append(l)
    def proche(lat, lon):
        for dx in (-0.01, 0, 0.01):
            for dy in (-0.01, 0, 0.01):
                for l in grille.get((round(lat + dx, 2), round(lon + dy, 2)), []):
                    if abs(l["lat"] - lat) * 111 < 0.15 and abs(l["lon"] - lon) * 75 < 0.15: return True
        return False
    r = requests.get(ADEME_CSV, stream=True, timeout=600, headers={"User-Agent": "broc-carte/1.0"})
    r.raise_for_status()
    flux = io.TextIOWrapper(r.raw, encoding="utf-8", errors="replace")
    r.raw.decode_content = True
    ajout = []
    for row in csv.DictReader(flux):
        if not OBJETS.search(row.get("acheter") or ""): continue
        if row.get("type_dacteur") not in ("commerce", "ess", "artisan", "collectivite"): continue
        nom = (row.get("nom_commercial") or row.get("nom") or "").strip()
        if not nom or EXCLURE.search(nom): continue
        try: lat, lon = float(row["latitude"]), float(row["longitude"])
        except Exception: continue
        if not (41 < lat < 51.5 and -5.5 < lon < 10): continue
        n = nom.lower()
        typ = ("permanent" if PERMANENT.search(n) else
               "emmaus" if re.search(r"emma[uü]s", n) else
               "ressourcerie" if re.search(r"ressourcerie|recyclerie|r[ée]emploi|trocante|recup", n) else
               "brocante" if BROCANTE.search(n) and not re.search(r"d[ée]p[oô]t.?vente", n) else
               "solidaire" if row.get("type_dacteur") == "ess" or re.search(r"croix.rouge|secours|solidaire", n) else
               "depot-vente")
        if proche(lat, lon): continue
        l = {"name": nom[:80], "type": typ, "lat": round(lat, 5), "lon": round(lon, 5), "city": row.get("ville", "").title(),
             "address": ", ".join(x for x in [row.get("adresse", ""), " ".join(x for x in [row.get("code_postal", ""), row.get("ville", "").title()] if x)] if x),
             "hours": row.get("horaires_osm") or "", "website": row.get("site_web") or "", "phone": row.get("telephone") or ""}
        ajout.append(l)
        grille.setdefault((round(l["lat"], 2), round(l["lon"], 2)), []).append(l)
    return ajout


# ── Sources ajoutées : enseignes, réseau des ressourceries, annuaire des entreprises ──
RACINE = pathlib.Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143 Safari/537.36"}

def lieu(name, typ, lat, lon, city="", address="", hours="", website="", phone="", **k):
    return {"name": name.strip()[:80], "type": typ, "lat": round(float(lat), 5), "lon": round(float(lon), 5), "city": city or "",
            "address": address or "", "hours": hours or "", "website": website or "", "phone": phone or "", **k}

def avec_cache(nom, fonction):
    """Garde la dernière bonne version : un site en panne ne fait pas disparaître ses lieux de la carte."""
    f = RACINE / "data" / f"{nom}.json"
    ancien = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    if os.environ.get("SANS_RELEVE"): return ancien  # refait la carte à partir de data/, sans interroger les sites
    try:
        neuf = fonction()
        if neuf and len(neuf) >= 0.6 * len(ancien):
            f.write_text(json.dumps(neuf, ensure_ascii=False, indent=0), encoding="utf-8")
            print(nom, ":", len(neuf)); return neuf
        print(nom, ": seulement", len(neuf), "lieux, on garde l'ancienne version", file=sys.stderr)
    except Exception as e:
        print(nom, ": erreur, on garde l'ancienne version :", e, file=sys.stderr)
    return ancien

def au_vide_grenier():
    plan = requests.get("https://auvidegrenier.fr/sitemap/shops.xml", headers=UA, timeout=30).text
    out = []
    for u in re.findall(r"<loc>(https://auvidegrenier.fr/magasins/[^<]+)", plan):
        page = requests.get(u, headers=UA, timeout=30).text
        m = re.search(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S)
        if not m: continue
        d = json.loads(m.group(1)); a, g = d.get("address", {}), d.get("geo") or {}
        j = {"Monday": "Mo", "Tuesday": "Tu", "Wednesday": "We", "Thursday": "Th", "Friday": "Fr", "Saturday": "Sa", "Sunday": "Su"}
        h = "; ".join(f"{j[o['dayOfWeek'].split('/')[-1]]} {o['opens']}-{o['closes']}" for o in d.get("openingHoursSpecification", [])
                      if isinstance(o.get("dayOfWeek"), str) and o.get("opens"))
        adr = f"{a.get('streetAddress', '')}, {a.get('postalCode', '')} {a.get('addressLocality', '')}".strip(", ")
        lat, lon = (g.get("latitude"), g.get("longitude")) if g.get("latitude") else geocode(adr)
        if lat: out.append(lieu(d["name"], "permanent", lat, lon, a.get("addressLocality"), adr, h, u, d.get("telephone")))
        time.sleep(.3)
    return out

def troc_com():
    import html
    t = requests.get("https://www.troc.com/fr/magasins", headers=UA, timeout=40).text
    out = []
    for c in re.split(r"(?=js-card-liste-magasin)", t)[1:]:
        m = re.search(r"data-lat='([\d.]+)' data-lng='(-?[\d.]+)' data-pid='58'", c)
        n = re.search(r'name-magasin.*?<a href="([^"]+)"[^>]*>(.*?)</a>', c, re.S)
        if not m or not n: continue
        txt = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", " ", c)))
        a = re.search(r"Tous les produits (.*?\d{5} [^\d]*?) (?:ouvert|ferm|Contacter)", txt, re.I)
        adr = a.group(1).strip() if a else ""
        v = re.search(r"\d{5} (.+)$", adr)
        out.append(lieu("Troc.com " + html.unescape(n.group(2)).strip(), "depot-vente", m.group(1), m.group(2), v.group(1).title() if v else "", adr, "", n.group(1)))
    return out

def ressourceries():
    d = requests.get("https://ressourceries.gogocarto.fr/api/elements.json", headers=UA, timeout=60).json()["data"]
    out = []
    for e in d:
        g, a = e.get("geo") or {}, e.get("address") or {}
        lat, lon = g.get("latitude"), g.get("longitude")
        if not lat or e.get("status", 1) < 1 or not (41 < lat < 51.5 and -5.5 < lon < 10): continue
        rue = " ".join(x for x in [a.get("streetNumber"), a.get("streetAddress")] if x)
        ville = " ".join(x for x in [a.get("postalCode"), a.get("addressLocality")] if x)
        out.append(lieu(e["name"], "ressourcerie", lat, lon, a.get("addressLocality"), ", ".join(x for x in [rue, ville] if x)))
    return out

MOTS = ["depot vente", "troc", "trocante", "vide grenier", "brocante", "brocanteur", "antiquites", "antiquaire", "occasion", "occaz",
        "ressourcerie", "recyclerie", "puces", "grenier", "chineur", "trouvailles", "caverne des particuliers", "emmaus"]
NOM_OK = re.compile(r"brocant|antiqu|d[ée]p[oô]t.{0,4}vente|\btroc|vide.?grenier|\bgrenier|occas|occaz|ressourcerie|recyclerie|\bpuces\b|chineu|trouvaille|caverne des part|emma[uü]s", re.I)
HORS_SUJET = re.compile(r"machine|industri|mat[ée]riel|engin|agricol|btp|pi[eè]ces|photo|golf|nautis|bateau|piano|musi|ski\b|sport|mode\b|couture|chic\b|robe|mari[ée]e|dressing|enfant|kid|baby|bijou|\bor\b|montre|v[eê]tement|palette|conteneur|bureau|carrefour|rive droite|voiture|v[eé]hicule", re.I)

def entreprises(liste=MOTS, minutes=12):
    """Annuaire des entreprises (État, Licence Ouverte). Sociétés et associations seulement, jamais les entrepreneurs
    individuels : leur adresse est souvent leur domicile. Il faut une enseigne déclarée ou au moins un salarié."""
    out, vus, rates, fin = [], set(), 0, time.time() + minutes * 60
    for mot in liste:
        page = 1
        while True:
            d = None
            for essai in range(4):
                try:
                    r = requests.get("https://recherche-entreprises.api.gouv.fr/search", timeout=40, headers=UA, params={
                        "q": mot, "activite_principale": "47.79Z", "etat_administratif": "A", "per_page": 25, "page": page, "limite_matching_etablissements": 100})
                    if r.ok: d = r.json(); break
                except requests.RequestException: pass
                time.sleep(1 + 2 * essai)
            if d is None:
                rates += 1; page += 1
                if page > 30 or rates > 40: break
                if time.time() > fin: break
                continue
            for e in d["results"]:
                if str(e.get("nature_juridique") or "1000").startswith("1"): continue
                for s in {x["siret"]: x for x in [e["siege"]] + e.get("matching_etablissements", [])}.values():
                    if s["siret"] in vus or s.get("etat_administratif") != "A" or not (s.get("activite_principale") or "").startswith("47.79"): continue
                    if s.get("statut_diffusion_etablissement") != "O" or not s.get("latitude"): continue
                    ens = (s.get("liste_enseignes") or [None])[0] or s.get("nom_commercial")
                    if not ens and s.get("tranche_effectif_salarie") in (None, "NN", "00"): continue
                    nom = ens if ens and NOM_OK.search(ens) else (e.get("nom_raison_sociale") or ens or "")
                    if not NOM_OK.search(nom) or HORS_SUJET.search(nom) or EXCLURE.search(nom): continue
                    vus.add(s["siret"])
                    n = nom.lower()
                    typ = type_de(n, {}) or "depot-vente"
                    v = (s.get("libelle_commune") or "").title()
                    adr = re.sub(r"\s+\d{5}\s.*$", "", s.get("adresse") or "").title()
                    out.append(lieu(nom.title() if nom.isupper() else nom, typ, s["latitude"], s["longitude"], v, f"{adr}, {s.get('code_postal') or ''} {v}", verif=1))
            if page >= d["total_pages"] or time.time() > fin: break
            page += 1; time.sleep(.25)
    if rates: print("annuaire des entreprises :", rates, "pages manquées", file=sys.stderr)
    return out

def geocode(adr):
    r = requests.get("https://data.geopf.fr/geocodage/search", params={"q": adr, "limit": 1}, headers=UA, timeout=30).json()["features"]
    if not r or r[0]["properties"]["score"] < .5: print("adresse introuvable :", adr, file=sys.stderr); return None, None
    lon, lat = r[0]["geometry"]["coordinates"]; return lat, lon

def manuels():
    """Enseignes ajoutées à la main : data/manuels.json (nom, type, adresse). Les coordonnées sont calculées."""
    out = []
    for m in json.loads((RACINE / "data" / "manuels.json").read_text(encoding="utf-8")):
        lat, lon = geocode(m["address"])
        if lat: out.append(lieu(m["name"], m["type"], lat, lon, re.sub(r"^.*\d{5} ", "", m["address"]), m["address"], m.get("hours"), m.get("website"), m.get("phone")))
    return out

VIDES = {"le", "la", "les", "l", "de", "des", "du", "d", "au", "aux", "et", "a", "sarl", "sas", "eurl", "association", "magasin", "boutique"}
GENERIQUES = {"brocante", "antiquite", "antiquaire", "depot", "vente", "emmau", "communaute", "ressourcerie", "recyclerie", "troc", "com", "occasion", "puce",
              "marche", "galerie", "solidaire", "secour", "populaire", "francai", "croix", "rouge", "saint", "st", "sur", "en", "village", "atelier", "grenier", "vide", "art", "deco"}
def mots(nom):
    import unicodedata
    n = unicodedata.normalize("NFD", nom.lower().replace("œ", "oe")).encode("ascii", "ignore").decode()
    return {m.rstrip("s") for m in re.findall(r"[a-z0-9]+", n)} - VIDES

def fusion(sources):
    """Première source prioritaire. Doublon entre deux sources : même mot distinctif à moins de 400 m, ou mot
    générique (« Emmaüs », « brocante ») à moins de 150 m. Dans une même source : même nom à moins de 60 m."""
    garde, grille = [], {}
    for i, src in enumerate(sources):
        for l in src:
            if PAS_UN_LIEU.search(l["name"]): continue
            m, dbl = mots(l["name"]), None
            cx, cy = round(l["lat"] / .02), round(l["lon"] / .03)
            for g, ig in (x for dx in (-1, 0, 1) for dy in (-1, 0, 1) for x in grille.get((cx + dx, cy + dy), [])):
                d = (((g["lat"] - l["lat"]) * 111) ** 2 + ((g["lon"] - l["lon"]) * 77) ** 2) ** .5
                commun = m & mots(g["name"])
                if ig == i: ok = d < .06 and m == mots(g["name"])
                else: ok = (commun - GENERIQUES and d < .4) or (commun and d < .15) or (l.get("verif") and d < .04) or (commun and d < 1.5 and g["type"] == l["type"] == "permanent")
                if ok: dbl = g; break
            if dbl:
                for k in ("city", "address", "hours", "website", "phone"): dbl[k] = dbl[k] or l[k]
                if not l.get("verif"): dbl.pop("verif", None)
                continue
            l = dict(l); garde.append(l); grille.setdefault((cx, cy), []).append((l, i))
    return garde

def completer_villes(lieux):
    """Retrouve la commune et l'adresse des lieux qui n'en ont pas (géocodage inverse de l'IGN, par lots)."""
    import csv, io
    vides = [l for l in lieux if not l["city"]]
    for k in range(0, len(vides), 1000):
        lot = vides[k:k + 1000]
        f = "id,lat,lon\n" + "".join(f"{i},{l['lat']},{l['lon']}\n" for i, l in enumerate(lot))
        try:
            r = requests.post("https://data.geopf.fr/geocodage/reverse/csv", files={"data": ("p.csv", f, "text/csv")}, timeout=180)
            r.raise_for_status()
            for row in csv.DictReader(io.StringIO(r.content.decode("utf-8"))):
                l = lot[int(row["id"])]
                if row.get("result_city"):
                    l["city"] = row["result_city"]
                    if not l["address"]: l["address"] = "vers " + (row.get("result_label") or row["result_city"])
        except Exception as e: print("villes non complétées :", e, file=sys.stderr)

def osm(requete=REQUETE):
    data = None
    for url in SERVEURS * 3:
        for essai in range(1):
            try:
                r = requests.post(url, data={"data": requete}, timeout=900, headers={"User-Agent": "broc-carte/1.0 (carte des chines)"})
                if r.ok: data = r.json(); break
                print(url, r.status_code, file=sys.stderr)
            except Exception as e:
                print(url, e, file=sys.stderr)
            time.sleep(45)
        if data: break
    if not data: raise RuntimeError("Overpass injoignable")
    vus, lieux = set(), []
    for el in data.get("elements", []):
        t = el.get("tags", {})
        nom = (t.get("name") or t.get("brand") or "").strip()
        if not nom or "highway" in t or "route" in t or "public_transport" in t or "clothes" in t or EXCLURE.search(nom): continue
        typ = type_de(nom, t)
        if not typ: continue
        lat = el.get("lat") or el.get("center", {}).get("lat"); lon = el.get("lon") or el.get("center", {}).get("lon")
        if lat is None or lon is None: continue
        cle = (nom.lower(), round(lat, 3), round(lon, 3))
        if cle in vus: continue
        vus.add(cle)
        lieux.append({"name": nom, "type": typ, "lat": round(lat, 5), "lon": round(lon, 5),
                      "city": t.get("addr:city", ""), "address": adresse(t), "hours": t.get("opening_hours", ""),
                      "website": t.get("website") or t.get("contact:website") or "", "phone": t.get("phone") or t.get("contact:phone") or ""})
    return lieux

def main():
    avg = avec_cache("au-vide-grenier", au_vide_grenier)
    base = avec_cache("osm", osm)
    broc = avec_cache("osm-brocantes", lambda: osm(REQUETE_BROC))
    if not base: sys.exit("Aucune donnée OpenStreetMap")
    ad = avec_cache("ademe", lambda: ademe([]))
    anciens = []
    if avg:  # le site de l'enseigne fait foi : on retire ses magasins fermés ou mal placés
        hors = re.compile(r"^au vide.?grenier\b", re.I)
        ecart = lambda x, y: (((x["lat"] - y["lat"]) * 111) ** 2 + ((x["lon"] - y["lon"]) * 77) ** 2) ** .5
        for l in base + broc + ad:  # plus sur le site de l'enseigne : fermé ou devenu indépendant
            if hors.search(l["name"]) and "fouillouse" not in (l["name"] + l["city"]).lower() and min(ecart(l, a) for a in avg) > 5 \
               and all(ecart(l, a) > 2 for a in anciens): anciens.append({**l, "type": "permanent", "verif": 2})
        base, broc, ad = ([l for l in x if not hors.search(l["name"])] for x in (base, broc, ad))
    lieux = fusion([avg, avec_cache("manuels-geo", manuels), avec_cache("troc-com", troc_com), base, broc,
                    avec_cache("ressourceries", ressourceries), ad, anciens, avec_cache("entreprises", entreprises)])
    completer_villes(lieux)
    for l in lieux:
        if l["city"].isupper(): l["city"] = l["city"].title()
    lieux.sort(key=lambda x: (x["type"], x["name"]))
    out = {"generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "source": "© contributeurs OpenStreetMap (ODbL) · Que faire de mes objets & déchets - ADEME · Réseau National des Ressourceries · Annuaire des entreprises", "total": len(lieux),
           "par_type": {k: sum(1 for l in lieux if l["type"] == k) for k in ["permanent", "brocante", "depot-vente", "ressourcerie", "emmaus", "solidaire"]},
           "lieux": lieux}
    p = pathlib.Path(__file__).resolve().parent.parent / "public" / "lieux.json"
    p.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(lieux), "lieux", out["par_type"])

if __name__ == "__main__":
    main()
