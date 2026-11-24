#!/usr/bin/env bash
# Hero media builder (re-run only when the keyframe or the clip changes). Local ffmpeg only, no network, no spend.
#   bash build/hero_media.sh <keyframe.jpg> [clip.mp4]
# Writes, under site/assets/:
#   img/hero/poster-d.webp (1600x900) + poster-m.webp (720x1280, 9:16 crop on the front door): the graded keyframe = LCP
#   video/hero-d.webm (VP9) + hero-d.mp4 (H.264), 1600x900, <= 2.5 MB each      (only with a clip)
#   video/hero-m.webm + hero-m.mp4, 720x1280, <= 1.2 MB each                       (only with a clip)
# Grade (wow2, 2026-11-24): darker, lower-contrast filmic look: blacks lifted into navy, warm highlights, saturation -10%
# vs the first grade; then a slight soften (gblur 0.6) and fine baked grain so generated surfaces read as photographed.
# Framing: desktop keeps the upper facade and light (the smeared hedge at left and the door hardware fall outside the
# crop); mobile is a 9:16 crop right of the bay, the door's lower half sits in the page's navy fade. CSS adds grain too.
# Loop: the last XF seconds crossfade into the first ones, so the end frame flows into frame 0 with no jump; the
# crossfade is placed at the end of the loop file so playback starts on a clean frame.
set -euo pipefail
KF="$1"; CLIP="${2:-${HERO_CLIP:-}}"
SITE="$(cd "$(dirname "$0")/.." && pwd)"; IMG="$SITE/assets/img/hero"; VID="${HERO_VID_OUT:-$SITE/assets/video}"
mkdir -p "$IMG" "$VID"
GRADE="eq=contrast=0.94:brightness=-0.035:saturation=0.81:gamma=0.97,colorbalance=rs=-0.07:gs=-0.02:bs=0.12:rm=0.015:bm=-0.03:rh=0.085:gh=0.04:bh=-0.08,curves=r='0/0.035 0.5/0.47 1/0.94':g='0/0.045 0.5/0.47 1/0.93':b='0/0.10 0.5/0.49 1/0.90'"
# finish after the crop + scale: soften, then fine grain (temporal for the video, static for the posters)
FIN_V="gblur=sigma=0.6,noise=c0s=7:c0f=t+u:c1s=2:c2s=2"
FIN_P="gblur=sigma=0.6,noise=c0s=7:c0f=u:c1s=2:c2s=2"
D_CROP="${DESKTOP_CROP:-crop=iw*0.61:iw*0.61*9/16:iw*0.39:0}"
# crop centres as a fraction of the source width (the door sits at ~0.69 of the keyframe; the 9:16 crop keeps bay + door)
MX="${MOBILE_CX:-0.75}"
M_CROP="crop=ih*9/16:ih:max(0\\,min(iw-ih*9/16\\,iw*$MX-ih*9/32)):0"

ffmpeg -v error -y -i "$KF" -vf "crop=min(iw\,ih*16/9):min(ih\,iw*9/16),scale=1600:900:flags=lanczos,$GRADE" -c:v libwebp -quality 74 -compression_level 6 "$IMG/poster-d.webp"
ffmpeg -v error -y -i "$KF" -vf "crop=ih*9/16:ih:max(0\,min(iw-ih*9/16\,iw*$MX-ih*9/32)):0,scale=720:1280:flags=lanczos,$GRADE" -c:v libwebp -quality 72 -compression_level 6 "$IMG/poster-m.webp"
echo "posters: $(stat -c%s "$IMG/poster-d.webp") B desktop, $(stat -c%s "$IMG/poster-m.webp") B mobile"

[ -z "$CLIP" ] && { echo "no clip given: posters only"; exit 0; }
DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$CLIP"); XF=1.2
BODY_END=$(python3 -c "print(round($DUR-$XF,3))")
TMP="$(mktemp -d)"; trap 'rm -f "$TMP"/*; rmdir "$TMP"' EXIT
# 1) seamless loop at source resolution, graded, 24 fps: body + [tail xfade head]. The crossfade sits at the END, so
#    frame 0 (and the poster) is a clean frame with no ghosting; body end -> tail and head end -> body start stay continuous
ffmpeg -v error -y -i "$CLIP" -filter_complex "\
[0:v]fps=24,format=yuv420p,$GRADE,split=3[a][b][c];\
[a]trim=0:$XF,setpts=PTS-STARTPTS[head];\
[b]trim=$XF:$BODY_END,setpts=PTS-STARTPTS[body];\
[c]trim=$BODY_END:$DUR,setpts=PTS-STARTPTS[tail];\
[tail][head]xfade=transition=fade:duration=$XF:offset=0[x];\
[body][x]concat=n=2:v=1[v]" -map "[v]" -an -c:v libx264 -crf 12 -preset slow "$TMP/loop.mp4"
LOOP_DUR=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$TMP/loop.mp4")
# posters = frame 0 of the graded loop, so the fade from poster to video has no jump (the keyframe posters above are replaced)
ffmpeg -v error -y -i "$TMP/loop.mp4" -frames:v 1 -vf "$D_CROP,scale=1600:900:flags=lanczos,$FIN_P" -c:v libwebp -quality 74 -compression_level 6 "$IMG/poster-d.webp"
ffmpeg -v error -y -i "$TMP/loop.mp4" -frames:v 1 -vf "$M_CROP,scale=720:1280:flags=lanczos,$FIN_P" -c:v libwebp -quality 72 -compression_level 6 "$IMG/poster-m.webp"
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
enc hero-d "$D_CROP,scale=1600:900:flags=lanczos,$FIN_V" 2500000
enc hero-m "$M_CROP,scale=720:1280:flags=lanczos,$FIN_V" 1200000
