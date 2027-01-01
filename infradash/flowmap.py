"""Carte des flux : nœuds, ports, flux mesurés et pistes, calculés à partir des relevés réseau déjà collectés.

@author : Jeff Pomponne

Module PUR : `build(inp)` ne lit ni `STATE`, ni l'horloge, ni le réseau, et ne lève jamais d'exception, quelle que soit
l'entrée (toute lecture passe par les petites fonctions tolérantes `_num`, `_dict`, `_list`). Règles : spec du
2026-12-11 (flux live), § 6.1 ; graphe physique : spec du 2026-12-21 (switch, lot B), § 5.

- Graphe physique : les 10 nœuds dessinés (Internet, routeur, switch, répéteur, trois serveurs, Home Assistant — le
  boîtier —, VPS, mobiles), puis un nœud par îlot du réseau local (`lan1` … `lan6`, voir `islets`), à partir de la clé
  `devices` (liste des appareils, format de `lan.roster()` ; absente ou abîmée, elle vaut une liste vide : aucun îlot).
  Aucune adresse IP dans la carte. Les appareils dessinés comme objets n'entrent dans aucun îlot : ceux dont l'adresse
  est celle d'un nœud (switch, Home Assistant…) et les nœuds répéteurs du routeur (clé `ap_macs`).
- Rattachements (clé `attach`, `{mac: {"via", "port"}}`, la mémoire tenue par `inputs`) : par où chaque appareil est
  branché (`switch`, `box`, `repeater`, voir `cablage`). Les câbles d'une pièce sont ceux de ses appareils, un par chemin ;
  une pièce sans aucun rattachement connu a un seul câble `box-lanN` « chemin à confirmer » (`unsure`).
- Appareils : chaque échange d'un serveur avec une adresse du réseau local est attribué à l'appareil qui la porte (s'il y
  en a deux, celui qui est présent, puis le plus petit identifiant), donc à son îlot. Une adresse qu'aucun appareil connu
  ne porte n'est dessinée nulle part : elle reste dans le non attribué. Chaque appareil publie ses liens (serveur,
  protocole, application, débits) ; il est présent s'il est en ligne ou vu en train d'échanger. `ap` est le point d'accès
  Wi-Fi : le nom d'un nœud (« Box », « Répéteur »…), `"?"` (à confirmer) ou `""` ; jamais d'adresse. `via` (`switch`, `box`,
  `repeater` ou `""`) et `port` : son rattachement, pour qu'une interface puisse dessiner une dalle par pièce.
  La part d'un appareil dans le débit d'une application du NAS est estimée dès que le conteneur a plus d'un couple
  (pair, protocole), un pair étant un appareil ou une machine : un seul appareil sur deux protocoles suffit.
- Chemins : chaque conversation suit le chemin unique de l'arbre (squelette plus câbles des pièces, `cablage.route`) ;
  celles vers une pièce sont regroupées par (machine, pièce, rattachement) et prennent le câble de ce rattachement
  (identifiant `…>lanN@<rattachement>:…`, champ `via`). Un appareil sans rattachement connu prend le câble « chemin à
  confirmer » de sa pièce ; dans une pièce qui a des câbles connus, ses conversations ne sont pas dessinées (elles restent
  dans ses liens d'appareil) : jamais un appareil sur un câble qui n'est pas le sien. Son trafic avec les serveurs (la somme
  de ses liens d'appareil) compte pourtant dans le débit du nœud de sa pièce, alors estimé (`est`), et la pièce publie le
  nombre de ces appareils au chemin inconnu qui échangent (`hidden`, 0 s'il n'y en a aucun). Le même débit, réparti par
  serveur, est publié dans `peers` ({machine: octets/s}, pour « Parle avec » ; leur somme est le débit de la pièce) : flux
  dessinés par machine d'origine, plus les liens d'appareil des appareils au chemin inconnu, par machine. Les arcs Tailscale
  vers le VPS et les mobiles sont logiques (chemin `[homelab, vps]`), non routés.
- Ports : l'interface de chaque serveur (arêtes `box → serveur` de la topologie) contre sa capacité (vitesse négociée, 1 Gb/s à défaut) ; pour clawhost, son
  port du switch quand il est frais dans les deux sens (mesure réelle, capacité = vitesse du port), sinon l'estimation
  d'aujourd'hui ; la fibre contre le dernier test de débit.
- Flux : sockets des serveurs (mesurés, octets par port), liens Tailscale repris de la topologie et applications
  (conteneurs : part estimée au prorata des connexions pour le NAS, cas connus du code pour le homelab).
- Applications : chaque conteneur en marche du NAS et du homelab, ses pairs, le débit qui quitte la machine.
- Pistes : le squelette (`SKELETON`), puis les câbles des pièces, îlot par îlot, dans l'ordre `switch`, `box`,
  `repeater` (l'îlot toujours en bout `b`). Chacune additionne, par protocole (« brins »), les flux dont le chemin
  l'emprunte. Mesure de chaque câble (`meas`, spec du lot B, § 6 ; `ab` = du bout `a` vers le bout `b`, donc « reçu » par
  le bout `b`) : `internet-box` la fibre (estimée ; inconnue sans homelab ni NAS joignable) ; `box-nas`, `switch-homelab`
  et `switch-clawhost` le port du serveur ; `box-switch`, `switch-ha` et `switch-repeater` le port du switch du routeur,
  de Home Assistant, du répéteur ; `switch-lanN` le port de la pièce, seulement s'il est seul et qu'on n'y voit que des
  appareils de la pièce ; aucune mesure (`None`, « non mesuré ») sur le Wi-Fi, les câbles de la box vers les pièces et
  les arcs Tailscale. Valeurs `None` (« à confirmer », jamais 0) quand le port est inconnu ou le relevé pas frais.
  `ports` : numéros de port du switch qui étiquettent le câble ; `load` / `state` : charge de sa propre mesure (None
  sans mesure). Brin gris « non attribué » (`na`) en dernier sur un câble mesuré : mesure moins attribué, par sens,
  jamais négatif (arbitrage 6 : sur le câble d'un serveur, l'attribué est l'ensemble des flux dont le chemin contient le
  serveur, Tailscale compris ; ailleurs, les brins qui empruntent le câble : un arc Tailscale tombe dans leur gris).
  `ab` / `ba` / `rate` d'une piste : somme de ses brins, gris compris.
- Bloc `switch` : `cablage.switch_block` (état « ok », « stale » ou « off », ports, rôles, libellés, débits en octets/s
  vus du switch, aucune MAC).
- Synthèses : non attribué par serveur (somme des deux sens de son brin gris), débit total, répartition par protocole,
  classement (12 au plus) et plus gros contributeur de chaque port. Un port sans mesure n'a ni non attribué ni
  contributeur, et le total ne le couvre pas.
- Serveur injoignable : ses relevés restés en mémoire (conteneurs, pairs, `conntrack`) et les arêtes qui partent de lui
  sont ignorés ; son port et son nœud n'ont aucun chiffre. Les flux que les autres serveurs mesurent vers lui restent.
- Un échange d'application avec un serveur dont les sockets sont relevés (homelab, NAS) n'est pas dessiné : il l'est déjà
  comme flux hôte. Le pair reste listé dans l'application.

`inputs()` est la seule fonction du module qui lit `STATE` et l'horloge : elle rassemble les relevés déjà collectés et tient
la mémoire des rattachements (`_ATTACH` : jamais publiée telle quelle, jamais écrite sur disque).
"""
import ipaddress
import math
import time
import unicodedata

