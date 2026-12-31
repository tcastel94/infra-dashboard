#!/usr/bin/env bash
# Refabrique static/vendor/three-<version>.min.js : la bibliothèque 3D de la nouvelle interface, figée dans le dépôt.
#
# À LANCER EN SESSION CLOUD, JAMAIS SUR LE HOMELAB : le Homelab n'a besoin ni de npm, ni d'esbuild, il lit le fichier du dépôt.
# Principe : comme une image Docker au tag figé. Les deux archives viennent du registre npm, leur empreinte est vérifiée,
# puis esbuild n'en garde que les classes listées plus bas (1,7 Mo -> environ 625 Ko).
#
# Usage : bash tools/vendor-three.sh           refuse d'écraser un fichier existant
#         bash tools/vendor-three.sh --force   le refabrique (relançable sans risque : même entrée, même sortie)
# Monter de version : changer THREE_V et THREE_SHA (« npm view three@X dist.integrity »), puis le nom du fichier dans les
# import de static/neuf/js. Le nom porte la version parce que le navigateur garde static/vendor 24 h en cache.
set -euo pipefail

THREE_V=0.188.0
THREE_SHA="GaivmqgAanchd5Jcw3qV2BY6HwWjkJsYDIuG7MHFNAiVFqrJJjgUtZR+wfCNNIfoWb7pFGcI5nywzfeyvCamYg=="
ESBUILD_V=0.28.2
ESBUILD_SHA="4xTZr1FUmSoQW4XIWmit3tzQrUTZM+N3P0XV8xROKYF50XfI7xeO90+1bZvNwxIufQ9hDQVRJH5YhgPVF8A/HQ=="

# Classes de three.js utilisées par la baie et par la vue des flux : tout ce qui n'est pas ici est retiré du fichier
CLASSES="REVISION AdditiveBlending BackSide Box3 BoxGeometry BufferAttribute BufferGeometry CanvasTexture CatmullRomCurve3
CircleGeometry Color CylinderGeometry DirectionalLight DoubleSide ExtrudeGeometry Fog Group HalfFloatType HemisphereLight
InstancedMesh Matrix4 Mesh MeshBasicMaterial MeshPhysicalMaterial MeshStandardMaterial NeutralToneMapping NoColorSpace Object3D
PCFShadowMap PMREMGenerator PerspectiveCamera PlaneGeometry PointLight Points Raycaster RepeatWrapping RingGeometry
SRGBColorSpace Scene ShaderMaterial Shape ShapeGeometry SphereGeometry SpotLight TorusGeometry TubeGeometry Vector2 Vector3
WebGLRenderTarget WebGLRenderer"
MODULES="geometries/RoundedBoxGeometry postprocessing/EffectComposer postprocessing/RenderPass
postprocessing/UnrealBloomPass postprocessing/OutputPass objects/Reflector"

RACINE="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
SORTIE="$RACINE/static/vendor/three-$THREE_V.min.js"
LICENCE="$RACINE/static/vendor/three-LICENSE.txt"

if [[ -e "$SORTIE" && "${1:-}" != "--force" ]]; then
    echo "Déjà présent : $SORTIE (ajoute --force pour le refabriquer)" >&2
    exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# telecharger <adresse> <empreinte sha512 en base64> <dossier> : refuse toute archive qui ne correspond pas à l'empreinte
telecharger() {
    local url="$1" attendu="$2" dossier="$3" lu
    mkdir -p "$dossier"
    curl -fsSL --retry 3 "$url" -o "$dossier.tgz"
    lu="$(openssl dgst -sha512 -binary "$dossier.tgz" | openssl base64 -A)"
    if [[ "$lu" != "$attendu" ]]; then
        echo "Empreinte inattendue pour $url : arrêt" >&2
        exit 1
    fi
    tar -xzf "$dossier.tgz" -C "$dossier" --strip-components=1
}

telecharger "https://registry.npmjs.org/three/-/three-$THREE_V.tgz" "$THREE_SHA" "$TMP/node_modules/three"
telecharger "https://registry.npmjs.org/@esbuild/linux-x64/-/linux-x64-$ESBUILD_V.tgz" "$ESBUILD_SHA" "$TMP/esbuild"

# Entrée : une ligne pour les classes, une par module complémentaire
{
    echo "export { $(echo $CLASSES | tr ' ' ',') } from 'three';"
    for m in $MODULES; do
        echo "export { ${m##*/} } from 'three/addons/$m.js';"
    done
} > "$TMP/entree.js"

(cd "$TMP" && ./esbuild/bin/esbuild entree.js --bundle --minify --format=esm --legal-comments=inline --log-level=warning --outfile=sortie.js)

install -m 644 "$TMP/sortie.js" "$SORTIE"
install -m 644 "$TMP/node_modules/three/LICENSE" "$LICENCE"
echo "Écrit : ${SORTIE#"$RACINE"/} ($(wc -c < "$SORTIE") octets), sha256 $(sha256sum "$SORTIE" | cut -c1-16)"
