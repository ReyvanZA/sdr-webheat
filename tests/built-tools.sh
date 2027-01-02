#!/bin/sh
# For GitHub: do the programs that install.sh built start here, without a dongle? Also after the system tidied up.
set -eu
apt=apt-get; [ "$(id -u)" = 0 ] || apt='sudo apt-get'
$apt autoremove -y >/dev/null
for p in wmbusmeters rtl_wmbus rtl_lora dec406_scan dsd-fme CellSearch voracious wave-in dump978-fa dump1030 stdc_decoder stdc_parser rtl_airband; do
    if ldd "$(command -v $p)" | grep 'not found'; then echo "$p misses a library"; exit 1; fi
done

# wants "text" command...: the output must hold that text
wants() {
    text=$1; shift
    "$@" >/tmp/out 2>&1 </dev/null || true
    if grep -q -- "$text" /tmp/out; then echo "ok: $*"; else echo "No \"$text\" from: $*"; tail -40 /tmp/out; exit 1; fi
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
wants 'No LTE cells were found\|no RTL-SDR USB devices found' timeout 20 CellSearch -i 0 -s 796000000 -n 2 -g 30
# a simulated satellite. The messages must come out, and those for single ships must not
/usr/bin/python3 tests/inmarsat_signal.py
# GNSS-SDR with the settings that the page writes, for both choices
for systems in gps both; do
    /usr/bin/python3 - "$systems" <<'PYTHON'
import sys
from pathlib import Path
sys.path.insert(0, 'sdr-scan')
import tools
s = {'gain': '38.6', 'ppm': '0', 'bias': 'off', 'systems': sys.argv[1]}
tools.TOOLS['gnss'].command(tools.Dongle(0, ''), s, ('1575420000',), Path('/tmp'))
PYTHON
    wants 'Wrong rtlsdr device index given' timeout 20 gnss-sdr --config_file=/tmp/gnss-sdr.conf --log_dir=/tmp --minloglevel=3
done
# the settings that the page makes, with simulated radio instead of a dongle
wants '^fine$' python3 tests/airband-tool.py
# the parts of gr-gsm that the page uses. Silence holds no mast, and that is no error
head -c 4000000 /dev/zero | tr '\0' '\200' >/tmp/silence
wants '^done$' sh -c '/usr/bin/python3 sdr-scan/masts.py read /tmp/silence 937.0 && echo done'

if command -v satdump >/dev/null; then       # Ubuntu 24.04 does not have it
    # SatDump first gets the orbits from celestrak.org and waits for ever when that site does not answer. That is not what this checks, so the way there is closed
    wants 'Could not find a handler for source type : rtlsdr' env http_proxy=http://127.0.0.1:9 HOME="$(mktemp -d)" timeout 60 satdump live meteor_m2-x_lrpt "$(mktemp -d)" --source rtlsdr --source_id 00000001 \
        --samplerate 1024000 --frequency 137900000 --gain 29.7 --ppm_correction -5 --bias false --fill_missing true --finish_processing true
    wants 'Could not find a handler for source type : rtlsdr' env HOME="$(mktemp -d)" timeout 60 python3 sdr-scan/orbcomm.py "$(mktemp -d)" --source rtlsdr --source_id 00000001 \
        --samplerate 1024000 --frequency 137500000 --gain 29.7 --ppm_correction -5 --bias false
    # its settings and the orbits of satellites go to its home folder
    home=$(mktemp -d); http_proxy=http://127.0.0.1:9 HOME=$home timeout 60 satdump live meteor_m2-x_lrpt "$(mktemp -d)" --source rtlsdr --samplerate 1024000 --frequency 137900000 >/dev/null 2>&1 || true
    test -d "$home/.config/satdump" || { echo 'SatDump made no folder for its settings'; exit 1; }
    # the app gives it a file with orbits, and then it must not ask the site
    printf '%s\n' TEST '1 25544U 98067A   08264.51782528 -.00002182  00000-0 -11606-4 0  2927' '2 25544  51.6416 247.4627 0006703 130.5360 325.0288 15.72125391563537' >/tmp/orbits.txt
    wants '1 TLEs loaded' env http_proxy=http://127.0.0.1:9 HOME="$(mktemp -d)" timeout 60 satdump live meteor_m2-x_lrpt "$(mktemp -d)" --source rtlsdr --samplerate 1024000 --frequency 137900000 --tle_override /tmp/orbits.txt
    if grep -q 'curl\|celestrak' /tmp/out; then echo 'SatDump asks for orbits that it has'; exit 1; fi
    # an empty file, as at the first start while the site does not answer
    : >/tmp/orbits.txt
    wants 'Could not find a handler for source type : rtlsdr' env http_proxy=http://127.0.0.1:9 HOME="$(mktemp -d)" timeout 60 satdump live meteor_m2-x_lrpt "$(mktemp -d)" --source rtlsdr --samplerate 1024000 --frequency 137900000 --tle_override /tmp/orbits.txt
    # the real site. Only shown, because it does not always answer
    if timeout 30 python3 sdr-scan/orbits.py "$home/orbits.txt" 2>/dev/null; then echo "celestrak.org gave $(grep -c '^1 ' "$home/orbits.txt") orbits"; else echo 'celestrak.org gave no orbits'; fi
    # without a home folder that it can write to, it complains and goes on
    wants 'Error initializing log file' env HOME=/proc/no-home timeout 60 satdump live meteor_m2-x_lrpt "$(mktemp -d)" --source rtlsdr --samplerate 1024000 --frequency 137900000
    wants 'Could not find a handler for source type : rtlsdr' env HOME=/proc/no-home timeout 60 satdump live meteor_m2-x_lrpt "$(mktemp -d)" --source rtlsdr --samplerate 1024000 --frequency 137900000
    for p in meteor_m2-x_lrpt meteor_m2-x_lrpt_80k orbcomm_stx_auto_plotter inmarsat_std_c inmarsat_aero_6 inmarsat_aero_12 inmarsat_aero_105 meteor_hrpt metop_ahrpt goes_hrit elektro_lrit; do grep -rq "\"$p\"" /usr/share/satdump/pipelines || { echo "SatDump does not know $p"; exit 1; }; done
    for p in rtlsdr_sdr_support meteor_support orbcomm_support inmarsat_support noaa_metop_support goes_support elektro_arktika_support; do find /usr/lib -name "lib$p.so" | grep -q . || { echo "SatDump misses $p"; exit 1; }; done
fi

if command -v gr_satellites >/dev/null; then /usr/bin/python3 tests/satellite-signal.py; fi

# a message from a switch, 20 times, as radio waves, tuned as the page does it. waving-z misses some, also strong ones. The first has the check number of slow devices, the second that of fast ones
/usr/bin/python3 - <<'PYTHON'
import subprocess
import sys

import numpy as np

sys.path.insert(0, 'sdr-scan')
import tools

rate = 1024000
for message, speed, shift in (('d6b262080141030d072501ff63', 40000, 20000), ('d6b262080141030e072501ffba15', 100000, 29000)):
    bits = np.unpackbits(np.frombuffer(b'\x55' * 40 + b'\xf0' + bytes.fromhex(message), np.uint8))
    hz = tools.BESIDE + np.where(bits[np.arange(len(bits) * rate // speed) * speed // rate], -shift, shift)
    wave = np.tile(np.pad(.5 * np.exp(2j * np.pi * np.cumsum(hz) / rate), 11000), 20)
    wave = wave + np.random.default_rng(1).normal(0, .02, (2, len(wave))).T @ [1, 1j]
    raw = np.clip(np.column_stack((wave.real, wave.imag)) * 127 + 127.5, 0, 255).astype(np.uint8).tobytes()
    out = subprocess.run(['wave-in', '-u', '-s', str(rate)], input=raw, capture_output=True, timeout=60).stdout.decode()
    heard = [x for x in map(tools.read_zwave, out.splitlines()) if x]
    print('wave-in, %d bit/s: %d of 20' % (speed, len(heard)))
    assert len(heard) >= 5 and set(heard) == {'Network D6B26208, device 1 to device 7: switch, set to on'}, out
PYTHON

# a meter that nobody gave a name must show. The telegram comes from the tests of the makers
python3 - <<'PYTHON'
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, 'sdr-scan')
import numpy as np
import tools
from dongles import Dongle

tmp = Path(tempfile.mkdtemp())
tools.write_meters([{'name': 'Mine', 'id': '12345678', 'key': ''}], tmp)
line = ('T1;1;1;2019-04-03 19:00:42.000;97;148;88888888;'
        '0x2e44333003020100071b7a634820252f2f0265840842658308820165950802fb1aae0142fb1aae018201fb1aa9012f\n')
r = subprocess.run(['wmbusmeters', '--useconfig=%s' % tmp], input=line, capture_output=True, text=True, timeout=60)
out = [x for x in map(tools.read_meter, (r.stdout + r.stderr).splitlines()) if x]
print('wmbusmeters:', out)
assert any(x.startswith('Meter ') for x in out), r.stdout + r.stderr

# the same meter on 169 MHz: made-up radio on each channel, through the real programs, with the commands of the page


def crc(block):
    r = 0
    for x in block:
        r ^= x << 8
        for _ in range(8):
            r = (r << 1 ^ (0x3D65 if r & 0x8000 else 0)) & 0xffff
    return (r ^ 0xffff).to_bytes(2, 'big')


t = bytes.fromhex(line.split(';0x')[1])
raw = b'\x55' * 6 + b'\xf6\x8d' + b''.join(b + crc(b) for b in [t[:10], *(t[i:i + 16] for i in range(10, len(t), 16))]) + b'\x55'
bits = np.unpackbits(np.frombuffer(raw, np.uint8))
for n, mhz in enumerate((169.40625, 169.41875, 169.43125, 169.44375, 169.45625, 169.46875)):
    rate = 2400 if n in (2, 3) else 4800
    shift = np.where(bits[np.arange(len(bits) * 1600000 // rate) * rate // 1600000], 2400, -2400) + (mhz - 169.5) * 1e6
    wave = np.concatenate([np.zeros(80000), np.exp(2j * np.pi * np.cumsum(shift) / 1600000) / 4, np.zeros(400000)])
    data = np.round(np.stack([wave.real, wave.imag], 1) * 127 + 127.5).astype(np.uint8).tobytes()
    tmp = Path(tempfile.mkdtemp())
    tools.write_meters([], tmp)
    for c in tools.TOOLS['meters'].command(Dongle(0, '1'), {'gain': 'auto', 'ppm': '0'}, tools.TOOLS['meters'].freqs[1][1], tmp)[1:]:
        r = subprocess.run(c, input=data, capture_output=True, timeout=60)
        data = r.stdout
    out = [x for x in map(tools.read_meter, data.decode().splitlines()) if x]
    print(mhz, 'MHz:', out)
    assert any(x.startswith('Meter 00010203') for x in out), (r.stdout + r.stderr).decode()
PYTHON
