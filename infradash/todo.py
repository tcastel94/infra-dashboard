"""File « À faire » unique de l'accueil : une entrée par cause, alimentée par le centre d'alertes (déjà dédoublonné),
les axes d'amélioration du barème, le plan de correction des vulnérabilités et les constats de l'architecte.

Règles (déterministes) :
* Entrées = alertes actives (critique / attention) ∪ axes du barème (hors prévisions « fc: », affichées dans
  « Tendances ») ∪ constats critique / attention de l'architecte non couverts. Les diagnostics « info » (mises à jour
  en attente, pic de tâches…) ne sont pas des tâches : l'accueil les montre dans la ligne de la machine.
* Rattachement alerte ↔ axe ↔ plan de correction : même identifiant, alias connus (ALIAS), préfixe (egress:dns:…),
  ou titre identique / contenu dans le détail de l'axe.
* Regroupement par cause (CAUSES) : les entrées dont la clé correspond à une même cause forment UN item, avec les
  titres, constats, étapes et sources cumulés. Exemple : domaines publics en erreur + hôtes NPM orphelins + liens
  morts de Homepage = « Nettoyer Nginx Proxy Manager et Homepage ».
* Titre = l'action (plan de correction, puis axe), pas le constat : une liste de choses à faire, pas d'alertes.
* Urgence : score = base + gain / poids(effort). base = 10 (critique), 2 (attention), ou 2 / 1 / 0 pour un axe seul
  de priorité haute / moyenne / basse. score > 3 : « maintenant » ; ≥ 2 : « cette semaine » ; sinon « quand tu veux ».
* Un bouton par ligne (`btn`), choisi par `_boutons` : « Lancer » si InfraDash sait exécuter la correction (élément `auto` de
  maint.py : la validation passe par agenda.approve, phrase secrète comprise ; ce module n'exécute rien), « Prévu … » si un créneau
  est déjà validé, « Valider » pour les appareils inconnus, « Agir » / « Vérifier » pour les actions du catalogue, sinon « Étapes ».
* Les lignes vagues « corrections de priorité basse » et « correctifs mineurs en retard » sont remplacées par les vraies actions
  (lots de maint.py) et, s'il en reste sans commande, par une ligne qui les nomme.
* `blocked` : pourquoi InfraDash ne peut pas lancer lui-même une correction (raison donnée par remedy.py).
* Statuts persistés dans data/todo.json, jamais de faux « corrigé » :
  - fait : l'item reste visible « à confirmer » tant que la cause est encore constatée ; si elle disparaît, il est
    confirmé (événement dans le journal) ; si elle est toujours là après 48 h, il revient avec la mention ;
  - plus tard : jusqu'au prochain 08:00 (au moins 2 h), ou N jours ;
  - ignoré : 30 jours, puis il revient.
"""
import hashlib
import json
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta

from . import tempo
from .config import DATA_DIR
from .state import STATE
from .util import TZ

TODO_FILE = os.path.join(DATA_DIR, "todo.json")
EFFORT_W = {"faible": 1, "moyen": 2, "eleve": 4}
BASE_LEVEL = {"crit": 10, "warn": 2}
BASE_PRIO = {"haute": 2, "moyenne": 1, "basse": 0}
NOW_MIN, WEEK_MIN = 3.0, 2.0
DONE_GRACE_S = 48 * 3600
IGNORE_S = 30 * 86400
LATER_HOUR = 8
URGENCIES = {"now": "maintenant", "week": "cette semaine", "later": "quand tu veux"}

# (id, titre, motif sur la clé de l'entrée, page du dashboard)
CAUSES = [
    ("npm-cleanup", "Nettoyer Nginx Proxy Manager et Homepage", r"^(ip-change:|clawhost-ip$|npm-|homepage-|diag:(internet:)?#proxy host)", "#network"),
    ("db-lan", "Bases de données publiées sur tout le LAN", r"^(db-exposed-lan$|vuln:expo:(redis|postgres|mariadb|mysql|mongo))", "#ports"),
    ("dns-bypass", "Machines qui contournent le DNS du réseau (AdGuard)", r"^egress:dns:", "#egress"),
    ("disks-hot", "Disques chauds", r"^(disk-temp:|cooling$)", "#storage"),
]
ALIAS = {"backup-offsite": "offsite", "parity-errors-recurrent": "parity-root-cause", "parity-errors-current": "parity-errors",
         "nas-cache-full": "nas-cache", "homepage-dead-links": "homepage-links", "ip-change:clawhost": "clawhost-ip",
         "host-down:nas": "host-nas", "host-down:clawhost": "host-clawhost", "host-down:homelab": "host-homelab",
         "nas-docker-img": "nas-dockerimg"}