from . import cablage
from .config import FLOW_DNS_APP, FLOW_WAN_APPS, HOSTS, KNOWN_IPS, LAN_PREFIX, LOAD_BUSY, LOAD_SAT, PORT_CAPACITY, PORT_PROTO
from .state import STATE
from .util import is_private, is_tailscale

SERVERS = ("homelab", "nas", "clawhost")
NODES = ("internet", "box", "switch", "repeater", "homelab", "nas", "clawhost", "ha", "vps", "mobile")   # les îlots suivent
# squelette physique (spec du lot B, § 5.2) puis arcs Tailscale logiques ; les câbles des pièces suivent
SKELETON = (("internet", "box"), ("box", "nas"), ("box", "switch"), ("switch", "homelab"), ("switch", "clawhost"),
            ("switch", "ha"), ("switch", "repeater"), ("homelab", "vps"), ("homelab", "mobile"))

LABELS = {"internet": "Internet", "box": "Routeur", "switch": "Switch", "repeater": "Répéteur", "homelab": "Homelab",
          "nas": "NAS Unraid", "clawhost": "clawhost", "ha": "Home Assistant", "vps": "VPS", "mobile": "Mobiles (Tailscale)"}
KINDS = {"internet": "net", "box": "net", "switch": "net", "repeater": "net", "homelab": "server", "nas": "server",
         "clawhost": "server", "ha": "device", "vps": "remote", "mobile": "remote"}
TUNNEL = ("vps", "mobile")          # joints par Tailscale : arcs logiques, non routés, sans capacité propre
PINGED = ("box", "nas", "clawhost", "internet")

# Îlots du réseau local (pièces ou familles d'appareils)
ISLET_MAX = 6                       # nombre d'îlots au plus sur la carte
ISLET_RECENT = 86400                # un appareil sans pièce est gardé s'il a été vu dans les dernières 24 h
MACHINES = ("nas", "homelab", "clawhost", "ha", "box")   # valeurs de `infra` déjà dessinées comme machines
_BY_ADDRESS = ("box", "switch", "ha") + SERVERS          # nœuds reconnus par l'adresse : un appareil qui la porte est ce nœud
FAMILIES = ("Réseau", "Multimédia", "Maison connectée", "Mobiles", "Ordinateurs & serveurs", "Autres")   # copie de lan.CATS
_BOTH = ("wired", "wifi")


# --------------------------------------------------------------------------- lectures tolérantes
def _num(x):
    """Nombre fini et positif, ou 0 (un entier trop grand pour un flottant compte pour 0)."""
    try:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            return 0
    except OverflowError:
        return 0
    return max(0, x)


def _numornone(x):
    """Nombre fini, ou None (un entier trop grand pour un flottant n'en est pas un)."""
    try:
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            return None
    except OverflowError:
        return None
    return x


def _dict(x):
    return x if isinstance(x, dict) else {}


def _list(x):
    return x if isinstance(x, list) else []


def _proto(port):
    """Protocole d'un port (clé entière, ou chaîne après un passage par JSON) ; « tcp » s'il est inconnu."""
    try:
        return PORT_PROTO.get(int(port), "tcp")
    except (TypeError, ValueError, OverflowError):
        return "tcp"


def _port_key(port):
    try:
        return int(port)
    except (TypeError, ValueError, OverflowError):
        return str(port)


# --------------------------------------------------------------------------- règles élémentaires
def load_state(load):
    """« ok » (fluide), « busy » (chargé, strictement au-delà de 60 %), « sat » (saturé, au-delà de 85 %), None sans charge."""
    load = _numornone(load)
    if load is None:
        return None
    if load > LOAD_SAT:
        return "sat"
    if load > LOAD_BUSY:
        return "busy"
    return "ok"


def node_of(ip, host):
    """Nœud de la carte où se trouve l'adresse `ip`, vue depuis la machine `host`. Une adresse du réseau local donne « lan » :
    `build` la résout en l'appareil qui la porte, donc en son îlot (ou ne la dessine pas)."""
    if not isinstance(ip, str) or not ip:
        return "autre"
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "autre"
    if is_tailscale(ip):
        return "autre"
    if ip == _dict(HOSTS.get(host)).get("ip"):
        return "voisins"
    for name in SERVERS:
        if ip == HOSTS[name]["ip"]:
            return name
    known = KNOWN_IPS.get(ip, ("",))[0]
    if known in ("box", "ha", "switch"):
        return known
    if ip.startswith(LAN_PREFIX):
        return "lan"
    if is_private(ip) or addr.is_loopback or addr.is_link_local or addr.is_unspecified or addr.is_multicast:
        return "voisins"
    return "internet"


def _pbytes(peer):
    """{port: [sortant, entrant]} d'un pair ; un pair sans octets par port donne un seul port inconnu (« tcp »)."""
    peer = _dict(peer)
    pb = peer.get("pbytes")
    if not isinstance(pb, dict):
        return {None: [_num(peer.get("out")), _num(peer.get("in"))]}
    out = {}
    for port, v in pb.items():
        v = _list(v)
        k = _port_key(port) if port is not None else None
        cur = out.setdefault(k, [0, 0])
        cur[0] += _num(v[0]) if len(v) > 0 else 0
        cur[1] += _num(v[1]) if len(v) > 1 else 0
    return out


def _by_proto(pairs, into):
    """Additionne dans `into` ({proto: [ab, ba]}) des couples {port: [ab, ba]}."""
    for port, (a, b) in pairs.items():
        cur = into.setdefault(_proto(port), [0, 0])
        cur[0] += a
        cur[1] += b
    return into


# --------------------------------------------------------------------------- applications (conteneurs)
_NO_TRACK = ("voisins", "autre")           # pairs d'application qui ne donnent aucun flux dessiné
# serveurs dont les sockets sont relevés : un échange d'application avec l'un d'eux est déjà un flux hôte (pas de double compte)
_SOCKETS = ("homelab", "nas")


def _running(conts):
    """Conteneurs en marche (nom texte non vide), dans l'ordre de la liste."""
    return [c for c in _list(conts) if isinstance(c, dict) and c.get("state") == "running"
            and isinstance(c.get("name"), str) and c["name"]]


def _peer_of(ip, host, dev_of):
    """Pair d'une adresse vue de `host` : son nœud ; une adresse du réseau local devient l'appareil qui la porte
    (`dev_of` : {adresse: appareil}), `("appareil", identifiant)`, ou « autre » si aucun appareil connu ne la porte."""
    node = node_of(ip, host)
    if node != "lan":
        return node
    d = dev_of.get(ip)
    return ("appareil", d) if d else "autre"


