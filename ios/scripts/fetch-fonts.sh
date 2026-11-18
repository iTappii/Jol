#!/usr/bin/env bash
# Downloads Lora and Manrope (SIL Open Font License) into JoLUI resources.
set -euo pipefail
DIR="$(cd "$(dirname "$0")/.." && pwd)/JoLKit/Sources/JoLUI/Resources/Fonts"
mkdir -p "$DIR"
BASE="https://raw.githubusercontent.com/google/fonts/main/ofl"
curl -fsSL "$BASE/lora/Lora%5Bwght%5D.ttf" -o "$DIR/Lora.ttf"
curl -fsSL "$BASE/manrope/Manrope%5Bwght%5D.ttf" -o "$DIR/Manrope.ttf"
curl -fsSL "$BASE/lora/OFL.txt" -o "$DIR/Lora-OFL.txt"
curl -fsSL "$BASE/manrope/OFL.txt" -o "$DIR/Manrope-OFL.txt"
echo "Fonts saved to $DIR"
