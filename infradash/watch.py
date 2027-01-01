"""Veille : règles de détection déterministes qui complètent `model.build_insights` (couche 2 de l'opérateur de nuit).

@author : Jeff Pomponne

Principe : ce module ne fait QUE constater, avec des seuils fixes. Aucune IA ici. Chaque constat est un « fait qualifié »
(niveau, machine, titre, détail chiffré) que `model.build_insights` reprend tel quel ; il suit donc le circuit habituel :
centre d'alertes → file « À faire » → journal. L'IA (couche 3) ne lira que ces faits, jamais les mesures brutes.

Règles et seuils (tout est en constantes ci-dessous, à ajuster ici et nulle part ailleurs) :

| Règle | Condition | Niveau |
|---|---|---|
| SMART santé | `smartctl -H` répond FAILED | critique |
| SMART compteur critique | secteurs réalloués (5), non corrigibles (187, 198), en attente (197), erreurs média NVMe : hausse depuis le relevé précédent | critique (visible 7 j) |
| SMART en attente | secteurs en attente (197) ou non corrigibles hors ligne (198) > 0, même stables | attention |
| SMART CRC | erreurs CRC (199) en hausse depuis le relevé précédent (câble ou connecteur SATA) | attention (visible 7 j) |
| SMART usure NVMe | « Percentage Used » ≥ 90 % | attention |
| Hausse de température | disque ≥ 40 °C et +6 °C ou plus en 1 h | attention |
| Boucle de redémarrage | même conteneur : 3 arrêts/redémarrages ou plus en 30 min (hors épisode collectif) | critique (visible 1 h) |
| Home Assistant | boîtier muet : 2 sondes ratées de suite sur `/manifest.json` (1 par minute) | critique |

Lecture seule : `smartctl -n standby` ne réveille pas un disque en veille (il garde alors son dernier relevé) ; la sonde
Home Assistant est un simple GET sans jeton sur `/manifest.json`.

Jamais de faux « corrigé » : si le NAS est injoignable, le dernier relevé SMART est conservé avec sa date ; un compteur
qui a monté reste signalé 7 jours même si le disque repasse en veille.
"""
import json
import os
import re
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime

from .config import DATA_DIR, HA_URL, NIGHT_SNAPSHOT_AT, is_retired
from .state import STATE
from .util import TZ

# ------------------------------------------------------------------------------------------------ seuils
SMART_EVERY_S = 6 * 3600        # un relevé SMART toutes les 6 h
SMART_RETRY_S = 900             # NAS injoignable : nouvel essai 15 min plus tard
SMART_KEEP_RISE_S = 7 * 86400   # une hausse de compteur reste signalée 7 jours
SMART_WEAR_WARN = 90            # % d'usure NVMe
# attributs ATA suivis : identifiant → (libellé, gravité d'une HAUSSE)
SMART_ATA = {"5": ("secteurs réalloués", "crit"), "187": ("erreurs non corrigibles signalées", "crit"),
             "197": ("secteurs en attente", "crit"), "198": ("secteurs non corrigibles hors ligne", "crit"),
             "199": ("erreurs CRC (câble ou connecteur SATA)", "warn")}
SMART_PENDING = ("197", "198")  # > 0 = défaut en cours, signalé même sans hausse
SMART_NVME = {"Media and Data Integrity Errors": ("media", "erreurs d'intégrité NVMe", "crit")}

TEMP_RISE_C = 6                 # °C gagnés…
TEMP_RISE_WINDOW_S = 3600       # …en 1 h
TEMP_RISE_MIN_SPAN_S = 1500     # il faut au moins 25 min d'historique pour conclure
TEMP_RISE_FLOOR_C = 40          # en dessous, une hausse (réveil d'un disque froid) n'est pas un incident

