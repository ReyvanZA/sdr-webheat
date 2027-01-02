#!/bin/sh
# For GitHub: do the programs that install.sh built start here, without a dongle? Also after the system tidied up.
set -eu
apt=apt-get; [ "$(id -u)" = 0 ] || apt='sudo apt-get'
$apt autoremove -y >/dev/null
for p in wmbusmeters rtl_wmbus rtl_lora dec406_scan dsd-fme CellSearch voracious dump978-fa dump1030; do
    if ldd "$(command -v $p)" | grep 'not found'; then echo "$p misses a library"; exit 1; fi
done

# wants "text" command...: the output must hold that text
wants() {
    text=$1; shift
    "$@" >/tmp/out 2>&1 </dev/null || true
    if grep -q -- "$text" /tmp/out; then echo "ok: $*"; else echo "No \"$text\" from: $*"; head -40 /tmp/out; exit 1; fi
}
wants 'enable bias-T' rtl_lora -h
wants '--alert-delivery' dec406_scan
wants 'null for no audio output' dsd-fme -h
# with the options of the page, and no dongle: the complaint must be about the dongle, not about an option
wants 'evice' timeout 20 rtl_lora -d 0 --center-freq 869525000 --bw 250k -s 11 -w 0x2b --input-rate 1024k -g 29.7
wants 'no supported SDR hardware' timeout 20 dec406_scan 406.0M 406.1M 30 0 --alert-delivery json --json -
wants 'No RTL-SDR device found' timeout 20 voracious 'rtlsdr://?serial=SDR1&gain=29.7&bias_tee=false' --vor-freq 113.994300 --window 10
wants 'RTL-SDR' timeout 20 voracious 'rtlsdr://0?gain=auto&bias_tee=false' --vor-freq 114.000000 --window 10
wants 'No supported devices' timeout 20 dsd-fme -ft -i rtl:0:446006250:30:0:12 -o null

wants 'reports EOF' dump978-fa --stdin --format CU8 --json-stdout --raw-stdout
wants 'Keine RTL-SDR-Geraete' timeout 20 dump1030 --device 0 --gain 29.7 --ppm 0 --sample-rate 2400000 --msgs --continuous
# a radar of its own making: learn from a recording, and count the questions in it
dump1030-learn gen -o /tmp/radar.cu8 --sample-rate 2400000 --count 300 --gap 2000 >/dev/null 2>&1
wants 'Kanal geschrieben' dump1030-learn realtest /tmp/radar.cu8 --sample-rate 2400000 --max-decoded 1 --chan-out /tmp/radar.channel
wants '^Mode S .* t=' dump1030 --input /tmp/radar.cu8 --sample-rate 2400000 --chan /tmp/radar.channel --uplink-decode --msgs --continuous

# meters on 169 MHz: this version must know the option. Silence holds no meter, and that is no error
wants 'listened' sh -c 'head -c 3200000 /dev/zero | rtl_wmbus -f -N 169500000 && echo listened'
