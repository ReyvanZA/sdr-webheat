<div align="center">

# SDR WebHeat

**See what is on the air around you, all day long.**<br>
Heat maps of the radio spectrum in your browser, made with a cheap RTL-SDR dongle.

[![check](https://github.com/ReyvanZA/sdr-webheat/actions/workflows/check.yml/badge.svg)](https://github.com/ReyvanZA/sdr-webheat/actions/workflows/check.yml)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-b42a6a)](LICENSE)

[Install](#install) · [What it does](#what-it-does) · [Tools](docs/using.md#tools) · [Help](docs/install.md#when-something-goes-wrong)

<img src="docs/images/current-map.jpg" alt="SDR WebHeat: a day of RTL-SDR scans as heat maps, with the level of each radio band" width="900">

</div>

Plug in an RTL-SDR USB dongle and an antenna. SDR WebHeat scans the frequencies you choose, day and night, and draws a heat map (also called a waterfall or spectrogram): frequency from left to right, time from top to bottom, and bright where a signal was strong. You look at it in your browser, on your computer or phone.

## What it does

- **Scans every day by itself.** Fill in the length of your antenna, and it plans the ranges that fit it.
- **Finds signals.** A list of what comes and goes, what is always there, and what is new since yesterday.
- **Compares.** Put two maps next to each other, for example before and after you moved the antenna.
- **Names the bands.** FM radio, aircraft, DAB, mobile networks, 433 MHz devices and more, by general European use.
- **Shares the dongle with other tools.** Listen live with OpenWebRX+, or read sensors, aircraft, ships, weather balloons and your own water meter.
- **Stays light.** About 20 MB of memory while it scans, and about 200 MB for a moment when it draws a map. No Docker, no cloud, no account.
- **Protects your dongle.** Safe settings by default, and a question before you choose a risky one.

<img src="docs/images/signals.jpg" alt="A list of 433 MHz signals found with an RTL-SDR dongle, with one signal highlighted in the heat map" width="900">

## Install

You need:

- an **RTL-SDR dongle** with an antenna
- a computer that can stay on, with **Debian 13**, **Raspberry Pi OS 13** or **Ubuntu 24.04**

Then paste this in a terminal on that computer:

```sh
curl -fsSL https://raw.githubusercontent.com/ReyvanZA/sdr-webheat/main/install.sh | sudo bash
```

Not sure about a question? Press Enter. At the end, the script shows the address of your page. Open it and choose **Scans** and then **Scan now** for your first map.

Never done this before, or does something not work? The [step-by-step guide](docs/install.md) explains everything, from plugging in the dongle to removing the app.

> [!IMPORTANT]
> The page has no login. Use it on your own network, and do not open it to the internet.

## Tools

One dongle, many uses. Start a tool in the page, and the scan makes room for it. Choose Resume scan, and the scan goes on.

| Tool | What it is for | What you see |
| --- | --- | --- |
| [OpenWebRX+](https://luarvique.github.io/ppa/) | Live receiver | Listen, and see the signals move |
| [rtl_433](https://github.com/merbanan/rtl_433) | Sensors and remotes | Weather sensors, doorbells and other small devices |
| [dump1090-fa](https://github.com/flightaware/dump1090) | Aircraft | Aircraft near you, with height and speed (ADS-B) |
| [acarsdec](https://github.com/f00b4r0/acarsdec) | Aircraft messages | Short texts between aircraft and airlines (ACARS) |
| [AIS-catcher](https://github.com/jvde-github/AIS-catcher) | Ships | Ships and barges on a map (AIS) |
| [stdcdec](https://github.com/cropinghigh/stdcdec) | Ship safety messages | Weather, warnings and distress alerts that satellites send to all ships (Inmarsat-C). Needs an aerial for 1.5 GHz |
| [radiosonde_auto_rx](https://github.com/projecthorus/radiosonde_auto_rx) | Weather balloons | Balloons on a map (radiosondes) |
| [SatDump](https://github.com/SatDump/SatDump) | Satellites | Pictures of the earth to download, positions of Orbcomm satellites, and messages for ships and aircraft (Inmarsat) |
| [gr-satellites](https://github.com/daniestevez/gr-satellites) | Amateur satellites | What small satellites of radio amateurs and universities send: readable values or numbers |
| [GNSS-SDR](https://github.com/gnss-sdr/gnss-sdr) | GPS and Galileo | Which satellites you hear, and the place of your aerial, hidden until you ask for it |
| [wmbusmeters](https://github.com/wmbusmeters/wmbusmeters) | Water and heat meters | Meters nearby that send by radio (wireless M-Bus), on 868 or 169 MHz |
| [multimon-ng](https://github.com/EliasOenal/multimon-ng) | Pagers and data | Pager messages (POCSAG and FLEX) |
| [LTE-Cell-Scanner](https://github.com/JiaoXianjun/LTE-Cell-Scanner) and [gr-gsm](https://github.com/ptrkrysik/gr-gsm) | Mobile masts | The masts of 4G, 2G and the railways near you |
| [redsea](https://github.com/windytan/redsea) | Radio station text | The name and text of FM stations (RDS) |
| [dumpvdl2](https://github.com/szpajder/dumpvdl2) | Aircraft data link | The newer aircraft messages (VDL2) |
| [dumphfdl](https://github.com/szpajder/dumphfdl) | Long-range aircraft | Messages and positions of aircraft far away, on shortwave (HFDL). Needs an RTL-SDR Blog V3 |
| [voracious](https://github.com/xoolive/desperado) | Navigation beacons | The name of a beacon (VOR), and in which direction from it you are |
| [dump978](https://github.com/flightaware/dump978) | Small aircraft | Small aircraft near you on 978 MHz, in North America (UAT) |
| [dump1030](https://github.com/davidkirberich/dump1030) | Questions of radar | The radar that asks aircraft who they are, on 1030 MHz |
| [Dire Wolf](https://github.com/wb2osz/direwolf) | Amateur radio positions | Positions and short messages (APRS) |
| [waving-z](https://github.com/baol/waving-z) | Smart home devices | Which switches, sensors and thermostats talk to each other (Z-Wave) |
| [rxx_lora](https://github.com/xdab/rxx_lora) | LoRa packets | Packets of Meshtastic, LoRaWAN and others |
| Sigfox receiver, part of this app | Sigfox devices | Short messages of sensors and trackers, as codes |
| [dec406](https://github.com/moricef/dec406) | Emergency beacons | Beacons on 406 MHz (COSPAS-SARSAT) |
| Voice scanner | Listening to voices | Goes across a range such as aircraft voice, and plays who talks in your browser |
| [RTLSDR-Airband](https://github.com/rtl-airband/RTLSDR-Airband) | Fixed channels | Listens to a few fixed channels at the same time, plays them in your browser and records the calls |
| [DSD-FME](https://github.com/lwvmobile/dsd-fme) | Digital voice | Which signals are on the air (DMR and others), without sound |

<img src="docs/images/tools.png" alt="The Tools page of SDR WebHeat, with rtl_433, dump1090, AIS-catcher and more" width="900">

You choose which tools to install. The Tools page suggests the ones that fit your scan.

## More

- [Step-by-step installation, updates and problems](docs/install.md)
- [Using the page: scans, settings and tools](docs/using.md)
- [Working on the code](docs/development.md)

## Licence

[MIT](LICENSE): use, change and share it. Keep the copyright notice, with the link to this repository, in every copy.

Created by [ReyvanZA](https://github.com/ReyvanZA/sdr-webheat). It scans with `rtl_power` from [rtl-sdr](https://osmocom.org/projects/rtl-sdr/wiki). Thanks to the makers of all these programs.
