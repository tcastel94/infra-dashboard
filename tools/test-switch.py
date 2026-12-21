#!/usr/bin/env python3
"""Tests du client SNMP v2c en lecture seule (infradash/snmp.py), sur des trames écrites à la main et un faux agent.
Aucune machine contactée hors 127.0.0.1 (faux agent UDP du test), MAC fictives (02:00:00:00:00:NN),
adresses IP de documentation (192.0.2.x), communauté d'exemple.

@author : Jeff Pomponne

Lancer :  python3 -I tools/test-switch.py
Sortie :  une ligne par test, code retour 1 au premier échec (utilisable comme test de non-régression).
"""
import os
import random
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infradash import snmp  # noqa: E402

NB = [0]   # nombre de contrôles passés


def check(name, cond):
    NB[0] += 1
    print(("ok    " if cond else "ÉCHEC ") + name)
    if not cond:
        sys.exit(1)


# ---------------------------------------------------------------- petits outils de test (indépendants du module)
def tlv(tag, contenu):
    """Fabrique un octet d'étiquette + longueur (courte ou longue) + contenu."""
    n = len(contenu)
    if n < 128:
        lg = bytes([n])
    else:
        nb = (n.bit_length() + 7) // 8
        lg = bytes([0x80 | nb]) + n.to_bytes(nb, "big")
    return bytes([tag]) + lg + contenu


def oid_tlv(t):
    """OID en TLV, écrit à part du module."""
    def b128(v):
        out = [v & 0x7F]
        v >>= 7
        while v:
            out.append(0x80 | (v & 0x7F))
            v >>= 7
        return bytes(reversed(out))
    corps = b128(40 * t[0] + t[1]) + b"".join(b128(x) for x in t[2:])
    return tlv(0x06, corps)


def vb(oid, valeur_tlv):
    return tlv(0x30, oid_tlv(oid) + valeur_tlv)


def reponse(varbinds, rid=1, version=1, pdu=0xA2, es=0, ei=0, comm=b"exemple"):
    corps = (tlv(0x02, rid.to_bytes(4, "big", signed=True)) + tlv(0x02, bytes([es])) + tlv(0x02, bytes([ei]))
             + tlv(0x30, b"".join(varbinds)))
    return tlv(0x30, tlv(0x02, bytes([version])) + tlv(0x04, comm) + tlv(pdu, corps))


def une(valeur_tlv, oid=(1, 3, 6, 1, 2, 1, 1, 3, 0), **kw):
    """Réponse à une seule liaison : décodée, renvoie la valeur."""
    r = snmp.decode_response(reponse([vb(oid, valeur_tlv)], **kw))
    return r["varbinds"][0][1] if r else "REFUSÉ"


def lire_requete(data):
    """Identifiant de requête d'une requête reçue par le faux agent UDP."""
    pos = 2 if data[1] < 128 else 2 + (data[1] & 0x7F)
    for _ in range(2):                      # version, communauté
        pos += 2 + data[pos + 1]
    pos += 2 if data[pos + 1] < 128 else 2 + (data[pos + 1] & 0x7F)   # étiquette du PDU + longueur
    return int.from_bytes(data[pos + 2:pos + 2 + data[pos + 1]], "big", signed=True)


# ---------------------------------------------------------------- agent simulé (interrogé sans réseau)
class FakeAgent:
    """Répond comme un switch : table {oid: valeur}, et `order` pour rejouer un GetNext qui renvoie en désordre."""

    def __init__(self, table, order=None):
        self.table = dict(table)
        self.order = list(order) if order else None
        self.appels = 0

    def _next(self, oid):
        if self.order and oid in self.order:
            i = self.order.index(oid)
            if i + 1 < len(self.order):
                nxt = self.order[i + 1]
                return nxt, self.table[nxt]
            cands = sorted(k for k in self.table if k > oid and k not in self.order)
        else:
            cands = sorted(k for k in self.table if k > oid)
            if cands and self.order and cands[0] in self.order:
                cands = [self.order[0]]
        if cands:
            return cands[0], self.table[cands[0]]
        return oid, snmp.END_OF_MIB

    def query(self, kind, oids):
        self.appels += 1
        if kind == "get":
            vbs = [(o, self.table.get(o, snmp.NO_SUCH_INSTANCE)) for o in oids]
        else:
            vbs = [self._next(o) for o in oids]
        return {"request_id": 0, "error_status": 0, "error_index": 0, "varbinds": vbs}


class FauxUDP:
    """Faux agent SNMP sur 127.0.0.1 (port libre, fil séparé). mode : ok | parasite | muet | tronque."""

    def __init__(self, mode):
        self.mode = mode
        self.recus = 0
        self.stop = threading.Event()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self.fil = threading.Thread(target=self._boucle, daemon=True)
        self.fil.start()

    def _boucle(self):
        while not self.stop.is_set():
            try:
                data, adr = self.sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                return
            self.recus += 1
            rid = lire_requete(data)
            bonne = reponse([vb((1, 3, 6, 1, 2, 1, 1, 3, 0), tlv(0x43, (12345).to_bytes(2, "big")))], rid=rid)
            if self.mode == "ok":
                self.sock.sendto(bonne, adr)
            elif self.mode == "parasite":
                self.sock.sendto(reponse([vb((1, 3, 6, 1, 2, 1, 1, 3, 0), tlv(0x43, b"\x01"))], rid=rid + 1), adr)
                self.sock.sendto(bonne, adr)
            elif self.mode == "tronque":
                self.sock.sendto(bonne[:10], adr)

    def fermer(self):
        self.stop.set()
        self.fil.join(2)
        self.sock.close()


# ---------------------------------------------------------------- requêtes : seules Get et GetNext existent
REQ = bytes.fromhex("30 29 02 01 01 04 06 70 75 62 6c 69 63 a1 1c 02 02 04 d2 02 01 00 02 01 00 30 10 30 0e 06 0a 2b 06 01 02 01 11 04 03 01 02 05 00")
check("requête GetNext : octets exacts", snmp.encode_request("next", "public", [(1, 3, 6, 1, 2, 1, 17, 4, 3, 1, 2)], 1234) == REQ)
check("requête Get : étiquette 0xA0", snmp.encode_request("get", "public", [(1, 3, 6, 1, 2, 1, 1, 3, 0)], 7)[13] == 0xA0)
check("aucune autre requête possible", set(snmp._PDU.values()) == {0xA0, 0xA1})
src = open(snmp.__file__, encoding="utf-8").read().lower()
check("aucune SetRequest dans le module", "0xa3" not in src and "\\xa3" not in src)
for mauvais in ("set", "bulk", ""):
    try:
        snmp.encode_request(mauvais, "public", [(1, 3, 6, 1)], 1)
        ok = False
    except ValueError:
        ok = True
    check(f"requête « {mauvais} » refusée (ValueError)", ok)

check("constantes d'exception", (snmp.NO_SUCH_OBJECT, snmp.NO_SUCH_INSTANCE, snmp.END_OF_MIB)
      == ("noSuchObject", "noSuchInstance", "endOfMibView"))

# OID à grands sous-identifiants (octet de MAC 236, valeur 2³²-1) : codage exact, puis aller-retour par une réponse
OID_MAC = (1, 3, 6, 1, 2, 1, 17, 4, 3, 1, 2, 2, 0, 0, 0, 0, 236)
OID_MAC_HEX = bytes.fromhex("06 11 2b 06 01 02 01 11 04 03 01 02 02 00 00 00 00 81 6c")
OID_GROS = (1, 3, 4294967295)
OID_GROS_HEX = bytes.fromhex("06 06 2b 8f ff ff ff 7f")
check("OID de MAC (octet 236) : octets exacts", oid_tlv(OID_MAC) == OID_MAC_HEX
      and OID_MAC_HEX in snmp.encode_request("get", "exemple", [OID_MAC], 5))
check("OID 2³²-1 : octets exacts", oid_tlv(OID_GROS) == OID_GROS_HEX
      and OID_GROS_HEX in snmp.encode_request("get", "exemple", [OID_GROS], 5))
