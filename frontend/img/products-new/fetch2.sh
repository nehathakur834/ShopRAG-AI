#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
apparel-rain-jacket https://www.codebuff.com/api/v1/generate-image/c9930a21-d872-4c90-8728-2408fafe68f2.jpg
apparel-ribbed-tank-top https://www.codebuff.com/api/v1/generate-image/b64a6e9e-a8df-4b01-81f9-a91b6041b4f5.jpg
apparel-sleeveless-blouse https://www.codebuff.com/api/v1/generate-image/9aa34b9b-c9a3-4325-b066-acafd8ec7c8c.jpg
apparel-slim-fit-jeans https://www.codebuff.com/api/v1/generate-image/9b7ceb72-5cf8-4c0e-b2df-1ab08e3a5cb1.jpg
apparel-sweatshirt https://www.codebuff.com/api/v1/generate-image/e0af84bd-9573-4325-9911-09f8621b3aab.jpg
apparel-track-pants https://www.codebuff.com/api/v1/generate-image/40aa9b9f-71ba-4c55-ac79-d7a880b5d8e1.jpg
apparel-turtleneck-sweater https://www.codebuff.com/api/v1/generate-image/28783768-436b-422f-b3cc-0a2ea8a0b469.jpg
apparel-wrap-dress https://www.codebuff.com/api/v1/generate-image/0fc95a51-24b2-4525-927d-ff90662a2fcd.jpg
beauty-aloe-vera-gel https://www.codebuff.com/api/v1/generate-image/a576227e-8726-4040-824d-e1e73b44e717.jpg
beauty-argan-hair-oil https://www.codebuff.com/api/v1/generate-image/61304570-d882-4c7f-ba32-1ef8f3c5f213.jpg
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
