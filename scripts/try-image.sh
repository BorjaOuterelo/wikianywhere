#!/bin/sh
# Try an image with a throwaway wiki, away from your real one:
#   scripts/try-image.sh [IMAGE]
# Run it on the kind of machine that people use, such as a NAS. It opens no port, and
# removes its container and its wiki at the end. The image itself stays.
set -eu

image=${1:-ghcr.io/borjaouterelo/wikianywhere:edge}
here=$(dirname "$0")
name=wikianywhere-try-$$

cleanup() {
  status=$?
  if [ "$status" -ne 0 ]; then docker logs "$name" 2>&1 | tail -n 20 || true; fi
  docker rm --force "$name" >/dev/null 2>&1 || true
  docker volume rm "$name" >/dev/null 2>&1 || true
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT TERM

in_image() {
  docker run --rm --read-only --tmpfs /tmp --cap-drop ALL --volume "$name:/state" \
    --env WIKIANYWHERE_VAULT=/state/vault "$image" "$@"
}

credentials=$(docker run --rm "$image" create-token)
token=$(echo "$credentials" | sed -n 's/^Token: //p')
hash=$(echo "$credentials" | sed -n 's/^WIKIANYWHERE_TOKEN_HASH: //p')

in_image --version
in_image init
docker run --detach --name "$name" --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true --memory 512m --volume "$name:/state" \
  --env WIKIANYWHERE_VAULT=/state/vault --env "WIKIANYWHERE_TOKEN_HASH=$hash" "$image" >/dev/null
docker exec "$name" wikianywhere doctor
docker exec --interactive --env "TRY_TOKEN=$token" "$name" python - <"$here/try_image.py"
echo "This image works: $image"