r = snmp.decode_response(reponse([vb(OID_MAC, b"\x05\x00"), vb(OID_GROS, b"\x05\x00")], rid=77))
check("OID à grands sous-identifiants relus", r and [v[0] for v in r["varbinds"]] == [OID_MAC, OID_GROS])
check("requête : plusieurs OID, identifiant négatif ou grand",
      snmp.encode_request("get", "exemple", [(1, 3, 6, 1), (1, 3, 6, 2)], 2**31 - 1)[2:5] == b"\x02\x01\x01")

# ---------------------------------------------------------------- décodage des valeurs
check("réponse : champs d'en-tête", r["request_id"] == 77 and r["error_status"] == 0 and r["error_index"] == 0)
check("Counter32 2³²-1", une(bytes.fromhex("41 05 00 ff ff ff ff")) == 4294967295)
check("INTEGER -1", une(bytes.fromhex("02 01 ff")) == -1)
check("INTEGER 128 (deux octets)", une(bytes.fromhex("02 02 00 80")) == 128)
check("TimeTicks", une(bytes.fromhex("43 02 30 39")) == 12345)
check("Gauge32", une(bytes.fromhex("42 04 3b 9a ca 00")) == 1000000000)
check("Counter64 2⁶⁴-1", une(bytes.fromhex("46 09 00 ff ff ff ff ff ff ff ff")) == 2**64 - 1)
check("IpAddress", une(bytes.fromhex("40 04 c0 00 02 01")) == "192.0.2.1")
check("OCTET STRING", une(tlv(0x04, b"Port 1")) == b"Port 1" and isinstance(une(tlv(0x04, b"x")), bytes))
check("NULL", une(b"\x05\x00") is None)
check("type inconnu → None", une(tlv(0x44, b"ab")) is None)
check("OID en valeur", une(oid_tlv((1, 3, 6, 1, 4, 1))) == (1, 3, 6, 1, 4, 1))
check("noSuchObject", une(bytes.fromhex("80 00")) == snmp.NO_SUCH_OBJECT)
check("noSuchInstance", une(bytes.fromhex("81 00")) == snmp.NO_SUCH_INSTANCE)
check("endOfMibView", une(bytes.fromhex("82 00")) == snmp.END_OF_MIB)
check("longueur longue 0x81 (200 octets)", une(tlv(0x04, b"a" * 200)) == b"a" * 200)
check("longueur longue 0x82 (300 octets)", une(tlv(0x04, b"b" * 300)) == b"b" * 300)
check("erreur : champs error_status / error_index",
      snmp.decode_response(reponse([vb((1, 3, 6, 1), b"\x05\x00")], es=2, ei=1))["error_status"] == 2)

# ---------------------------------------------------------------- trames refusées : None, jamais d'exception
bonne = reponse([vb((1, 3, 6, 1, 2, 1, 1, 3, 0), tlv(0x43, b"\x30\x39"))])
check("trame valide lisible", snmp.decode_response(bonne) is not None)
check("trame vide refusée", snmp.decode_response(b"") is None)
check("trame tronquée à chaque longueur refusée", all(snmp.decode_response(bonne[:n]) is None for n in range(1, len(bonne))))
check("longueur indéfinie refusée", snmp.decode_response(b"\x30\x80" + bonne[2:]) is None)
check("version 0 (SNMP v1) refusée", snmp.decode_response(reponse([], version=0)) is None)
check("version 3 refusée", snmp.decode_response(reponse([], version=3)) is None)
check("étiquette 0xA0 à la place de 0xA2 refusée", snmp.decode_response(reponse([], pdu=0xA0)) is None)
check("étiquette 0xA1 à la place de 0xA2 refusée", snmp.decode_response(reponse([], pdu=0xA1)) is None)
check("étiquette 0xA3 à la place de 0xA2 refusée", snmp.decode_response(reponse([], pdu=0xA3)) is None)
check("octets en trop refusés", snmp.decode_response(bonne + b"\x00") is None)
check("IpAddress de 3 octets refusée", snmp.decode_response(reponse([vb((1, 3), tlv(0x40, b"\xc0\x00\x02"))])) is None)
check("OID vide refusé", snmp.decode_response(reponse([tlv(0x30, tlv(0x06, b"") + b"\x05\x00")])) is None)
check("sous-identifiant inachevé refusé", snmp.decode_response(reponse([tlv(0x30, tlv(0x06, b"\x2b\x81") + b"\x05\x00")])) is None)
alea = random.Random(20261221)
hasard = [bytes(alea.randrange(256) for _ in range(alea.randrange(0, 80))) for _ in range(200)]
check("200 trames au hasard : None, sans exception", all(snmp.decode_response(t) is None for t in hasard))
mutes = []
for _ in range(300):                         # trame valide abîmée d'un octet : lisible ou None, jamais d'exception
    b = bytearray(bonne)
    b[alea.randrange(len(b))] = alea.randrange(256)
    mutes.append(bytes(b))
res = [snmp.decode_response(t) for t in mutes]
check("300 trames abîmées d'un octet : dict ou None, sans exception", all(x is None or isinstance(x, dict) for x in res))

# ---------------------------------------------------------------- walk
RACINE = (1, 3, 6, 1, 2, 1, 2, 2, 1, 2)
DEHORS = {(1, 3, 6, 1, 2, 1, 2, 2, 1, 3, 1): 6}      # première ligne hors de la racine
t16 = {RACINE + (i,): f"Port {i}".encode() for i in range(1, 17)}
t16.update(DEHORS)
lignes, complet = snmp.walk(FakeAgent(t16).query, RACINE)
check("walk : 16 lignes, complet, dans l'ordre", complet and [o[-1] for o, _ in lignes] == list(range(1, 17))
      and lignes[3][1] == b"Port 4")
t_fin = {RACINE + (i,): i for i in range(1, 4)}      # rien après la racine : endOfMibView
lignes, complet = snmp.walk(FakeAgent(t_fin).query, RACINE)
check("walk : endOfMibView → complet", complet and len(lignes) == 3)
lignes, complet = snmp.walk(FakeAgent({}).query, RACINE)
check("walk : table vide → complet, 0 ligne", complet and lignes == [])

# motif réel du switch : 43 MAC, GetNext qui renvoie en désordre
BASE = (1, 3, 6, 1, 2, 1, 17, 4, 3, 1, 2)
mac = lambda i: BASE + (2, 0, 0, 0, 0, i)  # noqa: E731  (02:00:00:00:00:i)
mac_tab = {mac(i): 1 + i % 16 for i in range(1, 44)}
mac_tab[(1, 3, 6, 1, 2, 1, 17, 4, 3, 1, 3, 0)] = 0   # hors de la racine
MOTIF = [11, 24, 14, 29, 19, 34, 20, 12, 6, 39, 21, 30, 25, 42, 31, 9, 13, 32, 40, 1, 10, 15, 17, 28, 2, 16, 36, 4, 5, 37, 38, 22, 27, 23, 3, 26, 8, 7, 33, 41, 43, 35, 18]
check("motif : 43 rangs distincts", len(MOTIF) == 43 and sorted(MOTIF) == list(range(1, 44)))
lignes, complet = snmp.walk(FakeAgent(mac_tab, [mac(i) for i in MOTIF]).query, BASE)
check("walk : motif réel du switch, 43 lignes dans l'ordre d'arrivée, complet",
      complet and [o for o, _ in lignes] == [mac(i) for i in MOTIF])

# arrêts anormaux : incomplet
def boucle(kind, oids):
    return {"request_id": 0, "error_status": 0, "error_index": 0, "varbinds": [(RACINE + (1,), 5)]}
lignes, complet = snmp.walk(boucle, RACINE)
check("walk : OID répété → incomplet", not complet and len(lignes) == 1)

compteur = [0]
def sans_fin(kind, oids):
    compteur[0] += 1
    return {"request_id": 0, "error_status": 0, "error_index": 0, "varbinds": [(RACINE + (compteur[0],), compteur[0])]}
lignes, complet = snmp.walk(sans_fin, RACINE)
check("walk : plafond de 2048 lignes → incomplet", not complet and len(lignes) == 2048)
compteur[0] = 0
lignes, complet = snmp.walk(sans_fin, RACINE, max_rows=10)
check("walk : plafond réglable", not complet and len(lignes) == 10)

