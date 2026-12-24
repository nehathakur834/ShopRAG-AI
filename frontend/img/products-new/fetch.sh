#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
accessories-analog-watch https://www.codebuff.com/api/v1/generate-image/232a4f3e-6c93-476c-a32a-860fef487b4c.jpg
accessories-baseball-cap https://www.codebuff.com/api/v1/generate-image/25ad90e4-b0b5-4f7e-ad41-1908fd641bba.jpg
accessories-canvas-backpack https://www.codebuff.com/api/v1/generate-image/64f583dc-0798-443c-bfa3-a8f837840069.jpg
accessories-card-holder https://www.codebuff.com/api/v1/generate-image/6f7eaa6a-4e6a-47f4-91bd-66324ddf2a93.jpg
accessories-chronograph-watch https://www.codebuff.com/api/v1/generate-image/0d1cd2dc-207f-404e-b07c-a713fd04621d.jpg
accessories-cotton-tote-bag https://www.codebuff.com/api/v1/generate-image/15eed2b5-8dfd-465f-a3c3-a74d742c718a.jpg
accessories-crossbody-bag https://www.codebuff.com/api/v1/generate-image/50e494da-4bd6-4af2-9d9b-743214bf8df4.jpg
accessories-laptop-sleeve https://www.codebuff.com/api/v1/generate-image/880c4e43-8280-472e-b6bb-02b606bc909f.jpg
accessories-leather-belt https://www.codebuff.com/api/v1/generate-image/3c459c06-4d89-4337-9427-01eab6ae464f.jpg
accessories-leather-gloves https://www.codebuff.com/api/v1/generate-image/dc07fd34-8f0b-4993-99dc-b7dbee5982c1.jpg
accessories-leather-journal https://www.codebuff.com/api/v1/generate-image/24fc3b40-f2b4-4b54-a1a5-260567d6c125.jpg
accessories-leather-wallet https://www.codebuff.com/api/v1/generate-image/5d7f7929-d653-4ef7-a03b-6364f509b37d.jpg
accessories-luggage-tag https://www.codebuff.com/api/v1/generate-image/f139e216-c2b7-4fa4-8255-3cc19d306e45.jpg
accessories-passport-holder https://www.codebuff.com/api/v1/generate-image/c3499a18-1e02-4fdc-a1de-57030353f074.jpg
accessories-pendant-necklace https://www.codebuff.com/api/v1/generate-image/60988f0d-64f1-44c0-8066-6a3132b1cc72.jpg
accessories-phone-crossbody-pouch https://www.codebuff.com/api/v1/generate-image/1d6c7d13-a0c6-48d3-8a7d-d78249908f97.jpg
accessories-reading-glasses https://www.codebuff.com/api/v1/generate-image/89a327cc-e62c-4b21-8c9c-1050b00c43ef.jpg
accessories-silk-scarf https://www.codebuff.com/api/v1/generate-image/798908e3-762b-4171-846c-5c55d0701296.jpg
accessories-silver-bracelet https://www.codebuff.com/api/v1/generate-image/3b93e08c-7d9d-4772-8543-2040af9c85ab.jpg
accessories-stud-earrings https://www.codebuff.com/api/v1/generate-image/66a15851-acf2-491b-92c3-d0c80bf0a3a5.jpg
accessories-sunglasses https://www.codebuff.com/api/v1/generate-image/277224be-b505-4dc7-a3eb-278676055361.jpg
accessories-travel-belt-bag https://www.codebuff.com/api/v1/generate-image/d7ab5358-59c5-422d-a049-8da31d712634.jpg
accessories-travel-duffel-bag https://www.codebuff.com/api/v1/generate-image/d374f36f-d1f4-4f3b-98f0-0105a63d53ae.jpg
accessories-umbrella https://www.codebuff.com/api/v1/generate-image/bbec2a02-d9af-4a6b-899f-5894b888f666.jpg
accessories-wool-beanie https://www.codebuff.com/api/v1/generate-image/e5bfaced-3f8e-4ab6-b09f-a09bde67a9a2.jpg
accessories-wool-muffler https://www.codebuff.com/api/v1/generate-image/9bb61635-2895-4a1c-b1c1-a2d05f84e9fe.jpg
apparel-a-line-dress https://www.codebuff.com/api/v1/generate-image/f47a4335-7c35-43ac-a479-dbbaeafb2cc2.jpg
apparel-anarkali-kurta https://www.codebuff.com/api/v1/generate-image/8307a0fc-f2b1-4540-a386-e99a0e0a0fd4.jpg
apparel-cargo-joggers https://www.codebuff.com/api/v1/generate-image/6d846243-0fc4-4c02-b695-4d6055baf1c4.jpg
apparel-cargo-shorts https://www.codebuff.com/api/v1/generate-image/b99aa73e-9e40-4c6b-a5e7-b657632de342.jpg
apparel-chikankari-kurta https://www.codebuff.com/api/v1/generate-image/91ad51cc-9d87-4739-a66e-eedcf223cfc0.jpg
apparel-chino-trousers https://www.codebuff.com/api/v1/generate-image/f3c45956-9e0b-4f4f-b4b0-8b40caad33a7.jpg
apparel-corduroy-trousers https://www.codebuff.com/api/v1/generate-image/e8ceb1bf-8917-4bbd-975f-77e6bfc22c08.jpg
apparel-cotton-shirt https://www.codebuff.com/api/v1/generate-image/97932f38-9ccd-4894-8a89-7727a81ec807.jpg
apparel-denim-jacket https://www.codebuff.com/api/v1/generate-image/5695dd34-18c1-47f3-8f44-0c2be106c48e.jpg
apparel-denim-skirt https://www.codebuff.com/api/v1/generate-image/bdd57491-f5a2-4fa4-8a99-4e7f0b465149.jpg
apparel-flannel-shirt https://www.codebuff.com/api/v1/generate-image/7389b042-a975-43ca-9b7c-530e451a8cbf.jpg
apparel-formal-blazer https://www.codebuff.com/api/v1/generate-image/55464aa9-0dbb-4c05-b202-8ee778350077.jpg
apparel-graphic-t-shirt https://www.codebuff.com/api/v1/generate-image/af9acd5d-49c6-4c2a-9c52-4bb44e5574ce.jpg
apparel-hoodie https://www.codebuff.com/api/v1/generate-image/cc3696d0-0fff-4954-8381-32f71732e639.jpg
apparel-knit-cardigan https://www.codebuff.com/api/v1/generate-image/203678f2-8bb9-42d0-9b08-4efdc4ad6fc9.jpg
apparel-kurta https://www.codebuff.com/api/v1/generate-image/97a420ac-62da-4b64-ac42-0462bbe1864d.jpg
apparel-linen-shirt https://www.codebuff.com/api/v1/generate-image/f7d01f0b-ee9c-4d1c-9925-f768ec4d6843.jpg
apparel-linen-shorts https://www.codebuff.com/api/v1/generate-image/1df7b341-374b-4308-ae6d-796370120b48.jpg
apparel-maxi-dress https://www.codebuff.com/api/v1/generate-image/46db1380-3b04-44ac-b460-0d33aafd1cb8.jpg
apparel-oversized-t-shirt https://www.codebuff.com/api/v1/generate-image/a61b347b-54e3-4846-8bb7-4427c290c0da.jpg
apparel-palazzo-pants https://www.codebuff.com/api/v1/generate-image/875980c5-34d1-4b27-845a-82d34ea28d84.jpg
apparel-pleated-skirt https://www.codebuff.com/api/v1/generate-image/35c45066-857a-41a0-8d5d-777c2dc09f74.jpg
apparel-puffer-jacket https://www.codebuff.com/api/v1/generate-image/60546678-759e-467e-b46f-093c81a2cd71.jpg
apparel-quilted-jacket https://www.codebuff.com/api/v1/generate-image/0faaf275-db3f-40a5-8ab9-cfb290a3b731.jpg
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
