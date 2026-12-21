"""Switch D-Link DGS-1100-16 : débits, table MAC et rôle des ports (SNMP v2c) — lecture seule.

Rôle : relever le switch toutes les 15 s, calculer le débit de chaque port, le rôle du port (routeur, répéteur, machine,
appareils, inconnu, silencieux, éteint) et le port de chaque appareil. Les fonctions de calcul sont PURES (ni réseau, ni
horloge, ni état global) ; le relevé SNMP (`snmp.py`), le suivi d'un relevé à l'autre (`Tracker`) et la publication
(`run`, `snapshot`) sont en bas du module. Rien n'est écrit dans VictoriaMetrics.

Lecture seule : hôte fixe `HOST` (entrée « switch » de KNOWN_IPS), port UDP 161, jamais un paramètre ; seules les requêtes
GetRequest et GetNextRequest existent dans `snmp.py`.

Réglage (hors dépôt, mode 600 conseillé) :
  ~/.config/infradash/switch.json   {"community": "…"}   communauté SNMP v2c en lecture seule
Sans fichier de réglage, le collecteur est « off ». La communauté n'apparaît que dans les datagrammes envoyés au switch :
ni dans l'état publié, ni dans le journal, ni dans un message d'erreur.

Intégration : loop("switch", 15, switch.run) ; état publié dans STATE slow.switch.
"""
import json
import os
import re
import threading
import time

from . import snmp, wifi
from .config import KNOWN_IPS
from .state import STATE

HOST = next(ip for ip, v in KNOWN_IPS.items() if v[0] == "switch")
PORT = 161
CFG_FILE = os.environ.get("INFRADASH_SWITCH_FILE", os.path.expanduser("~/.config/infradash/switch.json"))

FAST_S = 15                  # période du relevé rapide (état des ports, compteurs)
SLOW_EVERY = 4               # relevé lent (noms, table MAC) : un passage rapide sur 4
STALE_S = 45                 # relevé plus vieux : débits inconnus (None)
DOWN_S = 180                 # relevé plus vieux : « injoignable »
ERR_WINDOW_S = 3600          # fenêtre de comptage des erreurs de réception
ERR_JOURNAL_MIN = 10         # nouvelles erreurs sur la fenêtre à partir desquelles un évènement est écrit
RATE_CEIL = 1.05             # plafond de débit = vitesse du port × 1,05
WALK_MAX_ROWS = 2048         # plafond de lignes par parcours de table
WALK_MAX_S = 5.0             # plafond de durée par parcours de table
TIMEOUT_S = 2.0              # délai d'une requête, avec 1 nouvelle tentative
RETRIES = 1
LABEL_MAX = 32               # longueur maximale d'un libellé de port
DESCR_MAX = 64               # longueur maximale de sysDescr gardée

_IF = (1, 3, 6, 1, 2, 1, 2, 2, 1)
SYS_DESCR = (1, 3, 6, 1, 2, 1, 1, 1, 0)
SYS_UPTIME = (1, 3, 6, 1, 2, 1, 1, 3, 0)
IF_DESCR = _IF + (2,)
IF_SPEED = _IF + (5,)
IF_OPER = _IF + (8,)
IF_IN = _IF + (10,)
IF_IN_ERR = _IF + (14,)
IF_OUT = _IF + (16,)
BASE_PORT = (1, 3, 6, 1, 2, 1, 17, 1, 4, 1, 2)            # dot1dBasePortIfIndex : port du pont → interface
FDB_PORT = (1, 3, 6, 1, 2, 1, 17, 4, 3, 1, 2)             # dot1dTpFdbPort : MAC → port du pont
QFDB_PORT = (1, 3, 6, 1, 2, 1, 17, 7, 1, 2, 2, 1, 2)      # dot1qTpFdbPort : FDB + MAC → port du pont

ERR_CFG = "communauté illisible dans switch.json"
_COMMUNITY = re.compile(r"[\x21-\x7e]{1,64}")
_PORT_END = re.compile(r"(\d+)\s*$")
_MACHINES = {"nas", "homelab", "clawhost", "ha"}          # valeurs « infra » de l'inventaire qui sont des machines


