#!/usr/bin/env bash
# code: language=shell
# Acceptance checks for system-tts-phonon-adapter (awfulwoman/infra).
# English-only by design: the model map has the single 'phonon' entry.
#
#   BASE_URL=http://192.168.1.99:8001 ./check.sh
#
# Needs only curl and od (both POSIX; od does audio signature checks).
set -euo pipefail

BASE_URL="${BASE_URL:-http://192.168.1.99:8001}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

say()  { printf 'OK   %s\n' "$1"; }
fail() { printf 'FAIL %s\n' "$1" >&2; exit 1; }

# POSTs a JSON body to /v1/audio/speech; echoes "<http_code> <content_type>"
speech() {
    curl -sS -m 60 -o "$tmp/body" -w '%{http_code} %{content_type}' \
        -H 'Content-Type: application/json' -d "$1" "$BASE_URL/v1/audio/speech"
}

# Audio-signature helper: prints the first four bytes as hex.
sig4() { od -An -tx1 -N4 "$1" | tr -d ' \n'; }
# first4 = <hex> ; verifies the hex prefix, so no "file"(1) dependency.
check_sig() { [ "$(sig4 "$tmp/body")" = "$2" ] || fail "$1 signature: got '$(sig4 "$tmp/body")', want $2"; }

# --- 1. Health: 200 plus Ollama reachability object -----------------------
code="$(curl -sS -m 10 -o "$tmp/health" -w '%{http_code}' "$BASE_URL/health")"
[ "$code" = "200" ] || fail "GET /health -> $code"
grep -q '"reachable": *true' "$tmp/health" \
    || fail "health body reports ollama unreachable: $(cat "$tmp/health")"
say "GET /health -> 200, ollama reachable"
if grep -q '"phonon:latest"' "$tmp/health"; then
    say "health reports single-entry model map (phonon -> phonon:latest)"
else
    fail "health body missing phonon:latest model map: $(cat "$tmp/health")"
fi

# --- 2. THE regression this proxy exists for ------------------------------
# Ollama itself 400s on voice "alloy" and response_format "opus"; the
# proxy must absorb both and return Ogg Opus.
resp="$(speech '{"model":"phonon","input":"Hello Charlie","voice":"alloy","response_format":"opus"}')"
code="${resp%% *}"; mime="${resp#* }"
[ "$code" = "200" ] || fail "opus + voice=alloy -> $code"
[ "$mime" = "audio/opus" ] || fail "opus content type: got '$mime', want audio/opus"
# OggS (0x4f 67 67 53) — the Ogg container Ollama never produces itself.
check_sig "opus output" "4f676753"
say "opus + voice=alloy -> 200, Ogg Opus confirmed"

# --- 3. mp3 (OpenAI's default response_format) ----------------------------
resp="$(speech '{"model":"phonon","input":"Hello Charlie","voice":"alloy","response_format":"mp3"}')"
code="${resp%% *}"; mime="${resp#* }"
[ "$code" = "200" ] || fail "mp3 -> $code"
[ "$mime" = "audio/mpeg" ] || fail "mp3 content type: got '$mime', want audio/mpeg"
# ID3 tag (0x49 44 33 ...) or MPEG frame sync (0xFF 0xFx).
sig="$(sig4 "$tmp/body")"
case "$sig" in
    494433*|fffb*|fff3*|fffa*|fff2*) say "mp3 -> 200, MPEG signature confirmed" ;;
    *) fail "mp3 signature: got '$sig', want ID3 or frame sync" ;;
esac

# --- 4. wav passthrough (unchanged Ollama output) -------------------------
resp="$(speech '{"model":"phonon","input":"Hello Charlie","voice":"alloy","response_format":"wav"}')"
code="${resp%% *}"; mime="${resp#* }"
[ "$code" = "200" ] || fail "wav -> $code"
[ "$mime" = "audio/wav" ] || fail "wav content type: got '$mime', want audio/wav"
[ "$(od -An -tx1 -N4 "$tmp/body" | tr -d ' \n')" = "52494646" ] \
    || fail "wav output does not start with a RIFF header"
say "wav -> 200, RIFF header present"

# --- 5. pcm: RIFF header stripped, raw s16le payload ----------------------
resp="$(speech '{"model":"phonon","input":"Hello Charlie","voice":"alloy","response_format":"pcm"}')"
code="${resp%% *}"; mime="${resp#* }"
[ "$code" = "200" ] || fail "pcm -> $code"
[ "$mime" = "application/octet-stream" ] || fail "pcm content type: got '$mime', want application/octet-stream"
[ "$(od -An -tx1 -N4 "$tmp/body" | tr -d ' \n')" != "52494646" ] \
    || fail "pcm output still has its RIFF header"
[ -s "$tmp/body" ] || fail "pcm output is empty"
say "pcm -> 200, RIFF header stripped, non-empty payload"

# --- 6. aac and flac -------------------------------------------------------
for fmt in aac flac; do
    resp="$(speech "{\"model\":\"phonon\",\"input\":\"Hello Charlie\",\"response_format\":\"$fmt\"}")"
    code="${resp%% *}"; mime="${resp#* }"
    [ "$code" = "200" ] || fail "$fmt -> $code"
    case "$fmt" in
        aac)  [ "$mime" = "audio/aac" ]  || fail "aac content type: got '$mime', want audio/aac"
              # ADTS frame sync: only the first two bytes are fixed (0xFF 0xF1);
              # the following bytes carry per-stream header fields.
              sig="$(sig4 "$tmp/body")"
              [ "${sig:0:4}" = "fff1" ] || fail "aac signature: got '$sig', want fff1 prefix" ;;
        flac) [ "$mime" = "audio/flac" ] || fail "flac content type: got '$mime', want audio/flac"
              check_sig "flac output" "664c6143" ;;  # "fLaC"
    esac
    say "$fmt -> 200 ($mime)"
done

# --- 7. Unknown response_format must be rejected with 400 ------------------
resp="$(speech '{"model":"phonon","input":"Hello Charlie","response_format":"wma"}')"
code="${resp%% *}"
[ "$code" = "400" ] || fail "unknown format wma -> $code (want 400)"
say "unknown response_format -> 400"

# --- 8. Models listing -----------------------------------------------------
code="$(curl -sS -m 10 -o "$tmp/models" -w '%{http_code}' "$BASE_URL/v1/models")"
[ "$code" = "200" ] || fail "GET /v1/models -> $code"
grep -q '"id": *"phonon"' "$tmp/models" || fail "models listing lacks phonon: $(cat "$tmp/models")"
say "GET /v1/models lists phonon"

echo "All checks passed against $BASE_URL"