PAGES = [(r"^maj:", "#planning"), (r"^(vuln:|vuln-|pin-versions|outdated)", "#vulns"), (r"^egress", "#egress"), (r"^backup", "#backups"), (r"^netscan", "#lan"),
         (r"^(parity|nas-cache|disk-|cooling|ups-)", "#storage"), (r"^(npm|homepage|ip-change|clawhost-ip|cert:)", "#network"),
         (r"^db-exposed", "#ports"), (r"^(claw-probe|host-down|dns-down)", "#machines"), (r"^architect:", "#architect")]
DOMAIN_BY_SOURCE = {"vulnérabilités": "Sécurité", "flux sortants": "Confidentialité", "sauvegardes": "Résilience", "supervision": "Santé",
                    "réseau local": "Sécurité", "prévision": "Santé", "diagnostic": "Santé", "architecte": "Sécurité", "plan de correction": "Sécurité"}
# constats de l'architecte (pas d'identifiant stable) -> entrée existante ou nouvelle clé
ARCH_MAP = [(r"base.*joignable", "db-exposed-lan"), (r"tag flottant", "pin-versions"), (r"jamais valid|non identifi|services à risque", "netscan:unknown"),
            (r"^Conflit de port", "architect:port-conflict"), (r"objets connectés partagent", "architect:iot"),
            (r"conteneur\(s\) instable", "architect:instables")]
REMPLACEES = ("vuln-basse", "outdated")   # lignes vagues remplacées par leurs vraies actions
STATUS_LABEL = {"done": "fait · à confirmer à la prochaine relecture", "later": "plus tard", "ignore": "ignoré pendant 30 jours"}

_mem = {"statuses": None}


def _norm(s, n=80):
    s = unicodedata.normalize("NFD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\d+", "#", s)
    return re.sub(r"\s+", " ", s).strip()[:n]


def _cut(s, n):
    s = str(s or "").strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def _load():
    if _mem["statuses"] is None:
        try:
            with open(TODO_FILE) as f:
                _mem["statuses"] = json.load(f).get("items") or {}
        except (OSError, ValueError):
            _mem["statuses"] = {}
    return _mem["statuses"]


def _save():
    tmp = TODO_FILE + ".tmp"
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        with open(tmp, "w") as f:
            json.dump({"items": _mem["statuses"] or {}, "t": time.time()}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, TODO_FILE)
    except OSError:
        pass


def _next_morning(now):
    d = datetime.fromtimestamp(now, TZ).replace(hour=LATER_HOUR, minute=0, second=0, microsecond=0)
    while d.timestamp() < now + 2 * 3600:
        d += timedelta(days=1)
    return d.timestamp()


# =====================================================================================================
# Rattachements
# =====================================================================================================
def _axis_for(key, title, axes_by_id, axes):
    for k in (key, ALIAS.get(key)):
        if k and k in axes_by_id:
            return axes_by_id[k]
    m = re.match(r"^diag:[a-z]+:(.*)$", key)
    if m and "diag:" + m.group(1) in axes_by_id:
        return axes_by_id["diag:" + m.group(1)]
    nt = _norm(title)
    for a in axes:
        aid = a.get("id") or ""
        if aid.startswith(key + ":") or aid.startswith(key + " "):
            return a
    for a in axes:
        if nt and (_norm(a.get("title")) == nt or nt in _norm(a.get("detail"), 400)):
            return a
    return None


def _page_for(key, cause):
    if cause:
        return cause[3]
    for rx, page in PAGES:
        if re.match(rx, key):
            return page
    return "#insights"


def _cause_for(keys):
    for c in CAUSES:
        if any(re.match(c[2], k) for k in keys if k):
            return c
    return None