def load_cfg():
    """(config, erreur) — config = {"community"} ; (None, None) sans fichier ; (None, message) sinon.
    Le message ne contient jamais la valeur lue."""
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError):
        return None, ERR_CFG
    c = d.get("community") if isinstance(d, dict) else None
    if not isinstance(c, str) or not _COMMUNITY.fullmatch(c):
        return None, ERR_CFG
    return {"community": c}, None


def clean_descr(v):
    """sysDescr (bytes ou str) → caractères imprimables, espaces réduits, 64 caractères au plus ; autre type → ''."""
    if isinstance(v, (bytes, bytearray)):
        v = bytes(v).decode("utf-8", "replace")
    if not isinstance(v, str):
        return ""
    v = "".join(c if c.isprintable() else (" " if c.isspace() else "") for c in v)
    return " ".join(v.split())[:DESCR_MAX]


def port_number(descr, ifindex):
    """Numéro affiché du port : nombre final de ifDescr (1 à 999), sinon l'ifIndex."""
    m = _PORT_END.search(descr) if isinstance(descr, str) else None
    if m and 1 <= int(m.group(1)) <= 999:
        return int(m.group(1))
    return ifindex


def rate_mbps(prev, cur, dt, speed_mbps, rebooted):
    """Débit en Mb/s entre deux relevés d'un compteur d'octets 32 bits (tour de compteur géré), arrondi à 3 décimales.
    None si un relevé manque, après un redémarrage, si dt est hors de ]0 ; STALE_S], si dt dépasse le temps d'un tour
    complet du compteur au plafond du port (≈ 32,7 s à 1 Gb/s ; vitesse inconnue ou 0 : on suppose 1 Gb/s), ou si le
    résultat dépasse 1,05 × la vitesse du port (vitesse inconnue ou 0 : pas de plafond)."""
    tour = 2 ** 32 * 8 / ((speed_mbps or 1000) * 1e6 * RATE_CEIL)
    if rebooted or prev is None or cur is None or not 0 < dt <= min(STALE_S, tour):
        return None
    mbps = ((cur - prev) % 2 ** 32) * 8 / dt / 1e6
    if speed_mbps and mbps > speed_mbps * RATE_CEIL:
        return None
    return round(mbps, 3)


def fdb_map(rows, root, index_len, base, numbers):
    """Table MAC → {mac: numéro de port affiché}. `rows` = [(oid, port du pont)] sous `root` ; `index_len` = 6 (FDB_PORT)
    ou 7 (QFDB_PORT, dont le premier nombre est le numéro de FDB). `base` : port du pont → ifIndex ; `numbers` :
    ifIndex → numéro affiché. Une entrée abîmée (OID hors racine, index de longueur inattendue, nombre > 255, port du
    pont 0 ou inconnu) est ignorée, le reste est gardé."""
    out = {}
    n = len(root)
    for oid, bport in rows:
        if not isinstance(oid, tuple) or oid[:n] != root or len(oid) - n != index_len:
            continue
        mac = oid[-6:]
        if not all(isinstance(x, int) and 0 <= x <= 255 for x in oid[n:]):
            continue
        if isinstance(bport, bool) or not isinstance(bport, int) or bport == 0 or bport not in base:
            continue
        num = numbers.get(base[bport])
        if num is not None:
            out[":".join("%02x" % x for x in mac)] = num
    return out


def _mac(v):
    return v.strip().lower() if isinstance(v, str) else None


