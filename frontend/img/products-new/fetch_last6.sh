#!/bin/bash
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
shoes-peshawari-sandals https://www.codebuff.com/api/v1/generate-image/9273d91c-246f-4a6f-88eb-3a3e9ad243c5.jpg
shoes-rain-boots https://www.codebuff.com/api/v1/generate-image/34f12506-4928-4958-a760-8a7e58b5fe0e.jpg
shoes-running-shoes https://www.codebuff.com/api/v1/generate-image/355dda05-aa4f-4ae8-8edf-2f14d4da3109.jpg
shoes-slide-sandals https://www.codebuff.com/api/v1/generate-image/b3c365a7-31e9-4dec-94bc-ddfbcaae7f97.jpg
shoes-slingback-heels https://www.codebuff.com/api/v1/generate-image/44b8b317-eee8-41e9-a81e-555c64e039ba.jpg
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
