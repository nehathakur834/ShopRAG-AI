#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
electronics-portable-projector https://www.codebuff.com/api/v1/generate-image/a86b735a-31ec-43f4-a1fe-7246bfbe8b04.jpg
electronics-portable-ssd https://www.codebuff.com/api/v1/generate-image/a490668a-4992-453c-a7bb-4c071492aed2.jpg
electronics-power-bank https://www.codebuff.com/api/v1/generate-image/090b599f-a3fc-45f2-bde6-be325decc26c.jpg
electronics-smart-bulb https://www.codebuff.com/api/v1/generate-image/c343f35d-2a5c-4ea8-b4b5-b0b54df75df9.jpg
electronics-smart-doorbell https://www.codebuff.com/api/v1/generate-image/0d4a7cb8-43fe-4d8f-bc23-b0e70c49af60.jpg
electronics-smart-plug https://www.codebuff.com/api/v1/generate-image/40d6be0f-c9e4-4888-9a02-b660a44e495b.jpg
electronics-smart-scale https://www.codebuff.com/api/v1/generate-image/e4cff45c-7eca-41c5-8741-c88e57208bc1.jpg
electronics-smart-speaker https://www.codebuff.com/api/v1/generate-image/a089c951-d5c5-4c4f-87a3-d327af3fcdd7.jpg
electronics-smart-watch https://www.codebuff.com/api/v1/generate-image/acd0c22c-7a3a-4ed1-b68b-a50743c7ae84.jpg
electronics-tablet-stand https://www.codebuff.com/api/v1/generate-image/022c6243-1bc9-42f3-a876-dc9d6e6b7184.jpg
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