def _steps(entry):
    """Étapes dédoublonnées : action de l'alerte, remédiation et commandes du plan de correction, mode opératoire de l'axe."""
    out = []

    def add(text, cmd=""):
        """Une étape dont le texte contient (ou est contenu dans) une étape déjà présente est un doublon : l'action
        d'une alerte de vulnérabilité reprend par exemple la remédiation du plan, précédée du titre."""
        text, cmd = _cut(text, 400), str(cmd or "").strip()
        if not text and not cmd:
            return
        nt = _norm(text, 400)
        for s in out:
            ns = _norm(s["text"], 400)
            if cmd and s["cmd"] == cmd:
                return
            if not cmd and nt and ns and (nt[:100] in ns or ns[:100] in nt):   # même début de phrase : même étape
                return
        out.append({"text": text, "cmd": cmd})

    for c in entry.get("cmds") or []:
        add("Commande du plan de correction", c)
    v = entry.get("vuln")
    if v:
        if v.get("remediation"):
            add(v["remediation"])
        for c in v.get("commands") or []:
            if isinstance(c, str) and c.strip():
                add("Commande vérifiée par le plan de correction" + (f" (sur {v.get('host')})" if v.get("host") else ""), c)
    a = entry.get("axis")
    if a and a.get("action"):
        add(a["action"])
    mo = entry.get("modop")
    if mo:
        for st in mo.get("steps") or []:
            if isinstance(st, (list, tuple)) and st:
                add(st[0], st[1] if len(st) > 1 else "")
        if mo.get("verify"):
            add("Vérifier : " + mo["verify"])
    if entry.get("action"):
        add(entry["action"])
    return out[:8]


def _facts(entry):
    out = []
    det = entry.get("detail") or ""
    parts = [p.strip() for p in re.split(r" ; |\n", det) if p.strip()] if det else []
    if len(parts) > 1:   # un détail en un seul bloc est déjà affiché comme « pourquoi » : pas de constat en double
        out.extend(parts[:6])
    v = entry.get("vuln")
    if v and v.get("exposure_detail") and "exposition" not in det.lower():
        out.append(f"Exposition : {v['exposure_detail']}")
    for f in entry.get("arch") or []:
        if f.get("evidence"):
            out.append(_cut(f["evidence"], 250))
    return [_cut(x, 300) for x in out][:8]


# =====================================================================================================
# Construction
# =====================================================================================================
def _entries():
    """Une entrée par problème, avant regroupement par cause."""
    al = STATE.get("derived", "alerts") or {}
    sc = STATE.get("derived", "scores") or {}
    vu = STATE.get("slow", "vulns") or {}
    ac = STATE.get("derived", "actions") or {}
    ar = STATE.get("derived", "architect") or {}
    axes = [a for a in (sc.get("axes") or []) if isinstance(a, dict)]
    axes_by_id = {a.get("id"): a for a in axes}
    vulns_by_id = {a.get("id"): a for a in (vu.get("actions") or []) if isinstance(a, dict)}
    vuln_rank = {a.get("id"): i + 1 for i, a in enumerate(vu.get("actions") or [])}
    axis_rank = {a.get("id"): i + 1 for i, a in enumerate(axes)}
    modops = ac.get("modops") or {}
    safe_all = ac.get("actions") or {}

    def safe_for(ids):
        return [{"id": k, "title": x.get("title"), "kind": x.get("kind"), "confirm": x.get("confirm") or "", "about": x.get("about") or ""}
                for k, x in safe_all.items() if x.get("available") and any(i in (x.get("for") or []) for i in ids if i)]

    entries, linked_axes = {}, set()
    for a in al.get("active") or []:
        if a.get("level") not in ("crit", "warn"):
            continue
        key = a.get("key") or ""
        axis = _axis_for(key, a.get("title"), axes_by_id, axes)
        vuln = vulns_by_id.get(key[5:]) if key.startswith("vuln:") else (vulns_by_id.get(axis["id"][5:]) if axis and str(axis.get("id", "")).startswith("vuln:") else None)
        if axis:
            linked_axes.add(axis.get("id"))
        ids = [key, ALIAS.get(key), axis.get("id") if axis else None]
        entries[key] = {"key": key, "level": a["level"], "obs": a.get("title") or "", "detail": a.get("detail") or "", "action": a.get("action") or "",
                        "host": a.get("host") or "", "sources": list(a.get("sources") or [a.get("source") or "alerte"]), "axis": axis, "vuln": vuln,
                        "modop": modops.get(axis.get("id")) if axis else None, "safe": safe_for(ids), "first_seen": a.get("first_seen"),
                        "acked": bool(a.get("acked")), "ranks": {"axe": axis_rank.get(axis.get("id")) if axis else None,
                                                                  "plan": vuln_rank.get(vuln.get("id")) if vuln else None}}
    for a in axes:
        aid = a.get("id") or ""
        if aid in linked_axes or aid.startswith("fc:") or not aid:
            continue
        vuln = vulns_by_id.get(aid[5:]) if aid.startswith("vuln:") else None
        entries[aid] = {"key": aid, "level": None, "prio": a.get("priority") or "basse", "obs": a.get("detail") or "", "detail": a.get("detail") or "",
                        "action": "", "host": vuln.get("host") if vuln else "", "sources": ["axe du barème"], "axis": a, "vuln": vuln,
                        "modop": modops.get(aid), "safe": safe_for([aid]), "first_seen": None, "acked": False,
                        "ranks": {"axe": axis_rank.get(aid), "plan": vuln_rank.get(vuln.get("id")) if vuln else None}}
    for f in ar.get("facts") or []:
        if not isinstance(f, dict) or f.get("level") not in ("crit", "warn"):
            continue
        target = None
        for rx, k in ARCH_MAP:
            if re.search(rx, f.get("title") or "", re.I):
                target = k
                break
        if target and target in entries:
            e = entries[target]
            e.setdefault("arch", []).append(f)
            if "architecte" not in e["sources"]:
                e["sources"].append("architecte")
            continue
        key = target or "architect:" + _norm(f.get("title"), 50)
        if key in entries:
            entries[key].setdefault("arch", []).append(f)
            continue
        entries[key] = {"key": key, "level": f["level"], "obs": f.get("title") or "", "detail": f.get("evidence") or "",
                        "action": f.get("fix") or f.get("hint") or f.get("remedy") or f.get("action") or "",
                        "host": f.get("host") or "", "sources": ["architecte"], "axis": None, "vuln": None, "modop": None, "safe": [],
                        "first_seen": None, "acked": False, "ranks": {}, "arch": [f]}
    return entries