horloge = [0.0]
def tic():
    horloge[0] += 1.0
    return horloge[0]
lignes, complet = snmp.walk(FakeAgent(t16).query, RACINE, max_s=5.0, clock=tic)
check("walk : plafond de temps → incomplet", not complet and 0 < len(lignes) < 16)
check("walk : sans plafond atteint, l'horloge réelle suffit", snmp.walk(FakeAgent(t16).query, RACINE)[1])

lignes, complet = snmp.walk(lambda k, o: None, RACINE)
check("walk : query sans réponse → incomplet", not complet and lignes == [])
ag3 = FakeAgent(t16)
def moitie(kind, oids):                      # trois bonnes réponses, puis plus rien
    moitie.n += 1
    return ag3.query(kind, oids) if moitie.n <= 3 else None
moitie.n = 0
lignes, complet = snmp.walk(moitie, RACINE)
check("walk : réponse perdue en route → incomplet, lignes gardées", not complet and len(lignes) == 3)
def en_erreur(kind, oids):
    return {"request_id": 0, "error_status": 5, "error_index": 1, "varbinds": [(RACINE + (1,), 1)]}
lignes, complet = snmp.walk(en_erreur, RACINE)
check("walk : error_status non nul → incomplet", not complet and lignes == [])
def sans_liaison(kind, oids):
    return {"request_id": 0, "error_status": 0, "error_index": 0, "varbinds": []}
check("walk : réponse sans liaison → incomplet", snmp.walk(sans_liaison, RACINE) == ([], False))

def gros_oid(kind, oids):
    """Comme le vrai `udp_query` : la requête est encodée (ValueError si un sous-identifiant dépasse 2³²-1), puis la réponse revient."""
    snmp.encode_request(kind, "exemple", oids, 1)
    return {"request_id": 1, "error_status": 0, "error_index": 0, "varbinds": [(RACINE + (2 ** 32,), 5)]}
try:
    lignes, complet = snmp.walk(gros_oid, RACINE)
    leve = False
except ValueError:
    leve = True
check("walk : OID à sous-identifiant ≥ 2³² → ne lève pas, incomplet, ligne gardée", not leve and complet is False and len(lignes) == 1)

# ---------------------------------------------------------------- get
ag = FakeAgent({(1, 3, 6, 1, 2, 1, 1, 3, 0): 4242, (1, 3, 6, 1, 2, 1, 1, 5, 0): b"sw"})
res = snmp.get(ag.query, [(1, 3, 6, 1, 2, 1, 1, 3, 0), (1, 3, 6, 1, 2, 1, 1, 5, 0), (1, 3, 6, 1, 2, 1, 1, 9, 0)])
check("get : valeurs rendues par OID",
      res == {(1, 3, 6, 1, 2, 1, 1, 3, 0): 4242, (1, 3, 6, 1, 2, 1, 1, 5, 0): b"sw", (1, 3, 6, 1, 2, 1, 1, 9, 0): snmp.NO_SUCH_INSTANCE})
check("get : query sans réponse → None", snmp.get(lambda k, o: None, [(1, 3)]) is None)
check("get : error_status non nul → None", snmp.get(en_erreur, [(1, 3)]) is None)

# ---------------------------------------------------------------- udp_query contre un faux agent sur 127.0.0.1
OIDT = (1, 3, 6, 1, 2, 1, 1, 3, 0)
a = FauxUDP("ok")
rep = snmp.udp_query("127.0.0.1", "exemple", port=a.port, timeout=1.0)("get", [OIDT])
a.fermer()
check("udp : réponse correcte décodée", rep and rep["varbinds"] == [(OIDT, 12345)] and a.recus == 1)

a = FauxUDP("parasite")
rep = snmp.udp_query("127.0.0.1", "exemple", port=a.port, timeout=1.0)("get", [OIDT])
a.fermer()
check("udp : datagramme d'un autre identifiant ignoré, bonne réponse rendue", rep and rep["varbinds"] == [(OIDT, 12345)])

a = FauxUDP("muet")
t0 = time.monotonic()
rep = snmp.udp_query("127.0.0.1", "exemple", port=a.port, timeout=0.2, retries=1)("get", [OIDT])
duree = time.monotonic() - t0
time.sleep(0.2)
a.fermer()
check("udp : agent muet → None en moins de 1 s", rep is None and duree < 1.0)
check("udp : une nouvelle tentative = deux datagrammes envoyés", a.recus == 2)

a = FauxUDP("tronque")
rep = snmp.udp_query("127.0.0.1", "exemple", port=a.port, timeout=0.2, retries=0)("get", [OIDT])
a.fermer()
check("udp : trame tronquée puis rien → None", rep is None)

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)    # port libre puis fermé : l'erreur réseau donne None
s.bind(("127.0.0.1", 0))
port_ferme = s.getsockname()[1]
s.close()
check("udp : port fermé → None, sans exception",
      snmp.udp_query("127.0.0.1", "exemple", port=port_ferme, timeout=0.2, retries=0)("get", [OIDT]) is None)
try:
    snmp.udp_query("127.0.0.1", "exemple", port=port_ferme)("set", [OIDT])
    interdit = False
except ValueError:
    interdit = True
check("udp : requête de type interdit → ValueError", interdit)


# ================================================================ switch.py : calculs purs (sans réseau)
import json  # noqa: E402
import tempfile  # noqa: E402

from infradash import switch  # noqa: E402

_TMP = tempfile.mkdtemp()
_CFG = os.path.join(_TMP, "switch.json")
switch.CFG_FILE = _CFG
ILLISIBLE = "communauté illisible dans switch.json"


def ecrire_cfg(contenu):
    with open(_CFG, "w", encoding="utf-8") as f:
        f.write(contenu if isinstance(contenu, str) else json.dumps(contenu))


check("switch : hôte fixe de KNOWN_IPS, port 161", switch.HOST == "192.168.2.2" and switch.PORT == 161)
check("switch : constantes du plan", (switch.FAST_S, switch.SLOW_EVERY, switch.STALE_S, switch.DOWN_S, switch.ERR_WINDOW_S,
                                      switch.ERR_JOURNAL_MIN, switch.WALK_MAX_ROWS, switch.WALK_MAX_S)
      == (15, 4, 45, 180, 3600, 10, 2048, 5.0))
check("switch : OID", switch.IF_IN == (1, 3, 6, 1, 2, 1, 2, 2, 1, 10) and switch.QFDB_PORT == (1, 3, 6, 1, 2, 1, 17, 7, 1, 2, 2, 1, 2)
      and switch.SYS_UPTIME == (1, 3, 6, 1, 2, 1, 1, 3, 0))

# --- load_cfg
check("cfg : fichier absent → (None, None)", switch.load_cfg() == (None, None))
for com in ("exemple", "p@ss!#1", "a" * 64):
    ecrire_cfg({"community": com})
    check(f"cfg : communauté acceptée ({len(com)} car.)", switch.load_cfg() == ({"community": com}, None))
for nom, contenu in (("65 caractères", {"community": "a" * 65}), ("espace", {"community": "ex emple"}),
                     ("vide", {"community": ""}), ("non ASCII", {"community": "é"}), ("nombre", {"community": 123}),
                     ("clé absente", {"autre": "x"}), ("JSON abîmé", "{community: "), ("JSON liste", ["exemple"])):
    ecrire_cfg(contenu)
    cfg, err = switch.load_cfg()
    check(f"cfg : refusée ({nom}), message sans la valeur", cfg is None and err == ILLISIBLE)

# --- port_number
check("port_number : « Port 15 »", switch.port_number("D-Link Corporation DGS-1100-16 HW B1 firmware 1.00 Port 15", 15) == 15)
check("port_number : nombre final, espaces ignorés", switch.port_number("Port 3 ", 9) == 3)
check("port_number : sans nombre → ifIndex", switch.port_number("CPU", 50) == 50)
check("port_number : 0 ou > 999 → ifIndex", switch.port_number("Port 0", 7) == 7 and switch.port_number("Port 1000", 7) == 7)

