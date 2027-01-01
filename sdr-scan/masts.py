"""Finds the masts of mobile networks and prints a line of JSON for each. tools.py starts it.

Only what a mast tells every phone: who it is. For 2G this uses the building blocks of gr-gsm and not its own scanner
(grgsm_scanner), because that one also follows the channels that single phones get.
"""
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from statistics import median
from typing import Any

Mast = dict[str, Any]
RATE, CHANNELS, SECONDS = 2000000, 10, 5        # of a recording for 2G. A mast repeats its name within 2 seconds
USED = range(-4, 4)                             # the channels of a recording that are not at its edge
STRONGER = 3                                    # dB. A mast shows again when it changed this much


def tell(what: Mast) -> None:
    print(json.dumps(what), flush=True)


def table(text: str) -> list[Mast]:
    """The masts in the table that CellSearch prints at the end."""
    out = []
    for line in text.splitlines():
        x = line.split()
        if len(x) != 11 or x[0] not in ('FDD', 'TDD') or not x[3].endswith('M'):
            continue
        out.append({'kind': '4G', 'cell': int(x[1]), 'mhz': float(x[3][:-1]), 'strength': round(float(x[5])), 'blocks': int(x[7]),
                    'ppm': (1 / float(x[10]) - 1) * 1e6})
    return out


def run(command: list[str], env: dict[str, str] | None = None) -> str:
    """The output of a program. It ends together with this one, and gets the time to let go of the dongle."""
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', env=env) as p:
        try:
            out = p.communicate()[0]
        except BaseException:
            p.terminate()
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
            raise
    if p.returncode:
        sys.exit('Error: ' + (out.strip().splitlines() or ['%s ended with %d' % (command[0], p.returncode)])[-1])
    return out


def find_4g(dongle: str, gain: str, mhz: float) -> list[Mast]:
    """Without the frequency correction of the dongle: CellSearch would apply it twice. It finds the whole error by itself."""
    level = [] if gain == 'auto' else ['-g', '%d' % max(1, round(float(gain)))]       # 0 is automatic here
    return table(run(['CellSearch', '-i', dongle, '-s', '%.0f' % (mhz * 1e6), '-n', '2', *level]))


def find_2g(dongle: str, gain: str, ppm: int, mhz: float, tmp: Path) -> list[Mast]:
    """mhz: the channel in the middle. The dongle listens just below it, so that its own tone falls between two channels."""
    record = tmp / 'recording'
    level = [] if gain == 'auto' else ['-g', gain]
    try:
        run(['rtl_sdr', '-d', dongle, '-f', '%.0f' % (mhz * 1e6 - 1e5), '-s', str(RATE), '-n', str(RATE * SECONDS), '-p', str(ppm), *level, str(record)])
        # in a program of its own, so that GNU Radio cannot fill the memory in the long run
        text = run([sys.executable, __file__, 'read', str(record), str(mhz)], env={**os.environ, 'HOME': str(tmp)})
    finally:
        record.unlink(missing_ok=True)      # also after Stop
    return [json.loads(x) for x in text.splitlines() if x.startswith('{"kind"')]


def read_2g(record: str, mhz: float) -> None:
    from math import pi

    from gnuradio import blocks, gr, gsm
    from gnuradio.filter import pfb
    top = gr.top_block()
    names = gsm.extract_system_info()                       # reads only what a mast says about itself
    source, pairs = blocks.file_source(1, record, False), blocks.interleaved_char_to_complex()
    signed, scale, shift = blocks.add_const_bb(128), blocks.multiply_const_cc(1 / 128), blocks.rotator_cc(-2 * pi * 1e5 / RATE)
    split = pfb.channelizer_ccf(CHANNELS, (), 2, 100)
    top.connect(source, signed, pairs, scale, shift, split)
    for n in range(CHANNELS):
        at = n if n < CHANNELS / 2 else n - CHANNELS
        if at not in USED:
            top.connect((split, n), blocks.null_sink(8))
            continue
        hz = mhz * 1e6 + at * 2e5
        tune, hear = gsm.gsm_input(ppm=0, osr=4, fc=hz, samp_rate_in=4e5), gsm.receiver(4, [n], [])
        control, parts, words = gsm.clock_offset_control(hz, 4e5, osr=4), gsm.gsm_bcch_ccch_demapper(0), gsm.control_channels_decoder()
        top.connect((split, n), tune, hear)
        top.msg_connect(hear, 'measurements', control, 'measurements')
        top.msg_connect(control, 'ctrl', tune, 'ctrl_in')
        top.msg_connect(hear, 'C0', parts, 'bursts')
        top.msg_connect(parts, 'bursts', words, 'bursts')
        top.msg_connect(words, 'msgs', names, 'msgs')
    top.run()
    for n, cell, area, country, network, power in zip(names.get_chans(), names.get_cell_id(), names.get_lac(), names.get_mcc(), names.get_mnc(), names.get_pwrs()):
        if country and cell:  # else it heard only a part
            tell({'kind': '2G', 'cell': cell, 'area': area, 'country': country, 'network': network, 'strength': power,
                  'mhz': round(mhz + (n if n < CHANNELS / 2 else n - CHANNELS) * .2, 1)})


def middles(first: float, last: float) -> list[float]:
    """The middle channels of the recordings that together hold every channel from first to last, in MHz."""
    count, step = round((last - first) / .2) + 1, len(USED)
    return [round(first + (i - USED[0]) * .2, 1) for i in range(0, count, step)]


def key(m: Mast) -> tuple[Any, ...]:
    return m['mhz'], m['cell'], m.get('country'), m.get('network')


def watch(kind: str, dongle: str, gain: str, ppm: int, tmp: Path, mhz: list[float]) -> None:
    """Round after round. A mast shows when it is new, or much stronger or weaker than before."""
    told: dict[tuple[Any, ...], int] = {}
    before: Mast = {}
    while True:
        heard: dict[tuple[Any, ...], Mast] = {}
        for f in (mhz if kind == '4g' else middles(*mhz)):
            for m in find_4g(dongle, gain, f) if kind == '4g' else find_2g(dongle, gain, ppm, f, tmp):
                heard[key(m)] = m
                if abs(m['strength'] - told.get(key(m), -999)) >= STRONGER:
                    told[key(m)] = m['strength']
                    tell(m)
        now: Mast = {'round': len(heard), 'kind': kind}
        off = [m['ppm'] for m in heard.values() if 'ppm' in m]
        if off:
            now.update(ppm=round(median(off)), set=ppm)
        if {**now, 'ppm': 0} != {**before, 'ppm': 0} or abs(now.get('ppm', 0) - before.get('ppm', 0)) > 1:
            tell(now)
            before = now


def stop(*_: object) -> None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)       # once is enough
    sys.exit(0)                                         # run() then ends the program that it started


def main(a: list[str]) -> None:
    signal.signal(signal.SIGTERM, stop)
    if a[0] == 'read':
        read_2g(a[1], float(a[2]))
    else:
        watch(a[0], a[1], a[2], int(a[3]), Path(a[4]), [float(x) for x in a[5:]])


if __name__ == '__main__':
    main(sys.argv[1:])