def _titres(entries):
    """Constats dont le titre ne dit pas quoi faire : titre réécrit en action, à partir des valeurs du constat."""
    e = entries.get("egress:new")
    if e:
        flux = [f.strip() for f in e["detail"].split(";") if f.strip()]
        n = max(int((re.match(r"\d+", e["obs"]) or ["1"])[0]), 1)
        e["titre"] = ("Vérifier un nouveau flux sortant" if n == 1 else f"Vérifier {n} nouveaux flux sortants") + \
            (f" : {_cut(flux[0], 90)}" + (f", et {n - 1} autre{'s' if n > 2 else ''}" if n > 1 else "") if flux else "")
        e["obs"], e["detail"] = "", " ; ".join(flux)
    e = entries.get("architect:iot")
    if e:
        n = re.match(r"\d+", e["obs"])
        e["titre"] = f"Isoler les {n[0] + ' ' if n else ''}objets connectés sur un réseau séparé"
        e["urgence"] = "later"   # un chantier (réseau, Wi-Fi, Home Assistant), pas une tâche de la semaine
    e = entries.get("architect:instables")
    noms = re.findall(r"([A-Za-z0-9][\w.-]*)(?: \([^)]*\))?(?:, | et \d+ autre|$)", e["detail"]) if e else []
    if noms:
        a_part = {m[1] for k in entries for m in [re.match(r"^(?:container|ct):(?:[a-z]+:)?([\w.-]+?)(?::\w+)?$", k)] if m}
        reste = [n for n in noms if n not in a_part]   # un conteneur qui a déjà sa ligne n'est pas répété
        if reste or re.search(r" et \d+ autre", e["detail"]):
            e["titre"], e["obs"] = f"Stabiliser {_noms(reste or noms)}", "Redémarrages répétés ou contrôle de santé en échec"
        else:
            del entries["architect:instables"]
    e = entries.get("netscan:unknown")
    m = e and re.match(r"(\d+) appareil\(s\) apparu", e["obs"])
    if m:
        n = int(m[1])
        e["titre"], e["obs"] = f"Valider {n} appareil{'s' if n > 1 else ''} nouveau{'x' if n > 1 else ''} sur le réseau", ""


def _maint():
    """(éléments de maint.py, {action: élément}, créneaux actifs {élément: créneau}, éléments refusés)."""
    items = [i for i in (STATE.get("slow", "maint") or {}).get("items") or [] if isinstance(i, dict) and i.get("id")]
    ag = STATE.get("derived", "agenda") or {}
    actifs = {e.get("item_id"): e for e in ag.get("entries") or [] if e.get("status") in ("planifié", "en cours")}
    return items, {a: i for i in items for a in i.get("actions") or []}, actifs, set(ag.get("refused") or {})