# --- rate_mbps
check("rate : 1 Mb/s", switch.rate_mbps(1_000_000, 2_875_000, 15.0, 1000, False) == 1.0)
check("rate : tour de compteur", switch.rate_mbps(2 ** 32 - 1_000, 1_874_000, 15.0, 1000, False) == 1.0)
check("rate : précédent inconnu → None", switch.rate_mbps(None, 5, 15.0, 1000, False) is None)
check("rate : valeur courante inconnue → None", switch.rate_mbps(5, None, 15.0, 1000, False) is None)
check("rate : redémarrage → None", switch.rate_mbps(1_000, 9_000_000, 15.0, 1000, True) is None)
check("rate : dt 46 → None", switch.rate_mbps(0, 1000, 46.0, 1000, False) is None)
check("rate : dt 0 → None", switch.rate_mbps(0, 1000, 0, 1000, False) is None)
check("rate : au-dessus de 1,05 × vitesse → None", switch.rate_mbps(0, 2_000_000_000, 15.0, 1000, False) is None)
check("rate : vitesse inconnue ou 0 → pas de plafond",
      switch.rate_mbps(0, 2_000_000_000, 15.0, None, False) == 1066.667 and switch.rate_mbps(0, 2_000_000_000, 15.0, 0, False) == 1066.667)

check("rate : 1 Gb/s, dt 30 s → débit", switch.rate_mbps(0, 3_750_000, 30.0, 1000, False) == 1.0)
check("rate : 1 Gb/s, dt 40 s (un tour possible) → None", switch.rate_mbps(0, 1000, 40.0, 1000, False) is None)
check("rate : 100 Mb/s, dt 40 s → débit", switch.rate_mbps(0, 5_000_000, 40.0, 100, False) == 1.0)
check("rate : vitesse inconnue, dt 40 s → None (on suppose 1 Gb/s)", switch.rate_mbps(0, 1000, 40.0, None, False) is None
      and switch.rate_mbps(0, 1000, 40.0, 0, False) is None)

# --- fdb_map
M = lambda n: "02:00:00:00:00:%02x" % n  # noqa: E731
R = switch.FDB_PORT
Q = switch.QFDB_PORT
check("fdb : Bridge", switch.fdb_map([(R + (2, 0, 0, 0, 0, 10), 7)], R, 6, {7: 7}, {7: 7}) == {M(10): 7})
check("fdb : Q-BRIDGE (index de 7 nombres)", switch.fdb_map([(Q + (1, 2, 0, 0, 0, 0, 10), 7)], Q, 7, {7: 7}, {7: 7}) == {M(10): 7})
check("fdb : port du pont traduit en numéro affiché", switch.fdb_map([(R + (2, 0, 0, 0, 0, 10), 3)], R, 6, {3: 9}, {9: 5}) == {M(10): 5})
lignes = [(R + (2, 0, 0, 0, 0, 1), 0),                    # port du pont 0
          (R + (2, 0, 0, 0, 0, 2), 99),                   # port du pont inconnu
          (R + (2, 0, 0, 0, 3), 7),                       # index de 5 nombres
          (R + (2, 0, 0, 0, 0, 0, 4), 7),                 # index de 7 nombres pour un index_len de 6
          (R + (2, 0, 0, 0, 256, 5), 7),                  # nombre > 255
          (R + (2, 0, 0, 0, 0, 6), 7)]                    # seule bonne ligne
check("fdb : lignes abîmées ignorées, le reste gardé", switch.fdb_map(lignes, R, 6, {7: 7}, {7: 7}) == {M(6): 7})
check("fdb : index de 8 nombres ignoré", switch.fdb_map([(Q + (1, 2, 0, 0, 0, 0, 0, 10), 7)], Q, 7, {7: 7}, {7: 7}) == {})
check("fdb : OID hors de la racine ignoré", switch.fdb_map([((1, 3, 6, 1, 9, 2, 0, 0, 0, 0, 10), 7)], R, 6, {7: 7}, {7: 7}) == {})

# --- context
BOX, REP, AP = M(1), M(2), M(3)
inv = [{"mac": M(1).upper(), "infra": "box", "known": True, "name": "Box", "room": ""},
       {"mac": M(20), "infra": "nas", "known": True, "name": "NAS", "room": "Salon"},
       {"mac": M(21), "infra": "homelab", "known": True, "name": "Homelab", "room": "Salon"},
       {"mac": M(22), "infra": "clawhost", "known": True, "name": "clawhost", "room": ""},
       {"mac": M(23), "infra": "ha", "known": True, "name": "Home Assistant", "room": ""},
       {"mac": M(30), "infra": None, "known": True, "name": "PC", "room": "Bureau"},
       {"mac": M(31), "infra": "pc", "known": False, "name": "PC fixe", "room": "Bureau"},
       "n'importe quoi", {"infra": "nas"}, {"mac": 5}]
ctx = switch.context(inv, {BOX: "Box", REP: "Répéteur", AP: "Point d'accès 1"})
check("context : routeur (infra box, nœud Box)", ctx["router"] == {M(1)})
check("context : répéteurs", ctx["repeaters"] == {REP})
check("context : « Point d'accès N » nulle part", AP not in ctx["router"] | ctx["repeaters"])
check("context : machines", ctx["machines"] == {M(20), M(21), M(22), M(23)})
check("context : pc n'est pas une machine, known suit l'inventaire", M(31) not in ctx["machines"] and M(30) in ctx["known"] and M(31) not in ctx["known"])
check("context : noms et pièces", ctx["names"][M(20)] == {"name": "NAS", "room": "Salon"})
vide = switch.context(None, None)
check("context : inventaire et nœuds absents → ensembles vides",
      vide == {"router": set(), "repeaters": set(), "machines": set(), "known": set(), "names": {}})
check("context : répéteurs numérotés", switch.context([], {M(5): "Répéteur 2"})["repeaters"] == {M(5)})

# --- port_roles
UP = {n: True for n in range(1, 10)}
UP[9] = False
macs = {1: [M(1), M(20)], 2: [REP, M(30)], 3: [M(20), M(90)], 4: [M(30), M(31)], 5: [M(91)], 6: [], 9: [M(30)]}
roles = switch.port_roles(macs, UP, ctx)
check("rôles : routeur prioritaire sur machine", roles[1] == "routeur")
check("rôles : répéteur", roles[2] == "répéteur")
check("rôles : machine + inconnue → machine", roles[3] == "machine")
check("rôles : appareils connus", roles[4] == "appareils")
check("rôles : seulement des inconnues", roles[5] == "inconnu")
check("rôles : actif sans MAC → silencieux", roles[6] == "silencieux")
check("rôles : éteint → None même avec des MAC", roles[9] is None)
check("rôles : port absent de up → None", switch.port_roles({12: [M(30)]}, {}, ctx)[12] is None)
check("rôles : contexte vide, jamais routeur ni répéteur", switch.port_roles({1: [M(1)]}, {1: True}, vide)[1] == "inconnu")

# --- device_links
lk = switch.device_links(macs, roles, ctx)
check("liens : MAC du routeur → direct", lk[M(1)] == {"port": 1, "role": "direct", "others": 1})
lk1 = switch.device_links({1: [M(1), M(20)]}, {1: "routeur"}, ctx)
check("liens : machine sur le port routeur → routeur", lk1[M(20)] == {"port": 1, "role": "routeur", "others": 1})
lk2 = switch.device_links({2: [REP, M(30)]}, {2: "répéteur"}, ctx)
check("liens : répéteur direct, client → répéteur", lk2[REP]["role"] == "direct" and lk2[M(30)] == {"port": 2, "role": "répéteur", "others": 1})
lk3 = switch.device_links({5: [M(91)]}, {5: "inconnu"}, ctx)
check("liens : seule MAC du port → direct", lk3[M(91)] == {"port": 5, "role": "direct", "others": 0})
lk4 = switch.device_links({4: [M(30), M(31), M(32)]}, {4: "appareils"}, ctx)
check("liens : trois MAC sur un port « appareils » → partagé", all(v == {"port": 4, "role": "partagé", "others": 2} for v in lk4.values()) and len(lk4) == 3)
lk5 = switch.device_links({8: [M(n) for n in range(40, 54)]}, {8: "inconnu"}, vide)
check("liens : contexte vide, 14 MAC → toutes partagé, aucune direct", len(lk5) == 14 and all(v["role"] == "partagé" and v["others"] == 13 for v in lk5.values()))
check("liens : port éteint ou rôle None → aucune entrée", switch.device_links({9: [M(30)]}, {9: None}, ctx) == {})
check("liens : rôle absent → aucune entrée", switch.device_links({9: [M(30)]}, {}, ctx) == {})