def context(inventory, nodes):
    """Ce que l'on sait des adresses MAC : routeur, répéteurs, machines, appareils connus, noms et pièces.
    `inventory` : liste d'appareils (dicts, éléments invalides tolérés) ou None ; `nodes` : {mac de nœud: libellé Wi-Fi}
    (« Box », « Répéteur », « Répéteur 2 », « Point d'accès N ») ou None."""
    ctx = {"router": set(), "repeaters": set(), "machines": set(), "known": set(), "names": {}}
    for d in inventory if isinstance(inventory, list) else []:
        mac = _mac(d.get("mac")) if isinstance(d, dict) else None
        if not mac:
            continue
        infra = d.get("infra")
        if infra == "box":
            ctx["router"].add(mac)
        if infra in _MACHINES:
            ctx["machines"].add(mac)
        if d.get("known"):
            ctx["known"].add(mac)
        ctx["names"][mac] = {"name": str(d.get("name") or ""), "room": str(d.get("room") or "")}
    for mac, label in (nodes.items() if isinstance(nodes, dict) else []):
        mac, label = _mac(mac), str(label or "")
        if not mac:
            continue
        if label == "Box":
            ctx["router"].add(mac)
        elif label.startswith("Répéteur"):
            ctx["repeaters"].add(mac)
    return ctx


def port_roles(port_macs, up, ctx):
    """{port: rôle} — None (éteint, ou absent de `up`), « routeur », « répéteur », « machine », « appareils », « inconnu »,
    « silencieux ». Priorité dans cet ordre."""
    roles = {}
    for port in set(port_macs) | set(up):
        if not up.get(port):
            roles[port] = None
            continue
        macs = set(port_macs.get(port, ()))
        if macs & ctx["router"]:
            roles[port] = "routeur"
        elif macs & ctx["repeaters"]:
            roles[port] = "répéteur"
        elif macs & ctx["machines"]:
            roles[port] = "machine"
        elif macs & ctx["known"]:
            roles[port] = "appareils"
        elif macs:
            roles[port] = "inconnu"
        else:
            roles[port] = "silencieux"
    return roles


def device_links(port_macs, roles, ctx):
    """{mac: {"port", "role": direct | partagé | routeur | répéteur, "others"}} pour les MAC des ports dont le rôle n'est pas
    None. « direct » : seule adresse du port, ou celle qui donne son rôle au port routeur / répéteur. Sans contexte, un
    port à plusieurs adresses ne donne jamais « direct »."""
    out = {}
    for port, macs in port_macs.items():
        role = roles.get(port)
        if role is None:
            continue
        macs = sorted(set(macs))
        owners = ctx["router"] if role == "routeur" else ctx["repeaters"] if role == "répéteur" else None
        for mac in macs:
            if owners is not None:
                kind = "direct" if mac in owners else role
            else:
                kind = "direct" if len(macs) == 1 else "partagé"
            out[mac] = {"port": port, "role": kind, "others": len(macs) - 1}
    return out


def port_label(role, macs, ctx):
    """Libellé court du port (32 caractères au plus), calculé côté serveur."""
    macs = sorted(set(macs))
    names = ctx["names"]

    def name(m):
        return names.get(m, {}).get("name") or "Inconnu"
    if role is None:
        return "Éteint"
    if role == "routeur":
        return "Routeur"
    if role == "répéteur":
        return "Répéteur"
    if role == "silencieux":
        return "Silencieux"
    if role == "machine":
        first = next((m for m in macs if m in ctx["machines"]), None)
        txt = name(first) if first else "Inconnu"
    elif role == "appareils":
        if len(macs) == 1:
            txt = name(macs[0])
        else:
            rooms = {names.get(m, {}).get("room", "") for m in macs}
            same = len(rooms) == 1 and "" not in rooms
            txt = f"{next(iter(rooms))} · {len(macs)}" if same else f"{len(macs)} appareils"
    else:
        txt = "Inconnu" if len(macs) <= 1 else f"{len(macs)} adresses inconnues"
    return txt[:LABEL_MAX]


# --- relevé SNMP (lecture seule : GetRequest et GetNextRequest, via `snmp.py`) ---

