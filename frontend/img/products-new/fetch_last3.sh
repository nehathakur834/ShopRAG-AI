#!/bin/bash
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
home-kitchen-storage-basket https://www.codebuff.com/api/v1/generate-image/ea546931-2ebb-4d9c-b36d-353e1ac46055.jpg
home-kitchen-wall-clock https://www.codebuff.com/api/v1/generate-image/659f2a0c-8244-4dc7-a9d6-432ff3c0468f.jpg
home-kitchen-wall-shelf https://www.codebuff.com/api/v1/generate-image/a2bfbff7-fe6e-4bf4-88a3-7d8b0b53a2f1.jpg
home-kitchen-wooden-serving-tray https://www.codebuff.com/api/v1/generate-image/20291b31-6592-4c05-a8e0-2e31c193638a.jpg
shoes-ankle-boots https://www.codebuff.com/api/v1/generate-image/971948cd-5c03-422d-85e0-cdc6af939e63.jpg
shoes-boat-shoes https://www.codebuff.com/api/v1/generate-image/67130617-7b96-4c41-818c-e4fef0732236.jpg
shoes-brogue-shoes https://www.codebuff.com/api/v1/generate-image/0267c430-d592-46a4-bde4-997473994956.jpg
shoes-canvas-sneakers https://www.codebuff.com/api/v1/generate-image/107d4265-7a76-4eb8-97c1-a283a9c42a9d.jpg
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
