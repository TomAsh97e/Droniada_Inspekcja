#!/usr/bin/env bash
# Wgrywanie firmware przez USB DFU (bootloader systemowy STM32H743).
# Użycie: tools/flash_dfu.sh [Debug|Release]   (domyślnie Debug)
# Jeśli działa nasz firmware (od etapu 1), skrypt sam przełącza płytkę w DFU
# komendą "DFU" przez /dev/mikrofony. W przeciwnym razie: trzymaj B0,
# naciśnij i puść NR, puść B0.
set -euo pipefail

CFG="${1:-Debug}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ELF="$ROOT/firmware/build/$CFG/firmware.elf"
BIN="${ELF%.elf}.bin"
PORT=/dev/mikrofony

[[ -f "$ELF" ]] || { echo "Brak $ELF — najpierw zbuduj: cmake --build --preset $CFG (w firmware/)"; exit 1; }

arm-none-eabi-objcopy -O binary "$ELF" "$BIN"
arm-none-eabi-size "$ELF"
echo "Plik: $BIN ($(stat -c %s "$BIN") B)"

in_dfu() { dfu-util -l 2>/dev/null | grep -q "0483:df11"; }

if ! in_dfu && [[ -e "$PORT" ]]; then
    echo "Przełączam płytkę w DFU przez $PORT..."
    printf 'DFU' > "$PORT" || true
    for _ in $(seq 50); do in_dfu && break; sleep 0.1; done
fi
if ! in_dfu; then
    echo "Nie widzę STM32 w trybie DFU (0483:df11). Wejdź ręcznie: trzymaj B0, naciśnij i puść NR, puść B0."
    exit 1
fi

# ':leave' — po wgraniu bootloader uruchamia program (firmware sam robi czysty reset)
OUT=$(dfu-util -d 0483:df11 -a 0 -s 0x08000000:leave -D "$BIN" 2>&1) || true
# "Error during download get_status" po "Submitting leave request" jest normalny:
# bootloader uruchamia program, zanim odpowie na ostatnie zapytanie dfu-util.
echo "$OUT" | grep -vE "^(Download\s+\[|Erase\s+\[)" \
    | sed 's/^dfu-util: Error during download get_status$/(koniec DFU: bootloader uruchomił program — to normalne)/' | tail -6
echo "$OUT" | grep -q "File downloaded successfully" || { echo "BŁĄD wgrywania"; exit 1; }

for _ in $(seq 50); do [[ -e "$PORT" ]] && break; sleep 0.1; done
if [[ -e "$PORT" ]]; then
    echo "Gotowe: firmware działa ($PORT)."
else
    echo "Wgrane, ale $PORT się nie pojawił — naciśnij NR na płytce."
fi
