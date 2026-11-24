#!/usr/bin/env bash
# Hero media builder (re-run only when the keyframe or the clip changes). Local ffmpeg only, no network, no spend.
#   bash build/hero_media.sh <keyframe.jpg> [clip.mp4]
# Writes, under site/assets/:
#   img/hero/poster-d.webp (1600x900) + poster-m.webp (720x1280, 9:16 crop on the front door): the graded keyframe = LCP
#   video/hero-d.webm (VP9) + hero-d.mp4 (H.264), 1600x900, <= 2.5 MB each      (only with a clip)
#   video/hero-m.webm + hero-m.mp4, 720x1280, <= 1.2 MB each                       (only with a clip)
# Grade: navy shadows, warm gold highlights, slightly lifted blacks (film look). Grain and vignette are CSS overlays.
# Loop: the last XF seconds crossfade into the first ones, so the end frame flows into frame 0 with no jump.
set -euo pipefail
KF="$1"; CLIP="${2:-${HERO_CLIP:-}}"
SITE="$(cd "$(dirname "$0")/.." && pwd)"; IMG="$SITE/assets/img/hero"; VID="${HERO_VID_OUT:-$SITE/assets/video}"
mkdir -p "$IMG" "$VID"
GRADE="eq=contrast=1.07:saturation=0.9:gamma=0.95,colorbalance=rs=-0.07:gs=-0.02:bs=0.11:rm=0.015:bm=-0.03:rh=0.07:gh=0.035:bh=-0.07,curves=all='0/0.03 0.25/0.22 0.75/0.74 1/0.96'"
# crop centres as a fraction of the source width (the door sits at ~0.69 of the keyframe; the 9:16 crop keeps bay + door)
MX="${MOBILE_CX:-0.62}"

ffmpeg -v error -y -i "$KF" -vf "crop=min(iw\,ih*16/9):min(ih\,iw*9/16),scale=1600:900:flags=lanczos,$GRADE" -c:v libwebp -quality 74 -compression_level 6 "$IMG/poster-d.webp"
ffmpeg -v error -y -i "$KF" -vf "crop=ih*9/16:ih:max(0\,min(iw-ih*9/16\,iw*$MX-ih*9/32)):0,scale=720:1280:flags=lanczos,$GRADE" -c:v libwebp -quality 72 -compression_level 6 "$IMG/poster-m.webp"
echo "posters: $(stat -c%s "$IMG/poster-d.webp") B desktop, $(stat -c%s "$IMG/poster-m.webp") B mobile"

[ -z "$CLIP" ] && { echo "no clip given: posters only"; exit 0; }
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$CLIP"); XF=1.2
BODY_END=$(python3 -c "print(round($DUR-$XF,3))")
TMP="$(mktemp -d)"; trap 'rm -f "$TMP"/*; rmdir "$TMP"' EXIT
# 1) seamless loop at source resolution, graded, 24 fps: [tail xfade head] + body
ffmpeg -v error -y -i "$CLIP" -filter_complex "\
[0:v]fps=24,format=yuv420p,$GRADE,split=3[a][b][c];\
[a]trim=0:$XF,setpts=PTS-STARTPTS[head];\
[b]trim=$XF:$BODY_END,setpts=PTS-STARTPTS[body];\
[c]trim=$BODY_END:$DUR,setpts=PTS-STARTPTS[tail];\
[tail][head]xfade=transition=fade:duration=$XF:offset=0[x];\
[x][body]concat=n=2:v=1[v]" -map "[v]" -an -c:v libx264 -crf 12 -preset slow "$TMP/loop.mp4"
LOOP_DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$TMP/loop.mp4")
# posters = frame 0 of the graded loop, so the fade from poster to video has no jump (the keyframe posters above are replaced)
ffmpeg -v error -y -i "$TMP/loop.mp4" -frames:v 1 -vf "crop=min(iw\,ih*16/9):min(ih\,iw*9/16),scale=1600:900:flags=lanczos" -c:v libwebp -quality 74 -compression_level 6 "$IMG/poster-d.webp"
ffmpeg -v error -y -i "$TMP/loop.mp4" -frames:v 1 -vf "crop=ih*9/16:ih:max(0\,min(iw-ih*9/16\,iw*$MX-ih*9/32)):0,scale=720:1280:flags=lanczos" -c:v libwebp -quality 72 -compression_level 6 "$IMG/poster-m.webp"
echo "posters from loop frame 0: $(stat -c%s "$IMG/poster-d.webp") B desktop, $(stat -c%s "$IMG/poster-m.webp") B mobile"

# 2) encode a variant under a byte cap, stepping the bitrate down until it fits
enc() { # name vf capBytes
  local name="$1" vf="$2" cap="$3" kbps
  kbps=$(python3 -c "print(int($cap*8/1000/$LOOP_DUR*0.9))")
  for _ in 1 2 3 4 5 6; do
    ffmpeg -v error -y -i "$TMP/loop.mp4" -vf "$vf" -an -c:v libvpx-vp9 -b:v "${kbps}k" -maxrate "$((kbps*3/2))k" -bufsize "$((kbps*2))k" -row-mt 1 -deadline good -cpu-used 2 -pass 1 -passlogfile "$TMP/p" -f webm /dev/null
    ffmpeg -v error -y -i "$TMP/loop.mp4" -vf "$vf" -an -c:v libvpx-vp9 -b:v "${kbps}k" -maxrate "$((kbps*3/2))k" -bufsize "$((kbps*2))k" -row-mt 1 -deadline good -cpu-used 2 -pass 2 -passlogfile "$TMP/p" "$VID/$name.webm"
    ffmpeg -v error -y -i "$TMP/loop.mp4" -vf "$vf" -an -c:v libx264 -profile:v high -pix_fmt yuv420p -preset slow -b:v "${kbps}k" -maxrate "$((kbps*3/2))k" -bufsize "$((kbps*2))k" -movflags +faststart "$VID/$name.mp4"
    local w m; w=$(stat -c%s "$VID/$name.webm"); m=$(stat -c%s "$VID/$name.mp4")
    if [ "$w" -le "$cap" ] && [ "$m" -le "$cap" ]; then echo "$name: webm $w B, mp4 $m B (${kbps} kb/s, ${LOOP_DUR}s loop)"; return 0; fi
    kbps=$((kbps*85/100))
  done
  echo "FAILED: $name over $cap bytes"; exit 1
}
enc hero-d "crop=min(iw\,ih*16/9):min(ih\,iw*9/16),scale=1600:900:flags=lanczos" 2500000
enc hero-m "crop=ih*9/16:ih:max(0\,min(iw-ih*9/16\,iw*$MX-ih*9/32)):0,scale=720:1280:flags=lanczos" 1200000
