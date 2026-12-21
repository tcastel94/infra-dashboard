"""Wi-Fi : point d'accès de chaque appareil (box ou répéteur AiMesh) — lecture seule.

Rôle : savoir, pour chaque appareil en Wi-Fi, à quel nœud du réseau AiMesh (routeur ASUS ou répéteur) il est accroché,
sur quelle bande et avec quel signal. Une fois par minute, le collecteur lit sur le routeur la liste des clients AiMesh
(/tmp/clientlist.json) et l'adresse MAC du routeur ; `parse` (pur : ni réseau, ni fichier, ni horloge) en tire
« client → nœud, bande, signal ». Rien n'est écrit dans VictoriaMetrics.

Lecture seule : une seule commande, la chaîne fixe `CMD`, sur l'hôte fixe `HOST` (l'adresse de la box dans KNOWN_IPS),
jamais un paramètre. Côté routeur, la clé n'ouvre que cette commande (« command="…" » imposée dans authorized_keys) :
aucune clé d'administration sans commande imposée.

Réglage (hors dépôt, mode 600 conseillé) :
  ~/.config/infradash/router.json   {"user": "…"}   compte SSH du routeur
  ~/.ssh/infradash_router           clé privée dédiée à cet usage
Sans fichier de réglage, le collecteur est « off » : aucun appareil n'a de point d'accès connu.

Intégration : loop("wifi", 60, wifi.run) ; état publié dans STATE slow.wifi. Un relevé plus vieux que FRESH_S secondes
n'est jamais présenté comme actuel : le point d'accès devient « à confirmer ».
"""
import json
import os
import re
import threading
import time

from .config import KNOWN_IPS
from .ssh import SSH
from .state import STATE

HOST = next(ip for ip, v in KNOWN_IPS.items() if v[0] == "box")
CMD = "cat /tmp/clientlist.json; echo; echo @@mac; nvram get lan_hwaddr"
SEP = "@@mac"                # sépare le JSON de la ligne donnant l'adresse MAC du routeur
MAX_CLIENTS = 500            # plafond de clients gardés par relevé
CFG_FILE = os.environ.get("INFRADASH_ROUTER_FILE", os.path.expanduser("~/.config/infradash/router.json"))
RO_KEY = os.environ.get("INFRADASH_ROUTER_KEY", os.path.expanduser("~/.ssh/infradash_router"))
DEFAULT_PORT = 2211          # port SSH du routeur ASUS (Dropbear, réglé côté routeur)
FRESH_S = 180                # au-delà, le relevé n'est plus présenté comme actuel
_USER = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]{0,31}$")   # jamais de « - » en tête : le compte finit dans « compte@hôte »

# Clés de bande du routeur → libellé affiché (table fixe : aucun texte du routeur n'est repris tel quel).
# Un suffixe « _N » (ex. « 2G_1 », « 5G1_1 », relevés sur la box de l'utilisateur le 2026-12-12) : la bande reste celle du
# préfixe. Sans doute un second réseau (invité, objets connectés) ; ce sens n'étant pas documenté, le numéro n'est pas affiché.
BANDS = ((re.compile(r"^2G(_\d+)?$", re.I), "2,4 GHz"),
         (re.compile(r"^5G\d*(_\d+)?$", re.I), "5 GHz"),
         (re.compile(r"^6G\d*(_\d+)?$", re.I), "6 GHz"))
WIRED = "wired_mac"
_MAC = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")
_RSSI = re.compile(r"^-?\d{1,4}$")
_ECHEC = {"ok": False, "nodes": [], "clients": {}}


def _mac(v):
    """Adresse MAC en minuscules, ou None si elle n'a pas la forme attendue."""
    if not isinstance(v, str):
        return None
    v = v.strip().lower()
    return v if _MAC.match(v) else None


def _rssi(v):
    """Signal entier de -100 à -1, sinon None (le routeur écrit 0 quand le signal est inconnu)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, str) and _RSSI.match(v.strip()):
        v = int(v.strip())
    if isinstance(v, int) and -100 <= v <= -1:
        return v
    return None


def _band(key):
    for rx, label in BANDS:
        if rx.match(key):
            return label
    return None


def _labels(macs, router):
    """Étiquettes des nœuds (macs triées) : « Box » si le routeur est identifié, sinon « Point d'accès N »."""
    if router not in macs:
        return {m: f"Point d'accès {i}" for i, m in enumerate(macs, 1)}
    others = [m for m in macs if m != router]
    out = {router: "Box"}
    for i, m in enumerate(others, 1):
        out[m] = "Répéteur" if len(others) == 1 else f"Répéteur {i}"
    return out


