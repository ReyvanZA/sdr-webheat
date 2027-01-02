#!/bin/sh
# For GitHub: do the programs that install.sh built start here, without a dongle? Also after the system tidied up.
set -eu
apt=apt-get; [ "$(id -u)" = 0 ] || apt='sudo apt-get'
$apt autoremove -y >/dev/null
for p in wmbusmeters rtl_wmbus rtl_lora dec406_scan dsd-fme CellSearch voracious; do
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

wants 'No LTE cells were found\|no RTL-SDR USB devices found' timeout 20 CellSearch -i 0 -s 796000000 -n 2 -g 30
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
# the parts of gr-gsm that the page uses. Silence holds no mast, and that is no error
head -c 4000000 /dev/zero | tr '\0' '\200' >/tmp/silence
wants '^done$' sh -c '/usr/bin/python3 sdr-scan/masts.py read /tmp/silence 937.0 && echo done'

if command -v satdump >/dev/null; then       # Ubuntu 24.04 does not have it
    wants 'Could not find a handler for source type : rtlsdr' env HOME="$(mktemp -d)" timeout 60 satdump live meteor_m2-x_lrpt "$(mktemp -d)" --source rtlsdr --source_id 00000001 \
        --samplerate 1024000 --frequency 137900000 --gain 29.7 --ppm_correction -5 --bias false --fill_missing true --finish_processing true
    for p in meteor_m2-x_lrpt meteor_m2-x_lrpt_80k; do grep -rq "\"$p\"" /usr/share/satdump/pipelines || { echo "SatDump does not know $p"; exit 1; }; done
    for p in rtlsdr_sdr_support meteor_support; do find /usr/lib -name "lib$p.so" | grep -q . || { echo "SatDump misses $p"; exit 1; }; done
fi

# a meter that nobody gave a name must show. The telegram comes from the tests of the makers
python3 - <<'PYTHON'
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, 'sdr-scan')
import tools

tmp = Path(tempfile.mkdtemp())
tools.write_meters([{'name': 'Mine', 'id': '12345678', 'key': ''}], tmp)
line = ('T1;1;1;2019-04-03 19:00:42.000;97;148;88888888;'
        '0x2e44333003020100071b7a634820252f2f0265840842658308820165950802fb1aae0142fb1aae018201fb1aa9012f\n')
r = subprocess.run(['wmbusmeters', '--useconfig=%s' % tmp], input=line, capture_output=True, text=True, timeout=60)
out = [x for x in map(tools.read_meter, (r.stdout + r.stderr).splitlines()) if x]
print('wmbusmeters:', out)
assert any(x.startswith('Meter ') for x in out), r.stdout + r.stderr
PYTHON