def _nas_conns(conts, conntrack, dev_of):
    """{conteneur: {(pair, protocole): connexions}} à partir des lignes `conntrack` du NAS ; le pair est un nœud, ou un
    appareil du réseau local (voir `_peer_of`).

    Même règle que `model.build_topology` : le conteneur est celui dont l'adresse est `rsrc` (pair `src`), à défaut celui
    dont l'adresse est `src` (pair `dst`). Le protocole vient du port de destination."""
    ip2c = {}
    for c in conts:
        for x in _list(c.get("ips")):
            if isinstance(x, str) and "=" in x and x.split("=", 1)[1]:
                ip2c[x.split("=", 1)[1]] = c["name"]
    out = {}
    for f in _list(conntrack):
        f = _dict(f)
        n = _num(f.get("n"))
        rsrc, src = f.get("rsrc"), f.get("src")
        rsrc, src = (rsrc if isinstance(rsrc, str) else None), (src if isinstance(src, str) else None)
        cname = ip2c.get(rsrc) or ip2c.get(src)
        if n <= 0 or not cname:
            continue
        pair = src if ip2c.get(rsrc) else f.get("dst")
        key = (_peer_of(pair, "nas", dev_of), _proto(f.get("dport")))
        cur = out.setdefault(cname, {})
        cur[key] = cur.get(key, 0) + n
    return out


def _app_url(c, links):
    """Adresse de l'application : le premier lien http(s) vers le NAS dont le port est publié par le conteneur ; sinon None."""
    published = c.get("ports") if isinstance(c.get("ports"), str) else ""
    names = {HOSTS["nas"]["ip"].lower(), HOSTS["nas"]["hostname"].lower()}
    for link in _list(links):
        link = _dict(link)
        url, host, port = link.get("url"), link.get("host"), link.get("port")
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            continue
        if not isinstance(host, str) or host.lower() not in names or isinstance(port, bool):
            continue
        try:
            port = int(port)
        except (TypeError, ValueError, OverflowError):
            continue
        if f":{port}->" in published:
            return url
    return None


def _app(host, c, measured):
    """Fiche d'une application, sans pair : débits (None sans mesure) et état (jamais « au repos » sans mesure)."""
    app = {"id": f"{host}:{c['name']}", "host": host, "name": c["name"], "state": "unmeasured", "rx": None, "tx": None,
           "rate": None, "out": None, "est": False, "peers": [], "url": None}
    if measured:
        app["rx"], app["tx"] = round(_num(c.get("rx"))), round(_num(c.get("tx")))
        app["rate"] = app["rx"] + app["tx"]
        app["state"] = "on" if app["rate"] > 0 else "idle"
    return app


def _whole(app, node, proto, aflows):
    """Tout le débit de l'application vers un seul pair connu du code (estimé : on ne voit pas ses connexions)."""
    app["peers"] = [{"node": node, "proto": proto, "rate": app["rate"], "est": True}]
    app["out"], app["est"] = app["rate"], True
    aflows.append((app["host"], app["name"], node, proto, app["tx"], app["rx"], True, None))


def _share(app, n, tot):
    """Part (ab, ba) d'une application pour `n` connexions sur `tot` ; (0, 0) pour des grandeurs absurdes (infini, NaN)."""
    try:
        return round(app["tx"] * n / tot), round(app["rx"] * n / tot)
    except (OverflowError, ValueError):
        return 0, 0


def _apps(inp, ups, dev_of, isl_of, via_of):
    """Applications du NAS puis du homelab, leurs flux [(machine, application, pair, protocole, ab, ba, estimé,
    rattachement)] et les parts des appareils [(appareil, machine, application, protocole, ab, ba, estimé)].

    Les pairs du réseau local d'une application (`dev_of` : adresse → appareil, `isl_of` : appareil → îlot) sont
    regroupés par îlot : un pair par (îlot, protocole), un flux par (îlot, rattachement, protocole) (`via_of` : appareil →
    câble de sa pièce qu'il emprunte, ou None : sa part n'est pas dessinée, elle reste dans son lien d'appareil). La part
    d'un îlot est estimée dès que le conteneur a plus d'un couple (nœud, protocole) ; celle d'un appareil dès que le
    conteneur a plus d'une clé ; un flux l'est aussi dès qu'il ne porte pas toutes les connexions du conteneur (pièce à
    deux câbles, ou appareil de la pièce dont la part n'est pas dessinée).

    Un serveur injoignable n'a aucune application : ses conteneurs et ses connexions restés en mémoire sont périmés."""
    apps, aflows, dlinks = [], [], []
    nas_c = _running(inp.get("nas_containers")) if ups["nas"] else []
    conns = _nas_conns(nas_c, inp.get("conntrack") if ups["nas"] else None, dev_of)
    for c in nas_c:
        app = _app("nas", c, bool(c.get("net_measured")))
        app["url"] = _app_url(c, inp.get("links"))
        keys = conns.get(c["name"])
        if app["state"] == "unmeasured":
            pass
        elif keys:
            # part de chaque (pair, protocole) = ses connexions ÷ toutes celles du conteneur
            tot = sum(keys.values())
            groups, fgroups = {}, {}     # pairs : appareils regroupés par îlot ; flux : par (îlot, rattachement)
            for (pair, proto), n in keys.items():
                node, via = (isl_of.get(pair[1], "autre"), via_of.get(pair[1])) if isinstance(pair, tuple) else (pair, None)
                groups[(node, proto)] = groups.get((node, proto), 0) + n
                if isinstance(pair, tuple) and via is None:
                    continue             # appareil sans câble connu dans une pièce qui en a : sa part n'est pas dessinée
                fgroups[(node, via, proto)] = fgroups.get((node, via, proto), 0) + n
            est = len(groups) > 1
            for (node, proto), n in groups.items():
                fab, fba = _share(app, n, tot)
                app["peers"].append({"node": node, "proto": proto, "rate": fab + fba, "est": est})
            for (node, via, proto), n in fgroups.items():
                # pair homelab : la conversation est déjà comptée par les sockets du homelab (le pair reste listé)
                if node not in _NO_TRACK and node not in _SOCKETS:
                    fab, fba = _share(app, n, tot)
                    aflows.append(("nas", c["name"], node, proto, fab, fba, est or n != tot, via))
            for (pair, proto), n in keys.items():
                if isinstance(pair, tuple):
                    fab, fba = _share(app, n, tot)
                    dlinks.append((pair[1], "nas", c["name"], proto, fab, fba, len(keys) > 1))
            try:
                near = sum(n for (node, _), n in groups.items() if node == "voisins") / tot
                app["out"] = round(app["rate"] * (1 - near))
            except (OverflowError, ValueError):   # grandeurs absurdes : ce qui quitte la machine est inconnu
                app["out"] = None
            app["est"] = est
        elif "vpn" in c["name"]:
            _whole(app, "internet", "tcp", aflows)
        apps.append(app)
    wan = _dict(FLOW_WAN_APPS.get("homelab"))
    for c in (_running(inp.get("homelab_containers")) if ups["homelab"] else []):
        # le collecteur du homelab mesure tous ses conteneurs : seul un « non mesuré » explicite compte
        app = _app("homelab", c, c.get("net_measured", True))
        if app["state"] != "unmeasured":
            if FLOW_DNS_APP == ("homelab", c["name"]):
                _whole(app, "box", "dns", aflows)
            elif c["name"] in wan:
                _whole(app, "internet", wan[c["name"]], aflows)
        apps.append(app)
    return apps, aflows, dlinks


