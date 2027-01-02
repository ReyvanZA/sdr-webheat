# What the checks caught

| Date | Caught by | Problem |
| --- | --- | --- |
| 2026-12-30 | Tests | Settings could not be saved if no dongle had been looked for yet |
| 2026-12-30 | Browser test | The page was wider than a phone screen |
| 2026-12-30 | Browser test | The page icon was missing |
| 2026-12-30 | Checks on GitHub | A test file had the name of a part of Python, so tests failed with older versions |
| 2026-12-30 | Reviewer | A tool could start on the dongle of a running scan without asking, after the dongle got another role |
| 2026-12-30 | Reviewer | Two dongles with the same serial number counted as one, also for aerial power |
| 2026-12-30 | Reviewer | After a save in Settings, the number of days from the installer was ignored |
| 2026-12-30 | Reviewer | Smaller: signals missing on a new map, today's map hidden by a single scan, two gains in one map, direct sampling stayed on |
| 2026-12-30 | Acceptance tester | Finished ranges disappeared from the current map when the next range started |
| 2026-12-30 | Acceptance tester | Stopping a single scan also stopped the daily scan |
| 2026-12-30 | Acceptance tester | Settings dropped a wrong value without a message; Compare did not put the best match first; small texts |
| 2026-12-30 | Reviewer, round 2 | The first fix for the number of days had gaps: an old choice could come back, and settings of the first build stopped the app |
| 2026-12-30 | Reviewer, round 2 | If the dongles could not be listed, a tool could give aerial power to the wrong dongle |
| 2026-12-30 | Acceptance tester, round 2 | A refused Start of a second tool emptied the log on the screen |
| 2026-12-30 | First use on a real server | The aircraft program of the installer does not exist for Debian 13 |
| 2026-12-30 | Tests | The balloon tracker left its receiver running, so the scan could not resume |
| 2026-12-30 | Installation on GitHub | The two programs that are built did not install: a wrong folder, and a wrong name |
| 2026-12-30 | Reviewer | With two dongles, the balloon tracker could open the wrong one, also with aerial power. A failed download could break the updates of the computer |
| 2026-12-30 | Acceptance tester | Correcting the number of a meter deleted its key. A second window could delete a meter |
| 2026-12-30 | Reviewer | The page gave the wrong reason for an interval that could not be chosen |
| 2026-12-30 | Browser test, repeated | Settings undid a change made in the first second. Searching past maps for a number also found clock times |
| 2026-12-30 | Reviewer | LoRa never started when the dongle had a frequency correction: the program names that option in its help, but refuses it. The stand-in accepted it |
| 2026-12-30 | Reviewer | "apt autoremove" could remove libraries that a built tool needs |
| 2026-12-30 | Reviewer | The installer: an update could install an old copy from the current folder, cleaning up could remove a system update, a stop halfway left the compiler, and a risky number of days was not questioned |
| 2026-12-30 | Acceptance tester | A tool refused to start, but the reason was out of view: Start seemed to do nothing |
| 2026-12-31 | Reviewer | A scan with large steps still offered an exact frequency when it was in the list of the tool, such as one of eight walkie-talkie channels |
| 2026-12-31 | Reviewer | Smaller: unsaved changes were lost when you opened another tool, a frequency from a fine scan was rounded, "Saved" disappeared after two seconds |
| 2026-12-31 | Reviewer | Results: a tyre sensor that counts its repeats showed four times, a battery at 1% showed as good, and a tyre pressure warning was hidden in the details |
| 2026-12-31 | Acceptance tester | Results: "As received" was cut off for a message to more than 30 pagers |
| 2026-12-31 | Reviewer | Apply: a Stop that was pressed while the tool started again was ignored |
| 2026-12-31 | Acceptance tester | Apply: after "Keep scanning" and a reload, nothing said that the saved change was not in use |
| 2026-12-31 | Acceptance tester | Pressing Enter twice on Turn off turned the daily scan off and on again |
| 2026-12-31 | Reviewer | Apply in a second window could stop a scan that you had just chosen to keep |
| 2026-12-31 | Reviewer | Analysis: Back while another answer was loading left buttons that did nothing. Near the edge of a wide scan, a weak signal of the list could count as not heard |
| 2026-12-31 | Acceptance tester | Analysis: six hours of which one minute was scanned looked like six quiet hours. Opened during a first scan, the page said that there were no maps |
| 2026-12-31 | Reviewer | Aircraft results: the confirmation of an ocean crossing showed as the permission, and the real permission was not recognised. A damaged position report could show a wrong place. Two kinds of message had the wrong name |
| 2026-12-31 | Reviewer | Choosing a scan on the Analysis page: today's first scan was listed twice, and going to the map from a whole scan left a button that did nothing |
| 2026-12-31 | Acceptance tester | The newest scan could still be chosen after its log was deleted |
| 2027-01-01 | Reviewer | Replacing a tool: on a full disk the old tool was destroyed, while the script said that it stays. A tool that was removed by hand would be announced forever |
| 2027-01-01 | Acceptance tester | Looking for newer versions: it went on asking after it was turned off, and news disappeared when GitHub did not answer |
| 2027-01-01 | GitHub checks | Four tests failed because they ran in the last two minutes of the day, when the app starts no daily scan. In the tests it is now always around noon |
| 2027-01-01 | Reviewer | Keeping the map page: after the Back button, the page itself was at the top again. Past maps marked another map than the menu opened |
| 2027-01-01 | Test build | Navigation beacons: voracious does not build with the Rust compiler of Debian 13 or Ubuntu 24.04, although it says so nowhere. The installer now brings a newer one for the build |
| 2027-01-01 | Reviewer | Navigation beacons: when a beacon went away and came back, the output could say "No clear beacon" for up to a minute. Two checks for what stays behind after building could never fail |
| 2027-01-01 | Reviewer | Mobile masts: after you filled in the frequency correction that the tool advised, it found no 4G masts, or advised 0. A 2G recording stayed on the disk after Stop |
| 2027-01-01 | Reviewer | Weather satellites: power on the aerial cable came back at the next pass after it was turned off in Settings. A daily scan that was turned on while the pictures were made, paused itself again |
| 2027-01-01 | Reviewer | Weather satellites: with the dongle unplugged, the tool stayed on for ever and kept the scans waiting. Data that gave no pictures was thrown away |
| 2027-01-01 | Real SatDump, with a made-up signal | It printed errors about parts for other receivers, which looked as if something was broken |
| 2027-01-01 | Reviewer | Weather satellites: after Apply and then Stop, a daily scan that was turned on again still paused itself |
| 2027-01-01 | Reviewer | With two dongles, a scan below 24 MHz was refused when the shortwave dongle was not the first. Nothing tested that the right input is chosen |
| 2027-01-01 | Acceptance tester | The refusal of a range below 24 MHz did not name the setting that it needs |
| 2027-01-01 | Reviewer | Signal index: a search for 433 or 169 did not find the sensors or the pagers, and the list had a time station that closed in 2026 |
| 2027-01-01 | Acceptance tester | Signal index: a range with a unit at both ends, such as 500 kHz to 1 MHz, found nothing |
| 2027-01-01 | The owner, on the real server | A daily scan of 25 to 170 MHz showed no map for more than an hour. The gzip program held back the measurements, so the log was still empty at the first picture, and the next try was an hour later. The simulated dongle only measured wide ranges in the daily scan, where this does not happen |
| 2027-01-01 | Reviewer | Signal index links: a search for air also found television, through the name and address of a link. The page said that SatDump is not part of the app |
| 2027-01-01 | Reviewer and acceptance tester | Times in Past maps: when the computer was off during a scan, the stop was the time of the restart. It came from the log file, and the app writes that again when it starts. An older map whose log was deleted had no times, although they were known |
| 2027-01-01 | Reviewer | Voice scanner: a busy channel hid the one next to it. Skip could leave out another channel than the one on the page |
| 2027-01-01 | Acceptance tester | Voice scanner: after a call of about a second it did not wait for the answer. An own range with MHz in it was refused |
| 2027-01-01 | Reviewer, round 2 | Voice scanner: after Skip, a very strong station came back on the channel next to it. The voice in the tests was too soft and too dull to show this |
| 2027-01-01 | Reviewer | Rotate forgot the order that was just made with the arrows, and a wrong number of scans blocked it in a grey field |
| 2027-01-01 | Acceptance tester | The window of the daily scan said that a random plan repeats every day |
| 2027-01-01 | Reviewer | Help icons in Settings: one was empty until the dongles were found, and without tools to check, the page said that it found nothing new |
| 2027-01-01 | Reviewer | Signal index: with the filter for Inmarsat-C the decoder would not find the signal, and the one for labels (RFID) cut off the answers. The tests only checked that a text was there |
| 2027-01-01 | The owner, on the real server | The voice scanner played the noise of every signal that it stopped for. The simulated radio had one steady signal, and a real dongle has many |
| 2027-01-01 | The owner, on the real server | The voice scanner took some noise for a voice. The log had no line for the frequency that was on hold, and the buttons changed size with the frequency |
| 2027-01-01 | Reviewer | Voice scanner: after Next, the page could show the previous frequency again for a moment, so Skip could hit the wrong channel. And a squelch that was changed while the tool waited for the dongle was lost |
| 2027-01-01 | Reviewer | Voice scanner: after Stop, the last second of a call stayed in the browser and played at the next Start |
| 2027-01-01 | Acceptance tester | Voice scanner: on a locked frequency, a call after a silence started with a loud bang |
| 2027-01-01 | Reviewer | Orbcomm satellites: a channel that a satellite had left stayed in its list until the end of the pass |
| 2027-01-01 | Reviewer | Meters on 169 MHz: with very large scan steps, a pager on 169.65 MHz could have been suggested as a meter. That change to the suggestions was taken out |
| 2027-01-02 | Own test with the real SatDump | Inmarsat: SatDump read nothing when the dongle was 500 Hz off, which is normal for a dongle at these frequencies. The app now looks for the signal first |
| 2027-01-02 | Tests | SatDump as one tool: the time to finish the pictures was lost after Stop, so the pictures were cut off |
| 2027-01-02 | Reviewer | Amateur pagers: a line break in the news glued two words together, German letters came out as brackets, and a part for the other spelling of the decoder never ran and was wrong |
| 2027-01-02 | The owner, on the real server | SatDump could not write to the home folder of the user that runs the app, because that user was older than the app. The tests and the installations in the checks always had a home folder that worked |
| 2027-01-02 | Reviewer | Orbits of satellites: a list that was cut off halfway replaced the good one for a day, and Stop could take 20 seconds |
| 2027-01-02 | Reviewer | A button of the signal index could make the page forget a meter key or dongle that was filled in but not saved yet |
| 2027-01-02 | Reviewer | Signal index: the region filter hid signals in countries that the text itself named, the names made one region the normal one, and some signals that the live receiver can play said that there was no tool |
| 2027-01-02 | Reviewer | Select map: from one scan of today to the whole day, the selected band and the place in the picture stayed. And a long comment came between Bands and Signals and what belongs right below them |
| 2027-01-02 | Real gr-satellites | It sends packets to databases unless its settings say no, and its package in Ubuntu misses the Python part of GNU Radio. 18 satellites of the first list stopped it at once |
| 2027-01-02 | Tests | Amateur satellites: a way to read bytes looked like running typed code, which is never allowed. It is done in another way |
| 2027-01-02 | Reviewer | Amateur satellites: a long packet was cut without a word, and the log kept only the last minute of a pass |
| 2027-01-02 | GitHub's Debian check | SatDump waits for ever at its start when celestrak.org does not answer. The check now closes the way there. The tool itself can still have to wait |
| 2027-01-02 | Own test | Smart home devices: a message that was cut off could still show, when what was left happened to pass the one-byte check. Now its length must be right too |
| 2027-01-02 | Acceptance test | dump978: an aircraft showed twice a minute, with and without its name, because it sends its name only now and then. The simulated program always sent one. Now the name stays, and the test sends both kinds |
| 2027-01-02 | Review | dump1030: without a dongle the page showed a German error, and a failure while learning was blamed on a weak radar |
| 2027-01-02 | GitHub's install check | New tools that are built here: the check expected the installer to make up a version for a tool that was never written down. It now expects that only for the tools from before 2027 |
| 2027-01-02 | Own check | dump978 and dump1030: a repaired merge conflict had dropped the checks of the built SatDump, meters and masts, and everything still passed. They are back. After a conflict, read every line that is gone compared with main |
| 2027-01-02 | Reviewer | Ship safety messages: a long warning could lose its last letters, because the heading made the line too long. And repeats of a damaged message showed again and again, without filling in what was missing |
| 2027-01-02 | Reviewer and acceptance tester | GPS: after Show, Stop and Hide, the position was still in the output. On a slow computer, good lines disappeared, because the driver puts a letter in front of them |
| 2027-01-02 | Real GNSS-SDR, as a user without a home folder | It did not start at all. Tests as an administrator did not show this |
| 2027-01-02 | Reviewer | Sigfox receiver: an empty message showed as the value 0, and a strong message of a device whose frequency moves while it sends was lost. A second message with the same number did not show either (acceptance tester) |
| 2027-01-02 | Reviewer | Fixed channels: recordings went at once on a disk that the raw logs keep between 2 and 3 GB |
| 2027-01-02 | Acceptance tester | Fixed channels: the list of recordings moved under the mouse when a call ended, and a frequency that came from the voice scanner was lost after a reload |
| 2027-01-02 | Browser test | The map page had an error when the list of signals of a map was not there yet |
| 2027-01-02 | The owner, on the real server | SatDump could not write to the home folder of the user that runs the app, because that user was older than the app. The tests and the installations in the checks always had a home folder that worked |
| 2027-01-02 | Reviewer | Orbits of satellites: a list that was cut off halfway replaced the good one for a day, and Stop could take 20 seconds |
| 2027-01-02 | Tests of the combined branch | Putting eleven changes together: rows of two tools got mixed in the table of the README, and the stand-in for rtl_fm of one tool stopped the test of another. Each change had passed its own tests |
| 2027-01-02 | Reviewer | After you opened SatDump from a signal, the page could forget a removed channel of RTLSDR-Airband without asking |
| 2027-01-02 | Reviewer of the combined branch | The signal index told what to set in gr-satellites or DSD-FME at RTLSDR-Airband. And a removed channel came back without a question after a button of the index |
| 2027-01-02 | The owner, on the real server | The Analysis page said that Weather satellites was on air all night. It was noise, which is higher from about 134 MHz on. The tests only had noise that is the same everywhere |
| 2027-01-02 | Reviewer | The new noise floor still took the first 3 MHz after a sudden rise of the noise for a signal, and lost mobile masts near the edge of a scan. The test had a slow rise, and did not look there |
| 2027-01-02 | Acceptance tester | Close on a SatDump that runs: it stops slowly, so it came back in the list of tools in the menu |
| 2027-01-02 | The owner | DSD-FME offered only 433.45 MHz and walkie-talkies, and explained the other signals in a table below. A signal of Analysis also did not reach it |
| 2027-01-02 | Browser test | A band of 3 MHz opened DSD-FME on the radios of ships, because they have 0.08 MHz in the middle of it |
| 2027-01-02 | Reviewer | The button of Amateur 70 cm in the signal index opened DSD-FME on Land mobile. And a signal on a scan became the calling channel nearest to it, or did not carry over when a few channels far apart were chosen |
| 2027-01-02 | Acceptance tester | A digital mode that someone chose in DSD-FME went back to the usual one after choosing another channel of the same type |
| 2027-01-02 | Check on GitHub | Amateur satellites: gr-satellites printed an error at some starts, because GNU Radio gave a memory address back and another thread took it. It tried again and went on. It now uses a kind of memory without that gap |
| 2027-01-02 | Reviewer | Own list for pagers: its error line came first in the form, so errors of all other tools went to a hidden place. Also: a repeat showed twice, a full disk looked like a lost connection, and a number was read as the same pager in two networks |
