"""Genre d'un appareil du réseau local : son icône et sa famille, devinés d'après ce qu'on sait de lui. Module pur, sans réseau ni fichier.

@author : Jeff Pomponne

Une seule table pour l'icône ET la famille : avec deux tables, un même appareil pouvait porter l'icône d'une télé et être rangé parmi les
téléphones. Ordre des sources, la plus sûre d'abord, comme les règles d'un pare-feu (la première qui répond l'emporte) :
  1. le nom : c'est l'utilisateur ou l'appareil lui-même qui l'a choisi ;
  2. le type donné par NetScan, sauf « router » : NetScan le donne à tout appareil dont la carte réseau vient d'un fabricant de routeurs ;
  3. le fabricant de la carte réseau ;
  4. les indices faibles : « android » dans le nom (un boîtier télé aussi s'annonce ainsi), puis le type « router ».
Ce que l'utilisateur a réglé à la main passe toujours avant : voir `lan.publish`.
"""
import re

AUTRE = ("unknown", "Autres")
_MULTI, _MAISON, _MOBILE, _ORDI, _RESEAU = "Multimédia", "Maison connectée", "Mobiles", "Ordinateurs & serveurs", "Réseau"

# (expression cherchée, icône, famille) ; \b = bord de mot : « mac » ne doit pas reconnaître « machine à laver »
TABLE = [(re.compile(rx, re.I), icone, famille) for rx, icone, famille in [
    (r"home.?assistant|\bhaos\b", "home", _ORDI),
    (r"nintendo|xbox|playstation|\bps[345]\b|sony interactive|steam ?deck", "gamepad", _MULTI),
    (r"eufy|cam[ée]ra|cam\b|ezviz|hikvision|reolink|hangzhou|sonnette|doorbell", "camera", _MAISON),
    (r"printer|imprimante|\bbrw|epson|canon|\bhp\b|brother", "printer", _MAISON),
    (r"watch|montre|\bsm-[lr]\d", "watch", _MOBILE),
    (r"ipad|tablet|\btab\b|\bsm-[xt]\d", "tablet", _MOBILE),
    (r"harmony|rm ?mini|broadlink|\bir\b|t[ée]l[ée]commande", "home", _MAISON),
    (r"google.?(home|nest|mini)|\bnest\b|alexa|amazon|\becho\b|sonos|speaker|enceinte|homepod|\bbose\b|audiocast|fuchsia", "speaker", _MULTI),
    (r"freebox ?(server|serveur|delta|r[ée]volution)", "router", _RESEAU),
    (r"\btv|tv\b|\bt[ée]l[ée]s?\b|t[ée]l[ée]vis|webos|bravia|roku|chromecast|shield|nvidia|freebox|\bampli|yamaha|denon|\brx-[av]", "tv", _MULTI),
    (r"phone|t[ée]l[ée]phone|pixel|galaxy|\bsm-[sagf]\d|\bs2\d\b", "phone", _MOBILE),
    (r"samsung", "tv", _MULTI),
    (r"\bhue\b|philips|lighting|signify|\blumi\b|ampoule|\blampe", "bulb", _MAISON),
    (r"nuki|serrure", "lock", _MAISON),
    (r"thermostat|\btado\b|netatmo", "thermo", _MAISON),
    (r"espressif|tuya|shelly|smart innovation|\biot\b|\bplug\b|\bprise\b|dreame|roborock|xiaomi|quectel|nanoleaf|shapes|s380", "plug", _MAISON),
    (r"laptop|portable|macbook|thinkpad", "laptop", _ORDI),
    (r"\bpc|\bdesktop\b|\bwin-|\bi?mac\b|\bnuc\b|workstation", "pc", _ORDI),
    (r"\bnas\b|unraid|synology", "nas", _ORDI),
    (r"clawhost", "claw", _ORDI),
    (r"server|serveur|\bqemu\b|\bvm\b|homelab|raspberry|\brpi\b|proxmox", "server", _ORDI),
    (r"router|routeur|switch|r[ée]p[ée]teur|repeater|d-link|\bdgs-|ubiquiti|unifi|tp-link|netgear", "router", _RESEAU),
]]


def _chercher(texte):
    texte = texte if isinstance(texte, str) else ""
    return next(((icone, famille) for rx, icone, famille in TABLE if texte and rx.search(texte)), None)


def deviner(nom="", type_netscan="", fabricant=""):
    """(icône, famille) d'un appareil ; AUTRE si rien ne permet de le dire. Ne lève jamais d'exception."""
    nom, typ = nom if isinstance(nom, str) else "", type_netscan if isinstance(type_netscan, str) else ""
    faible = typ.lower() in ("router", "server", "unknown") or "android" in nom.lower()   # NetScan déduit « phone » de ce même « android »
    return (_chercher(nom) or (None if faible else _chercher(typ)) or _chercher(fabricant)
            or (("phone", _MOBILE) if "android" in nom.lower() or "android" in typ.lower() else None)
            or (("router", _RESEAU) if typ.lower() == "router" else None) or AUTRE)