# --------------------------------------------------------------------------- synthèses
def _port_rate(port):
    """Débit rx + tx d'un port ; un port sans mesure compte pour 0."""
    return _num(port.get("rx")) + _num(port.get("tx"))


def _measured(port):
    """Vrai si le port a un débit relevé (un port sans arête montante ou d'un serveur injoignable n'en a pas)."""
    return port.get("rx") is not None


def _toward(h, flows):
    """(reçu, émis, estimé) par le serveur `h` d'après les flux dont le chemin le contient, arcs Tailscale compris (arbitrage 6
    du lot B : « l'ensemble d'aujourd'hui »). Un serveur est toujours un bout de ses chemins (une feuille de l'arbre)."""
    rx = tx = 0
    est = False
    for f in flows:
        if h not in f["path"]:
            continue
        if f["a"] == h:
            rx, tx = rx + f["ba"], tx + f["ab"]
        else:
            rx, tx = rx + f["ab"], tx + f["ba"]
        est = est or f["est"]
    return rx, tx, est


def _unattributed(ports, flows):
    """{serveur: débit du port que les flux dessinés n'expliquent pas} : dans chaque sens, port moins flux, écrêté à 0, puis
    les deux sens additionnés (c'est le brin gris de son câble, arbitrage 6 du lot B) ; None pour un port sans mesure."""
    out = {}
    for h in SERVERS:
        if not _measured(ports[h]):
            out[h] = None
            continue
        rx, tx, _ = _toward(h, flows)
        out[h] = int(max(0, _num(ports[h]["rx"]) - rx) + max(0, _num(ports[h]["tx"]) - tx))
    return out


# --------------------------------------------------------------------------- mesures des câbles (spec du lot B, § 6)
_SERVER_CABLES = (("box", "nas"), ("switch", "homelab"), ("switch", "clawhost"))   # mesurés par le port du serveur (bout b)
_SWITCH_CABLES = {("box", "switch"): "box", ("switch", "ha"): "ha", ("switch", "repeater"): "repeater"}   # piste → objet au port
_ON_SWITCH = ("homelab", "clawhost", "ha")          # machines branchées sur un port du switch
_ROLE_OF = {"box": "routeur", "repeater": "répéteur"}   # objets dont le port se reconnaît à son rôle


def _switch_ports(devices, rates):
    """Port du switch de chaque objet qui y est branché : `{"box": 2, "ha": 3, …}` (absent : inconnu), d'après les ports
    allumés (`cablage.switch_rates`). Routeur et répéteur : premier port de ce rôle. Machine : premier port, par numéro, où
    l'on voit l'un de ses appareils (`infra`, ou adresse de la machine : les deux fiches de Home Assistant), hors ports de
    rôle routeur ou répéteur (tout ce qui est derrière eux y est vu, une deuxième interface Wi-Fi par exemple)."""
    members = {h: set() for h in _ON_SWITCH}
    for raw in _list(devices):
        d = _device(raw)
        if d is None:
            continue
        for h in _ON_SWITCH:
            if d["infra"] == h or (d["ip"] and node_of(d["ip"], None) == h):
                members[h].add(d["id"])
    out = {}
    for n in sorted(rates):
        r = rates[n]
        if r["role"] in _ROLE_OF.values():
            for node, role in _ROLE_OF.items():
                if r["role"] == role:
                    out.setdefault(node, n)
            continue
        for h, ids in members.items():
            if h not in out and ids.intersection(r["macs"]):
                out[h] = n
    return out


def _switch_meas(a, b, rate):
    """Mesure d'un câble par un port du switch (`rate` : entrée de `cablage.switch_rates`, None si le port n'est pas connu) :
    valeurs None (« à confirmer ») sans port ou sans relevé frais, jamais 0."""
    if rate is None:
        return {"src": "switch", "ab": None, "ba": None, "cap": None, "est": False}
    ab, ba = cablage.orient(a, b, rate)
    return {"src": "switch", "ab": ab, "ba": ba, "cap": rate["cap"], "est": False}


def _meas_load(meas):
    """Charge d'un câble d'après sa mesure (le plus fort des deux sens contre sa capacité), None si un chiffre manque."""
    if not meas or meas["ab"] is None or meas["ba"] is None or not meas["cap"]:
        return None
    try:
        return max(meas["ab"], meas["ba"]) / meas["cap"]
    except (OverflowError, ZeroDivisionError):
        return None


def _total(ports, flows):
    """Débit total : somme des ports mesurés, moins les échanges entre deux serveurs dont les deux ports sont mesurés (seuls
    ceux-là sont comptés deux fois), jamais négatif. Sans aucun port mesuré, pas de total (None). Un port sans mesure n'est pas
    couvert : le total ne le compte pas."""
    if not any(_measured(ports[h]) for h in SERVERS):
        return {"rate": None, "est": True}
    inner = sum(f["rate"] for f in flows if f["a"] in SERVERS and f["b"] in SERVERS and _measured(ports[f["a"]]) and _measured(ports[f["b"]]))
    return {"rate": int(max(0, sum(_port_rate(ports[h]) for h in SERVERS) - inner)), "est": True}


def _protos(flows, unattr):
    """Débit par protocole (chaque flux compté une fois), décroissant ; « na » (non attribué) en dernier s'il y en a."""
    acc = {}
    for f in flows:
        cur = acc.setdefault(f["proto"], [0, False])
        cur[0] += f["rate"]
        cur[1] = cur[1] or f["est"]
    out = [{"proto": p, "rate": r, "est": e} for p, (r, e) in sorted(acc.items(), key=lambda kv: (-kv[1][0], kv[0]))]
    na = sum(v for v in unattr.values() if v)
    if na > 0:
        out.append({"proto": "na", "rate": na, "est": False})
    return out


def _rank(flows, apps, off=()):
    """Classement : applications en marche (ce qui quitte la machine) et flux hôte ou lien, 12 au plus, rate > 0.
    Un flux dont un bout est un serveur injoignable (`off`) n'y figure pas : aucun chiffre pour une machine injoignable
    (sa piste est dessinée au repos), même si l'autre bout le mesure encore.
    Une application garde sa ligne (son débit est mesuré sur sa machine) ; son destinataire est son pair le plus fort hors
    conteneurs voisins et hors serveurs injoignables, ou aucun s'il n'en reste pas."""
    rows = []
    for app in apps:
        if app["state"] == "unmeasured" or app["rate"] is None:
            continue
        rate = app["out"] if app["out"] is not None else app["rate"]
        if rate <= 0:
            continue
        near = None
        for p in app["peers"]:
            if p["node"] != "voisins" and p["node"] not in off and (near is None or p["rate"] > near["rate"]):
                near = p
        rows.append({"kind": "app", "id": app["id"], "name": app["name"], "host": app["host"], "a": app["host"],
                     "b": near["node"] if near else None, "proto": near["proto"] if near else None, "rate": rate,
                     "est": app["est"] if app["out"] is not None else False, "inner": app["out"] is None})
    for f in flows:
        if f["kind"] in ("hote", "lien") and f["rate"] > 0 and f["a"] not in off and f["b"] not in off:
            rows.append({"kind": "flux", "id": f["id"], "name": None, "host": None, "a": f["a"], "b": f["b"],
                         "proto": f["proto"], "rate": f["rate"], "est": f["est"], "inner": False})
    rows.sort(key=lambda r: (-r["rate"], r["id"]))
    return rows[:12]