# --- port_label
check("label : routeur", switch.port_label("routeur", [M(1)], ctx) == "Routeur")
check("label : répéteur", switch.port_label("répéteur", [REP], ctx) == "Répéteur")
check("label : éteint", switch.port_label(None, [], ctx) == "Éteint")
check("label : silencieux", switch.port_label("silencieux", [], ctx) == "Silencieux")
check("label : machine → nom d'inventaire (première MAC triée)", switch.port_label("machine", [M(21), M(20), M(90)], ctx) == "NAS")
check("label : un appareil connu → son nom", switch.port_label("appareils", [M(30)], ctx) == "PC")
ctx2 = switch.context([{"mac": M(n), "known": True, "name": "T%d" % n, "room": "Salle de cinéma"} for n in (60, 61, 62)]
                      + [{"mac": M(63), "known": True, "name": "X", "room": "Cave"}], None)
check("label : trois appareils de la même pièce", switch.port_label("appareils", [M(60), M(61), M(62)], ctx2) == "Salle de cinéma · 3")
check("label : pièces différentes", switch.port_label("appareils", [M(60), M(61), M(63)], ctx2) == "3 appareils")
check("label : une inconnue", switch.port_label("inconnu", [M(91)], ctx) == "Inconnu")
check("label : deux inconnues", switch.port_label("inconnu", [M(91), M(92)], ctx) == "2 adresses inconnues")
ctx3 = switch.context([{"mac": M(70), "known": True, "name": "N" * 50, "room": ""}], None)
check("label : coupé à 32 caractères", len(switch.port_label("appareils", [M(70)], ctx3)) == 32)

# --- clean_descr
check("clean_descr : imprimables, espaces réduits", switch.clean_descr(b"DGS-1100-16\x00\x07  Gigabit\r\n") == "DGS-1100-16 Gigabit")
check("clean_descr : 64 caractères au plus", len(switch.clean_descr("x" * 200)) == 64)
check("clean_descr : type inattendu → vide", switch.clean_descr(None) == "")

# ================================================================ switch.py : relevé, suivi, état publié et journal
from infradash import wifi  # noqa: E402
from infradash.state import STATE  # noqa: E402

EVENTS = []                                                  # le journal réel (data/events.jsonl) n'est jamais touché
STATE.event = lambda niveau, hote, titre, detail="", kind="info": EVENTS.append((niveau, hote, titre, detail, kind))

SECRET = "p@ss!#1"


class Sim:
    """Un switch de 16 ports (ifIndex 1 à 16, port du pont = ifIndex) plus une interface « CPU » (17) hors du pont."""

    def __init__(self):
        self.agent = FakeAgent({})
        self.uptime = 100000
        self.up = {i: i <= 6 for i in range(1, 18)}
        self.ins = {i: 0 for i in range(1, 18)}
        self.outs = {i: 0 for i in range(1, 18)}
        self.errs = {i: 0 for i in range(1, 18)}
        self.fdb = {BOX: 1, REP: 2, M(20): 3, M(30): 4, M(31): 4, M(90): 5}
        self.speed = 1_000_000_000
        self.muet = False
        self.sans_uptime = self.sans_entrees = self.sans_base = self.en_q = False
        self.leve = None
        self.sur_get = None       # fonction appelée à chaque GetRequest (fait avancer l'horloge simulée)

    def add(self, port, rx=0, tx=0, err=0):
        self.ins[port] += rx
        self.outs[port] += tx
        self.errs[port] += err

    def build(self):
        t = {switch.SYS_DESCR: b"DGS-1100-16 Gigabit\x00 Switch"}
        if not self.sans_uptime:
            t[switch.SYS_UPTIME] = self.uptime
        for i in range(1, 18):
            t[switch.IF_DESCR + (i,)] = b"Port %d" % i if i <= 16 else b"CPU"
            t[switch.IF_SPEED + (i,)] = self.speed
            t[switch.IF_OPER + (i,)] = 1 if self.up[i] else 2
            if not self.sans_entrees:
                t[switch.IF_IN + (i,)] = self.ins[i] % 2 ** 32
            t[switch.IF_OUT + (i,)] = self.outs[i] % 2 ** 32
            t[switch.IF_IN_ERR + (i,)] = self.errs[i] % 2 ** 32
        if not self.sans_base:
            for i in range(1, 17):
                t[switch.BASE_PORT + (i,)] = i
        for mac, port in self.fdb.items():
            idx = tuple(int(x, 16) for x in mac.split(":"))
            t[(switch.QFDB_PORT + (1,) + idx) if self.en_q else (switch.FDB_PORT + idx)] = port
        return t

    def query(self, kind, oids):
        if self.leve:
            raise self.leve
        if self.muet:
            return None
        if kind == "get" and self.sur_get:
            self.sur_get()
        self.agent.table = self.build()
        cles = [o for o in self.agent.table if o[:len(switch.FDB_PORT)] == switch.FDB_PORT]
        random.Random(7).shuffle(cles)
        self.agent.order = cles or None
        return self.agent.query(kind, oids)


# --- read_fast
sim = Sim()
f = switch.read_fast(sim.query)
check("read_fast : uptime, quatre colonnes et heures de la réponse", f["uptime"] == 100000 and set(f) == {"uptime", "oper", "in", "out", "errs", "mono", "wall"}
      and len(f["oper"]) == 17 and f["oper"][1] == 1 and f["oper"][7] == 2 and f["in"][3] == 0 and f["errs"][17] == 0)
sim.sans_uptime = True
n0 = sim.agent.appels
check("read_fast : sysUpTime absent → None après une seule requête", switch.read_fast(sim.query) is None and sim.agent.appels == n0 + 1)
sim.sans_uptime, sim.sans_entrees = False, True
check("read_fast : une colonne vide → None", switch.read_fast(sim.query) is None)
sim.sans_entrees, sim.muet = False, True
check("read_fast : pas de réponse → None", switch.read_fast(sim.query) is None)
sim.muet = False

# --- read_slow
s = switch.read_slow(sim.query)
check("read_slow : modèle nettoyé, noms, vitesses, ports du pont", s["model"] == "DGS-1100-16 Gigabit Switch" and s["ifdescr"][1] == "Port 1"
      and s["ifdescr"][17] == "CPU" and s["speed"][5] == 1_000_000_000 and s["base"] == {i: i for i in range(1, 17)})
check("read_slow : table MAC (désordre d'arrivée), complète", s["fdb"] == {BOX: 1, REP: 2, M(20): 3, M(30): 4, M(31): 4, M(90): 5} and s["fdb_complete"] is True)
sim.en_q = True
check("read_slow : Q-BRIDGE seulement si Bridge est vide", switch.read_slow(sim.query)["fdb"] == s["fdb"])
sim.en_q, sim.sans_base = False, True
check("read_slow : ports du pont absents → None", switch.read_slow(sim.query) is None)
sim.sans_base, sim.muet = False, True
check("read_slow : pas de réponse → None", switch.read_slow(sim.query) is None)
sim.muet = False


def coupe(sim, racine, n=8):
    """Requête qui ne répond plus après `n` GetNext sous `racine` (parcours interrompu)."""
    cpt = [0]

    def q(kind, oids):
        if kind == "next" and oids[0][:len(racine)] == racine:
            cpt[0] += 1
            if cpt[0] > n:
                return None
        return sim.query(kind, oids)
    return q