LOOP_COUNT = 3                  # arrêts/redémarrages du même conteneur…
LOOP_WINDOW_S = 1800            # …en 30 min
LOOP_VISIBLE_S = 3600           # la boucle reste signalée 1 h après le dernier événement
MASS_COUNT = 5                  # 5 conteneurs touchés…
MASS_GAP_S = 300                # …à moins de 5 min d'écart = épisode collectif (reboot, auto-update), pas une boucle

HA_FAILS = 2                    # sondes ratées de suite avant d'alerter
HA_TIMEOUT_S = 5

SNAP_KEEP = 14                  # instantanés quotidiens conservés

SMART_FILE = os.path.join(DATA_DIR, "smart-hist.json")
SNAP_DIR = os.path.join(DATA_DIR, "night")

_DEV = re.compile(r"^(sd[a-z]{1,2}|nvme\d+n\d+)$")
_RESTART_RX = re.compile(r"(→ (exited|dead|restarting)|a redémarré)")
_RECREATED_RX = re.compile(r"^Conteneur recréé : (.+)$")
_lock = threading.Lock()
_S = {"smart": None, "smart_next": 0.0, "temps": deque(maxlen=120), "ha_fails": 0, "ha": {}, "snap_day": None, "smart_loaded": False}


def _hm(t):
    return datetime.fromtimestamp(t, TZ).strftime("%H:%M")


def _dm(t):
    return datetime.fromtimestamp(t, TZ).strftime("%d/%m %H:%M")


def _finding(level, host, title, detail, action="", tag=""):
    return {"level": level, "host": host, "title": title, "detail": detail, "action": action, "tag": tag}


def _atomic_write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


# ================================================================================================ SMART
def parse_smart(body):
    """Sortie de `smartctl -n standby -i -H -A` pour UN disque → dict, ou None si le disque dort (rien n'a été lu).

    Fonction pure (testée sur des sorties d'exemple dans tools/test-watch.py)."""
    if "STANDBY" in body or "SLEEP" in body:
        return None
    r = {"serial": "", "health": "", "attrs": {}, "wear": None}
    for l in body.splitlines():
        if l.startswith("Serial Number:"):
            r["serial"] = l.split(":", 1)[1].strip()
        elif "overall-health" in l or "SMART Health Status" in l:
            r["health"] = l.split(":", 1)[1].strip()
        p = l.split()
        # table ATA : ID NOM FLAG VALUE WORST THRESH TYPE UPDATED WHEN_FAILED RAW (la valeur brute est la 10e colonne)
        if len(p) >= 10 and p[0] in SMART_ATA and p[9].isdigit():
            r["attrs"][p[0]] = int(p[9])
        m = re.match(r"^(Media and Data Integrity Errors|Percentage Used):\s+([\d ,.]+)", l)
        if m:
            v = int(re.sub(r"\D", "", m.group(2)) or 0)
            if m.group(1) == "Percentage Used":
                r["wear"] = v
            else:
                r["attrs"][SMART_NVME[m.group(1)][0]] = v
    if not r["health"] and not r["attrs"] and r["wear"] is None:
        return None      # sortie illisible (disque absent, smartctl en erreur) : on ne conclut rien
    return r


def _attr_meta(key):
    if key in SMART_ATA:
        return SMART_ATA[key]
    for _name, (k, label, lvl) in SMART_NVME.items():
        if k == key:
            return label, lvl
    return key, "warn"