def _top(through):
    """Plus gros contributeur parmi des flux : application (ses flux additionnés) ou protocole ; None si rien ne passe."""
    groups = {}
    for f in through:
        key = ("app", f["host"], f["app"]) if f["app"] else ("proto", None, f["proto"])
        g = groups.setdefault(key, {"rate": 0, "est": False, "protos": {}})
        g["rate"] += f["rate"]
        g["est"] = g["est"] or f["est"]
        g["protos"][f["proto"]] = g["protos"].get(f["proto"], 0) + f["rate"]
    if not groups:
        return None
    kind, host, name = min(groups, key=lambda k: (-groups[k]["rate"], k[0], k[2]))
    g = groups[(kind, host, name)]
    proto = name if kind == "proto" else min(g["protos"], key=lambda p: (-g["protos"][p], p))
    return {"kind": kind, "name": name if kind == "app" else None, "host": host, "proto": proto, "rate": g["rate"], "est": g["est"]}


# --------------------------------------------------------------------------- lecture de l'état
_ATTACH = {}   # mémoire des rattachements {mac: {"via", "port"}} (spec du lot B, § 5.3) : tenue par inputs(), jamais vidée


def inputs():
    """Relevés déjà collectés, dans la forme attendue par `build` (seule lecture de `STATE` et de l'horloge du module).
    La clé `devices` (appareils à ranger, `lan.roster()`) est toujours fournie : la carte publiée a toujours ses îlots.

    Met à jour la mémoire des rattachements d'après les relevés déjà publiés du switch et du routeur (`cablage.attach_all`,
    `cablage.remember` : un rattachement connu remplace l'ancien, rien n'est retiré) et la fournit en copie (`attach`) ;
    `switch` est l'état du switch publié (`slow.switch`) ; `ap_macs` les MAC des nœuds répéteurs du routeur (tous ses nœuds
    autres que la box). Aucune lecture de machine : seulement les relevés déjà en mémoire."""
    # importés ici : le module reste pur à l'import (`lan` lit le registre des appareils en se chargeant)
    from . import lan, switch, wifi
    t = time.time()
    roster = lan.roster()
    cablage.remember(_ATTACH, cablage.attach_all(roster, switch.snapshot(t), wifi.snapshot(t)))
    live = lambda k: STATE.get("live", k)   # noqa: E731
    return {"t": t, "devices": roster, "homelab": live("homelab"), "nas": live("nas"), "clawhost": live("clawhost"),
            "homelab_peers": live("homelab_peers"), "nas_peers": live("nas_peers"),
            "homelab_containers": live("homelab_containers"), "nas_containers": live("nas_containers"),
            "conntrack": live("nas_conntrack"), "latency": live("latency"),
            "speedtest": STATE.get("slow", "speedtest"), "host_links": STATE.get("slow", "host_links"),
            "links": _dict(STATE.get("slow", "homepage_links")).get("links"),
            "topology": STATE.get("derived", "topology"),
            "attach": dict(_ATTACH), "switch": STATE.get("slow", "switch"),
            "ap_macs": sorted(m for m, lab in _dict(wifi.node_macs()).items() if isinstance(m, str) and lab != cablage.BOX)}


