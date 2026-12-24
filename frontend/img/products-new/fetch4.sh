#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
beauty-face-cleansing-brush https://www.codebuff.com/api/v1/generate-image/908f787f-59a9-4932-b51e-868a2da7b276.jpg
beauty-hair-mask https://www.codebuff.com/api/v1/generate-image/590f9094-b3df-4aff-9fdb-83199807b416.jpg
beauty-hair-serum https://www.codebuff.com/api/v1/generate-image/71980d66-5f9b-487f-99e7-e37a334bf0b3.jpg
beauty-highlighter-palette https://www.codebuff.com/api/v1/generate-image/a18ade41-77c7-4139-9323-6c91927c9fa2.jpg
beauty-hydrating-moisturiser https://www.codebuff.com/api/v1/generate-image/461354d3-d038-47b3-9063-3a1beb1edd37.jpg
beauty-kajal-pencil https://www.codebuff.com/api/v1/generate-image/55eab5be-3a9d-46fc-8b26-a376e5d21dd8.jpg
beauty-lip-balm-trio https://www.codebuff.com/api/v1/generate-image/96714066-996a-4d96-a7ac-b541f90372da.jpg
beauty-lip-gloss https://www.codebuff.com/api/v1/generate-image/2aa4a60a-1be8-4735-8699-14b75596c448.jpg
beauty-matte-lipstick https://www.codebuff.com/api/v1/generate-image/03ad484e-adf0-4bf6-b1d8-26f2ad6294a7.jpg
beauty-micellar-water https://www.codebuff.com/api/v1/generate-image/e92b7230-6c68-4d42-955e-3ebfd3e4866f.jpg
EOF
wait
for f in *.png; do
  [ -f "$f" ] || continue
  n=${f%.png}
  if sips -s format jpeg "$f" --out "$n.jpg" >/dev/null 2>&1; then rm -f "$f"; else echo "CONVERT FAIL $n"; fi
done
echo "BAD:"
for f in *.jpg; do
  [ -f "$f" ] || continue
  [ "$(file -b "$f" | cut -c1-4)" = "JPEG" ] || echo "$f"
done
echo ALLDONE
ls *.jpg | wc -l
