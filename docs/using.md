# Using SDR WebHeat

## Reading a heat map

Frequency runs from left to right and time from top to bottom. Bright means strong.

| View | Use it to |
| --- | --- |
| As measured | See the real strength. Strong stations can hide weak ones |
| Evened out | See weak signals next to strong ones |
| Only changes | See what comes and goes. Everything that is always there turns dark |

Click a scan in the list above the map to see only that one. Click it again for the whole day. **Select map**, at the top of the map page, opens a list with the older ones, and finds them by frequency, band or comment. Click a map to open it. The list shows when each scan started and stopped, and a day plan has a line for each of its scans. A scan that was paused in between shows its first start and its last stop. After a power cut, the stop is the last time that it measured something. When you were on another page, **Map** in the menu brings back the map that you had open, with the band or signal that you selected. For the newest scan, choose **Back to the current map**, next to **Select map**.

A dark spot does not prove that nothing was sent. The dongle hears about 2 MHz at a time and hops across the range, so a short burst is easily missed. A narrower range catches more.

## Analysis

Click a band or a signal in the table on the map page, and then **Analyse**. You can also open **Analysis** in the menu, and choose a scan and a band there. The list has the same scans as **Select map**, newest first. When you choose another scan, the band stays the same if that scan has it, so you can compare days. A scan whose raw log is deleted is grey.

| Part | What it shows |
| --- | --- |
| Time on air | How much of the scanned time a signal was heard, for each 15 or 30 minutes, 1, 3 or 6 hours of the day. In a band, a strip at the top shows when constant signals such as DAB were on, and the bars are the other signals |
| Strength | The average and peak level for the same parts of the day, with a line for the noise floor: the quiet level of this band, without signals |
| On and off | Each time that it was heard, how long it lasted and how long it was silent before |
| Likely match | What this part of the spectrum is mostly used for, and the tools that may fit |

Striped parts of the day were not scanned, or only for a small part. Busiest and quietest leave out blocks that were hardly scanned. In a band, signals that are there most of the time are shown apart, as **Constant signals**: always on, or for which part of the time, and how much of the band they take. Busiest, quietest, the bars, and On and off are then about the other signals. One line of the map is the smallest piece of time, so a shorter transmission can be missed, or look longer than it was.

## Signal index

A list of what is known to send from 500 kHz to 1.8 GHz, with the tool that reads it. Search for a frequency, such as 433.92 or 518 kHz, for a range, such as 430 to 440, or for a word, such as ships. Click a tool to open it with the frequency and the settings for that signal. If the signal has no single frequency, you fill in the channel. Nothing is saved until you choose **Save** or **Start**. **OpenWebRX+** is the live receiver, for what you listen to, and for the decoders that OpenWebRX+ has itself.

A blue button is another tool, and opens its own site in a new tab. The small text says where that tool runs: in a console, as a web page, or as a program on your desktop. SDR WebHeat does not use these tools for that signal, and they are not tested with it. Their site says which receiver and aerial they need. Choose **With a link to another tool** to see them all, and **Without any tool** for the signals for which we found nothing.

Below each signal are its mode, such as USB or NFM, its bandwidth, and what to set in each tool that reads it. If the app has no tool for it, the text says how to receive it with another program.

**Where** says in which part of the world a signal is used: in Europe, Africa and the Middle East, in the Americas, in Asia and the Pacific, or worldwide. Those are the three regions that the radio world uses. A smaller place is below it when that matters. Choose a region at **Where in the world** to leave out what is only used elsewhere.

The list shows what a frequency is known to be used for, and not what your dongle heard. Your scans are under **Map**.

## Scans

<img src="images/scan-and-settings.png" alt="The windows Scan now and Dongle settings" width="800">

| Choice | What it does |
| --- | --- |
| Step size | How fine the frequencies are. Smaller shows more detail, and makes bigger logs |
| Interval | How much time each line of the map covers. Shorter shows better when a signal started and stopped. Longer shows weak, steady signals better. For the daily scan this is automatic |

**Aerial scanning** in the daily plan has a **Scan order**:

| Scan order | What each day does |
| --- | --- |
| Sequential | Runs the scans as listed |
| Randomize | Runs the same scans, in a different order than the day before |
| Rotate | Runs one range for the whole day, and the next one the day after. After the last range it begins again. **Scans per day** is not used |

With **Rotate**, each day is a scan of its own in **Select map**. With the other two, the scans of a day are one day plan. The days count on when the dongle is off or used for something else, so a range can miss its turn. **Start today** and **Start tomorrow** begin with the first range in the list. Click a question mark for an explanation.

**Stop and free the dongle** stops the daily scan for today only. To stop it for good, open **Daily scan**, under **Scans**, and choose **Turn off**. Your plan is kept.

Compare only maps with the same step size, interval and gain. The page warns you when they differ.

## Dongle settings

| Setting | Default | The page asks "Are you sure?" |
| --- | --- | --- |
| Gain | 29.7 dB | above 40 dB. Strong signals can then overload the dongle and show false signals |
| Frequency correction | 0 ppm | above 100 ppm, or below -100 ppm |
| Send power up the aerial cable (bias tee) | Off | always when you turn it on. It can damage an antenna or a device that is not made for it |
| Direct sampling | Off | when you choose "On, other dongles". Most dongles need a special connection for it |
| Days to keep the raw logs | 180 | below 7 or above 730 |
| Days to keep output files | 1 | above 30, and when a lower number deletes files that are there now |
| Constant signals: how many dB above the noise floor they must be | 6 | never. From 4 to 12 |
| Short signals: how many dB above what is usual on their frequency | 7 | never. From 5 to 15 |

**Output files** are what the tools save, such as satellite pictures. The number of days is for all tools together. Older files are deleted, also while no tool runs, so download what you want to keep. Maps and raw logs of the scans are not output files.

**What counts as a signal.** The last two settings are for the list of signals and the **Analysis** page, and for all dongles together. Lower finds weaker signals, but also more noise and interference. They work for old scans too: after a change, the app makes the lists of signals again, as long as the raw log is there. With many scans this takes a while.

If you keep a risky setting, the page marks it with a caution sign.

**Two dongles.** The settings belong to the serial number of a dongle. Many dongles have the same number, 00000001. If two dongles have the same number, the app keeps the power on both antenna cables off. Give one of them another number with `rtl_eeprom -s SDR1`, and plug it in again. A name such as SDR1 is better than a plain number, because some programs read a plain number as a count.

## Below 24 MHz

An RTL-SDR Blog V3 can also receive shortwave, from 0.5 to 24 MHz. Open **Settings** and set **Direct sampling** to **On, RTL-SDR Blog V3**. Then choose **Own range** in **Scan now** or in the daily plan. Scans above 24 MHz stay the same.

- **Two dongles.** Scans below 24 MHz, and the tool for long-range aircraft, use the dongle that has this turned on by themselves.
- **Aerial.** A small whip hears almost nothing here. Use a long wire or a loop aerial, outside and away from electronics.
- **Gain.** It makes no difference here, because the signal does not go through the part of the dongle that has the gain.
- **Mirror images.** Strong stations also show at the same distance on the other side of 14.4 MHz. A station at 9.4 MHz then also shows at 19.4 MHz. This is how the dongle works.
- **Other dongles.** Some have a shortwave connection on the other input. Choose **On, other dongles** for those.

## Tools

One tool can run at a time. If a scan is using the dongle, the page asks before it stops the scan. The daily scan waits until you choose **Resume scan**. **Stop** ends only the tool, so you can try settings and start it again. After Stop, the daily scan stays off for today, unless you choose **Resume scan**. Tomorrow it starts by itself.

**Names.** Each tool has the name of the program that does the work, with what it is for underneath: **acarsdec**, and below it Aircraft messages.

**The page of a tool.** Choose **Open** at a tool. At the top you set it up, and below that you see its output. **Start**, **Stop** and **Resume scan** are there too. A tool that ran gets a place in the list under **Tools** in the menu, below **All tools**. That list has the tools that ran while this window was open. A green dot next to **Tools** means that one runs now. Each keeps the output of its last run. **Close** takes a tool off the list. If it is running, it stops first, and the daily scan stays off for today, as after **Stop**.