check("read_fast : parcours ifOperStatus interrompu après 8 lignes → None", switch.read_fast(coupe(sim, switch.IF_OPER)) is None)
check("read_fast : parcours ifInOctets interrompu → None", switch.read_fast(coupe(sim, switch.IF_IN)) is None)
check("read_slow : parcours ifDescr interrompu → None", switch.read_slow(coupe(sim, switch.IF_DESCR)) is None)
check("read_slow : parcours dot1dBasePortIfIndex interrompu → None", switch.read_slow(coupe(sim, switch.BASE_PORT)) is None)

# --- Tracker
W0 = 1_800_000_000.0


def pas(sim, tr, wall, slow=False, ctx_=None, fast=True):
    """Un relevé à l'heure `wall` (l'horloge monotone a un autre décalage)."""
    f = switch.read_fast(sim.query) if fast else None
    sl = switch.read_slow(sim.query) if slow else None
    return tr.update(f, sl, wall - 500_000.0, wall, ctx if ctx_ is None else ctx_)


def port(etat, n):
    return next(p for p in etat["ports"] if p["n"] == n)


sim, tr = Sim(), switch.Tracker()
sim.add(6, rx=2 ** 32 - 1000)                       # compteur près du tour
st, ev = pas(sim, tr, W0, slow=True)
check("tracker : premier relevé → ok, 16 ports triés, l'interface CPU absente",
      st["status"] == "ok" and st["error"] == "" and st["t"] == W0 and [p["n"] for p in st["ports"]] == list(range(1, 17)))
check("tracker : premier relevé → débits None, total None", all(p["rx_mbps"] is None and p["tx_mbps"] is None for p in st["ports"]) and st["total_mbps"] is None)
check("tracker : modèle, vitesse, table complète", st["model"] == "DGS-1100-16 Gigabit Switch" and port(st, 1)["speed_mbps"] == 1000 and st["fdb_complete"] is True)
check("tracker : rôles, libellés et MAC", port(st, 1)["role"] == "routeur" and port(st, 1)["label"] == "Routeur" and port(st, 1)["macs"] == [BOX]
      and port(st, 2)["label"] == "Répéteur" and port(st, 3)["label"] == "NAS" and port(st, 4)["macs"] == [M(30), M(31)] and port(st, 6)["label"] == "Silencieux")
check("tracker : port éteint → Éteint, débits None, aucune MAC", port(st, 9)["up"] is False and port(st, 9)["label"] == "Éteint"
      and port(st, 9)["role"] is None and port(st, 9)["macs"] == [] and port(st, 9)["rx_mbps"] is None)
check("tracker : aucun évènement au premier relevé", ev == [])
sim.uptime += 1500
sim.add(1, rx=187_500_000, tx=18_750_000)
sim.add(6, rx=187_500_000)
st, ev = pas(sim, tr, W0 + 15)
check("tracker : débits sur 15 s (100 Mb/s reçus, 10 Mb/s émis)", port(st, 1)["rx_mbps"] == 100.0 and port(st, 1)["tx_mbps"] == 10.0 and port(st, 2)["rx_mbps"] == 0.0)
check("tracker : tour de compteur 32 bits", port(st, 6)["rx_mbps"] == 100.0)
check("tracker : total = somme des ports actifs, éteints ignorés", st["total_mbps"] == 200.0 and port(st, 7)["rx_mbps"] is None)
sim.up[5] = False
sim.add(1, rx=187_500_000)
st, ev = pas(sim, tr, W0 + 30)
check("tracker : port qui vient de s'éteindre → débits None, total sans lui", port(st, 5)["rx_mbps"] is None and port(st, 5)["label"] == "Éteint" and st["total_mbps"] == 100.0)
sim.up[5] = True
st, ev = pas(sim, tr, W0 + 45)
sim.speed = 100_000_000
sim.add(1, rx=187_500_000)
st, ev = pas(sim, tr, W0 + 60, slow=True)
check("tracker : vitesse du port en Mb/s, 100 Mb/s sur 100 Mb/s accepté", port(st, 1)["speed_mbps"] == 100 and port(st, 1)["rx_mbps"] == 100.0)
sim.add(1, rx=187_500_000 * 2)
st, ev = pas(sim, tr, W0 + 75)
check("tracker : 200 Mb/s sur un port à 100 Mb/s → None", port(st, 1)["rx_mbps"] is None and st["total_mbps"] is None)
sim.speed = 0
st, ev = pas(sim, tr, W0 + 90, slow=True)
check("tracker : vitesse 0 → speed_mbps None", port(st, 1)["speed_mbps"] is None)
sim.speed = 1_000_000_000
st, ev = pas(sim, tr, W0 + 105, slow=True)

# redémarrage
sim.add(3, err=7)
sim.uptime = 500
sim.ins = {i: 0 for i in sim.ins}
sim.outs = {i: 0 for i in sim.outs}
sim.errs = {i: 0 for i in sim.errs}
st, ev = pas(sim, tr, W0 + 120)
check("redémarrage : débits None, total None, jamais de pic", all(p["rx_mbps"] is None and p["tx_mbps"] is None for p in st["ports"]) and st["total_mbps"] is None)
check("redémarrage : erreurs non comptées pour ce relevé", all(p["errors_hour"] == 0 for p in st["ports"]) and ev == [])
sim.uptime += 1500
sim.add(1, rx=187_500_000)
st, ev = pas(sim, tr, W0 + 135)
check("redémarrage : relevé suivant normal", port(st, 1)["rx_mbps"] == 100.0 and st["total_mbps"] == 100.0)

# erreurs
sim, tr = Sim(), switch.Tracker()
sim.add(3, err=100)
st, ev = pas(sim, tr, W0, slow=True)
check("erreurs : premier relevé → total gardé, aucune erreur comptée, aucun évènement",
      port(st, 3)["errors_total"] == 100 and port(st, 3)["errors_hour"] == 0 and port(st, 3)["errors_since"] == W0 and ev == [])
sim.add(3, err=3)
sim.add(4, err=4)
st, ev = pas(sim, tr, W0 + 15)
check("erreurs : +3 sur la fenêtre", port(st, 3)["errors_hour"] == 3 and ev == [])
sim.add(3, err=9)
sim.add(4, err=5)
st, ev = pas(sim, tr, W0 + 30)
TXT = "Port 3 : 12 nouvelles erreurs en réception sur la dernière heure (câble ?)"
check("erreurs : +3 puis +9 → 12 et un seul évènement", port(st, 3)["errors_hour"] == 12 and port(st, 3)["errors_total"] == 112 and ev == [("warn", TXT, "")])
check("erreurs : 9 erreurs → aucun évènement", port(st, 4)["errors_hour"] == 9)
sim.add(3, err=1)
st, ev = pas(sim, tr, W0 + 45)
check("erreurs : pas de second évènement avant une heure", port(st, 3)["errors_hour"] == 13 and ev == [] and port(st, 3)["errors_since"] == W0)
st, ev = pas(sim, tr, W0 + 3646)
check("erreurs : fenêtre écoulée → 0 et errors_since None", port(st, 3)["errors_hour"] == 0 and port(st, 3)["errors_since"] is None and ev == [])
sim.add(3, err=12)
st, ev = pas(sim, tr, W0 + 3661)
check("erreurs : nouvel évènement une heure après le premier", ev == [("warn", "Port 3 : 12 nouvelles erreurs en réception sur la dernière heure (câble ?)", "")])
sim, tr = Sim(), switch.Tracker()
sim.add(5, err=2 ** 32 - 5)
pas(sim, tr, W0, slow=True)
sim.errs[5] = 4
st, ev = pas(sim, tr, W0 + 15)
check("erreurs : compteur d'erreurs qui baisse (même 2³²-5 → 4) → rien compté, pas de faux évènement", port(st, 5)["errors_hour"] == 0 and ev == [])

# parcours interrompu (Tracker) : relevé raté, jamais de port « Éteint » inventé
sim, tr = Sim(), switch.Tracker()
sim.up[10] = True
st, ev = pas(sim, tr, W0, slow=True)
check("interrompu : port 10 actif au départ", port(st, 10)["label"] == "Silencieux")
f = switch.read_fast(coupe(sim, switch.IF_OPER))
st, ev = tr.update(f, None, W0 + 15 - 500_000.0, W0 + 15, ctx)
check("interrompu : relevé rapide coupé → error, port 10 jamais publié « Éteint »",
      f is None and st["status"] == "error" and st["error"] == "switch injoignable (aucune réponse SNMP)"
      and port(st, 10)["label"] == "Silencieux" and port(st, 10)["up"] is True and len(st["ports"]) == 16)