VIDE = {"level": None, "prio": "basse", "detail": "", "action": "", "sources": ["plan de correction"], "axis": None, "vuln": None, "modop": None,
        "safe": [], "first_seen": None, "acked": False, "ranks": {}}


def _ligne_maint(it, acts):
    """Ligne « À faire » d'un élément de maint.py (action seule ou lot), avec les commandes des actions `acts` qu'il contient."""
    # clé tirée du contenu : un lot garde son numéro quand son contenu change, un « ignoré » ne doit pas cacher le lot suivant
    key = "maj:" + hashlib.sha1("|".join(sorted(it.get("actions") or [])).encode()).hexdigest()[:12]
    cmds = [c for a in acts if a["id"] in (it.get("actions") or []) for c in a.get("commands") or [] if isinstance(c, str)]
    return dict(VIDE, key=key, titre=it.get("title") or "", obs=" · ".join(it.get("titles") or []), host=it.get("host") or "", maint=it["id"], cmds=cmds)


def _noms(noms):
    return _cut(", ".join(noms[:4]), 90) + (f" et {len(noms) - 4} autre{'s' if len(noms) > 5 else ''}" if len(noms) > 4 else "")


def _eclater_retards(entries):
    """Remplace « Rattraper les correctifs mineurs en retard » : un composant déjà traité par une autre ligne n'est pas répété,
    un composant qui a une commande prend la ligne de son lot, le reste est nommé, machine par machine (donc mis en pause avec elle)."""
    vu = STATE.get("slow", "vulns") or {}
    retards = [r for r in vu.get("eol") or [] if isinstance(r, dict) and r.get("status") == "en retard"]
    if "outdated" not in entries or not retards:
        return
    items, par_action, _, _ = _maint()
    acts = [a for a in vu.get("actions") or [] if isinstance(a, dict) and a.get("id")]
    lots = {i["id"]: i for i in items}
    listees = {e["vuln"]["id"] for e in entries.values() if e.get("vuln")} | \
        {a for e in entries.values() if e.get("maint") in lots for a in lots[e["maint"]].get("actions") or []} | \
        {a for e in entries.values() for a in e.get("couvre") or []}
    par_comp = {}
    for a in acts:
        for cid in a.get("component_ids") or [a.get("component_id")]:
            par_comp.setdefault(cid, []).append(a["id"])
    reste = {}
    for r in retards:
        ids = par_comp.get(r.get("component_id")) or []
        if any(i in listees for i in ids):
            continue
        it = next((par_action[i] for i in ids if i in par_action), None)
        if it:
            ligne = _ligne_maint(it, acts)
            entries.setdefault(ligne["key"], ligne)
        else:
            reste.setdefault(r.get("host") or "infra", []).append(str(r.get("component") or "?"))
    del entries["outdated"]
    for host, noms in reste.items():
        noms = list(dict.fromkeys(noms))
        entries[f"outdated:{host}"] = dict(VIDE, key=f"outdated:{host}", host=host, titre=f"Mettre à jour à la main : {_noms(noms)}",
                                           obs="Encore maintenus, mais pas au dernier correctif. Aucune commande prête dans le plan de correction.",
                                           action="Versions installées et disponibles : Vulnérabilités, onglet Fins de vie.")


def _eclater_basse(entries):
    """Remplace la ligne « corrections de priorité basse » par les actions réelles. Sans propositions de maint.py (pas encore
    calculées, ou machine jamais lue), la ligne d'origine reste : elle est vague, mais rien ne disparaît."""
    e = entries.get("vuln-basse")
    items, par_action, _, _ = _maint()
    if not e or not items:
        return
    couvertes = {k[5:] for k in entries if k.startswith("vuln:")}
    basses = [a for a in (STATE.get("slow", "vulns") or {}).get("actions") or [] if isinstance(a, dict) and a.get("priority", "basse") == "basse"
              and not a.get("kev") and a.get("kind") not in ("nofix-distro", "exposition") and a.get("max_score") and a.get("id") not in couvertes]
    lignes, reste = {}, []
    for a in basses:
        it = par_action.get(a["id"])
        if it:
            lignes[it["id"]] = it
        else:
            reste.append(a)
    if not lignes:
        return
    del entries["vuln-basse"]
    for it in lignes.values():
        ligne = _ligne_maint(it, basses)
        entries[ligne["key"]] = ligne
    if reste:
        noms = list(dict.fromkeys(str(a.get("component") or a["id"]) for a in reste))
        entries["vuln-basse-main"] = dict(VIDE, key="vuln-basse-main", couvre=[a["id"] for a in reste], titre=f"Traiter à la main : {_noms(noms)}",
                                          obs="Pas de commande prête : InfraDash ne peut pas les corriger lui-même.",
                                          host=reste[0].get("host") if len({a.get("host") for a in reste}) == 1 else "",
                                          action=" ; ".join(_cut(a.get("title"), 90) for a in reste[:5]))


