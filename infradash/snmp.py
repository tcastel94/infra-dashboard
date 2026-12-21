"""SNMP v2c en lecture seule : codage et décodage des messages, requête UDP, parcours d'une table.

Rôle : module de protocole, générique, qui ne sait rien du switch. Il fabrique des requêtes GetRequest et GetNextRequest,
lit les GetResponse, interroge un agent en UDP et parcourt une table colonne par colonne en tolérant le désordre
(certains firmwares rendent les lignes d'une table dans un ordre qui n'est pas croissant).

Lecture seule par construction : la table `_PDU` est la seule source d'étiquettes de requête et elle ne contient que
« get » et « next ». Aucune requête d'écriture n'existe dans le module : `encode_request` refuse (ValueError) tout
autre type, et le décodeur ne reconnaît qu'une réponse. Le test `tools/test-switch.py` vérifie que le module ne contient
l'étiquette d'aucune requête d'écriture, même en commentaire.

Sans dépendance : Python 3 standard (socket, random, time). Aucun outil externe. Aucune adresse n'est écrite ici : l'hôte
est donné par l'appelant. La communauté ne sert qu'à fabriquer le datagramme : elle n'est ni journalisée, ni affichée,
ni reprise dans un message d'erreur.

Le décodeur ne lève jamais d'exception : une trame illisible, tronquée, d'une autre version ou qui n'est pas une
réponse vaut `None`.
"""
import random
import socket
import time

NO_SUCH_OBJECT = "noSuchObject"
NO_SUCH_INSTANCE = "noSuchInstance"
END_OF_MIB = "endOfMibView"

# Seule table d'étiquettes de requête : GetRequest et GetNextRequest.
_PDU = {"get": 0xA0, "next": 0xA1}
_RESPONSE = 0xA2        # GetResponse, la seule étiquette de PDU que le décodeur accepte
_VERSION = 1            # SNMP v2c

_EXCEPTIONS = {0x80: NO_SUCH_OBJECT, 0x81: NO_SUCH_INSTANCE, 0x82: END_OF_MIB}
_UNSIGNED = (0x41, 0x42, 0x43, 0x46)    # Counter32, Gauge32, TimeTicks, Counter64


# ---------------------------------------------------------------------------------------------------- codage BER
def _len(n):
    """Longueur BER : forme courte (< 128) ou longue (jusqu'à 4 octets)."""
    if n < 0x80:
        return bytes([n])
    nb = (n.bit_length() + 7) // 8
    if nb > 4:
        raise ValueError("longueur trop grande")
    return bytes([0x80 | nb]) + n.to_bytes(nb, "big")


def _tlv(tag, content):
    return bytes([tag]) + _len(len(content)) + content