sim.fdb[M(90)] = 5
sl_ok = switch.read_slow(sim.query)
f = switch.read_fast(sim.query)
st, ev = tr.update(f, sl_ok, W0 + 30 - 500_000.0, W0 + 30, ctx)
for k in (45, 60):
    f = switch.read_fast(sim.query)
    sl = switch.read_slow(coupe(sim, switch.BASE_PORT))
    st, ev = tr.update(f, sl, W0 + k - 500_000.0 + 15, W0 + k + 15, ctx)
    check("interrompu : relevé lent coupé (%d) → None, ancien relevé gardé" % k, sl is None and st["status"] == "ok" and len(st["ports"]) == 16)
check("interrompu : MAC non retirées après deux relevés lents incomplets", port(st, 5)["macs"] == [M(90)] and port(st, 1)["macs"] == [BOX])

# erreurs : baisse du compteur (Clear counters), grand écart de temps, interfaces hors pont
sim, tr = Sim(), switch.Tracker()
sim.errs[3] = 318
pas(sim, tr, W0, slow=True)
sim.errs[3] = 0
sim.uptime += 15
st, ev = pas(sim, tr, W0 + 15)
check("erreurs : « Clear counters » (318 → 0, uptime qui monte) → rien compté, aucun évènement",
      port(st, 3)["errors_hour"] == 0 and port(st, 3)["errors_total"] == 0 and ev == [])
sim.add(3, err=4)
st, ev = pas(sim, tr, W0 + 30)
check("erreurs : après la baisse, la référence est reprise (+4)", port(st, 3)["errors_hour"] == 4 and ev == [])
sim.add(3, err=50)
st, ev = pas(sim, tr, W0 + 30 + 7200)
check("erreurs : écart de 2 h avec +50 → rien compté dans l'heure, aucun évènement, total à jour",
      port(st, 3)["errors_hour"] == 0 and port(st, 3)["errors_total"] == 54 and ev == [])
sim.add(3, err=2)
st, ev = pas(sim, tr, W0 + 30 + 7215)
check("erreurs : le relevé suivant recompte normalement", port(st, 3)["errors_hour"] == 2)
sim.add(17, err=5)
st, ev = pas(sim, tr, W0 + 30 + 7230)
sim.add(17, err=5)
st, ev = pas(sim, tr, W0 + 30 + 7245)
check("erreurs : une 17e interface hors pont ne garde aucune entrée", 17 not in tr.errlog and all(i <= 16 for i in tr.errlog))

# relevé raté
sim, tr = Sim(), switch.Tracker()
pas(sim, tr, W0, slow=True)
sim.add(1, rx=187_500_000)
st, ev = pas(sim, tr, W0 + 15)
T = W0 + 15
st, ev = pas(sim, tr, T + 10, fast=False)
check("raté : error, t inchangé, débits gardés", st["status"] == "error" and st["error"] == "switch injoignable (aucune réponse SNMP)" and st["t"] == T
      and port(st, 1)["rx_mbps"] == 100.0 and st["total_mbps"] == 100.0 and len(st["ports"]) == 16 and ev == [])
st, ev = pas(sim, tr, T + 45, fast=False)
check("raté : débits encore gardés à 45 s", port(st, 1)["rx_mbps"] == 100.0)
st, ev = pas(sim, tr, T + 46, fast=False)
check("raté : au-delà de 45 s, débits et total None", port(st, 1)["rx_mbps"] is None and port(st, 1)["tx_mbps"] is None and st["total_mbps"] is None
      and port(st, 1)["label"] == "Routeur")
st, ev = pas(sim, tr, T + 180, fast=False)
check("raté : à 180 s, pas encore d'évènement", ev == [])
st, ev = pas(sim, tr, T + 181, fast=False)
check("raté : à 181 s, un seul « Switch injoignable »", ev == [("warn", "Switch injoignable", "aucune réponse SNMP depuis 3 min")])
st, ev = pas(sim, tr, T + 196, fast=False)
check("raté : pas de second évènement", ev == [])
st, ev = pas(sim, tr, T + 210)
check("retour : un seul « Switch de nouveau joignable »", st["status"] == "ok" and st["t"] == T + 210 and ev == [("ok", "Switch de nouveau joignable", "")])
check("retour : débits None (relevé précédent trop ancien)", port(st, 1)["rx_mbps"] is None)
st, ev = pas(sim, tr, T + 225)
check("retour : rien de plus ensuite", ev == [])
sim, tr = Sim(), switch.Tracker()
pas(sim, tr, W0, slow=True)
pas(sim, tr, W0 + 15, fast=False)
st, ev = pas(sim, tr, W0 + 30)
check("raté court : pas d'évènement de retour sans évènement d'arrêt", ev == [] and st["status"] == "ok")
sim, tr = Sim(), switch.Tracker()
st, ev = pas(sim, tr, W0, fast=False)
check("jamais joint : error, t None, aucun port", st["status"] == "error" and st["t"] is None and st["ports"] == [] and ev == [])
st, ev = pas(sim, tr, W0 + 181, fast=False)
check("jamais joint : « Switch injoignable » 181 s après le premier essai", ev == [("warn", "Switch injoignable", "aucune réponse SNMP depuis 3 min")])

# table MAC
sim, tr = Sim(), switch.Tracker()
st, ev = pas(sim, tr, W0, slow=True)
del sim.fdb[M(31)]
st, ev = pas(sim, tr, W0 + 60, slow=True)
check("MAC : absente d'un seul relevé lent → garde son port", port(st, 4)["macs"] == [M(30), M(31)])
st, ev = pas(sim, tr, W0 + 75)
check("MAC : relevé rapide seul → rien ne change", port(st, 4)["macs"] == [M(30), M(31)])
sim.fdb[M(31)] = 4
st, ev = pas(sim, tr, W0 + 120, slow=True)
del sim.fdb[M(31)]
st, ev = pas(sim, tr, W0 + 180, slow=True)
check("MAC : retour remet le compteur à zéro", port(st, 4)["macs"] == [M(30), M(31)])
st, ev = pas(sim, tr, W0 + 240, slow=True)
check("MAC : absente deux relevés lents de suite → retirée", port(st, 4)["macs"] == [M(30)])
sim.fdb[M(30)] = 8
st, ev = pas(sim, tr, W0 + 300, slow=True)
check("MAC : changement de port pris tout de suite", port(st, 4)["macs"] == [] and port(st, 4)["label"] == "Silencieux" and port(st, 8)["macs"] == [])
sim.up[8] = True
st, ev = pas(sim, tr, W0 + 315)
check("MAC : visible dès que le port est actif", port(st, 8)["macs"] == [M(30)] and port(st, 8)["label"] == "PC")
sim.fdb[M(60)] = 7
st, ev = pas(sim, tr, W0 + 330, slow=True)
check("MAC : port éteint → aucune MAC publiée", port(st, 7)["macs"] == [] and port(st, 7)["label"] == "Éteint")
f, sl = switch.read_fast(sim.query), switch.read_slow(sim.query)
st, ev = tr.update(f, dict(sl, fdb_complete=False), W0 - 499_000.0, W0 + 345, ctx)
check("MAC : fdb_complete False publié tel quel", st["fdb_complete"] is False)
check("liens : un lien par MAC des ports actifs", tr.links[BOX] == {"port": 1, "role": "direct", "others": 0}
      and tr.links[M(30)] == {"port": 8, "role": "direct", "others": 0} and M(60) not in tr.links)

sim, tr = Sim(), switch.Tracker()
st, ev = pas(sim, tr, W0)
check("jamais de relevé lent → error « incomplet », t à jour, aucun port",
      st["status"] == "error" and st["error"] == "relevé du switch incomplet (noms des ports ou table MAC)" and st["t"] == W0 and st["ports"] == [])
sim.add(1, rx=187_500_000)
st, ev = pas(sim, tr, W0 + 15, slow=True)
check("relevé lent ensuite → ok, débit déjà calculé", st["status"] == "ok" and port(st, 1)["rx_mbps"] == 100.0)