def _fusion_majeures(entries):
    """Deux conteneurs d'un même projet compose qui feraient le même saut de version majeure (serveur et module d'IA d'Immich) :
    une seule décision, donc une seule ligne."""
    _, par_action, _, _ = _maint()
    vus = {}
    for a in (STATE.get("slow", "vulns") or {}).get("actions") or []:
        if not isinstance(a, dict) or not a.get("major") or a.get("id") not in par_action:
            continue
        it = par_action[a["id"]]
        key = next((k for k, e in entries.items() if e.get("maint") == it["id"]), None)
        projet = next((m[1] for c in a.get("commands") or [] for m in [re.match(r"cd (\S+)", str(c))] if m), None)
        if not key or not projet:
            continue
        saut = (projet, tuple(sorted({(m["from"], m["to"]) for m in a["major"]})))
        if saut in vus and vus[saut] != key:
            garde, e = entries[vus[saut]], entries.pop(key)
            noms = garde.setdefault("concerne", [])
            noms += [m["component"] for m in a["major"] if m["component"] not in noms]
            garde["obs"] = "Concerne " + ", ".join(noms)
            garde["cmds"] = list(dict.fromkeys((garde.get("cmds") or []) + (e.get("cmds") or [])))
        else:
            vus[saut] = key
            entries[key]["concerne"] = [m["component"] for m in a["major"]]


def _boutons(members):
    """(bouton de la ligne, corrections exécutables à montrer dans le panneau, raison si InfraDash ne peut pas lancer)."""
    _, par_action, actifs, refuses = _maint()
    ids = {i["id"]: i for i in par_action.values()}
    runs, blocked = {}, ""
    for m in members:
        cible = m.get("maint")
        if not cible:
            r = re.match(r"^container:(.+):unhealthy$", m["key"])
            acts = [m["vuln"]["id"]] if m.get("vuln") else [f"restart:{h}:{r.group(1)}" for h in ("nas", "homelab")] if r else []
            cible = next((par_action[a]["id"] for a in acts if a in par_action), None)
        it = ids.get(cible)
        if it and not it.get("auto"):
            blocked = blocked or it.get("blocked") or ""
        if it and it.get("auto") and it["id"] not in refuses:
            en, s = actifs.get(it["id"]), (it.get("slots") or [None])[0]
            runs[it["id"]] = {"id": it["id"], "title": it.get("title"), "titles": it.get("titles") or [], "impact": it.get("impact"),
                              "duration_min": it.get("duration_min"), "slot": s.get("label") if s else None,
                              "entry": {"id": en.get("id"), "start": en.get("start"), "status": en.get("status")} if en else None}
    runs = list(runs.values())
    libres = [r for r in runs if not r["entry"]]
    if libres:
        return {"kind": "run", "label": "Lancer"}, runs, blocked
    if runs:
        en = min((r["entry"] for r in runs), key=lambda e: e["start"] or 0)
        quand = datetime.fromtimestamp(en["start"] or 0, TZ).strftime("%d/%m %H:%M")
        return {"kind": "scheduled", "label": "En cours" if en["status"] == "en cours" else f"Prévu {quand}"}, runs, blocked
    if any(m["key"] == "netscan:unknown" for m in members):
        return {"kind": "page", "label": "Valider", "page": "#lan"}, runs, blocked
    if any(m["key"] == "egress:new" for m in members):
        return {"kind": "page", "label": "Voir", "page": "#egress"}, runs, blocked
    safe = [s for m in members for s in m.get("safe") or []]
    if safe:
        return {"kind": "steps", "label": "Agir" if any(s.get("kind") == "change" for s in safe) else "Vérifier"}, runs, blocked
    return {"kind": "steps", "label": "Étapes"}, runs, blocked