# --------------------------------------------------------------------------- carte
def build(inp):
    """Carte des flux à partir des relevés (toutes les clés de `inp` sont facultatives). Voir l'en-tête du module."""
    inp = _dict(inp)
    topo = _dict(inp.get("topology"))
    live = {h: _dict(inp.get(h)) for h in SERVERS}
    hl, nas, claw = live["homelab"], live["nas"], live["clawhost"]
    vps_up = _dict(_dict(topo.get("nodes")).get("vps")).get("up")
    ups = {"homelab": bool(hl) and not hl.get("down"), "nas": bool(nas) and not nas.get("down"),
           "clawhost": claw.get("up") is True, "vps": vps_up if isinstance(vps_up, bool) else None}
    off = {h for h in SERVERS if ups[h] is False}
    # un serveur injoignable : ses relevés restés en mémoire sont ignorés, ainsi que les arêtes qui partent de lui
    edges = [e for e in _list(topo.get("edges")) if isinstance(e, dict) and e.get("from") not in off]

    # appareils du réseau local, rangés en îlots (clé `devices` absente ou abîmée : aucun îlot) ; ceux qui sont dessinés comme
    # objets (adresse d'un nœud, nœud répéteur du routeur) n'y entrent pas
    isl = islets(inp.get("devices"), inp.get("t"), _drawn(inp.get("devices"), inp.get("ap_macs")))
    isl_of = {d["id"]: i["id"] for i in isl for d in i["devices"]}
    # câbles des pièces (rattachements mémorisés de tous leurs appareils) et câble que prend chaque appareil : le sien s'il est
    # connu, celui « chemin à confirmer » d'une pièce sans rattachement connu, sinon aucun (pas dessiné, arbitrage 3)
    attach = _dict(inp.get("attach"))
    cables = cablage.room_cables(isl, attach)
    via_of = {}
    for dev, iid in isl_of.items():
        c = cables.get(iid) or {"vias": ["box"], "unsure": True}
        mine = _dict(attach.get(dev)).get("via")
        via_of[dev] = "box" if c["unsure"] else (mine if mine in c["vias"] else None)
    dev_of, pc = {}, None            # adresse → appareil ; appareil du PC fixe
    for d in sorted((d for i in isl for d in i["devices"]), key=lambda d: (not d["alive"], d["id"])):
        # deux appareils à la même adresse : celui qui est présent, puis le plus petit identifiant
        if d["ip"]:
            dev_of.setdefault(d["ip"], d["id"])
        if d["infra"] == "pc" and pc is None:
            pc = d["id"]
    # pistes : le squelette, puis les câbles de chaque pièce (îlot en bout b, rattachements dans l'ordre switch, box, répéteur)
    track_ends = SKELETON + tuple((v, i["id"]) for i in isl for v in (cables.get(i["id"]) or {"vias": ["box"]})["vias"])
    unsure = {("box", i["id"]) for i in isl if (cables.get(i["id"]) or {"unsure": True})["unsure"]}
    segments = set(track_ends) | {(b, a) for a, b in track_ends}
    dlinks = {}                      # appareil → {(machine, protocole, application): [ab, ba, estimé]}

    def dlink(dev, host, proto, app, fab, fba, est):
        cur = dlinks.setdefault(dev, {}).setdefault((host, proto, app), [0, 0, False])
        cur[0] += fab
        cur[1] += fba
        cur[2] = cur[2] or est

    # switch : débits des ports allumés (octets/s vus du switch, None si le relevé n'est pas frais) et port de chaque objet
    now = _numornone(inp.get("t"))
    rates = cablage.switch_rates(inp.get("switch"), now)
    swp = _switch_ports(inp.get("devices"), rates)

    # ports des serveurs : capacité = vitesse négociée par leur carte réseau (`host_links`), 1 Gb/s si elle n'est pas connue
    speeds = {h: _numornone(_dict(_dict(inp.get("host_links")).get(h)).get("speed_mbps")) for h in SERVERS}
    ports = {}
    for h in SERVERS:
        cap = round(speeds[h] * 125_000) if speeds[h] and speeds[h] > 0 else PORT_CAPACITY
        e = next((e for e in edges if e.get("from") == "box" and e.get("to") == h and e.get("kind") == "uplink"), None)
        if e is None or h in off:
            ports[h] = {"rx": None, "tx": None, "cap": cap, "load": None, "state": None, "est": False}
            continue
        rx, tx = round(_num(e.get("ab"))), round(_num(e.get("ba")))
        try:
            load = max(rx, tx) / cap
        except OverflowError:
            load = None
        ports[h] = {"rx": rx, "tx": tx, "cap": cap, "load": load, "state": load_state(load), "est": bool(e.get("estimated"))}
    # clawhost : son port du switch, s'il est frais dans les deux sens, remplace l'estimation d'aujourd'hui (spec du lot B,
    # § 6) ; injoignable, il reste sans chiffre
    claw_sw = False
    r = rates.get(swp["clawhost"]) if "clawhost" in swp else None
    if "clawhost" not in off and r is not None and r["rx"] is not None and r["tx"] is not None:
        rx, tx = r["tx"], r["rx"]                      # vu de clawhost : reçu = émis par le switch
        try:
            load = max(rx, tx) / r["cap"]
        except OverflowError:
            load = None
        ports["clawhost"] = {"rx": rx, "tx": tx, "cap": r["cap"], "load": load, "state": load_state(load), "est": False}
        claw_sw = True

    # flux des sockets hôte : {(a, b, rattachement): {proto: [ab, ba]}} (rattachement : None hors des îlots)
    acc = {}
    peers = {h: _dict(inp.get(h + "_peers")) for h in ("homelab", "nas") if h not in off}
    h_nas = n_hl = None
    for host, plist in peers.items():
        for ip, peer in plist.items():
            node, via = node_of(ip, host), None
            if node in ("voisins", "autre"):
                continue
            if host == "homelab" and node == "nas":
                h_nas = _pbytes(peer)
                continue
            if host == "nas" and node == "homelab":
                n_hl = _pbytes(peer)
                continue
            if node == "lan":
                d = dev_of.get(ip)
                if d is None:        # adresse qu'aucun appareil connu ne porte : rien de dessiné, reste dans le non attribué
                    continue
                for proto, (fab, fba) in _by_proto(_pbytes(peer), {}).items():
                    dlink(d, host, proto, None, fab, fba, False)
                node, via = isl_of[d], via_of[d]
                if via is None:      # sans câble connu dans une pièce qui en a : pas dessiné, son lien d'appareil reste
                    continue
            _by_proto(_pbytes(peer), acc.setdefault((host, node, via), {}))
    if h_nas is not None or n_hl is not None:
        # homelab ⇄ NAS vu des deux côtés : par port, le plus fort des deux relevés
        h_nas, n_hl = h_nas or {}, n_hl or {}
        merged = {}
        for port in list(h_nas) + [p for p in n_hl if p not in h_nas]:
            ho, hi = h_nas.get(port, [0, 0])
            no, ni = n_hl.get(port, [0, 0])
            merged[port] = [max(ho, ni), max(hi, no)]
        _by_proto(merged, acc.setdefault(("homelab", "nas", None), {}))

    flows = []
    isl_ids = {i["id"] for i in isl}

    def add(kind, a, b, proto, fab, fba, est, app=None, via=None):
        """Flux dessiné sur le chemin unique de l'arbre (arc Tailscale : [a, b]) ; chemin vide ou hors pistes : rejeté."""
        fab, fba = round(_num(fab)), round(_num(fba))
        if fab + fba <= 0:
            return
        via = via if b in isl_ids else None
        path = [a, b] if b in TUNNEL else cablage.route(a, b, via)
        if len(path) < 2 or any((p, q) not in segments for p, q in zip(path, path[1:])):
            return
        dest = f"{b}@{via}" if via else b
        fid = f"a:{a}:{app}>{dest}:{proto}" if app else f"{kind[0]}:{a}>{dest}:{proto}"
        flows.append({"id": fid, "kind": kind, "host": a if app else None, "app": app, "a": a, "b": b, "via": via,
                      "path": path, "proto": proto, "ab": fab, "ba": fba, "rate": fab + fba, "est": est})

    for (a, b, via), protos in acc.items():
        for proto, (fab, fba) in protos.items():
            add("hote", a, b, proto, fab, fba, False, via=via)
    # liens repris de la topologie : Tailscale vu du homelab (l'arête NAS → Home Assistant de l'ancienne VM n'en donne plus)
    links = {}
    for e in edges:
        if e.get("from") != "homelab" or e.get("kind") != "tailscale" or not isinstance(e.get("to"), str):
            continue
        proto = e.get("proto") if isinstance(e.get("proto"), str) and e.get("proto") else "tcp"
        via = None
        if e["to"] != "pc":
            b = e["to"]
        elif pc is not None:         # le PC fixe : l'îlot de l'appareil qui le représente, par le câble de son rattachement
            dlink(pc, "homelab", proto, None, _num(e.get("ab")), _num(e.get("ba")), bool(e.get("estimated")))
            b, via = isl_of[pc], via_of[pc]
            if via is None:          # sans câble connu dans une pièce qui en a : pas dessiné, son lien d'appareil reste
                continue
        else:                        # aucun appareil n'est le PC fixe : pas dessiné
            continue
        cur = links.setdefault((e["from"], b, via, proto), [0, 0, False])
        cur[0] += _num(e.get("ab"))
        cur[1] += _num(e.get("ba"))
        cur[2] = cur[2] or bool(e.get("estimated"))
    for (a, b, via, proto), (fab, fba, est) in links.items():
        add("lien", a, b, proto, fab, fba, est, via=via)
    # applications : flux estimés des conteneurs (et part de chaque appareil)
    apps, aflows, alinks = _apps(inp, ups, dev_of, isl_of, via_of)
    for host, app, b, proto, fab, fba, est, via in aflows:
        add("app", host, b, proto, fab, fba, est, app, via)
    for dev, host, app, proto, fab, fba, est in alinks:
        dlink(dev, host, proto, app, fab, fba, est)
    flows.sort(key=lambda f: f["id"])

    # fibre : ce qui va vers Internet ou en vient, contre le dernier test de débit
    rx = sum(f["ba"] for f in flows if f["b"] == "internet")
    tx = sum(f["ab"] for f in flows if f["b"] == "internet")
    st = _dict(inp.get("speedtest"))
    down, upl = _num(st.get("download")), _num(st.get("upload"))
    fibre = {"rx": rx, "tx": tx, "cap_rx": None, "cap_tx": None, "load": None, "state": None, "est": True}
    if down > 0 and upl > 0:
        fibre["cap_rx"], fibre["cap_tx"] = down / 8, upl / 8
        fibre["load"] = max(rx / fibre["cap_rx"], tx / fibre["cap_tx"])
        fibre["state"] = load_state(fibre["load"])
    ports["fibre"] = fibre
    for h in SERVERS:
        ports[h]["top"] = _top([f for f in flows if h in f["path"]]) if _measured(ports[h]) else None
    fibre["top"] = _top([f for f in flows if f["b"] == "internet"])
    unattr = _unattributed(ports, flows)

    # pistes : brins par protocole, dans le sens de la piste ; mesure, ports du switch et charge de chaque câble (spec du lot B,
    # § 6) ; brin gris « non attribué » en dernier sur un câble mesuré
    homes = {i["id"]: {d["id"] for d in i["devices"]} for i in isl}
    fibre_known = ups["homelab"] or ups["nas"]   # la fibre est estimée d'après leurs sockets : sans eux, rien n'est connu
    tracks = []
    for a, b in track_ends:
        strands = {}
        for f in flows:
            for p, q in zip(f["path"], f["path"][1:]):
                if (p, q) == (a, b):
                    sab, sba = f["ab"], f["ba"]
                elif (q, p) == (a, b):
                    sab, sba = f["ba"], f["ab"]
                else:
                    continue
                s = strands.setdefault(f["proto"], {"proto": f["proto"], "ab": 0, "ba": 0, "est": False})
                s["ab"] += sab
                s["ba"] += sba
                s["est"] = s["est"] or f["est"]
        sl = sorted(strands.values(), key=lambda s: (-(s["ab"] + s["ba"]), s["proto"]))
        meas, nums, load = None, [], None    # sans mesure (Wi-Fi, câble de la box, arc Tailscale) : « non mesuré »
        if (a, b) == ("internet", "box"):
            meas = {"src": "fibre", "ab": fibre["rx"] if fibre_known else None, "ba": fibre["tx"] if fibre_known else None,
                    "cap": None, "est": True}    # deux capacités (descendante, montante) : voir ports.fibre
            load = fibre["load"] if fibre_known else None
        elif (a, b) in _SERVER_CABLES:
            port = ports[b]
            meas = {"src": "switch" if b == "clawhost" and claw_sw else "port", "ab": port["rx"], "ba": port["tx"], "cap": port["cap"],
                    "est": port["est"]}
            load, nums = port["load"], [swp[b]] if b in swp else []
        elif (a, b) in _SWITCH_CABLES:
            n = swp.get(_SWITCH_CABLES[(a, b)])
            nums = [n] if n is not None else []
            meas = _switch_meas(a, b, rates.get(n) if n is not None else None)
            load = _meas_load(meas)
        elif a == "switch" and b in homes:
            # câble d'une pièce : mesuré seulement s'il a un seul port et qu'on n'y voit que des appareils de la pièce
            nums = list((cables.get(b) or {}).get("ports") or [])
            r = rates.get(nums[0]) if len(nums) == 1 else None
            if len(nums) == 1 and (r is None or set(r["macs"]) <= homes[b]):
                meas = _switch_meas(a, b, r)
                load = _meas_load(meas)
        if meas is not None:
            if (a, b) in _SERVER_CABLES:     # attribué : les flux dont le chemin contient le serveur (arbitrage 6)
                att_ab, att_ba, att_est = _toward(b, flows)
            else:                            # attribué : les brins des flux qui empruntent le câble
                att_ab, att_ba, att_est = sum(s["ab"] for s in sl), sum(s["ba"] for s in sl), any(s["est"] for s in sl)
            na = cablage.na_strand(meas, att_ab, att_ba, meas["est"] or att_est)
            if na is not None:
                sl.append(na)
        tab, tba = sum(s["ab"] for s in sl), sum(s["ba"] for s in sl)
        tracks.append({"id": f"{a}-{b}", "a": a, "b": b, "ab": tab, "ba": tba, "rate": tab + tba,
                       "est": any(s["est"] for s in sl), "load": load, "state": load_state(load), "strands": sl,
                       "meas": meas, "ports": nums, "unsure": (a, b) in unsure})

    # nœuds
    latency = _dict(inp.get("latency"))
    nodes = {}
    for nid in NODES:
        n = {"label": LABELS[nid], "kind": KINDS[nid], "up": ups.get(nid)}
        if nid in SERVERS:
            p = ports[nid]
            n["rate"] = None if p["rx"] is None else p["rx"] + p["tx"]
            n["est"] = p["est"]
        else:
            through = [f for f in flows if nid in f["path"]]
            n["rate"] = sum(f["rate"] for f in through)
            n["est"] = any(f["est"] for f in through)
        if nid in SERVERS and nid not in off:   # injoignable : ni processeur, ni mémoire, ni température, ni conteneurs
            src = live[nid] if nid != "clawhost" else _dict(claw.get("metrics"))
            for k in ("cpu", "mem"):
                v = _numornone(src.get(k))
                if v is not None:
                    n[k] = v
        if nid == "homelab" and nid not in off:
            temp = _numornone(_dict(hl.get("temps")).get("cpu"))
            if temp is not None and temp > 0:
                n["temp"] = temp
        if nid in ("homelab", "nas") and nid not in off:
            conts = [c for c in _list(inp.get(nid + "_containers")) if isinstance(c, dict)]
            if conts:
                n["containers"] = sum(1 for c in conts if c.get("state") == "running")
        if nid in PINGED:
            lat = _dict(latency.get(nid))
            for k in ("ms", "loss"):
                v = _numornone(lat.get(k))
                if v is not None:
                    n[k] = v
        nodes[nid] = n

    # îlots et appareils : un appareil vu en train d'échanger est présent, même si l'inventaire le dit absent. Débit d'un îlot :
    # ses flux dessinés, plus le trafic avec les serveurs de ses appareils au chemin inconnu (pas dessinés, arbitrage 3 ; même
    # source que leurs liens d'appareil) : l'îlot est alors estimé et compte ces appareils (`hidden`). Le même débit, par
    # serveur (`peers`, pour « Parle avec ») : flux dessinés par machine d'origine, liens des appareils au chemin inconnu par
    # machine ; sa somme est toujours le débit de l'îlot
    devices = []
    for i in isl:
        through = [f for f in flows if f["b"] == i["id"]]
        peers = {}
        for f in through:
            peers[f["a"]] = peers.get(f["a"], 0) + f["rate"]
        n = {"label": i["label"], "kind": "islet", "group": i["group"], "up": None, "rate": sum(f["rate"] for f in through),
             "est": any(f["est"] for f in through), "present": 0, "total": len(i["devices"]), "hidden": 0}
        for d in i["devices"]:
            links = []
            for (host, proto, app), (fab, fba, est) in dlinks.get(d["id"], {}).items():
                fab, fba = round(_num(fab)), round(_num(fba))
                if fab + fba > 0:
                    links.append({"host": host, "proto": proto, "app": app, "ab": fab, "ba": fba, "rate": fab + fba, "est": est})
            links.sort(key=lambda x: (-x["rate"], x["host"], x["proto"], x["app"] or ""))
            rate, mine = sum(x["rate"] for x in links), _dict(attach.get(d["id"]))
            present = d["alive"] or rate > 0
            n["present"] += present
            if via_of[d["id"]] is None and rate > 0:   # au chemin inconnu dans une pièce à câbles connus : compté, non dessiné
                n["hidden"] += 1
                n["rate"] += rate
                n["est"] = True
                for x in links:
                    peers[x["host"]] = peers.get(x["host"], 0) + x["rate"]
            devices.append({"id": d["id"], "name": d["name"], "icon": d["icon"], "cat": d["cat"], "room": d["room"],
                            "islet": i["id"], "present": present, "conn": d["conn"], "ap": d["ap"], "ms": d["ms"], "rate": rate,
                            "via": mine.get("via") if mine.get("via") in cablage.VIAS else "",
                            "port": mine["port"] if isinstance(mine.get("port"), int) and not isinstance(mine["port"], bool) else None,
                            "est": any(x["est"] for x in links), "links": links})
        n["peers"] = dict(sorted(peers.items()))
        nodes[i["id"]] = n

    waiting = not any((ports[h]["rx"] or 0) + (ports[h]["tx"] or 0) > 0 for h in SERVERS)
    return {"t": float(now) if now is not None else 0.0, "waiting": waiting, "nodes": nodes, "ports": ports, "flows": flows,
            "tracks": tracks, "apps": apps, "unattributed": unattr, "total": _total(ports, flows), "protos": _protos(flows, unattr),
            "rank": _rank(flows, apps, off), "devices": devices, "present": sum(nodes[i["id"]]["present"] for i in isl),
            "switch": cablage.switch_block(inp.get("switch"), now)}