def _column(query, root):
    """({dernier nombre de l'OID: valeur entière}, parcours complet) d'une colonne de table ; vide si rien n'est revenu."""
    rows, complete = snmp.walk(query, root, WALK_MAX_ROWS, WALK_MAX_S)
    return ({oid[-1]: v for oid, v in rows if isinstance(oid, tuple) and oid[:len(root)] == root and len(oid) == len(root) + 1
             and isinstance(v, int) and not isinstance(v, bool)}, complete)


def read_fast(query):
    """Relevé rapide : {"uptime", "oper", "in", "out", "errs"} (les quatre derniers : {ifIndex: entier}). Commence par
    sysUpTime et rend None aussitôt s'il manque ; None aussi si une colonne revient vide ou si un parcours est interrompu.
    « wall » et « mono » : heures prises juste après la réponse à sysUpTime (c'est l'instant de lecture des compteurs)."""
    up = snmp.get(query, [SYS_UPTIME])
    uptime = up.get(SYS_UPTIME) if up else None
    if isinstance(uptime, bool) or not isinstance(uptime, int):
        return None
    wall, mono = time.time(), time.monotonic()
    out = {"uptime": uptime, "mono": mono, "wall": wall}
    for key, root in (("oper", IF_OPER), ("in", IF_IN), ("out", IF_OUT), ("errs", IF_IN_ERR)):
        out[key], complete = _column(query, root)
        if not out[key] or not complete:
            return None
    return out


def read_slow(query):
    """Relevé lent : {"model", "ifdescr", "speed", "base", "fdb", "fdb_complete"}. La table MAC vient de Bridge
    (`FDB_PORT`), et de Q-BRIDGE (`QFDB_PORT`) seulement si Bridge revient vide. None si ifDescr ou dot1dBasePortIfIndex
    revient vide, ou si l'un de ces deux parcours est interrompu (l'ancien relevé lent est alors gardé)."""
    descr = snmp.get(query, [SYS_DESCR])
    model = clean_descr(descr.get(SYS_DESCR)) if descr else ""
    rows, descr_complete = snmp.walk(query, IF_DESCR, WALK_MAX_ROWS, WALK_MAX_S)
    ifdescr = {oid[-1]: clean_descr(v.decode("latin-1")) for oid, v in rows
               if isinstance(v, (bytes, bytearray)) and isinstance(oid, tuple) and len(oid) == len(IF_DESCR) + 1}
    base, base_complete = _column(query, BASE_PORT)
    if not ifdescr or not base or not descr_complete or not base_complete:
        return None
    numbers = {i: port_number(ifdescr.get(i, ""), i) for i in base.values()}
    rows, complete = snmp.walk(query, FDB_PORT, WALK_MAX_ROWS, WALK_MAX_S)
    root, length = FDB_PORT, 6
    if not rows:
        rows, complete = snmp.walk(query, QFDB_PORT, WALK_MAX_ROWS, WALK_MAX_S)
        root, length = QFDB_PORT, 7
    return {"model": model, "ifdescr": ifdescr, "speed": _column(query, IF_SPEED)[0], "base": base,
            "fdb": fdb_map(rows, root, length, base, numbers), "fdb_complete": complete}


# --- suivi d'un relevé à l'autre ---

ERR_INCOMPLET = "relevé du switch incomplet (noms des ports ou table MAC)"
ERR_DOWN = "switch injoignable (aucune réponse SNMP)"
FDB_MISS_MAX = 2             # relevés lents de suite sans voir une MAC avant de l'oublier


def _state(t, status, error="", model="", fdb_complete=False, total=None, ports=None):
    return {"t": t, "status": status, "error": error, "model": model, "fdb_complete": fdb_complete,
            "total_mbps": total, "ports": ports or []}