def _item(keys, members, cause):
    lead = members[0]
    axes = {}
    for m in members:
        if m.get("axis"):
            axes[m["axis"].get("id")] = m["axis"]
    gain = round(sum(float(a.get("gain") or 0) for a in axes.values()), 1)
    efforts = [a.get("effort") for a in axes.values() if a.get("effort") in EFFORT_W] or ["faible"]
    effort = max(efforts, key=lambda e: EFFORT_W[e])
    base = max([BASE_LEVEL.get(m.get("level"), 0) for m in members] + [BASE_PRIO.get(m.get("prio"), 0) for m in members if not m.get("level")])
    score = base + gain / EFFORT_W[effort]
    urgency = "now" if score > NOW_MIN else "week" if score >= WEEK_MIN else "later"
    urgency = lead.get("urgence") or urgency
    level = "crit" if any(m.get("level") == "crit" for m in members) else "warn" if any(m.get("level") == "warn" for m in members) else "info"
    hosts = [m.get("host") for m in members if m.get("host")]
    host = max(set(hosts), key=hosts.count) if hosts else "infra"
    sources = []
    for m in members:
        for s in m.get("sources") or []:
            if s not in sources:
                sources.append(s)
    ranks = [m.get("ranks") or {} for m in members]
    btn, runs, blocked = _boutons(members)
    refs = sorted({f"axe n°{r['axe']}" for r in ranks if r.get("axe")}, key=lambda s: int(s.split("°")[1])) + \
        sorted({f"plan de correction n°{r['plan']}" for r in ranks if r.get("plan")}, key=lambda s: int(s.split("°")[1]))
    if refs and "axe du barème" in sources:
        sources.remove("axe du barème")
    domain = next((a.get("category") for a in axes.values() if a.get("category")), None) or \
        next((DOMAIN_BY_SOURCE[s] for s in sources if s in DOMAIN_BY_SOURCE), "Santé")
    if cause:
        title, meta = cause[1], " · ".join(_cut(m["obs"], 70) for m in members)
        why = ""   # les constats ci-dessous portent le détail de chaque membre ; un paragraphe cumulé ferait doublon
        facts = []
        for m in members:
            parts = _facts(m) or ([_cut(m["detail"], 300)] if m.get("detail") else [])
            facts.extend(parts)
        facts = facts[:10]
        steps, seen = [], set()
        for m in members:
            for s in _steps(m):
                k = _norm(s["text"], 60) + "|" + s["cmd"][:40]
                if k not in seen:
                    seen.add(k)
                    steps.append(s)
        steps = steps[:10]
    else:
        v, a = lead.get("vuln"), lead.get("axis")
        title = lead.get("titre") or (v or {}).get("title") or (a or {}).get("title") or lead["obs"]
        meta = lead["obs"] if _norm(lead["obs"]) != _norm(title) else ""
        facts, steps = _facts(lead), _steps(lead)
        why = _cut(lead.get("detail"), 600)
        if facts and all(p.strip() in facts for p in re.split(r" ; |\n", lead.get("detail") or "") if p.strip()):
            why = ""   # déjà entier dans les constats
    safe = []
    for m in members:
        for s in m.get("safe") or []:
            if s["id"] not in [x["id"] for x in safe]:
                safe.append(s)
    first = [m["first_seen"] for m in members if m.get("first_seen")]
    return {"key": "cause:" + cause[0] if cause else lead["key"], "cause": cause[0] if cause else None, "title": _cut(title, 160), "meta": _cut(meta, 220),
            "level": level, "urgency": urgency, "urgency_label": URGENCIES[urgency], "score": round(score, 2), "host": host, "domain": domain,
            "effort": effort, "gain": gain, "why": why, "facts": facts, "steps": steps, "safe": safe, "sources": sources + refs,
            "page": _page_for(lead["key"], cause), "first_seen": min(first) if first else None, "members": keys, "n_members": len(keys), "btn": btn, "runs": runs, "blocked": blocked,
            "acked": any(m.get("acked") for m in members)}


def _suspendu(it, off):
    """Item en pause : sa machine est éteinte, ou c'est un constat relevé à travers le NAS (domaines publics, Home Assistant).
    L'alerte sur la machine elle-même et l'array à déverrouiller restent toujours affichés."""
    if any(re.match(r"^(host-|nas-array-locked$)", k) for k in it["members"]):
        return False
    return it["host"] in off or ("nas" in off and any(tempo.VIA_NAS.match(k) for k in it["members"]))


