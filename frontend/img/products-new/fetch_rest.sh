#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
beauty-nail-care-kit https://www.codebuff.com/api/v1/generate-image/69873c9d-5398-47e5-82f9-5438c19ddd81.jpg
beauty-rose-water-toner https://www.codebuff.com/api/v1/generate-image/d2238fbd-cab7-40f7-9d24-933c0fe113d0.jpg
beauty-sheet-mask-pack https://www.codebuff.com/api/v1/generate-image/5bcd3e27-63c7-4074-8daf-8d162033dbde.jpg
beauty-sunscreen-spf-50 https://www.codebuff.com/api/v1/generate-image/74ca77ea-9555-4190-a305-66b2f356e0d6.jpg
beauty-under-eye-cream https://www.codebuff.com/api/v1/generate-image/f3075c0c-6daa-4721-ae2e-dd42fb33046b.jpg
beauty-vitamin-c-serum https://www.codebuff.com/api/v1/generate-image/bfeef923-73a8-4d2e-b446-75c0dbcb8c83.jpg
electronics-action-camera https://www.codebuff.com/api/v1/generate-image/23c9bb57-fbe1-4df6-9925-fb8c67ba78c4.jpg
electronics-bluetooth-soundbar https://www.codebuff.com/api/v1/generate-image/7c9bd15e-75da-45c1-9e54-e00caf0096e2.jpg
electronics-bluetooth-speaker https://www.codebuff.com/api/v1/generate-image/ee7f4e8e-3855-4dbe-b80d-3f9fa6c8f453.jpg
electronics-car-phone-mount https://www.codebuff.com/api/v1/generate-image/36fd4af4-a4a0-4a7d-9866-00370fd9ee34.jpg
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
electronics-usb-c-hub https://www.codebuff.com/api/v1/generate-image/05ac9b81-60cb-49f7-b04e-0c7b10a279be.jpg
electronics-usb-microphone https://www.codebuff.com/api/v1/generate-image/7201e79e-5bb6-4890-b79e-fd9ff5c96dc8.jpg
electronics-wireless-charger https://www.codebuff.com/api/v1/generate-image/b51516eb-8278-4afd-a0c6-d95704219db5.jpg
electronics-wireless-earbuds https://www.codebuff.com/api/v1/generate-image/38d0dff7-2aa3-4971-b97c-1cc99f2a4fa8.jpg
electronics-wireless-keyboard https://www.codebuff.com/api/v1/generate-image/a52ab956-ab41-4421-9259-d2aa0e69c956.jpg
electronics-wireless-mouse https://www.codebuff.com/api/v1/generate-image/8e5873a5-f031-49ba-9b3c-2f95369d80ba.jpg
home-kitchen-aroma-diffuser https://www.codebuff.com/api/v1/generate-image/490034c7-a9fe-490d-8c00-51a482ba98c4.jpg
home-kitchen-bamboo-cutting-board https://www.codebuff.com/api/v1/generate-image/c1da1ee7-a4e9-48ea-a58d-2ee15b808e28.jpg
home-kitchen-bamboo-dish-rack https://www.codebuff.com/api/v1/generate-image/11131bf6-347f-4e83-92f2-67a9d72c0d8b.jpg
home-kitchen-bamboo-laundry-basket https://www.codebuff.com/api/v1/generate-image/ea9f6a11-c866-489c-9fe3-79da3822b03e.jpg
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
