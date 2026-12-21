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

print(f"{NB[0]} tests passés.")
