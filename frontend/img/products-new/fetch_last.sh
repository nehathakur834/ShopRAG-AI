#!/bin/bash
# Download staged product images and convert them to JPEG.
cd "$(dirname "$0")" || exit 1
while read -r n u; do
  [ -z "$n" ] && continue
  grep -q "^$n " map.txt 2>/dev/null || echo "$n $u" >> map.txt
  if [ -f "$n.jpg" ] && [ "$(file -b "$n.jpg" | cut -c1-4)" = "JPEG" ]; then continue; fi
  curl -sS --retry 5 --retry-delay 3 -o "$n.png" "$u" &
done <<'EOF'
home-kitchen-bath-mat https://www.codebuff.com/api/v1/generate-image/fd45ec7a-74ea-4e4c-a2ff-8accde2f8d3b.jpg
home-kitchen-bath-towel-set https://www.codebuff.com/api/v1/generate-image/56dbbf4b-445a-48f2-9cae-4ea0cd1b7e9a.jpg
home-kitchen-cast-iron-skillet https://www.codebuff.com/api/v1/generate-image/96059fca-4dea-4401-8283-996f1e1e4257.jpg
home-kitchen-ceramic-dinner-plates https://www.codebuff.com/api/v1/generate-image/975a3650-7957-45db-83ee-2f9904d695d5.jpg
home-kitchen-ceramic-mug-set https://www.codebuff.com/api/v1/generate-image/522302d5-a8ce-437d-b856-0de49887cde5.jpg
home-kitchen-ceramic-planter https://www.codebuff.com/api/v1/generate-image/5da4a659-7190-495e-9e6b-8ba1209420ca.jpg
home-kitchen-ceramic-vase https://www.codebuff.com/api/v1/generate-image/ea8ea5d0-58fd-4bd1-9359-0ff65cc341f9.jpg
home-kitchen-cotton-apron https://www.codebuff.com/api/v1/generate-image/178dafe5-8960-4531-ad83-6281ac813476.jpg
home-kitchen-cotton-bedsheet https://www.codebuff.com/api/v1/generate-image/3da9df1b-22e7-4704-8d31-05835d4d84a1.jpg
home-kitchen-cotton-throw-blanket https://www.codebuff.com/api/v1/generate-image/f1b780fa-bba0-43d1-b680-8b0c2e66046d.jpg
home-kitchen-cushion-cover-set https://www.codebuff.com/api/v1/generate-image/c7862bfa-d78c-44dd-953b-8666ba9a8520.jpg
home-kitchen-electric-induction-cooktop https://www.codebuff.com/api/v1/generate-image/8bc67b10-2412-4139-b430-738fd1d18556.jpg
home-kitchen-french-press-coffee-maker https://www.codebuff.com/api/v1/generate-image/ae756e28-75e9-498d-bfe6-ad518c4b38c5.jpg
home-kitchen-glass-container-set https://www.codebuff.com/api/v1/generate-image/89291066-d06b-4b22-a1fd-3fc6269b781e.jpg
home-kitchen-glass-storage-jars https://www.codebuff.com/api/v1/generate-image/59f3c67c-4ccc-4765-a6d7-7ef08ecb926b.jpg
home-kitchen-non-stick-pan https://www.codebuff.com/api/v1/generate-image/865a1548-00e6-4ac2-9bc1-16fb7804e659.jpg
home-kitchen-pressure-cooker https://www.codebuff.com/api/v1/generate-image/42f75c3d-4700-4253-8635-1a18628b9376.jpg
home-kitchen-silicone-spatula-set https://www.codebuff.com/api/v1/generate-image/1207b0ef-b840-4aea-9069-882bde517862.jpg
home-kitchen-stainless-steel-kettle https://www.codebuff.com/api/v1/generate-image/1696844d-af71-4ea9-8dc6-8f25d1082533.jpg
home-kitchen-stainless-steel-tiffin-set https://www.codebuff.com/api/v1/generate-image/7b7b3e46-bf98-4f42-b57b-9d09897b6196.jpg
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
