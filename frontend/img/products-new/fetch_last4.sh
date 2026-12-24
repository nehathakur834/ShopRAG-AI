#!/bin/bash
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
shoes-ballet-flats https://www.codebuff.com/api/v1/generate-image/564b151e-c071-4481-9ded-3deaa9bd7b68.jpg
shoes-court-sneakers https://www.codebuff.com/api/v1/generate-image/82ab67d5-58fe-4dcc-9c64-1fcaab823f50.jpg
shoes-espadrilles https://www.codebuff.com/api/v1/generate-image/e37748b9-68f2-4b6f-99e5-0765e3bae76c.jpg
shoes-block-heel-sandals https://www.codebuff.com/api/v1/generate-image/8acf66fd-bb25-4e10-94f5-bc87c3bde760.jpg
shoes-chelsea-boots https://www.codebuff.com/api/v1/generate-image/8730372b-068a-4e67-9bfa-7e63f61ccaea.jpg
shoes-high-top-sneakers https://www.codebuff.com/api/v1/generate-image/be03c73c-d3ac-48ea-b9ca-5c466d302481.jpg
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