# --- run() : réglage, fabrique de requêtes, horloge simulée
class Horloge:
    wall = W0 + 10_000_000.0

    @classmethod
    def time(cls):
        return cls.wall

    @classmethod
    def monotonic(cls):
        return cls.wall - 500_000.0


_time0, _udp0, _slow0 = switch.time, switch.snmp.udp_query, switch.read_slow
switch.time = Horloge
APPELS, LENTS = [], [0]
sim = Sim()


def fabrique(host, community, port=161, timeout=2.0, retries=1):
    APPELS.append((host, community, port, timeout, retries))
    return sim.query


def lent(query):
    LENTS[0] += 1
    return _slow0(query)


switch.snmp.udp_query, switch.read_slow = fabrique, lent
OFF = {"t": None, "status": "off", "error": "", "model": "", "fdb_complete": False, "total_mbps": None, "ports": []}
etat = lambda: STATE.get("slow", "switch")  # noqa: E731

if os.path.exists(_CFG):
    os.remove(_CFG)
switch._reset()
switch.run()
check("run : réglage absent → off, aucune requête", etat() == OFF and APPELS == [] and switch.snapshot()["configured"] is False
      and switch.snapshot()["t"] is None and switch.snapshot()["fresh"] is False)
ecrire_cfg({"community": "a b"})
switch.run()
check("run : communauté refusée → error, aucune requête", etat()["status"] == "error" and etat()["error"] == ILLISIBLE and etat()["ports"] == [] and APPELS == [])

ecrire_cfg({"community": SECRET})
STATE.set("slow", "lan_inventory", {"devices": inv})
wifi._S["node_macs"] = {BOX: "Box", REP: "Répéteur"}
sim.add(1, rx=0)
switch.run()
check("run : hôte fixe, port 161, délai 2 s, une nouvelle tentative", APPELS[0] == ("192.168.2.2", SECRET, 161, 2.0, 1))
check("run : premier passage → ok, 16 ports, contexte de l'inventaire et du Wi-Fi",
      etat()["status"] == "ok" and len(etat()["ports"]) == 16 and port(etat(), 1)["label"] == "Routeur" and port(etat(), 2)["label"] == "Répéteur"
      and port(etat(), 3)["label"] == "NAS")
sn = switch.snapshot(now=Horloge.wall)
check("snapshot : configuré, t, liens du dernier relevé", sn["configured"] is True and sn["t"] == Horloge.wall
      and sn["links"][BOX] == {"port": 1, "role": "direct", "others": 0} and sn["links"][REP] == {"port": 2, "role": "direct", "others": 0})
T = Horloge.wall
check("snapshot : frais jusqu'à 45 s", switch.snapshot(now=T + 45)["fresh"] is True and switch.snapshot(now=T + 46)["fresh"] is False
      and switch.snapshot(now=T - 1)["fresh"] is False)
for _ in range(4):
    Horloge.wall += 15
    sim.add(1, rx=187_500_000)
    switch.run()
check("run : relevé lent au premier passage puis un passage sur 4", LENTS[0] == 2 and len(APPELS) == 5)
check("run : débits calculés avec l'horloge monotone", port(etat(), 1)["rx_mbps"] == 100.0 and etat()["t"] == Horloge.wall)

# horodatage pris à la réponse de sysUpTime (l'horloge avance pendant la GetRequest)
_av = [0.0]


def avance():
    Horloge.wall += _av[0]


sim.sur_get = avance
_av[0] = 7.0
avant = Horloge.wall
switch.run()
check("run : l'heure du relevé est celle de la réponse à sysUpTime", etat()["t"] == avant + 7.0 and switch.snapshot()["t"] == avant + 7.0)
sim.sur_get = None

# relevé lent raté au premier passage : retenté au passage suivant
switch._reset()
LENTS[0] = 0
sim.sans_base = True
switch.run()
check("run : relevé lent raté → error incomplet", etat()["status"] == "error" and etat()["error"] == "relevé du switch incomplet (noms des ports ou table MAC)" and etat()["ports"] == [])
sim.sans_base = False
Horloge.wall += 15
switch.run()
check("run : relevé lent retenté au passage suivant", LENTS[0] == 2 and etat()["status"] == "ok")

# switch muet puis évènements, sans fuite de la communauté
EVENTS.clear()
sim.muet = True
Horloge.wall += 15
switch.run()
check("run : muet → error « injoignable », ports gardés", etat()["status"] == "error" and etat()["error"] == "switch injoignable (aucune réponse SNMP)" and len(etat()["ports"]) == 16)
Horloge.wall += 200
switch.run()
check("run : injoignable depuis plus de 3 min → évènement sur « lan »", EVENTS == [("warn", "lan", "Switch injoignable", "aucune réponse SNMP depuis 3 min", "lan")])
check("run : liens gardés du dernier bon relevé", switch.snapshot()["links"][BOX]["role"] == "direct")
sim.muet = False
Horloge.wall += 15
switch.run()
check("run : retour → évènement « de nouveau joignable »", EVENTS[-1] == ("ok", "lan", "Switch de nouveau joignable", "", "lan") and len(EVENTS) == 2)
sim.leve = RuntimeError("secret " + SECRET)
Horloge.wall += 15
switch.run()
check("run : exception inattendue → error « (NomDuType) », jamais levée", etat()["status"] == "error" and etat()["error"] == "relevé du switch impossible (RuntimeError)")
sim.leve = None
sim.muet = True
Horloge.wall += 15
switch.run()
EVENTS.append(("x", "x", str(switch.snapshot()), "", ""))
check("communauté jamais publiée (état, snapshot, évènements)",
      SECRET not in json.dumps(etat(), ensure_ascii=False) and SECRET not in json.dumps(switch.snapshot(), ensure_ascii=False)
      and SECRET not in json.dumps(EVENTS, ensure_ascii=False) and SECRET not in json.dumps(STATE.get("slow", "switch")))
for com in ("a" * 64, "x" * 65, "", 5):
    ecrire_cfg({"community": com})
    switch.run()
    if com == "a" * 64:
        check("communauté de 64 caractères acceptée", etat()["status"] != "error" or etat()["error"] != ILLISIBLE)
    else:
        check("communauté %r refusée, non publiée" % (com,), etat()["error"] == ILLISIBLE and "xxxxx" not in json.dumps(etat()))
os.remove(_CFG)
switch.run()
check("run : réglage retiré → off, plus rien de périmé", etat() == OFF and switch.snapshot()["configured"] is False
      and switch.snapshot()["links"] == {} and switch.snapshot()["t"] is None)
check("wifi : node_macs lu par le switch", wifi.node_macs() == {BOX: "Box", REP: "Répéteur"})
switch.time, switch.snmp.udp_query, switch.read_slow = _time0, _udp0, _slow0


# ---------------------------------------------------------------- port du switch sur chaque appareil (lan._sw_field)
from infradash import lan  # noqa: E402

SWM = "02:00:00:00:00:21"
ENTREE = {"port": 16, "role": "direct", "others": 0}
check("sw : relevé frais, MAC présente → port, rôle, autres",
      lan._sw_field(SWM, {"fresh": True, "links": {SWM: dict(ENTREE)}}) == ENTREE)
check("sw : relevé pas frais → None", lan._sw_field(SWM, {"fresh": False, "links": {SWM: dict(ENTREE)}}) is None)
check("sw : MAC absente de la table → None", lan._sw_field(SWM, {"fresh": True, "links": {}}) is None)
check("sw : snap vide → None, sans exception", lan._sw_field(SWM, {}) is None)
check("sw : MAC en majuscules dans l'inventaire → trouvée (clé en minuscules)",
      lan._sw_field(SWM.upper(), {"fresh": True, "links": {SWM: dict(ENTREE)}}) == ENTREE)
_copie = lan._sw_field(SWM, {"fresh": True, "links": {SWM: ENTREE}})
_copie["port"] = 99
check("sw : dictionnaire renvoyé indépendant du snapshot", ENTREE["port"] == 16)


print(f"{NB[0]} tests passés.")
