# Requests

New requests go here first. They are planned at the start of the next round.

| Request | State |
| --- | --- |
| Slim top bar with pop-ups, past maps on their own page, compare, step size, sort and filter | In the public version |
| Dongle settings with safe defaults and "Are you sure?" | In the public version |
| Tools page with five tools | In the public version |
| Several dongles at the same time, each with its own scan | Parked. Now: one dongle for scans, one for tools |
| A map for aircraft, like the one for ships | Parked. The aircraft program in Debian has no usable map page |
| Weather balloon tracker, radiosonde_auto_rx, as a sixth tool | Built, waits for the owner |
| Water and heat meters by radio (wireless M-Bus, 868 MHz), with wmbusmeters | Built, waits for the owner |
| Text messages between aircraft and airlines (ACARS, about 131 MHz), with acarsdec | Built, waits for the owner |
| More decoders: redsea, dumpvdl2, Dire Wolf, rxx_lora, dec406 and DSD-FME. In the list, not installed. rtl-wmbus came with the water and heat meters | Built, waits for the owner |
| Tools page: "For this scan" or "All", in groups, with the fitting tools marked. From a band or signal on the map to its tools | Built, waits for the owner |
| Navigation beacons of aircraft (VOR, 108 to 118 MHz), with voracious | Built, waits for the owner |
| Small aircraft on 978 MHz, with dump978, and the radar that asks aircraft who they are, on 1030 MHz, with dump1030 | Built, waits for the owner |
| Readable results for navigation beacons: time, beacon, direction and signal, with a new row only when something changes | Built. The owner approved the example |
| Smart home devices (Z-Wave, in Europe on 868.4 and 869.85 MHz), with waving-z | Built, waits for the owner |
| A page for each tool, with the configuration above the output. A tab in the menu with the tools that ran, and Close to take one off. Open in the list, Start and Stop on the page | Built, waits for the owner |
| Suggestions for the configuration of a tool, from a scan that you choose there and from its makers | Built, waits for the owner |
| A frequency of your own for digital voice, instead of a fixed list | Built, waits for the owner. Also for sensors, pagers, balloons and aircraft messages |
| Readable results above the output, for pagers and for sensors and remotes: time, who or which sensor, and the message in plain words | Built, waits for the owner |
| Readable results for aircraft messages: time, aircraft, what it is about, and the message in plain words | Built, waits for the owner |
| Apply: save changed settings of a tool that runs, and start it again with them | Built, waits for the owner |
| No "Installed" or "Not installed" on the page of a tool: Start and the install command show it already. The list of tools keeps it | Built, waits for the owner |
| Messages of aircraft far away, on shortwave (HFDL), with dumphfdl | Built, waits for the owner |
| Scans below 24 MHz with an RTL-SDR Blog V3 | Built, waits for the owner |
| Readable results for aircraft far away | Waits for the owner, with an example |
| Sigfox receiver: a list of messages with the device, what it sent and the frequency, live from the dongle. Asked for as renard-phy, which only reads recordings | Built, waits for the owner |
| Mobile masts: a list of the masts near you, for 4G (700, 800 and 1400 MHz), 2G and the railways (GSM-R) | Built, waits for the owner |
| Safety messages for ships by satellite (Inmarsat-C), with stdcdec | Built, waits for the owner |
| Readable results for ship safety messages | Waits for the owner, with an example |
| The installer replaces a tool when its version in `install.sh` was raised | Built, waits for the owner |
| Look once a month for newer versions of tools, as a setting that is off at first | Built, waits for the owner |
| Compare two maps that share only part of a band | From the test of 2026-12-30. Now a whole band must be in both maps |
| A band table for ranges that hold no whole band, such as 720 to 780 MHz | From the test of 2026-12-30. Now only "Whole scan" shows |
| Share weather balloons with SondeHub, under your own name and place | Idea. Off now, because it shows where the receiver is |
| Click a scan in the list of today to see only its bands, signals and picture. Click again for the whole day | Built, waits for the owner |
| Choose the interval for Scan now, and show how long one pass takes | Built, waits for the owner |
| Weather satellites with SatDump. You do the setup and choose when it runs. The pictures are on the page, to download | Built, waits for the owner |
| Leave SatDump on: make the pictures after each pass, and listen for the next one | Built, waits for the owner |
| Orbcomm satellites with SatDump: which satellite you hear, where it is, and its channels | Built, waits for the owner |
| Every signal of the signal index that linked to the website of SatDump opens SatDump in the app: messages for ships and aircraft from Inmarsat satellites, and weather satellites on 1.7 GHz | Built, waits for the owner |
| SatDump is one tool. First choose the output, then the list shows only the frequencies of that output | Built, waits for the owner |
| When you open SatDump from a signal, the output and frequency of that signal are filled in, and you can change them there | Built, waits for the owner |
| Data of amateur satellites on 145 and 435 MHz, with gr-satellites: you choose the satellite | Built, waits for the owner |
| Readable results for amateur satellites | Waits for the owner, with an example |
| Analyse one band or signal: Analyse on the map, and an Analysis page that is always in the menu, with the time on air and the strength per 15 or 30 minutes, 1, 3 or 6 hours | Built, waits for the owner |
| Keep the map page as you left it when you go to another page and back: the map, the selected band or signal, and the place in the picture | Built, waits for the owner |
| Choose a previous scan on the Analysis page, and then one of its bands | Built, waits for the owner |
| On that page: how busy it is, when it was on and off, and what it may be | Built. Recommended to the owner, who said to go on |
| A signal index: all known signals from 500 kHz to 1.8 GHz, each with its tool | Built, waits for the owner |
| In the signal index: links to web, console and desktop tools for the signals that have no tool in the app, as blue buttons. The page is last in the menu, before Settings | Built, waits for the owner |
| In the signal index: the signals that were missing, each tool at every signal that it can receive, and where in the world each signal is used, with a choice of region at the top | Built, waits for the owner |
| The name at the top left links to the page on GitHub, with a small green radar screen behind it | Built, waits for the owner |
| The menu stays on the screen when you scroll, on every page | Built, waits for the owner |
| How to listen, on the page of each tool: mode (USB, LSB, NFM and others), bandwidth and what to set for each signal. All of it is in the signal index too, for every signal | Built, waits for the owner |
| A voice scanner: go quickly across a range such as aircraft voice, stop and play when someone talks, go on when it ends, and hold to stay on a frequency. The sound plays in the browser | Built, waits for the owner |
| Navigation satellites (GPS and Galileo), with GNSS-SDR | Built, waits for the owner |
| A noise floor for each band on the Analysis page. Above 24 MHz, noise that is higher in one part of a scan does not count as a signal. Example: in a scan of 70 to 230 MHz the noise is 9 dB higher from 134 MHz on, and Weather satellites is not on air all night because of it | Built, waits for the owner |
| Two settings for what counts as a signal: how far above the noise floor for one that is always there (6 dB), and how far above its usual level for one that comes and goes (7 dB). Example: a weak station that is 5 dB above the noise shows after you choose 4, also in an old scan | Built, waits for the owner |
| Constant signals in a band, such as DAB, show as always on in Time on air, and no longer as 0%. Example: DAB+ radio says "Constant signals: Always on", and next to it how much other signals were heard | Built, waits for the owner |
| The new noise floor below 24 MHz, with smaller pieces and one for each hour. Needs a real shortwave scan first | Idea |
| More for that page: a repeating pattern, the shape, a comparison with other days | Idea |
| Less memory for finding signals in scans with very small steps. Now up to 700 MB for 160 MHz in 5 kHz steps | Idea |
| A scan order for aerial scanning: sequential, randomize, or rotate with one range per day, where each day is a scan of its own in Past maps. The explanations in the planner are behind question marks | Built, waits for the owner |
| The explanations in Scan now and Settings behind question marks too | Built, waits for the owner |
| A better page on GitHub: pictures, less in the top folder, easier to find. The name is SDR WebHeat | Built |
| An installer that a beginner can use, with a short and a detailed guide | Built |
| Past maps: when each scan started and stopped, and under a day plan a line for each of its scans | Built, waits for the owner |
| Turn off next to Resume now, in the window of a daily scan that is stopped for today | Built, waits for the owner |
| Stop and Resume scan as two buttons: stop a tool without the daily scan going on | Built, waits for the owner |
| With two dongles and a daily scan below 24 MHz: Resume scan does not always end the tool that is in the way, because the page looks at the other dongle | Found in review, not built |
| Fixed channels with RTLSDR-Airband: listen to a few channels at the same time in the browser, and record each call. The voice scanner can add a frequency to the list | Built, waits for the owner |
| Meters on 169 MHz too, with rtl-wmbus, as a second choice in Water and heat meters | Built, waits for the owner |
| The panel of the voice scanner: squelch, noise reduction, Lock and Continue, Next, Skip with a list, and nothing that moves while someone talks | Built, waits for the owner |
| The pagers of radio amateurs (439.9875 MHz) in the pager tool, and opened from the signal index, not a link to a console program | Built, waits for the owner |
| Past maps in a pop-up on the map page, from a button Select map above Bands and Signals, and no page of its own. Current map is called Map. Compare with, and Show for signals, are right below Bands and Signals | Built, waits for the owner |
| Days to keep output files: one setting for the files of all tools, normally 1 day | Built, waits for the owner |
| Each tool has the name of its program, with what it is for underneath. Choosing a band, or a signal in the signal index, also fills in the settings for it | Built |
| In the menu: Tools as a list, with all tools and the tools that ran, in place of a tab with the name of a tool. Scans as a list, with Scan now and Daily scan in the same words | Built, waits for the owner |
| Two sliders for the map, in all three views: hide weak signals, and contrast. Example: in Only changes the noise turns dark at 30%, and short weak signals turn bright at 3× | Built, waits for the owner |
| More about each pager message, as plain text: the kind, the place, and who it is for. From a list that you load yourself, for FLEX and POCSAG | Built, waits for the owner |
