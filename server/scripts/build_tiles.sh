#!/usr/bin/env bash
# Builds the Almaty vector-tile package (OSM, Protomaps schema) and stores it in S3.
#
#   ./server/scripts/build_tiles.sh            # latest daily build
#   BUILD=20261115 ./server/scripts/build_tiles.sh
#
# Output: data/tiles/almaty.pmtiles (served by the `tiles` service in docker compose)
#         s3://$S3_BUCKET/tiles/almaty.pmtiles (canonical copy for staging / production)
# Needs Docker and network access to build.protomaps.com.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="$ROOT/data/tiles"
mkdir -p "$OUT"

if [[ -z "${BUILD:-}" ]]; then
  BUILD="$(date -u -v-1d +%Y%m%d 2>/dev/null || date -u -d yesterday +%Y%m%d)"
fi
# City + mountains + Charyn / Kolsai / Kaindy / Issyk (west,south,east,north).
BBOX="${BBOX:-76.60,42.75,79.50,43.65}"
MAXZOOM="${MAXZOOM:-15}"

echo "Extracting Protomaps build $BUILD, bbox $BBOX, z0-$MAXZOOM"
docker run --rm -v "$OUT:/data" protomaps/go-pmtiles \
  extract "https://build.protomaps.com/$BUILD.pmtiles" /data/almaty.pmtiles \
  --bbox="$BBOX" --maxzoom="$MAXZOOM"

ls -lh "$OUT/almaty.pmtiles"

if docker compose -f "$ROOT/docker-compose.yml" ps minio --status running >/dev/null 2>&1; then
  echo "Uploading to S3 (MinIO)"
  docker run --rm --network "$(basename "$ROOT")_default" -v "$OUT:/data" \
    -e S3_ACCESS_KEY="${S3_ACCESS_KEY:-jol}" -e S3_SECRET_KEY="${S3_SECRET_KEY:-jol-secret}" \
    --entrypoint sh minio/mc -c \
    'mc alias set local http://minio:9000 "$S3_ACCESS_KEY" "$S3_SECRET_KEY" >/dev/null &&
     mc cp /data/almaty.pmtiles local/jol/tiles/almaty.pmtiles'
fi
echo "Done. Tiles: http://localhost:8080/almaty.json"