**Apply.** Change the configuration of a tool while it runs, and **Save** becomes **Apply**. It saves the change and starts the tool again. The output and results then start empty.

**Results.** multimon-ng (pagers), rtl_433 (sensors) and acarsdec (aircraft messages) show each message in plain words above the output, newest first. **Details** gives the rest. A sensor often sends a message several times in a row: the results show it once. On 169.65 MHz, a pager channel of emergency services, the page also shows the service and the urgency. The name of a sensor is the type that rtl_433 recognises, which can differ from the brand on the box.

**Your own list for pagers.** On the page of multimon-ng, choose a file under **Your own list**. The results then also show the kind of message, the place, and who the message is for. It is a text file (CSV, saved as UTF-8, at most 5 MB) with one thing per line: what it is, what is in the message, and what to show:

```
flex,0100001,Example crew 1
pocsag,0100001,Other crew
place,TSTVIL,Testville
kind,Smoke shop,Shop fire
```

Capital letters and punctuation make no difference, and only whole words count. The longest match goes first. When a message has more than one place, the last one shows, because the street comes before the place. That is right for most messages, but a street that is named after another place can be wrong when the real place is not on your list. In the same way, a street with a word from your list in its name can give a wrong kind. A pager has a line with flex or pocsag, for the network that it is in, because the same number is another pager in the other one. **Details** always has the whole line of a call-out as it was received. The list stays on your own computer, and a new file replaces the old one. While the tool runs, **Apply** starts to use it. The pagers of radio amateurs (439.9875 MHz) don't use the list.

**Aircraft messages in the results.** The page explains position reports, arrival forecasts, positions for air traffic control and the permission to cross the ocean. Any other message stays as it was sent, and so does a damaged one. A repeat within a few seconds shows once. Times inside a message are UTC. Positions are latitude, longitude. Airports and points on the route show as the codes in the message.

**How to listen.** Below the configuration is a list of the signals of that tool, with the mode (such as USB, LSB or NFM), the bandwidth and what to set. A decoder sets the mode and bandwidth by itself. For OpenWebRX+ you choose them yourself.

**Suggestions.** Choose a scan on the page of the tool. The list has only scans that cover its frequencies. The page then shows the signals that the scan found there, and **Use** fills in the frequency. It also shows settings that the makers or users of the tool advise. Nothing is saved until you choose **Save** or **Start**. If the steps of the scan are too large to tell the exact frequency, the page says which step size you need.

**Settings for a band.** Choose another frequency, and the page also fills in the settings that belong to it: what the makers advise, and what is different in that band. You can still change them before you choose **Save** or **Start**.

**Own frequency.** Sensors, pagers, weather balloons, aircraft messages and digital voice can listen on a frequency of your own, inside the ranges that the page shows. A tool can also have its own gain. Above 40 dB, the page asks "Are you sure?".