class Tracker:
    """Garde d'un relevé à l'autre ce qu'il faut pour les débits, les erreurs et la table MAC. Pur (les horloges sont
    passées en paramètre) ; non partagé entre fils."""

    def __init__(self):
        self.slow = None          # dernier relevé lent réussi
        self.fdb = {}             # {mac: {"port": numéro affiché, "miss": relevés lents manqués}}
        self.prev = None          # {"uptime", "mono", "in", "out", "errs"} du dernier relevé rapide réussi
        self.errlog = {}          # {ifIndex: [(heure, écart d'erreurs)]}
        self.err_event = {}       # {ifIndex: heure du dernier évènement d'erreurs}
        self.first_wall = None    # heure du premier relevé rapide réussi
        self.first_call = None    # heure du premier appel de update
        self.t = None             # heure du dernier relevé rapide réussi
        self.down_sent = False
        self.last = None          # dernier état publié par un relevé réussi
        self.links = {}

    def _fdb_update(self, slow):
        seen = slow["fdb"]
        for mac in list(self.fdb):
            if mac not in seen:
                self.fdb[mac]["miss"] += 1
                if self.fdb[mac]["miss"] >= FDB_MISS_MAX:
                    del self.fdb[mac]
        for mac, num in seen.items():
            self.fdb[mac] = {"port": num, "miss": 0}

    def _failure(self, wall):
        events = []
        ref = self.t if self.t is not None else self.first_call
        if not self.down_sent and wall - ref > DOWN_S:
            self.down_sent = True
            events.append(("warn", "Switch injoignable", "aucune réponse SNMP depuis 3 min"))
        if self.last is None:
            return _state(self.t, "error", ERR_DOWN), events
        stale = wall - self.t > STALE_S
        ports = [dict(p, rx_mbps=None if stale else p["rx_mbps"], tx_mbps=None if stale else p["tx_mbps"])
                 for p in self.last["ports"]]
        out = dict(self.last, status="error", error=ERR_DOWN, ports=ports, total_mbps=None if stale else self.last["total_mbps"])
        return out, events

    def update(self, fast, slow, mono, wall, ctx):
        """(valeur de slow.switch, [(niveau, titre, détail)]). `fast` None : relevé rapide raté ; `slow` None : pas de
        relevé lent à ce passage (ou raté)."""
        if self.first_call is None:
            self.first_call = wall
        if fast is None:
            return self._failure(wall)
        events = []
        if self.down_sent:
            self.down_sent = False
            events.append(("ok", "Switch de nouveau joignable", ""))
        if slow is not None:
            self.slow = slow
            self._fdb_update(slow)
        if self.first_wall is None:
            self.first_wall = wall
        prev = self.prev
        rebooted = prev is not None and fast["uptime"] < prev["uptime"]
        dt = mono - prev["mono"] if prev else 0
        self.prev = {"uptime": fast["uptime"], "mono": mono, "in": fast["in"], "out": fast["out"], "errs": fast["errs"]}
        self.t = wall
        if self.slow is None:
            return _state(wall, "error", ERR_INCOMPLET), events
        sl = self.slow
        # erreurs : écart entre deux relevés réussis rapprochés, sur les seules interfaces du pont ; ni au premier, ni après
        # un redémarrage, ni après un grand écart de temps, ni si le compteur baisse (« Clear counters ») : on reprend
        # alors la référence sans rien compter
        bridge = set(sl["base"].values())
        self.errlog = {i: v for i, v in self.errlog.items() if i in bridge}
        if prev and not rebooted and dt <= STALE_S:
            for i, cur in fast["errs"].items():
                old = prev["errs"].get(i)
                if i in bridge and old is not None and cur >= old:
                    self.errlog.setdefault(i, []).append((wall, cur - old))
        since = self.first_wall if wall - self.first_wall < ERR_WINDOW_S else None
        up = {}
        macs_by_port = {}
        rows = []
        for ifindex in sl["base"].values():
            n = port_number(sl["ifdescr"].get(ifindex, ""), ifindex)
            up[n] = fast["oper"].get(ifindex) == 1
            rows.append((n, ifindex))
        for mac, d in self.fdb.items():
            macs_by_port.setdefault(d["port"], []).append(mac)
        roles = port_roles(macs_by_port, up, ctx)
        ports = []
        for n, ifindex in sorted(rows):
            is_up = up[n]
            speed = (sl["speed"].get(ifindex) or 0) // 1_000_000 or None

            def rate(key):
                if not is_up or not prev:
                    return None
                return rate_mbps(prev[key].get(ifindex), fast[key].get(ifindex), dt, speed, rebooted)
            log = [(w, d) for w, d in self.errlog.get(ifindex, []) if wall - w <= ERR_WINDOW_S]
            self.errlog[ifindex] = log
            hour = sum(d for _, d in log)
            if hour >= ERR_JOURNAL_MIN and wall - self.err_event.get(ifindex, wall - ERR_WINDOW_S) >= ERR_WINDOW_S:
                self.err_event[ifindex] = wall
                events.append(("warn", f"Port {n} : {hour} nouvelles erreurs en réception sur la dernière heure (câble ?)", ""))
            macs = sorted(macs_by_port.get(n, ())) if is_up else []
            role = roles.get(n)
            ports.append({"n": n, "up": is_up, "speed_mbps": speed, "rx_mbps": rate("in"), "tx_mbps": rate("out"),
                          "errors_total": fast["errs"].get(ifindex), "errors_hour": hour, "errors_since": since,
                          "role": role, "label": port_label(role, macs, ctx), "macs": macs})
        active = [p["rx_mbps"] for p in ports if p["up"]]
        total = None if not active or None in active else round(sum(active), 3)
        self.links = device_links(macs_by_port, roles, ctx)
        out = _state(wall, "ok", "", sl["model"], sl["fdb_complete"], total, ports)
        self.last = out
        return out, events


