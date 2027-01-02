# Working on the code

```sh
make -C tests setup        # once
make -C tests check        # style, types, tests, installer and secrets: about a minute
make -C tests browser      # clicks through the whole page; needs Node.js and Playwright
```

The tests use a simulated dongle. The rules for changes are in [CLAUDE.md](../.claude/CLAUDE.md).

**A newer version of a tool that is built.** Change its commit at the top of `install.sh` and try the tool. Every computer that runs the install script after that builds the tool again. A new tool that is built also needs an entry in `BUILT_FROM`. Never change `FIRST`.

| Path | What it does |
| --- | --- |
| `install.sh` | Installs, updates and removes the app |
| `sdr-scan/app.py` | Web server and scan scheduler |
| `sdr-scan/shortwave.py` | Scans below 24 MHz with an RTL-SDR Blog V3, instead of rtl_power |
| `sdr-scan/heatmap.py` | Draws the pictures and measures the levels |
| `sdr-scan/colours.py` | Makes the signals in a picture stand out, for the sliders above the map |
| `sdr-scan/detect.py` | Finds the signals in a scan |
| `sdr-scan/analyse.py` | Works out what one band or signal did during the day |
| `sdr-scan/known.py` | The signal index: what sends where, and which tool reads it |
| `sdr-scan/regions.py` | Where in the world each signal of the index is used |
| `sdr-scan/guide.py` | How to listen to each signal of the index: mode, bandwidth and settings |
| `sdr-scan/dongles.py` | Finds the dongles, and keeps their settings safe |
| `sdr-scan/tools.py` | Starts and stops the tools |
| `sdr-scan/radar.py` | Counts the questions of radar, with dump1030 |
| `sdr-scan/outputs.py` | Deletes old files that the tools saved. A new tool that saves files adds its folder to `FOLDERS` there |
| `sdr-scan/listen.py` | The voice scanner: finds who talks, and makes the sound |
| `sdr-scan/orbcomm.py` | Tells which Orbcomm satellites SatDump hears |
| `sdr-scan/satmessages.py` | Finds the signal of an Inmarsat satellite, and reads the messages that SatDump saves |
| `sdr-scan/inmarsat.py` | Finds the signal of the satellites for ships, and gives it to stdcdec |
| `sdr-scan/sigfox.py` | The receiver for Sigfox devices |
| `sdr-scan/channels.py` | The fixed channels: runs RTLSDR-Airband, and passes on its sound and who talks |
| `sdr-scan/recordings.py` | The recordings of the fixed channels: the list, and deleting the oldest when the disk is almost full |
| `sdr-scan/updates.py` | Looks for newer versions of the tools, if someone turned that on |
| `sdr-scan/index.html` | The web page |
| `setup/` | Files for the install script: the service, the rule that lets the app restart OpenWebRX+, and the parts of the balloon tracker |
| `tests/` | The tests and checks |
| `docs/` | [Requests](requests.md), [decisions](decisions.md) and [what the checks caught](gate-log.md) |