def _int(n):
    """INTEGER en complément à deux, sur le nombre minimal d'octets."""
    bits = (n if n >= 0 else ~n).bit_length() + 1
    return _tlv(0x02, n.to_bytes((bits + 7) // 8, "big", signed=True))


def _b128(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append(0x80 | (v & 0x7F))
        v >>= 7
    return bytes(reversed(out))


def _oid(oid):
    """OID en base 128 ; les deux premiers nombres tiennent dans un seul sous-identifiant (40 × a + b)."""
    if len(oid) < 2 or oid[0] > 2 or any(not 0 <= x < 2 ** 32 for x in oid) or (oid[0] < 2 and oid[1] > 39):
        raise ValueError("OID invalide")
    return _tlv(0x06, _b128(40 * oid[0] + oid[1]) + b"".join(_b128(x) for x in oid[2:]))


def encode_request(kind, community, oids, request_id):
    """Message SNMP v2c : GetRequest (kind « get ») ou GetNextRequest (kind « next »). ValueError pour tout autre kind."""
    if kind not in _PDU:
        raise ValueError("type de requête inconnu")
    liaisons = b"".join(_tlv(0x30, _oid(o) + b"\x05\x00") for o in oids)
    pdu = _int(request_id) + _int(0) + _int(0) + _tlv(0x30, liaisons)
    return _tlv(0x30, _int(_VERSION) + _tlv(0x04, community.encode("ascii")) + _tlv(_PDU[kind], pdu))


# -------------------------------------------------------------------------------------------------- décodage BER
def _read(data, pos):
    """Lit un TLV à `pos` : (étiquette, début du contenu, fin du contenu). ValueError si illisible."""
    if pos + 2 > len(data):
        raise ValueError("trame tronquée")
    tag, b = data[pos], data[pos + 1]
    pos += 2
    if b < 0x80:
        n = b
    else:
        nb = b & 0x7F
        if nb == 0 or nb > 4 or pos + nb > len(data):    # 0x80 : longueur indéfinie, refusée
            raise ValueError("longueur illisible")
        n = int.from_bytes(data[pos:pos + nb], "big")
        pos += nb
    if pos + n > len(data):
        raise ValueError("trame tronquée")
    return tag, pos, pos + n


def _expect(data, pos, tag):
    t, a, b = _read(data, pos)
    if t != tag:
        raise ValueError("étiquette inattendue")
    return a, b


def _decode_oid(corps):
    if not corps:
        raise ValueError("OID vide")
    subs, v = [], 0
    for i, o in enumerate(corps):
        v = (v << 7) | (o & 0x7F)
        if o & 0x80:
            if i == len(corps) - 1:
                raise ValueError("OID inachevé")
            continue
        subs.append(v)
        v = 0
    first = subs[0]
    head = (first // 40, first % 40) if first < 80 else (2, first - 80)
    return head + tuple(subs[1:])


def _decode_value(tag, corps):
    if tag in _EXCEPTIONS:
        if corps:
            raise ValueError("exception non vide")
        return _EXCEPTIONS[tag]
    if tag == 0x02:
        if not corps:
            raise ValueError("INTEGER vide")
        return int.from_bytes(corps, "big", signed=True)
    if tag in _UNSIGNED:
        if not corps:
            raise ValueError("compteur vide")
        return int.from_bytes(corps, "big")
    if tag == 0x04:
        return bytes(corps)
    if tag == 0x06:
        return _decode_oid(corps)
    if tag == 0x40:
        if len(corps) != 4:
            raise ValueError("IpAddress illisible")
        return ".".join(str(o) for o in corps)
    return None     # NULL ou type inconnu


def decode_response(data):
    """GetResponse SNMP v2c → {request_id, error_status, error_index, varbinds: [(oid, valeur)]} ; None sinon.
    Valeur : int, bytes, « a.b.c.d », tuple (OID), None (NULL ou type inconnu) ou l'une des trois constantes d'exception.
    Ne lève jamais d'exception."""
    try:
        a, b = _expect(data, 0, 0x30)
        if b != len(data):
            return None
        t, ia, ib = _read(data, a)                       # version
        if t != 0x02 or int.from_bytes(data[ia:ib], "big", signed=True) != _VERSION or ib == ia:
            return None
        _, _, pos = _read(data, ib)                      # communauté (non relue)
        pa, pb = _expect(data, pos, _RESPONSE)
        if pb != b:
            return None
        champs, pos = [], pa
        for _ in range(3):                               # identifiant, error-status, error-index
            ia, ib = _expect(data, pos, 0x02)
            if ib == ia:
                return None
            champs.append(int.from_bytes(data[ia:ib], "big", signed=True))
            pos = ib
        la, lb = _expect(data, pos, 0x30)
        if lb != pb:
            return None
        varbinds, pos = [], la
        while pos < lb:
            sa, sb = _expect(data, pos, 0x30)
            oa, ob = _expect(data, sa, 0x06)
            vt, va, vb = _read(data, ob)
            if vb != sb:
                return None
            varbinds.append((_decode_oid(data[oa:ob]), _decode_value(vt, data[va:vb])))
            pos = sb
        if pos != lb:
            return None
        return {"request_id": champs[0], "error_status": champs[1], "error_index": champs[2], "varbinds": varbinds}
    except Exception:       # noqa: BLE001 — une trame illisible n'est jamais une erreur du programme
        return None


# ------------------------------------------------------------------------------------------------------- réseau
def udp_query(host, community, port=161, timeout=2.0, retries=1):
    """Fabrique `query(kind, oids) -> dict | None` : un socket UDP par appel, une nouvelle tentative par défaut.
    Les datagrammes d'un autre identifiant de requête, tronqués ou qui ne sont pas une réponse sont ignorés : on attend
    la bonne réponse jusqu'au délai. Aucune réponse ou erreur réseau → None."""
    def query(kind, oids):
        rid = random.SystemRandom().randint(1, 2 ** 31 - 1)
        trame = encode_request(kind, community, oids, rid)       # ValueError si le type est interdit
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect((host, port))                           # ne lit que les datagrammes de cet hôte et de ce port
            for _ in range(retries + 1):
                sock.send(trame)
                fin = time.monotonic() + timeout
                while True:
                    reste = fin - time.monotonic()
                    if reste <= 0:
                        break
                    sock.settimeout(reste)
                    try:
                        rep = decode_response(sock.recv(65535))
                    except socket.timeout:
                        break
                    if rep is not None and rep["request_id"] == rid:
                        return rep
            return None
        except OSError:
            return None
        finally:
            sock.close()
    return query


def get(query, oids):
    """GetRequest : {oid: valeur}, ou None si pas de réponse ou erreur de l'agent."""
    rep = query("get", oids)
    if rep is None or rep["error_status"] != 0:
        return None
    return {oid: val for oid, val in rep["varbinds"]}


def walk(query, root, max_rows=2048, max_s=5.0, clock=time.monotonic):
    """Parcourt la table sous `root` par GetNext, chacun repartant du dernier OID reçu. Rend (lignes, complet).
    Les lignes sont gardées dans l'ordre d'arrivée, même hors d'ordre croissant. Complet : sortie de la racine ou
    endOfMibView. Incomplet : OID déjà vu (l'agent tourne en rond), réponse absente ou en erreur, plafond de lignes
    ou de temps atteint, OID impossible à ré-encoder."""
    debut = clock()
    lignes, vus, courant = [], set(), root
    while True:
        if len(lignes) >= max_rows or clock() - debut > max_s:
            return lignes, False
        try:
            rep = query("next", [courant])
        except ValueError:      # OID décodable mais non ré-encodable (sous-identifiant ≥ 2³²) : parcours interrompu
            return lignes, False
        if rep is None or rep["error_status"] != 0 or not rep["varbinds"]:
            return lignes, False
        oid, val = rep["varbinds"][0]
        if val == END_OF_MIB or oid[:len(root)] != root:
            return lignes, True
        if oid in vus:
            return lignes, False
        vus.add(oid)
        lignes.append((oid, val))
        courant = oid