# --------------------------------------------------------------------------- îlots du réseau local
def _text(x):
    return x.strip() if isinstance(x, str) else ""


def _device(x):
    """Appareil du réseau local sous forme normalisée, ou None si l'entrée n'a pas d'identifiant (adresse MAC) lisible."""
    x = _dict(x)
    mac = x.get("mac")
    if not isinstance(mac, str) or not mac.strip():
        return None
    cat = x.get("cat")
    conn = x.get("conn")
    icon = x.get("icon")
    ip = x.get("ip")
    infra = x.get("infra")
    ap = x.get("ap")
    return {"id": mac, "ip": ip if isinstance(ip, str) else "", "name": _text(x.get("name")) or "Appareil inconnu",
            "icon": icon if isinstance(icon, str) and icon else "unknown", "cat": cat if cat in FAMILIES else "Autres",
            "room": _text(x.get("room")), "alive": x.get("alive") is True, "infra": infra if isinstance(infra, str) else None,
            "conn": conn if conn in _BOTH else "", "ms": _numornone(x.get("ms")),
            "ap": ap if isinstance(ap, str) and 0 < len(ap) <= 32 else ""}


def _sort_key(label):
    """Ordre alphabétique sans tenir compte de la casse ni des accents ; l'écriture brute départage."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", label) if not unicodedata.combining(c))
    return (plain.casefold(), label)


def _by_name(devs):
    return sorted(devs, key=lambda d: (d["name"].casefold(), d["id"]))


def _drawn(devices, ap_macs):
    """Identifiants des appareils de l'inventaire dessinés comme objets, donc hors des îlots : ceux dont l'adresse est celle
    d'un nœud de la carte (switch, Home Assistant — ses deux fiches —, routeur, serveurs : la place dit qui c'est, jamais le
    nom) et les nœuds répéteurs du routeur (`ap_macs` : MAC des nœuds autres que la box)."""
    out = {m for m in _list(ap_macs) if isinstance(m, str)}
    for raw in _list(devices):
        d = _device(raw)
        if d is not None and d["ip"] and node_of(d["ip"], None) in _BY_ADDRESS:
            out.add(d["id"])
    return frozenset(out)


def islets(devices, now, skip=frozenset()):
    """Range les appareils du réseau local dans six îlots au plus (une pièce, une famille, « Sans pièce » ou « Le reste de la
    maison »). Pure : ne lève jamais d'exception. Les identifiants `lan1` … `lan6` désignent des emplacements ; la composition
    ne dépend ni de l'ordre des entrées, ni de la présence des appareils (seul le tri sans pièce lit `alive` et `last_seen`).

    - Les machines déjà dessinées (`infra` dans MACHINES) n'entrent dans aucun îlot ; le PC fixe (`pc`) est un appareil comme les autres.
    - Les appareils dont l'identifiant est dans `skip` (dessinés comme objets : switch, répéteur, voir `_drawn`) non plus.
    - Une pièce garde tous ses appareils, présents ou non. Deux écritures égales à la casse près sont la même pièce.
    - Sans pièce : gardé s'il est présent ou vu dans les dernières 24 h, puis rangé par famille.
    - Trop d'îlots : les pièces, puis une seule dalle « Sans pièce » ; et si les pièces seules ne tiennent pas, les cinq pièces les
      plus fournies et « Le reste de la maison ».
    """
    t = _numornone(now)
    skip = frozenset(x for x in skip if isinstance(x, str)) if isinstance(skip, (set, frozenset, list, tuple)) else frozenset()
    seen = set()
    rooms = {}                       # écriture de la pièce sans la casse → appareils
    loose = []                       # appareils sans pièce gardés
    for raw in _list(devices):
        d = _device(raw)
        if d is None or d["id"] in seen:
            continue
        seen.add(d["id"])
        if d["infra"] in MACHINES or d["id"] in skip:
            continue
        if d["room"]:
            rooms.setdefault(d["room"].casefold(), []).append(d)
            continue
        ls = _numornone(_dict(raw).get("last_seen"))
        if d["alive"] or (t is not None and ls is not None and t - ls <= ISLET_RECENT):
            loose.append(d)
    # une pièce : (libellé, appareils) ; le libellé est la plus petite des écritures
    named = sorted(((min(d["room"] for d in ds), ds) for ds in rooms.values()), key=lambda r: _sort_key(r[0]))
    fams = [(f, [d for d in loose if d["cat"] == f]) for f in FAMILIES]
    fams = [(f, ds) for f, ds in fams if ds]
    r, u = len(named), 1 if loose else 0
    out = [(label, "room", ds) for label, ds in named]
    if r + u > ISLET_MAX:
        # cinq pièces les plus fournies (à égalité, l'ordre alphabétique), puis tout le reste
        top = sorted(range(r), key=lambda i: (-len(named[i][1]), i))[:ISLET_MAX - 1]
        keep = set(top)
        rest = [d for i, (_, ds) in enumerate(named) if i not in keep for d in ds] + loose
        out = [out[i] for i in sorted(keep)] + [("Le reste de la maison", "rest", rest)]
    elif r + len(fams) <= ISLET_MAX:
        out += [(f, "family", ds) for f, ds in fams]
    elif loose:
        out.append(("Sans pièce", "none", loose))
    return [{"id": f"lan{n}", "label": label, "group": group, "devices": _by_name(ds)}
            for n, (label, group, ds) in enumerate(out, 1)]
