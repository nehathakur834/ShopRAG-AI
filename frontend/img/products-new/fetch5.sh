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