def smart_update(hist, readings, now):
    """Fusionne un relevé dans l'historique et note les hausses de compteurs. Fonction pure : renvoie le nouvel historique.

    hist = {"disks": {nom: {"serial", "health", "attrs", "wear", "t"}}, "rises": [{"t", "disk", "attr", "from", "to"}], "t"}
    readings = {nom: résultat de parse_smart, ou None si le disque dort}"""
    disks = dict((hist or {}).get("disks") or {})
    rises = [r for r in (hist or {}).get("rises") or [] if now - r["t"] < SMART_KEEP_RISE_S]
    for name, cur in readings.items():
        if cur is None:
            continue                                  # en veille : le dernier relevé reste valable
        old = disks.get(name)
        if old and old.get("serial") == cur["serial"]:
            for k, v in cur["attrs"].items():
                before = (old.get("attrs") or {}).get(k)
                if before is not None and v > before:
                    rises.append({"t": now, "disk": name, "attr": k, "from": before, "to": v})
        else:
            rises = [r for r in rises if r["disk"] != name]   # disque remplacé : on repart d'une base neuve
        disks[name] = dict(cur, t=now)
    for name in [n for n in disks if n not in readings]:       # disque retiré de l'array
        del disks[name]
    return {"disks": disks, "rises": rises, "t": now}


def smart_findings(hist, now):
    """Historique SMART → constats. Fonction pure."""
    out = []
    if not hist:
        return out
    for name, d in sorted((hist.get("disks") or {}).items()):
        when = f"Relevé du {_dm(d['t'])}."
        if d.get("health") and re.search(r"FAIL", d["health"], re.I):
            out.append(_finding("crit", "nas", f"SMART {name} : santé {d['health']}",
                                f"Le disque annonce lui-même sa panne. {when}",
                                "Remplacer ce disque sans attendre (Unraid : Main → arrêter l'array → changer le disque → reconstruire).", "stockage"))
            continue
        rises = [r for r in hist.get("rises") or [] if r["disk"] == name]
        if rises:
            lvl = "crit" if any(_attr_meta(r["attr"])[1] == "crit" for r in rises) else "warn"
            parts = "; ".join(f"{_attr_meta(r['attr'])[0]} : {r['from']} → {r['to']} (le {_dm(r['t'])})" for r in rises[-4:])
            crc_only = all(r["attr"] == "199" for r in rises)
            out.append(_finding(lvl, "nas", f"SMART {name} : compteur en hausse", f"{parts}. {when}",
                                "Changer le câble SATA ou de port, puis surveiller le compteur." if crc_only else
                                "Disque qui se dégrade : vérifier la sauvegarde de son contenu et prévoir son remplacement.", "stockage"))
            continue
        pend = [(k, (d.get("attrs") or {}).get(k, 0)) for k in SMART_PENDING if (d.get("attrs") or {}).get(k, 0) > 0]
        if pend:
            out.append(_finding("warn", "nas", f"SMART {name} : secteurs en attente",
                                "; ".join(f"{_attr_meta(k)[0]} : {v}" for k, v in pend) + f". {when}",
                                "Surveiller : si le compteur monte, remplacer le disque.", "stockage"))
        elif d.get("wear") is not None and d["wear"] >= SMART_WEAR_WARN:
            out.append(_finding("warn", "nas", f"SMART {name} : usure {d['wear']} %",
                                f"Le SSD a consommé {d['wear']} % de son endurance annoncée. {when}", "Prévoir son remplacement.", "stockage"))
    return out