def build(now=None):
    now = now or time.time()
    entries = _entries()
    _eclater_basse(entries)
    _eclater_retards(entries)
    _fusion_majeures(entries)
    _titres(entries)
    groups, singles = {}, []
    for key, e in entries.items():
        c = _cause_for([key, ALIAS.get(key), (e.get("axis") or {}).get("id")])
        if c:
            groups.setdefault(c[0], (c, []))[1].append(key)
        else:
            singles.append(key)
    items = [_item(keys, [entries[k] for k in keys], c) for c, keys in groups.values()]
    items += [_item([k], [entries[k]], None) for k in singles]

    statuses = _load()
    present = {it["key"] for it in items}
    changed = False
    for key in list(statuses):
        st = statuses[key]
        if key not in present:
            if st.get("status") == "done" and key not in REMPLACEES:   # ligne remplacée par ses vraies actions : rien n'est corrigé pour autant
                STATE.event("ok", st.get("host") or "infra", f"Corrigé : {st.get('title', key)}", "Confirmé : la cause n'est plus constatée.", "todo")
            del statuses[key]
            changed = True
        elif st.get("until") and now > st["until"]:
            if st.get("status") == "done":
                statuses[key] = {"status": "stale", "t": st.get("t"), "title": st.get("title"), "host": st.get("host")}
                STATE.event("warn", st.get("host") or "infra", f"Toujours constaté : {st.get('title', key)}",
                            f"Signalé fait le {datetime.fromtimestamp(st.get('t') or now, TZ).strftime('%d/%m %H:%M')}, la cause est encore là.", "todo")
            else:
                del statuses[key]
            changed = True
    if changed:
        _save()

    active, parked = [], []
    for it in items:
        st = statuses.get(it["key"]) or {}
        it["status"] = st.get("status") or ""
        it["status_t"] = st.get("t")
        it["until"] = st.get("until")
        if it["status"] in ("done", "later", "ignore"):
            lab = STATUS_LABEL[it["status"]]
            if it["status"] == "later" and st.get("until"):
                lab += " · revient " + datetime.fromtimestamp(st["until"], TZ).strftime("%d/%m à %H:%M")
            it["status_label"] = lab
            parked.append(it)
        else:
            it["status_label"] = ("signalé fait le " + datetime.fromtimestamp(st["t"], TZ).strftime("%d/%m") + ", toujours constaté") if it["status"] == "stale" and st.get("t") else ""
            active.append(it)
    # machine éteinte : ses conseils sont infaisables, et ceux qui en découlent peut-être faux → mis en pause, jamais « corrigés »
    off = {h for h in tempo.HOTES if tempo.indisponible(h, now)}
    suspended = [it for it in active if _suspendu(it, off)]
    active = [it for it in active if not _suspendu(it, off)]
    rank = {"now": 0, "week": 1, "later": 2}
    active.sort(key=lambda x: (rank[x["urgency"]], -x["score"], x["title"]))
    parked.sort(key=lambda x: -(x.get("status_t") or 0))
    counts = {"active": len(active), "now": sum(1 for x in active if x["urgency"] == "now"), "week": sum(1 for x in active if x["urgency"] == "week"),
              "later": sum(1 for x in active if x["urgency"] == "later"), "parked": len(parked),
              "suspended": len(suspended)}
    return {"t": now, "items": active, "parked": parked, "counts": counts, "suspended_hosts": sorted(off)}


def run():
    STATE.set("derived", "todo", build())


def set_status(key, status, days=None):
    """Fait / plus tard / ignoré / rouvrir (open) sur un item, depuis l'interface. Retourne la file recalculée."""
    now = time.time()
    statuses = _load()
    cur = STATE.get("derived", "todo") or build(now)
    it = next((x for x in (cur.get("items") or []) + (cur.get("parked") or []) if x.get("key") == key), None)
    if not it:
        return {"error": "item inconnu", **build(now)}
    if status in ("open", "", None):
        statuses.pop(key, None)
    elif status in ("done", "later", "ignore"):
        if status == "done":
            until = now + DONE_GRACE_S
        elif status == "ignore":
            until = now + IGNORE_S
        else:
            try:
                d = float(days) if days is not None else None
            except (TypeError, ValueError):
                d = None
            until = now + min(max(d, 0.1), 30) * 86400 if d else _next_morning(now)
        statuses[key] = {"status": status, "t": now, "until": until, "title": it.get("title"), "host": it.get("host")}
        STATE.event("info", it.get("host") or "infra", {"done": "Signalé fait", "later": "Remis à plus tard", "ignore": "Ignoré"}[status] + " : " + it.get("title", key),
                    "" if status != "done" else "À confirmer à la prochaine relecture des machines.", "todo")
    else:
        return {"error": "statut inconnu", **build(now)}
    _save()
    out = build(now)
    STATE.set("derived", "todo", out)
    return out