def parse(text):
    """Texte rendu par CMD → {"ok", "nodes": [{mac, label, wifi, wired}], "clients": {mac: {node, band, rssi, wired}}}.

    Ne lève jamais d'exception ; texte inexploitable → {"ok": False, "nodes": [], "clients": {}}.
    Un client vu par plusieurs nœuds ou à la fois en Wi-Fi et en filaire n'a qu'une entrée : la première rencontrée,
    d'abord les bandes de tous les nœuds (ordre des MAC, puis des clés), ensuite seulement les « wired_mac » de tous les nœuds.
    """
    try:
        if not isinstance(text, str) or not text.strip():
            return dict(_ECHEC, nodes=[], clients={})
        lines = text.splitlines()
        cut = next((i for i, ln in enumerate(lines) if ln.strip() == SEP), None)
        body = lines if cut is None else lines[:cut]
        router = None
        if cut is not None:
            router = _mac(next((ln for ln in lines[cut + 1:] if ln.strip()), ""))
        data = json.loads("\n".join(body))
        if not isinstance(data, dict):
            return dict(_ECHEC, nodes=[], clients={})
        found = {}
        for raw, node in data.items():
            m = _mac(raw)
            if m and isinstance(node, dict):
                found.setdefault(m, node)
        macs = sorted(found)
        labels = _labels(macs, router)
        nodes = {m: {"mac": m, "label": labels[m], "wifi": 0, "wired": 0} for m in macs}
        clients = {}
        # deux passes : le Wi-Fi de n'importe quel nœud passe avant le filaire de n'importe quel nœud
        for passe_filaire in (False, True):
            for m in macs:
                node = found[m]
                for k in [k for k in node if (k == WIRED) == passe_filaire]:
                    group = node[k]
                    if not isinstance(group, dict):
                        continue
                    wired = passe_filaire
                    band = None if wired else _band(str(k))
                    for craw, info in group.items():
                        c = _mac(craw)
                        if not c or c in clients:
                            continue
                        if len(clients) >= MAX_CLIENTS:
                            break
                        rssi = None if wired or not isinstance(info, dict) else _rssi(info.get("rssi"))
                        clients[c] = {"node": labels[m], "band": band, "rssi": rssi, "wired": wired}
                        nodes[m]["wired" if wired else "wifi"] += 1
        return {"ok": True, "nodes": [nodes[m] for m in macs], "clients": clients}
    except Exception:  # noqa: BLE001 — le lecteur ne doit jamais faire tomber le collecteur
        return dict(_ECHEC, nodes=[], clients={})


# --- collecte (seule partie qui touche au fichier de réglage, à la clé et au SSH) ---

_LOCK = threading.Lock()
_S = {"ssh": {}, "t": None, "clients": {}, "configured": False, "node_macs": {}}   # état du module, toujours sous _LOCK


def load_cfg():
    """(config, erreur) — config = {"user", "port"} ; (None, None) si le fichier n'existe pas ; (None, message) sinon."""
    try:
        with open(CFG_FILE) as f:
            d = json.load(f)
    except FileNotFoundError:
        return None, None
    except (OSError, ValueError) as e:
        return None, f"fichier de réglage du routeur illisible ({type(e).__name__})"
    if not isinstance(d, dict):
        return None, "fichier de réglage du routeur : un objet JSON est attendu"
    user = d.get("user")
    if not isinstance(user, str) or not _USER.fullmatch(user):
        return None, "fichier de réglage du routeur : « user » invalide (1 à 32 caractères : lettres, chiffres, « . », « _ », « - », sans « - » en tête)"
    port = d.get("port", DEFAULT_PORT)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        return None, "fichier de réglage du routeur : « port » doit être un entier de 1 à 65535"
    return {"user": user, "port": port}, None


def _publish(status, error="", nodes=None):
    with _LOCK:
        t = _S["t"]
    STATE.set("slow", "wifi", {"t": t, "status": status, "error": error, "nodes": nodes or []})


def _reset():
    with _LOCK:
        _S["t"], _S["clients"], _S["configured"] = None, {}, False


def _run():
    cfg, err = load_cfg()
    if cfg is None:
        _reset()
        _publish("error" if err else "off", err or "")
        return
    with _LOCK:
        _S["configured"] = True
    if not os.path.isfile(RO_KEY):
        _publish("error", "clé SSH du routeur absente : créez ~/.ssh/infradash_router (voir README)")
        return
    ident = (cfg["user"], cfg["port"], RO_KEY)
    with _LOCK:
        ssh = _S["ssh"].get(ident)
        if ssh is None:
            ssh = _S["ssh"][ident] = SSH(cfg["user"], HOST, cfg["port"], key=RO_KEY)
    out = ssh.run(CMD, timeout=15)
    if out is None:
        cause = (getattr(ssh, "last_error", "") or "").strip()[:200]
        _publish("error", "routeur injoignable" + (f" : {cause}" if cause else ""))
        return
    r = parse(out)
    if not r["ok"] or not r["nodes"]:
        _publish("error", "liste des clients illisible (AiMesh désactivé ?)")
        return
    with _LOCK:
        _S["t"], _S["clients"] = time.time(), r["clients"]
        _S["node_macs"] = {n["mac"]: n["label"] for n in r["nodes"]}   # gardées même sans router.json (_reset n'y touche pas)
    _publish("ok", "", [{"label": n["label"], "wifi": n["wifi"], "wired": n["wired"]} for n in r["nodes"]])


def run():
    """Un relevé du routeur ; ne lève jamais d'exception. Un échec garde le relevé précédent (la fraîcheur le périme)."""
    try:
        _run()
    except Exception as e:  # noqa: BLE001 — le collecteur ne doit jamais faire tomber le serveur
        try:
            _publish("error", f"relevé du routeur impossible ({type(e).__name__})")
        except Exception:  # noqa: BLE001
            pass


def node_macs():
    """{MAC de nœud: libellé} du dernier bon relevé (« Box », « Répéteur », « Point d'accès 1 »…) ; copie. Jamais vidé
    tant qu'InfraDash tourne : le switch s'en sert pour reconnaître les ports du routeur et des répéteurs."""
    with _LOCK:
        return dict(_S["node_macs"])


def snapshot(now=None):
    """{"configured", "fresh", "t", "clients"} ; `clients` est lu seulement par l'appelant (dictionnaire remplacé, jamais modifié)."""
    now = time.time() if now is None else now
    with _LOCK:
        t, clients, configured = _S["t"], _S["clients"], _S["configured"]
    return {"configured": configured, "fresh": t is not None and 0 <= now - t <= FRESH_S, "t": t, "clients": clients}