# --- collecte (seule partie qui touche au fichier de réglage, au réseau et à l'horloge) ---

_LOCK = threading.Lock()
_S = {"tracker": Tracker(), "runs": 0, "t": None, "links": {}, "configured": False}   # état du module, toujours sous _LOCK


def _reset():
    with _LOCK:
        _S["tracker"], _S["runs"], _S["t"], _S["links"], _S["configured"] = Tracker(), 0, None, {}, False


def _publish(value):
    STATE.set("slow", "switch", value)


def _run():
    cfg, err = load_cfg()
    if cfg is None:
        _reset()
        _publish(_state(None, "error", err) if err else _state(None, "off"))
        return
    with _LOCK:
        _S["configured"] = True
        tracker, n = _S["tracker"], _S["runs"]
        _S["runs"] = n + 1
    query = snmp.udp_query(HOST, cfg["community"], PORT, TIMEOUT_S, RETRIES)
    fast = read_fast(query)
    wall, mono = (fast["wall"], fast["mono"]) if fast is not None else (time.time(), time.monotonic())
    slow = read_slow(query) if fast is not None and (tracker.slow is None or n % SLOW_EVERY == 0) else None
    inv = STATE.get("slow", "lan_inventory")
    devices = inv.get("devices") if isinstance(inv, dict) else None
    value, events = tracker.update(fast, slow, mono, wall, context(devices, wifi.node_macs()))
    with _LOCK:
        _S["t"], _S["links"] = tracker.t, tracker.links
    _publish(value)
    for level, title, detail in events:
        STATE.event(level, "lan", title, detail, "lan")


def run():
    """Un relevé du switch ; ne lève jamais d'exception. Un échec garde le dernier bon relevé (la fraîcheur le périme)."""
    try:
        _run()
    except Exception as e:  # noqa: BLE001 — le collecteur ne doit jamais faire tomber le serveur ; seul le type est publié
        try:
            with _LOCK:
                t = _S["t"]
            _publish(_state(t, "error", f"relevé du switch impossible ({type(e).__name__})"))
        except Exception:  # noqa: BLE001
            pass


def snapshot(now=None):
    """{"configured", "fresh", "t", "links"} ; `links` est lu seulement par l'appelant (dictionnaire remplacé, jamais modifié)."""
    now = time.time() if now is None else now
    with _LOCK:
        t, links, configured = _S["t"], _S["links"], _S["configured"]
    return {"configured": configured, "fresh": t is not None and 0 <= now - t <= STALE_S, "t": t, "links": links}
