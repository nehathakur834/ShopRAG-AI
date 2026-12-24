#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
electronics-digital-voice-recorder https://www.codebuff.com/api/v1/generate-image/f60fa086-bf67-4492-9bb9-7c8dd00bdf70.jpg
electronics-fhd-webcam https://www.codebuff.com/api/v1/generate-image/68406850-0f32-4d9d-80bd-d9ab3f7c0727.jpg
electronics-fitness-band https://www.codebuff.com/api/v1/generate-image/8ccdc736-6096-4f80-8e88-bbfaed4a1690.jpg
electronics-gaming-controller https://www.codebuff.com/api/v1/generate-image/a8b638e0-31b1-4531-bee0-87471d88d9b8.jpg
electronics-laptop-cooling-pad https://www.codebuff.com/api/v1/generate-image/4decd893-97d6-415a-b7ac-b07e3f81b72e.jpg
electronics-laptop-stand https://www.codebuff.com/api/v1/generate-image/cdf56fe8-6133-414f-b18d-c991b5ac32cf.jpg
electronics-led-desk-lamp https://www.codebuff.com/api/v1/generate-image/90522fa2-5131-4410-b288-57f6b1f5bc77.jpg
electronics-mechanical-keyboard https://www.codebuff.com/api/v1/generate-image/225f9aba-cc4f-42be-8069-4d69d84a4d6a.jpg
electronics-mini-tripod https://www.codebuff.com/api/v1/generate-image/fa3ce5ac-a94e-427a-af0f-d1bf37e59c81.jpg
electronics-over-ear-headphones https://www.codebuff.com/api/v1/generate-image/143fa5c6-07ec-4c31-be26-7a1c0b6cd889.jpg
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
