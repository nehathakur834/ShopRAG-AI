#!/bin/bash
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
shoes-football-cleats https://www.codebuff.com/api/v1/generate-image/da507d76-1b26-407f-8c01-ab9c1b5a828c.jpg
shoes-gym-trainers https://www.codebuff.com/api/v1/generate-image/3def5f11-1e23-49ee-abea-a08bc4139745.jpg
shoes-hiking-boots https://www.codebuff.com/api/v1/generate-image/bbdda9a4-edb0-4164-83dd-af6196172701.jpg
shoes-kolhapuri-sandals https://www.codebuff.com/api/v1/generate-image/09e47a04-03f0-4479-ae32-d9105b1ff0fc.jpg
shoes-leather-derbies https://www.codebuff.com/api/v1/generate-image/5e6c5097-0cfb-48bf-aea2-ee524bbeb0c8.jpg
shoes-monk-strap-shoes https://www.codebuff.com/api/v1/generate-image/37ffa1bd-54d8-415f-9dce-73c905471bce.jpg
shoes-oxford-shoes https://www.codebuff.com/api/v1/generate-image/300390fe-356a-44d0-b84b-720c94f736fe.jpg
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