The page can start and stop tools, but it cannot install them. See [Add a tool later](install.md#add-a-tool-later).

**Newer versions of tools.** Under **Settings** you can turn on a look for newer versions, once a month. It is off until you do. It asks GitHub and installs nothing. If something cannot be checked, it tries again after a day, and **Settings** says what it was. The Tools page then says when an update is ready, with the command. It also names what the makers have that is not tested with SDR WebHeat yet. For those you do not need to do anything. It covers the tools that are built on your computer, except navigation beacons (voracious). The others come with the updates of your system, except AIS-catcher, which stays as it is.

**Which tool fits?** Look at a scan and then open **Tools**. **For this scan** shows only the tools for that range, installed ones first. **All** shows every tool, with a blue border around the ones that fit. You can also click a band or a signal in the table on the map page, and then **Find tools for this**. A tool "may fit": several kinds of signals can share a band.

**DSD-FME, digital voice.** First choose the **Signal type**, with the same names as in the signal index. Under **Frequency** you then see its standard channels, or ranges of 1 MHz where there are none. With a range, or with a choice that starts with "All", the tool tries each channel for about a second and stays while it hears something. The log says on which frequency that was. 1 MHz takes almost 3 minutes, so a short call can be missed: make the range as small as you can. A strong signal can also show on the channel beside it, and a mast that never stops sending keeps the tool there. When you come from a signal on a scan, or use a suggestion, the page fills in the range around it. Under **Digital mode**, choose NXDN, dPMR, D-STAR or M17 yourself: they are not found otherwise.

**SDR++.** DSD-FME (digital voice) and Dire Wolf (amateur radio positions) can take their sound from SDR++. The page shows the port. You start them by hand for that, not from the page.

**Voice scanner.** It goes across a range and stops where someone talks. You hear it in the browser, on any computer or phone that has the page open. When the voice stops, it goes on.

- **Lock** stays on a frequency, and you hear everything there that is stronger than the squelch. **Continue** scans on. **Go back and lock** returns to the last voice.
- **Next** moves on now. The channel comes back when it was silent, or after a minute.
- **Skip** takes a channel out of the scan, such as a recorded weather report or a noise. Below the panel you see the skipped channels, and you can put them back. They stay skipped after a restart.
- **Noise reduction** makes the hiss behind a voice softer. **Strong** can make a weak voice sound watery.
- **Squelch** sets how strong a signal must be before it stops, in dB above the noise. Move it to the right when it stops too often, and to the left when it misses calls. It works at once, and it is kept for the next time.
- It stays silent until it hears that someone talks, which takes a second or two. Then it plays the call from the start. On a channel where someone talked before, you hear the next call at once. A call of about a second on a new channel is only in the log. Choose **Every signal** at **What to play** to hear everything that it stops for.
- A signal without a voice, such as data, holds it up for about 2 seconds. Then it leaves that channel alone for 5 minutes, or until it was silent. A very weak voice can look like that too. Choose **Every signal** to hear those.
- Choose **Own range** at Frequency for other frequencies between 24 and 1766 MHz. A wider range takes longer to go across, so you can miss the start of a call.
- While a very strong station sends, a much weaker one on the channel right next to it is not found.
- Below the frequency you see the kind of sound and the bandwidth. The scanner chooses them for the whole range: AM for aircraft, FM for wide channels for ships, and narrow FM for most others. You can choose another one at **Kind of sound**.
- **When the voice stops** sets how long it waits for an answer.

It plays AM and FM. It cannot play digital voice or the sideband of radio amateurs. The sound is half a second to two seconds behind, and goes on when you open another page of the app. After you load the page again, press **Turn the sound on**.

**RTLSDR-Airband.** It listens to a few fixed channels at the same time, such as the tower and the approach of an airport. You hear them in the browser, and it can record the calls.

- Give each channel a name, a frequency and a mode. The page chooses AM for aircraft and FM for the rest when you fill in the frequency, and you can change it. At most 16 channels, and at most 2.3 MHz between the lowest and the highest, because the dongle hears them all at once. The page shows if they fit.
- In the voice scanner, **Add to RTLSDR-Airband** puts the frequency of a voice in this list. Open the page of RTLSDR-Airband to save it.
- **Squelch** sets how strong a signal must be, in dB above the noise. Choose **Always open** for a channel that never stops, such as a weather report.
- It opens for every signal, not only for a voice. The voice scanner is better at telling those apart.
- **Volume**, **Mute** and **Only this one** work at once, and only in your browser. Recording goes on for a channel that is muted, and when no page is open.
- With **Record**, each call becomes an MP3 file. On the page you can play, download and delete them. A channel that is always open gets a new file each hour. You see a recording in the list when it is finished.
- **Recordings** stay 1 day. You can choose more days in **Settings**, at **Days to keep output files**. They are also deleted when the disk is almost full, the oldest first. Download what you want to keep.
- Channels of aircraft in Europe have names that look like a frequency, such as 118.005. Fill in the name: in AM, the tool tunes to the real frequency.
- **Apply** starts the tool again, so all channels are silent for a few seconds.

It does not turn on power on the aerial cable, and it has no automatic gain: it then uses 29.7 dB. The daily scan waits while it runs, unless you have a second dongle and give one to the scans and one to the tools in **Settings**.

**dumphfdl, long-range aircraft.** Aircraft above the oceans report through ground stations on shortwave (HFDL). You need an RTL-SDR Blog V3 with **Direct sampling** set to **On, RTL-SDR Blog V3**, and an aerial for [below 24 MHz](#below-24-mhz). Start with 8.825 to 8.977 MHz. In general, the lower ranges work better at night and the higher ones by day. A line such as "Ground station Shannon, Ireland: heard" means that the reception works. Seven channels that lie far from the others are not in the list. Each ground station sends such a signal every 32 seconds, and the output shows it at most once a minute. Positions are latitude, longitude. The tool sends nothing to other computers.

**dump978: small aircraft.** In North America, many small aircraft send their position on 978 MHz instead of 1090 MHz. The list shows each aircraft at most once a minute, with its name or else its number. It also says when a station on the ground sends weather and traffic, but not what is in it. Messages are short, so a fixed gain works better than an automatic one.

**stdcdec, ship safety messages.** Satellites above the equator send weather, navigation warnings and distress alerts to all ships (Inmarsat-C). You need an aerial for 1.5 GHz with an amplifier, such as a patch aerial, pointed at the satellite. Most of these aerials take their power from the cable: turn on **Send power up the aerial cable** in Settings, but only if yours needs it. Choose the satellite that you can see:

| Frequency | Region | Place of the satellite, in 2024 |
| --- | --- | --- |
| 1537.1 MHz | Indian Ocean | 25° east |
| 1537.7 MHz | Atlantic, west | 98° west |
| 1541.45 MHz | Atlantic, east | 54° west |
| 1541.45 MHz | Pacific | 143.5° east |

The output first says that there is a signal, and how strong. Turn the aerial slowly until that number is as high as you can get it: there is a new line when it changes by 3 dB. In simulated signals, messages come in whole from about 6 dB. Then it says which satellite it is. A message can take minutes to come in, and some hours are quiet. When a part is missing, you see [...] there. Each message is sent more than once. The output shows it again only when a repeat filled in something that was missing. The signal may be up to 11 kHz from its frequency, which is about 7 ppm. If your dongle is further off, fill in its **Frequency correction** in Settings first. Messages to single ships and paid news for groups of ships are on the same satellites. They are not meant for you, so they do not show.

**dump1030: the questions of radar.** Radar on the ground asks aircraft who they are, on 1030 MHz. Once a minute you see how many questions came by: for the code (Mode A), for the height (Mode C), or to single aircraft (Mode S). You need a view of the radar. Choose **Also which aircraft are asked** to see the numbers of the aircraft and of the radar. It then first makes a recording of 30 seconds and learns from it. This is experimental: a number can be wrong, and it needs a radar that is strong. It keeps nothing of the recording.

**voracious, navigation beacons.** Aircraft find their way with radio beacons (VOR) between 108 and 118 MHz. Choose the frequency of one near you. The output shows its name of three letters, and the direction in degrees from the beacon to you, measured from magnetic north. The direction stays the same as long as your aerial does not move. There is a new line every 10 seconds. The name can take a little longer to appear. The results get a new row only when something changes: the name, the signal, or the direction by more than 5 degrees. "No clear beacon" means that the signal is missing or too weak to trust. These signals travel in a straight line, so hills and buildings block them. The tool does not turn on power on the aerial cable. It works only with dongles that have an R820T, R860 or R828D tuner and report themselves as the standard type (USB number 0bda:2832 or 0bda:2838), as most do.

**LTE-Cell-Scanner and gr-gsm, mobile masts.** Choose 4G, 2G or railway (GSM-R) at Frequency. A round takes about half a minute for 4G and the railways, a little longer around 1400 MHz, and a few minutes for 2G. A mast shows when it is new, or when its strength changed by 3 dB or more. For 4G you see the cell number, the frequency and the width. For 2G and the railways you also see whose mast it is, or the number of the network. The strength is only for comparing: it is not an exact measurement. The tool cannot read 5G, which also uses these bands.

The 4G frequencies in the list are the middles of blocks that are common in Europe. Networks divide the bands around 700 and 1400 MHz in different ways, and partly use them for 5G, so finding nothing there is normal. The exact frequency of a 4G mast also shows how far off your dongle is. Fill in that number at **Frequency correction** in Settings. 2G only works when the correction is right to about 15 ppm.

**Sigfox receiver.** Sensors, trackers and alarms of the Sigfox network send a few short messages a day. So it can be silent for a long time. Choose the frequency of your region. Each message is a row with the number of the device, what it sent, its counter and the frequency. What it sent stays in codes, because every maker uses a format of its own, and some encrypt it. A device sends each message three times, and you see it once. It takes 4 to 7 seconds before a message shows. The tool does not show what the network sends back. You need to install nothing for it.

**dec406, emergency beacons.** This tool works only when there is one dongle, because it resets all of them when it starts.

**radiosonde_auto_rx, weather balloons.** The tracker has its own page with a map, on port 5000. Sending what you receive to SondeHub is off. The map itself comes from the internet. In most countries, balloons go up around 00:00 and 12:00 UTC.

**SatDump, satellites.** First choose the **Output**: weather pictures, Orbcomm satellite positions, safety messages for ships, or messages for aircraft. Then you only see the frequencies and settings of that output. When you open the tool from a signal in the Signal index, the output and frequency of that signal are filled in. You can change them and press **Start** or **Apply**.

**Weather pictures.** The Meteor-M satellites send pictures on 137.9 or 137.1 MHz. One passes over a few times a day, for about 10 minutes. You can leave the tool on: a few minutes after a pass (longer for the sharper pictures on 1.7 GHz), they show on the page, and it listens for the next one. The daily scan waits all that time. Or set **When a satellite has passed** to wait, and start and stop it yourself around a pass. You find the times on sites such as [N2YO](https://www.n2yo.com/passes/?s=59051), with the numbers 57166 (Meteor-M N2-3) and 59051 (N2-4). Click a picture to see it in full, or download one picture or everything of that pass. The pictures stay 1 day, or shorter when the disk is almost full. You can choose more days in **Settings**. An upright whip indoors often gives broken pictures or none: a V-dipole outside, with a clear view of the sky, works much better. The app gets the orbits of the satellites from celestrak.org for SatDump, once a day. When that site does not answer, the tool starts without them. After a restart of the computer, you start the tool again yourself.

The same satellites send sharper pictures on 1700 MHz (Meteor-M), and the MetOp satellites on 1701.3 MHz. For these you need a dish that follows the satellite, with an amplifier and filter for this band. MetOp sends wider than an RTL-SDR can take in, so it only works with a strong signal. The setting **Kind of signal** is for 137 MHz only.

Some weather satellites stay in one place and send pictures of a whole side of the earth, day and night: GOES, over the Americas, on 1694.1 MHz and Elektro-L, over Europe, Africa and Asia, on 1691 MHz. You aim the dish once. While you leave the tool on, the pictures show on the page every hour. **Stop** makes them at once. A picture that is coming in at that moment is cut in two. GK-2A, over Asia on 1692.14 MHz, sends its pictures with a lock for which you need a key. The app cannot read those.

**Orbcomm satellites.** These carry short messages of trackers on containers and machines, between 137.2 and 137.8 MHz. Each satellite says itself where it is. Under **Results** you see its name, the place on earth that it is above, its height, and the channels on which you hear it. A satellite shows again after a minute, or sooner when you hear it on another channel. The messages of the trackers stay unreadable, because each company has a format of its own.

**Safety messages for ships (Inmarsat-C).** Weather, warnings and calls for help at sea, as text. Satellites that stay in one place above the equator send them on 1537.1, 1537.7 and 1541.45 MHz. Choose the one that you can see from where you are. You need an aerial for this band with an amplifier at the aerial, and a free view of the satellite. The amplifier often needs power through the cable: see **Send power up the aerial cable** in **Settings**. The tool first looks for the signal near its frequency, because most dongles are a little off. The log then says how strong it is, which helps to aim the aerial. Without a signal it keeps looking. Messages for groups of subscribers are left out. A new warning can take a few hours to come.

**Messages for aircraft (Inmarsat Aero).** The ground side of the text messages with aircraft, mostly over the ocean, from the same kind of satellites on 1545 to 1547 MHz, with the same kind of aerial. The list has the channels for each satellite. They change now and then, so you can also fill in a frequency of your own. **Speed** says how fast the channel sends. Channels of 10500 bit/s are the busiest. Of a long message that comes in parts, the last part can be missing.

**GNSS-SDR.** This tool listens to navigation satellites (GPS and Galileo) on 1575.42 MHz and works out where your aerial is. You need an aerial for GPS with a free view of the sky. Most of those have an amplifier that gets its power over the cable: see **Send power up the aerial cable** in [Dongle settings](#dongle-settings). That power can stay on after Stop, until another tool or a scan uses the dongle or you unplug it. An aerial without an amplifier, such as a discone, is rarely enough. A satellite shows as soon as one whole message from it came in, which takes half a minute or more. A position needs four satellites. **Your position** is hidden at first: the output then only says that it is known. Choose **Show it** to see latitude, longitude and height, once a minute. The height is that of GPS itself, which can differ tens of metres from the height above the sea. The position is not written to a file and goes to no other computer, except to one that has this page open. **Save the log** does save it, if it shows. The choice stays until you choose **Hide it** again, and then it also goes out of the output. The frequency correction of your dongle must be right to about 3 ppm. With Galileo, the computer has about three times as much work.

**waving-z, for smart home devices.** This tool reads Z-Wave, which many switches, sensors, locks and thermostats use. A line such as "Network D6B26208, device 1 to device 7: switch, set to on" says which device sent something, to which one, and what it was about. The network number belongs to one home. Many newer devices encrypt their messages. You then see only which devices talk. In Europe, start with 868.4 MHz, and then try 869.85 MHz, where newer devices send. The tool hears one of the two at a time. The same two frequencies are used in the Middle East and in large parts of Africa and Asia, those of North America in much of Latin America, and those of Australia and New Zealand in Brazil, Chile, Malaysia and others. Japan, South Korea, Singapore, Taiwan and Thailand use other frequencies, which are not in the list. Press a switch to test it, because devices are silent most of the time. It misses some messages, also strong ones, and it does not read the oldest devices, which send much slower. A steady signal close to the frequency can keep it silent. It also takes a good part of the processor, so a small computer may miss more. None of this was tried with real devices yet. The tool only listens, and cannot switch anything.

**gr-satellites.** Small satellites of radio amateurs and universities send short packets on 145.8 to 146 and 435 to 438 MHz. Under **Configuration** you choose one satellite. The tool tunes to it and shows every packet that it receives. Of many satellites you can read the values, such as the voltage of the battery. Of others you see numbers, with the text that is in them. The page shows the last 500 lines, and **Save the log** gives up to 20,000, which is enough for a whole pass. Nothing shows until the satellite passes over, a few times a day, for about 10 minutes. You find the times on sites such as [N2YO](https://www.n2yo.com). Satellites that send the same way on the same frequency are one choice, such as TEVEL2.

The list has satellites that were marked as active in the database of SatNOGS in September 2026. Some of them may be silent by now. The frequency of a satellite shifts while it passes. With **Shift of the frequency** on the first choice, the tool follows most of a pass. The other choice hears weaker signals, but only in the middle of a pass. A few satellites, such as AO-73, send in a way that bears less of this shift. Of those you miss the start and the end of a pass with either choice. A V-dipole outside works, with arms of 49 cm for 145 MHz and 16 cm for 435 MHz. The tool sends nothing to other computers.

**wmbusmeters, water and heat meters.** You see every meter that the dongle hears, with its number. Under **Configuration** you can give a meter a name. Some meters encrypt their readings. You then need a key from your supplier, and fill it in there. The app keeps the key on your computer and never sends it to the page. Not every meter uses this kind of radio. Most are on 868.95 MHz. In some countries, gas and water meters use six channels around 169 MHz: choose those at **Frequency**. The tool listens to one of the two bands at a time. A few meters on 169 MHz send in a faster way that rtl_wmbus cannot read (channel g, and some Wize meters).