def _smart_load():
    try:
        with open(SMART_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def smart_collect(now=None):
    """Relevé SMART sur le NAS (chaînes fixes, lecture seule). Renvoie True si le relevé a pu être fait."""
    from . import nas
    now = now or time.time()
    disks = [(n, d.get("device", "")) for n, d in ((STATE.get("slow", "nas") or {}).get("disks") or {}).items()
             if n != "flash" and re.match(r"^\w+$", n) and _DEV.match(d.get("device", "") or "")]
    if not disks:
        return False
    cmd = "; ".join(f"echo @@{n}; smartctl -n standby -i -H -A /dev/{d} 2>&1 | head -120" for n, d in disks)
    out = nas.SSHC.run(cmd, timeout=90)
    if out is None:
        return False
    readings = {}
    for blk in out.split("@@")[1:]:
        name, _, body = blk.partition("\n")
        readings[name.strip()] = parse_smart(body)
    with _lock:
        _S["smart"] = smart_update(_S["smart"] or _smart_load(), readings, now)
        print(f"{datetime.fromtimestamp(now, TZ).strftime('%F %T')} veille : relevé SMART, {sum(v is not None for v in readings.values())} disque(s) lu(s) "
              f"sur {len(readings)}, {len(_S['smart']['rises'])} compteur(s) en hausse", flush=True)
        try:
            _atomic_write(SMART_FILE, _S["smart"])
        except OSError:
            pass
    return True


# ================================================================================================ températures
def temp_rises(samples, now):
    """samples = [(t, {disque: °C})] → [(disque, avant, maintenant, minutes)] pour les hausses rapides. Fonction pure."""
    if not samples:
        return []
    cur_t, cur = samples[-1]
    out = []
    for disk, temp in sorted(cur.items()):
        if temp < TEMP_RISE_FLOOR_C:
            continue
        past = [(t, s[disk]) for t, s in samples if disk in s and now - TEMP_RISE_WINDOW_S <= t < cur_t]
        if not past or cur_t - past[0][0] < TEMP_RISE_MIN_SPAN_S:
            continue
        t_low, low = min(past, key=lambda x: x[1])
        if temp - low >= TEMP_RISE_C:
            out.append((disk, low, temp, round((cur_t - t_low) / 60)))
    return out


def _temps_sample(now):
    disks = (STATE.get("slow", "nas") or {}).get("disks") or {}
    cur = {n: int(d["temp"]) for n, d in disks.items() if str(d.get("temp", "")).isdigit()}
    if cur and (not _S["temps"] or now - _S["temps"][-1][0] >= 55):
        _S["temps"].append((now, cur))


def temp_findings(samples, now, parity=False):
    return [_finding("warn", "nas", f"{disk} : +{cur - low} °C en {mins} min",
                     f"{disk} est passé de {low} °C à {cur} °C en {mins} min."
                     + (" Un contrôle de parité est en cours (tous les disques tournent à plein régime)." if parity else ""),
                     "Vérifier la ventilation de la baie et ce qui sollicite ce disque.", "stockage")
            for disk, low, cur, mins in temp_rises(samples, now)]


# ================================================================================================ boucles de redémarrage
def _ev_name(title):
    return re.split(r" : | a redémarré", title)[0].strip()


def restart_loops(events, now):
    """Événements du journal → [(conteneur, nombre, premier, dernier)] pour les boucles récentes. Fonction pure.
    « Conteneur recréé : x » (mise à jour, nouveau déploiement) n'est pas un plantage et remet le compte de x à zéro : les arrêts
    d'avant concernaient l'ancien conteneur. Si le nouveau plante à son tour, il est compté normalement."""
    recreated = {}
    for e in events:
        m = _RECREATED_RX.match(e.get("title", "")) if e.get("kind") == "container" else None
        if m:
            k = (e.get("host"), m.group(1))
            recreated[k] = max(recreated.get(k, 0), e.get("t", 0))
    evs = sorted((e for e in events if e.get("kind") == "container" and _RESTART_RX.search(e.get("title", ""))
                  and e.get("t", 0) >= now - LOOP_VISIBLE_S - LOOP_WINDOW_S), key=lambda e: e["t"])
    # on écarte les épisodes collectifs (reboot du NAS, auto-update de 07:00) : beaucoup de conteneurs en quelques minutes
    groups, cur = [], []
    for e in evs:
        if cur and e["t"] - cur[-1]["t"] > MASS_GAP_S:
            groups.append(cur)
            cur = []
        cur.append(e)
    if cur:
        groups.append(cur)
    single = [e for g in groups if len({_ev_name(x["title"]) for x in g}) < MASS_COUNT for e in g
              if e["t"] > recreated.get((e.get("host"), _ev_name(e["title"])), 0)]
    by = {}
    for e in single:
        by.setdefault(_ev_name(e["title"]), []).append(e["t"])
    out = []
    for name, ts in sorted(by.items()):
        best = None
        for i in range(len(ts)):                      # plus grande rafale récente tenant dans la fenêtre ; à égalité, la dernière
            j = i
            while j + 1 < len(ts) and ts[j + 1] - ts[i] <= LOOP_WINDOW_S:
                j += 1
            if j - i + 1 >= LOOP_COUNT and now - ts[j] <= LOOP_VISIBLE_S and (best is None or j - i >= best[1] - best[0]):
                best = (i, j)
        if best and not is_retired(name):
            out.append((name, best[1] - best[0] + 1, ts[best[0]], ts[best[1]]))
    return out


def loop_findings(events, now):
    return [_finding("crit", "nas", f"{name} redémarre en boucle",
                     f"{n} arrêts ou redémarrages entre {_hm(t0)} et {_hm(t1)}.",
                     f"Lire ses logs avant de le relancer : docker logs --tail 100 {name}", "docker")
            for name, n, t0, t1 in restart_loops(events, now)]


# ================================================================================================ Home Assistant
def _ha_probe():
    try:
        req = urllib.request.Request(HA_URL + "/manifest.json", headers={"User-Agent": "infradash"})
        with urllib.request.urlopen(req, timeout=HA_TIMEOUT_S) as r:
            return r.status == 200, f"HTTP {r.status}"
    except Exception as e:  # noqa — toute erreur réseau compte comme une sonde ratée
        return False, type(e).__name__


def ha_findings(fails, last_error):
    """fails = sondes ratées de suite sur le boîtier Home Assistant. Fonction pure."""
    if fails >= HA_FAILS:
        return [_finding("crit", "lan", "Home Assistant ne répond plus",
                         f"{fails} sondes ratées de suite sur {HA_URL} ({last_error}).",
                         "Vérifier l'alimentation et le câble réseau du boîtier Home Assistant, puis le redémarrer "
                         "(Paramètres → Système → Redémarrer, ou en le débranchant).", "domotique")]
    return []


# ================================================================================================ instantané « depuis hier »
def snapshot(now=None):
    """Photo de ce qui doit être comparé d'un jour à l'autre : conteneurs (image, identifiant) et espace disque."""
    now = now or time.time()
    nslow = STATE.get("slow", "nas") or {}
    conts = {c["name"]: {"image": c.get("image", ""), "id": (c.get("id") or "")[:12], "state": c.get("state", "")}
             for c in STATE.get("live", "nas_containers") or []}
    space = {}
    data = [d for d in (nslow.get("disks") or {}).values() if d.get("type") == "Data" and str(d.get("fsSize", "")).isdigit()]
    if data:      # disks.ini compte en Kio
        space["array"] = {"used": sum(int(d["fsUsed"]) for d in data) * 1024, "size": sum(int(d["fsSize"]) for d in data) * 1024}
    for df in (STATE.get("slow", "nas_sched") or {}).get("df") or []:
        key = {"/mnt/cache": "cache", "/var/lib/docker": "docker"}.get(df.get("target"))
        if key:
            space[key] = {"used": df["used"], "size": df["size"]}
    return {"t": now, "containers": conts, "space": space}


def diff_snapshots(old, new):
    """Deux instantanés → ce qui a changé. Fonction pure. Un côté vide (NAS illisible) ne produit aucun faux changement."""
    res = {"from": (old or {}).get("t"), "to": (new or {}).get("t"), "added": [], "removed": [], "recreated": [], "image_changed": [], "space": []}
    oc, nc = (old or {}).get("containers") or {}, (new or {}).get("containers") or {}
    if oc and nc:
        res["added"] = sorted(n for n in nc if n not in oc)
        res["removed"] = sorted(n for n in oc if n not in nc)
        for n in sorted(set(oc) & set(nc)):
            if oc[n]["image"] != nc[n]["image"]:
                res["image_changed"].append({"name": n, "from": oc[n]["image"], "to": nc[n]["image"]})
            elif oc[n]["id"] and nc[n]["id"] and oc[n]["id"] != nc[n]["id"]:
                res["recreated"].append(n)            # même image déclarée, conteneur recréé : mise à jour de l'image
    osp, nsp = (old or {}).get("space") or {}, (new or {}).get("space") or {}
    for k in sorted(set(osp) & set(nsp)):
        if nsp[k]["size"] and osp[k]["size"]:
            res["space"].append({"name": k, "delta": nsp[k]["used"] - osp[k]["used"],
                                 "pct": round(100 * nsp[k]["used"] / nsp[k]["size"], 1),
                                 "pct_before": round(100 * osp[k]["used"] / osp[k]["size"], 1)})
    return res


def _snap_path(day):
    return os.path.join(SNAP_DIR, f"snap-{day}.json")


def load_snapshots():
    """Les deux derniers instantanés (hier, aujourd'hui), pour le rapport du matin."""
    try:
        files = sorted(f for f in os.listdir(SNAP_DIR) if re.match(r"^snap-\d{4}-\d{2}-\d{2}\.json$", f))
    except OSError:
        return None, None
    snaps = []
    for f in files[-2:]:
        try:
            with open(os.path.join(SNAP_DIR, f)) as fh:
                snaps.append(json.load(fh))
        except (OSError, ValueError):
            pass
    return (snaps[-2] if len(snaps) > 1 else None), (snaps[-1] if snaps else None)


def _maybe_snapshot(now):
    dt = datetime.fromtimestamp(now, TZ)
    day = dt.strftime("%Y-%m-%d")
    if _S["snap_day"] == day or dt.strftime("%H:%M") < NIGHT_SNAPSHOT_AT:
        return
    if os.path.exists(_snap_path(day)):               # déjà pris avant un redémarrage du serveur
        _S["snap_day"] = day
        return
    snap = snapshot(now)
    if not snap["containers"] or not {"array", "cache"} <= set(snap["space"]):
        return                                        # NAS pas encore lu en entier : on réessaie à la prochaine minute
    try:
        _atomic_write(_snap_path(day), snap)
        _S["snap_day"] = day
        for f in sorted(f for f in os.listdir(SNAP_DIR) if f.startswith("snap-"))[:-SNAP_KEEP]:
            os.remove(os.path.join(SNAP_DIR, f))
    except OSError:
        pass


# ================================================================================================ orchestration
def run():
    """Appelée chaque minute par server.py."""
    now = time.time()
    if not _S["smart_loaded"]:                        # premier passage : on reprend l'historique du disque
        _S["smart_loaded"] = True
        _S["smart"] = _smart_load()
        last = (_S["smart"] or {}).get("t") or 0
        _S["smart_next"] = max(now + 120, last + SMART_EVERY_S) if last else now + 120
    if now >= _S["smart_next"]:
        _S["smart_next"] = now + (SMART_EVERY_S if smart_collect(now) else SMART_RETRY_S)
    ok, err = _ha_probe()
    _S["ha_fails"] = 0 if ok else _S["ha_fails"] + 1
    _S["ha"] = {"ok": ok, "fails": _S["ha_fails"], "error": "" if ok else err, "url": HA_URL, "t": now}
    _temps_sample(now)
    parity = int(((STATE.get("live", "nas") or {}).get("array") or {}).get("mdResyncPos") or 0) > 0
    findings = (smart_findings(_S["smart"], now) + temp_findings(list(_S["temps"]), now, parity)
                + loop_findings(STATE.recent_events(3000), now)
                + ha_findings(_S["ha_fails"], err))
    _maybe_snapshot(now)
    STATE.set("slow", "watch", {"findings": findings, "ha": _S["ha"], "t": now,
                                "smart": {"t": (_S["smart"] or {}).get("t"), "disks": len((_S["smart"] or {}).get("disks") or {}),
                                          "rises": (_S["smart"] or {}).get("rises") or []}})
