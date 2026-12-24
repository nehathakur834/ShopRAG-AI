#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
beauty-beard-oil https://www.codebuff.com/api/v1/generate-image/5addb784-55ee-49e1-b7f3-5d2e354a1760.jpg
beauty-biotin-shampoo https://www.codebuff.com/api/v1/generate-image/bdd3e306-3027-43af-881d-08b354a1c67b.jpg
beauty-blush-compact https://www.codebuff.com/api/v1/generate-image/89ebd30b-9153-4b02-9c26-b8ad8aa89d03.jpg
beauty-body-butter https://www.codebuff.com/api/v1/generate-image/77ae6d10-d9ae-435c-a449-435b43a18d46.jpg
beauty-body-lotion https://www.codebuff.com/api/v1/generate-image/6f51622e-aa3a-43fb-b6b9-162efff940c3.jpg
beauty-body-wash https://www.codebuff.com/api/v1/generate-image/04b23c3c-2a11-4abd-8e48-9f2d58d35eda.jpg
beauty-charcoal-face-wash https://www.codebuff.com/api/v1/generate-image/764c215f-75c0-4a89-9869-a940c1d7bcc5.jpg
beauty-clay-face-mask https://www.codebuff.com/api/v1/generate-image/034e492b-117e-4669-a48b-7bd1fe362f1a.jpg
beauty-coffee-body-scrub https://www.codebuff.com/api/v1/generate-image/f7236646-131c-4265-9564-ca35637b67ec.jpg
beauty-eyeliner-pen https://www.codebuff.com/api/v1/generate-image/740fa1f1-b249-421e-b565-9d7232e968fd.jpg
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
