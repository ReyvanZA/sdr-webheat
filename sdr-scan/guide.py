"""How to listen to each signal of the index: mode, bandwidth and what else to set. The names are those in known.py.

The numbers for OpenWebRX+ come from its own code: owrx/modes.py for the modes, and its bookmarks for how far below a data signal to tune.
"""
from typing import NamedTuple


class How(NamedTuple):
    mode: str
    width: str                                      # bandwidth: how wide to set the filter
    live: str = ''                                  # what else to set in OpenWebRX+
    tool: str = ''                                  # what to set in the decoder of this app
    scan: str = ''                                  # what to set in the voice scanner
    other: str = ''                                 # how to receive it with a program outside this app, when the app has no tool for it
    pick: dict[str, str] = {}                       # for each decoder, what its button in the index fills in: the start of a frequency in its list, OWN_MHZ, or KEEP
                                                    # a tool with outputs gets KEEP: the page finds the output and the frequency itself


OWN_MHZ, KEEP = 'own', ''                           # a frequency that someone fills in, and what was saved before. KEEP is for a choice that depends on the place
SSB, FM, AIR = '2.7 kHz', '12.5 kHz', '8 kHz'
BELOW = 'Tune 1 kHz below the frequency in the list, so that the tone is at 1 kHz, where the decoder listens.'
ROUND = 'You can leave the filter wider. If you make it narrow, keep 1 kHz in the middle of it.'
FADES = 'Try SAM when the sound fades in and out.'
MORSE = 'Morse code is at the bottom of the band: choose CW, 0.2 to 0.5 kHz wide.'
LOWER = MORSE + ' For data, choose USB.'
DIGITAL = 'For digital voice, choose DMR, D-Star or YSF instead.'
OWN = 'Choose Own frequency and fill in the channel. Leave Kind of signal on the first choice for DMR, P25 and YSF. Choose NXDN, dPMR, D-STAR or M17 yourself.'
DATA = 'The receiver sets the bandwidth itself.'
MASTS = 'Choose 4G and the band as the frequency. The tool listens to the middle of each block, so you set no bandwidth.'
LORA = 'The tool sets bandwidth and spreading factor (SF) together with the frequency.'
PHONE = 'There is nothing to listen to, because it is encrypted. A scan shows when and where it is on the air.'
QUIET = 'Measure the strength instead of listening: average for some minutes, with a fixed gain. Turn automatic gain off.'
RADAR = 'Listen in AM, as wide as the program allows: you hear a rattle or a buzz. Nothing can be read from it.'
SKY = 'You need an aerial for this band with an amplifier at the aerial, and a free view of the sky. '

GUIDE = {
    # ---- 500 kHz to 30 MHz
    'Ship navigation warnings (NAVTEX)': How('USB', '0.5 kHz', 'Choose NAVTEX. ' + BELOW + ' So 517 kHz for 518 kHz. ' + ROUND),
    'Navigation beacons for aircraft (NDB)': How('USB', SSB, 'Tune to the beacon itself. You hear its Morse code as a tone of about 400 or 1020 Hz.'),
    'AM radio (medium wave)': How('AM', '9 kHz', 'Stations are 9 kHz apart. ' + FADES),
    'Coast radio and fishing buoys': How('USB', SSB, 'Buoys send Morse code: choose CW for those.'),
    'Pirate radio': How('AM', '9 kHz', FADES),
    'Amateur 160 m': How('LSB', SSB, LOWER),
    'Distress calls of ships, voice': How('USB', SSB, 'Tune to exactly the frequency in the list.'),
    'Distress calls of ships, data (DSC)': How('USB', '0.5 kHz', 'Choose DSC. ' + BELOW + ' ' + ROUND),
    'Shortwave radio': How('AM', '9 kHz', FADES + ' For digital radio choose DRM, 10 kHz wide.'),
    'Time signals': How('AM', AIR, 'For RWM, on 4.996, 9.996 and 14.996 MHz, choose CW.'),
    'Aircraft over the ocean, voice': How('USB', SSB, 'Tune to exactly the frequency of the channel.'),
    'Aircraft over the ocean, data (HFDL)': How('USB', '3 kHz', 'Choose HFDL. Tune to exactly the frequency of the channel.',
                                                'Turn on direct sampling for the dongle in Settings. Choose 8 or 10 MHz to start, 11 MHz and higher by day, and 6 MHz and lower at night. Gain does nothing with direct sampling.', pick={'hfdl': KEEP}),
    'Military aircraft, shortwave': How('USB', SSB),
    'Search and rescue, shortwave': How('USB', SSB),
    'Amateur 80 m': How('LSB', SSB, LOWER),
    'FT8, short digital contacts': How('USB', '3 kHz', 'Choose FT8. Tune to exactly the frequency in the list, on every band.'),
    'WSPR beacons': How('USB', '0.3 kHz', 'Choose WSPR. Tune to exactly the frequency in the list. The beacons are about 1.5 kHz above it.'),
    'Weather maps for ships (fax)': How('USB', SSB, 'Choose Fax. Tune 1.9 kHz below the frequency in the list, so 3.8531 MHz for 3.855 MHz.'),
    'Weather reports as text (RTTY)': How('USB', '0.6 kHz', 'Choose RTTY-450 (50N). ' + BELOW + ' ' + ROUND),
    'Ships, shortwave': How('USB', SSB),
    'The Buzzer': How('USB', '3 kHz', 'Tune to exactly 4.625 MHz.'),
    'Fixed links, military and embassies': How('USB', '3 kHz', 'Some number stations use AM.'),
    'Amateur 60 m': How('USB', SSB, 'This band uses USB, unlike the other bands below 10 MHz.'),
    'Amateur 40 m': How('LSB', SSB, LOWER),
    'Amateur 30 m': How('CW', '0.2 to 0.5 kHz', 'For data, choose USB. There is no voice on this band.'),
    'Amateur 20 m': How('USB', SSB, MORSE),
    'Amateur pictures (SSTV)': How('LSB below 10 MHz, USB above, NFM on 144.5 MHz', '2.7 kHz, or 12.5 kHz in NFM', 'Choose SSTV, and then LSB, USB or FM next to it. Tune to exactly the frequency in the list.'),
    'Beacons of the amateur beacon network': How('CW', '0.2 to 0.5 kHz', 'Each beacon sends for 10 seconds, once every 3 minutes.'),
    'Amateur 17 m': How('USB', SSB, MORSE),
    'Amateur 15 m': How('USB', SSB, MORSE),
    'Amateur 12 m': How('USB', SSB, MORSE),
    'CB radio': How('NFM', AIR, 'The channels are 10 kHz apart. Some people use AM or USB (2.7 kHz).',
        scan='Choose 26.965 to 27.405 MHz. It plays FM. For AM, choose it at Kind of sound.', pick={'scanner': '26.965 to 27.405 MHz'}),
    'CB radio, British channels': How('NFM', AIR, 'The channels are 10 kHz apart.'),
    'Amateur 10 m': How('USB', SSB, 'Above 29.5 MHz choose NFM, 12.5 kHz wide.'),
    # ---- 30 to 137 MHz
    'Old cordless phones and baby monitors': How('NFM', '12.5 to 25 kHz'),
    'Meteor radar beacon': How('USB', SSB, 'Tune 1 kHz below it, to 49.969 MHz. You then hear each meteor as a tone.'),
    'Amateur 6 m': How('USB', SSB, 'Above 51 MHz mostly NFM, 12.5 kHz wide.'),
    'FM radio, Eastern Europe': How('WFM', '150 kHz'),
    'Amateur 4 m': How('NFM', FM, 'For far contacts around 70.2 MHz, choose USB, 2.7 kHz wide.'),
    'Land mobile, 4 m band': How('NFM', FM),
    'Runway marker beacons': How('AM', AIR, 'Tune to 75 MHz.'),
    'FM radio': How('WFM', '150 to 200 kHz', 'Stations are on steps of 0.1 MHz.', 'Choose the station as the frequency. It must come in well, because the text (RDS) needs a stronger signal than the sound.', pick={'rds': KEEP}),
    'Navigation beacons (VOR)': How('AM', '22 kHz', '', 'Choose the channel of a beacon as the frequency. To hear only its Morse code in another program, 8 kHz is enough.', pick={'navigation': KEEP}),
    'Air traffic control, voice': How('AM', AIR, 'Channels in Europe are 8.33 kHz apart, so tune in small steps. Set the squelch just above the noise.',
        scan='Choose 118 to 137 MHz.', pick={'scanner': '118 to 137 MHz'}),
    'Aircraft emergency channel': How('AM', AIR, 'Set the squelch just above the noise: it is silent most of the time.',
        scan='Choose 118 to 137 MHz for 121.5 MHz. For 243 MHz, choose 225 to 380 MHz. To hear only this channel, press Lock when it stops there.', pick={'scanner': '118 to 137 MHz'}),
    'Aircraft messages (ACARS)': How('AM', '12 kHz', 'Choose ACARS. ' + DATA, 'Choose the channels of Europe or America. Own frequencies: at most 8, within 2 MHz.', pick={'acars': KEEP}),
    'Aircraft data link (VDL2)': How('Data (D8PSK)', '25 kHz', 'Choose VDL2. ' + DATA, 'Start with 136.975 MHz. The gain that its maker advises is about 40 dB.', pick={'vdl2': '136.975 MHz'}),
    # ---- 137 to 174 MHz
    'Weather satellites, pictures (Meteor)': How('Data (QPSK)', '150 kHz', '', 'Choose the output "Weather pictures", 137.9 or 137.1 MHz, and the standard kind of signal (72k). You need an aerial with a free view of the sky, such as a V-shaped dipole.', pick={'satellites': KEEP}),
    'Military and land mobile, 138 to 144 MHz': How('AM', AIR, 'Two-way radio on the ground uses NFM, 12.5 kHz wide.'),
    'Space radar GRAVES': How('USB', SSB, 'Tune 1 kHz below it, to 143.049 MHz. You then hear each meteor as a tone.'),
    'Amateur 2 m': How('NFM', FM, 'For far contacts around 144.3 MHz, choose USB, 2.7 kHz wide. ' + DIGITAL, OWN,
        scan='Choose 144 to 146 MHz.', pick={'scanner': '144 to 146 MHz', 'voice': OWN_MHZ}),
    'Amateur radio positions (APRS)': How('NFM', FM, 'Choose Packet. ' + DATA, 'Choose 144.8 MHz in Europe, or 144.39 MHz in North America.', pick={'aprs': KEEP}),
    'Space station, amateur radio': How('NFM', '16 kHz', 'Choose Packet on 145.825 MHz, and SSTV with FM for pictures. The frequency shifts up to 3.5 kHz during a pass.'),
    'Amateur satellites': How('NFM, USB or CW', '16 kHz in NFM, 2.7 kHz in USB', 'It differs for each satellite. The frequency shifts during a pass: up to 3.5 kHz on 145 MHz and 10 kHz on 435 MHz. Keep retuning in USB and CW.'),
    'Land mobile, 2 m band': How('NFM', FM, 'Set the squelch just above the noise. For digital voice, choose DMR or NXDN instead.', OWN,
        scan='Choose 146 to 156 MHz. For 162 to 174 MHz, choose Own range.', pick={'scanner': '146 to 156 MHz', 'voice': OWN_MHZ}),
    'Pagers, other channels': How('NFM', FM, '', 'Choose Own frequency and fill in the channel. Leave Kind of messages on FLEX and POCSAG.', pick={'pagers': OWN_MHZ}),
    'Ships and ports, voice': How('NFM', '16 kHz', 'Channels are 25 kHz apart. Set the squelch just above the noise.',
        scan='Choose 156 to 162 MHz.', pick={'scanner': '156 to 162 MHz'}),
    'Distress calls nearby, data (DSC)': How('NFM', '16 kHz', 'You hear the calls as short rasps. The DSC decoder of OpenWebRX+ is only for the slower calls on shortwave.'),
    'Ship positions (AIS)': How('NFM', '12.5 to 25 kHz', 'Choose AIS. ' + DATA, 'It hears both channels at the same time. Start with gain on Automatic, RTL AGC on, and a tuner bandwidth of 192 kHz.', pick={'ships': '161.975'}),
    'Weather radio, North America': How('NFM', '16 kHz', 'Channels are 25 kHz apart.'),
    'Emergency service pagers': How('NFM', FM, 'Choose Page. ' + DATA, 'Choose 169.65 MHz, and leave Kind of messages on FLEX and POCSAG.', pick={'pagers': '169.65 MHz'}),
    'Wireless microphones and hearing aids': How('WFM', '100 to 200 kHz', 'Use NFM for hearing aids with a narrow signal.'),
    # ---- 174 to 470 MHz
    'Digital radio (DAB+)': How('DAB', '1.5 MHz', 'Tune to the middle of a block, such as 174.928 MHz for block 5A. The profile needs a sample rate of at least 2.048 MHz.'),
    'Military aircraft': How('AM', AIR, 'Channels are 25 kHz apart. Set the squelch just above the noise.',
        scan='Choose 225 to 380 MHz. For 380 to 400 MHz, choose Own range, and AM at Kind of sound.', pick={'scanner': '225 to 380 MHz'}),
    'Military satellites': How('NFM', '16 to 25 kHz', 'You need an aerial with a free view of the sky.'),
    'Remotes and tyre sensors, 315 MHz': How('Data (OOK or FSK)', '250 kHz', '', 'Choose 315 MHz.', pick={'rtl433': '315 MHz'}),
    'Alarm sensors, 345 MHz': How('Data (OOK)', '250 kHz', '', 'Choose 345 MHz.', pick={'rtl433': '345 MHz'}),
    'Weather balloons': How('NFM', '12.5 kHz, or 25 kHz for the types M10 and M20', '', 'It searches the whole band and finds the type by itself. Fill in a frequency of your own only when you know where a balloon is.', pick={'sondes': '400.05 to 406 MHz'}),
    'Emergency beacons (406 MHz)': How('Data (phase modulation)', '3 kHz for each channel', '', 'It scans the whole band, so there is nothing to choose. It works only with one dongle.'),
    'Land mobile, 70 cm band': How('NFM', FM, 'Set the squelch just above the noise. For digital voice, choose DMR or NXDN instead.', OWN,
        scan='Choose 440 to 470 MHz. For 406 to 430 MHz, choose Own range.', pick={'scanner': '440 to 470 MHz', 'voice': OWN_MHZ}),
    'Amateur 70 cm': How('NFM', FM, 'For far contacts around 432.2 MHz, choose USB, 2.7 kHz wide. ' + DIGITAL, OWN,
        scan='Choose 430 to 440 MHz.', pick={'scanner': '430 to 440 MHz', 'voice': '433.45 MHz'}),
    'Sensors and remotes, 433 MHz': How('Data (OOK or FSK)', '250 kHz', 'Choose ISM on 433.92 MHz. ' + DATA, 'Choose 433.92 MHz. Start with gain on Automatic. If you miss a sensor, try another choice at Finding signals.', pick={'rtl433': '433.92 MHz'}),
    'LoRa positions, 433 MHz': How('LoRa, SF12', '125 kHz', '', 'Choose APRS positions, 433.775 MHz. ' + LORA, pick={'lora': 'APRS positions'}),
    'Amateur pagers (DAPNET)': How('NFM', FM, 'Choose Page. ' + DATA, 'Choose 439.9875 MHz, and leave Kind of messages on FLEX and POCSAG.', pick={'pagers': '439.9875 MHz'}),
    'Walkie-talkies (PMR446)': How('NFM', FM, 'The channels are 12.5 kHz apart, from 446.00625 MHz. For digital ones, choose DMR.',
                                   'Choose one of the 16 channels. Digital walkie-talkies use DMR without a base station or dPMR: choose that as the kind of signal.',
        scan='Choose 446 to 446.2 MHz.', pick={'scanner': '446 to 446.2 MHz', 'voice': '446.00625 MHz'}),
    'Radios on board ships': How('NFM', FM,
        scan='Choose 440 to 470 MHz.', pick={'scanner': '440 to 470 MHz'}),
    'Walkie-talkies, North America (FRS and GMRS)': How('NFM', '12.5 to 20 kHz',
        scan='Choose 440 to 470 MHz.', pick={'scanner': '440 to 470 MHz'}),
    # ---- 470 MHz to 1.8 GHz
    'Wireless microphones, TV band': How('WFM', '100 to 200 kHz', 'Digital microphones only give noise.'),
    '700 MHz mobile, masts': How('Data (4G)', '5 to 20 MHz for each network', '', MASTS, pick={'masts': '4G around 700 MHz'}),
    '800 MHz mobile, masts': How('Data (4G)', '5 to 20 MHz for each network', '', MASTS, pick={'masts': '4G around 800 MHz'}),
    'Cordless headphones': How('WFM', '150 kHz'),
    'Small devices, 863 to 870 MHz': How('Data (FSK, OOK or LoRa)', '25 to 250 kHz', 'Choose ISM on 868.3 MHz for sensors. ' + DATA),
    'Sensors, 868 MHz': How('Data (FSK)', '250 kHz to 1 MHz', 'Choose ISM on 868.3 MHz. ' + DATA,
                            'Choose 868.3 MHz. The tool then listens 1 MHz wide. If you miss a sensor, choose "Adapts, and other detector for 868 MHz sensors" at Finding signals.', pick={'rtl433': '868.3 MHz'}),
    'LoRaWAN': How('LoRa, SF7 to SF12', '125 kHz', '', 'Choose 868.1 MHz, SF7 for sensors nearby or SF12 for those far away. ' + LORA, pick={'lora': 'LoRaWAN, 868.1 MHz, short range'}),
    'Water and heat meters': How('Data (FSK)', '250 kHz', '', 'Choose 868.95 MHz. Start with gain on Automatic.', pick={'meters': '868.95 MHz'}),
    'Meshtastic': How('LoRa, SF11 for LongFast, SF9 for MediumFast', '250 kHz', '', 'Choose LongFast first, because that is what Meshtastic starts with. ' + LORA, pick={'lora': 'Meshtastic LongFast'}),
    'Sensors and meters, North America': How('Data (OOK or FSK)', '250 kHz to 1 MHz', '', 'Choose 915 MHz. The tool then listens 1 MHz wide.', pick={'rtl433': '915 MHz'}),
    'Railway (GSM-R), masts': How('Data (GSM)', '200 kHz for each channel', '', 'Choose Railway (GSM-R). The tool goes through all channels by itself.', pick={'masts': 'Railway'}),
    '900 MHz mobile, masts': How('Data (GSM)', '200 kHz for each channel', '', 'Choose 2G. The tool goes through all channels by itself.', pick={'masts': '2G'}),
    'Aircraft positions (ADS-B)': How('Data (pulses)', '2 MHz', 'Choose ADSB on 1090 MHz. The profile needs a sample rate of 2.4 MHz.', 'Only 1090 MHz, so there is no frequency to choose. Turn on Gain that adapts.', pick={'aircraft': '1090 MHz'}),
    'Amateur 23 cm': How('NFM', FM, 'For far contacts around 1296.2 MHz, choose USB, 2.7 kHz wide.'),
    '1400 MHz mobile, masts': How('Data (4G)', '5 to 20 MHz for each network', '', MASTS, pick={'masts': '4G around 1400 MHz'}),
    # ---- without a tool in this app
    'Radar over the horizon': How('AM', '10 to 40 kHz', other=RADAR),
    'Radar for sea currents': How('USB', SSB, other='The whole signal is 25 to 150 kHz wide. In USB you hear a part of it, as a tone that sweeps past again and again.'),
    'Contactless cards and labels (RFID)': How('AM', '2 MHz', other='Tune to 13.56 MHz and hold a small loop of wire against the reader. The answer of a card is 0.85 MHz on each side, so a decoder needs at least 2 MHz.'),
    'Radio astronomy, shortwave': How('AM', '5 to 10 kHz', other='Bursts of Jupiter and the sun sound like waves on a beach. Choose a quiet frequency between 18 and 28 MHz, and turn automatic gain off.'),
    'Model cars and toys': How('Data (AM or FM pulses)', '10 kHz', other='Channels are 10 kHz apart. In AM you hear a buzz that changes when someone steers.'),
    'Military radio, 30 to 88 MHz': How('NFM', '25 kHz', other='Radios that hop give only short clicks. Voice without encryption is rare.'),
    'Model aircraft': How('Data (FM pulses)', '10 kHz', other='Channels are 10 kHz apart. In NFM you hear a steady buzz.'),
    'Wind radar': How('Data (radar pulses)', '0.5 to 3 MHz', other=RADAR),
    'Runway guidance (ILS)': How('AM', AIR, other='Channels are 50 kHz apart below 112 MHz, and 150 kHz apart above 328 MHz. You hear a low hum of 90 and 150 Hz and, below 112 MHz, the name of the runway in Morse code. Tune exactly, because a decoder compares the two tones.'),
    'Orbcomm satellites': How('Data (PSK)', '10 kHz for each channel', '', 'Choose the output "Which Orbcomm satellites pass". It listens to all channels at the same time. A V-shaped dipole outside, with a clear view of the sky, is enough.', pick={'satellites': KEEP}),
    'Gas and water meters, 169 MHz': How('Data (FSK)', FM, '', 'Choose 169.41 MHz and the others in that line. The tool listens to all six channels at once. Meters send only now and then, so leave it on for hours.', pick={'meters': '169.41'}),
    'Alarm buttons and hearing aids, 169 MHz': How('Data (FSK)', FM, other='Alarm buttons are on 169.48 and 169.59 MHz, and send only when someone presses them or as a test. Hearing aids are between those two, and can be up to 50 kHz wide.'),
    'Emergency services (TETRA)': How('Data (TETRA)', '25 kHz', other='Channels are 25 kHz apart. Tune to the middle of a channel that is always on the air: that is a mast. A decoder shows the network and the mast, and no voice.'),
    'TETRA of companies': How('Data (TETRA)', '25 kHz', other='Channels are 25 kHz apart. Tune to the middle of a channel that is always on the air: that is a mast.'),
    'Satellites, 400 MHz': How('Data (FSK or PSK)', '10 to 40 kHz', other='It differs for each satellite. The frequency shifts up to 9 kHz during a pass, so record wider than the signal.'),
    'Medical implants': How('Data (FSK)', 'up to 300 kHz', other='There is nothing to set. They send only when a doctor or a box at home asks for it.'),
    'Energy network, 450 MHz': How('Data (CDMA or 4G)', '1.25 to 5 MHz', other=PHONE),
    'Digital TV': How('Data (DVB-T or DVB-T2)', '8 MHz', other='Tune to the middle of a channel, such as 474 MHz for channel 21. The steps are 8 MHz. It takes a TV receiver, because a program needs the full 8 MHz at once.'),
    'Radio astronomy, 608 MHz': How('Noise', '1 to 2 MHz', other=QUIET),
    '700 MHz mobile, phones': How('Data (4G or 5G)', '5 to 20 MHz for each network', other=PHONE),
    '700 MHz mobile, middle part': How('Data (4G or 5G)', '5 to 20 MHz for each network', other=PHONE),
    '800 MHz mobile, phones': How('Data (4G)', '5 to 20 MHz for each network', other=PHONE),
    'Labels in shops and warehouses (RFID)': How('AM', '1 MHz or more', other='Tune to the strong steady signal of the reader. A reader uses 200 kHz, but the labels answer beside it, often 300 kHz away. They are much weaker, so stay within a few metres.'),
    'Gliders and small aircraft (FLARM)': How('Data (FSK)', '200 kHz for each channel', other='It uses 868.2 and 868.4 MHz in turn. Record 1 MHz around 868.3 MHz to get both.'),
    'Sigfox': How('Data (PSK)', '0.1 kHz for each message', other='A message can be anywhere within 192 kHz. Record 250 kHz around 868.13 MHz, and let the program find the messages.'),
    'House and personal alarms': How('Data (FSK or OOK)', '12.5 to 25 kHz', other='They send only at an alarm or a test. Record some seconds around it, to look at the signal later.'),
    'Meters and smart devices, 870 MHz': How('Data (FSK)', '25 to 250 kHz', other='Smart home devices with Z-Wave are on 869.85 MHz, and also on 868.4 MHz.'),
    'Railway (GSM-R), trains': How('Data (GSM)', '200 kHz for each channel', other=PHONE),
    '900 MHz mobile, phones': How('Data (GSM, 4G or 5G)', '200 kHz for GSM, 5 to 20 MHz for the others', other=PHONE),
    'Aircraft distance (DME and TACAN)': How('Data (pulses)', '1 MHz for each channel', other='Channels are 1 MHz apart. In AM you hear a hiss of thousands of pulses a second, and the name of a beacon in Morse code.'),
    'Military data link (Link 16)': How('Data (pulses)', '3 MHz for each burst', other='There is nothing to listen to: it is encrypted, and changes frequency thousands of times a second.'),
    'Small aircraft, North America (UAT)': How('Data (FSK)', '1.3 MHz', other='Tune to 978 MHz, with a sample rate of 2.083334 MHz. The decoder sets both itself when it has the dongle.'),
    'Radar that asks aircraft who they are': How('Data (pulses)', '2 MHz or more', other='Tune to 1030 MHz, with a sample rate of at least 2 MHz. You need a view of the radar, because it sends a narrow beam that turns around.'),
    'GPS, Galileo and others, second signals': How('Data (PSK)', '2 to 20 MHz', other=SKY + 'An active GPS aerial needs power over the cable, and one for these signals says L2 or L5.'),
    'Long range radar': How('Data (radar pulses)', '1 to 5 MHz', other=RADAR + ' It comes back each time that the aerial has turned around, about every 5 to 12 seconds.'),
    'Wireless microphones, 1.4 GHz': How('WFM', '100 to 200 kHz', other='Digital microphones only give noise.'),
    'Hydrogen line': How('Noise', '1 to 2 MHz', other='Tune to 1420.4 MHz. ' + QUIET + ' Compare the Milky Way with an empty part of the sky: the difference is the hydrogen.'),
    'Radio astronomy, 1400 MHz': How('Noise', '1 to 2 MHz', other=QUIET),
    'Fixed links, 1.4 GHz': How('Data (PSK or QAM)', '25 kHz to 3.5 MHz', other='There is nothing to listen to. A steady block on a scan, always equally strong, can be one.'),
    'Satellite phones and internet, down': How('Data (PSK or QAM)', '31 to 200 kHz for each channel', other=SKY + 'These satellites stay in one place, so point the aerial once. Calls are encrypted.'),
    'Safety messages for ships (Inmarsat-C)': How('USB', '4 kHz', '', 'Choose the output "Safety messages for ships", and the satellite that you can see from where you are. ' + SKY + 'The satellite stays in one place, so aim the aerial once. A new warning can take a few hours to come.', pick={'satellites': KEEP}),
    'Aircraft messages by satellite (Inmarsat Aero)': How('USB', '1 to 2 kHz for slow channels, 10.5 kHz for fast ones', '', 'Choose the output "Messages for aircraft", and a channel of the satellite that you can see from where you are. ' + SKY + 'Start with 10500 bit/s: those channels are the busiest. Try another channel when nothing comes.', pick={'satellites': KEEP}),
    'GPS, Galileo, GLONASS and BeiDou': How('Data (PSK)', '2 MHz for GPS', other=SKY + 'Tune to 1575.42 MHz with a sample rate of at least 2 MHz. An active GPS aerial needs power over the cable.'),
    'Iridium satellites': How('Data (PSK)', '31.5 kHz for each channel', other=SKY + 'Record as wide as you can around 1626 MHz, where the alerts to phones and pagers are. The sample rate must be a multiple of 100 kHz.'),
    'Satellite phones, up': How('Data (PSK)', '31 to 200 kHz for each channel', other=PHONE),
    'Radio astronomy, 1660 MHz': How('Noise', '1 to 2 MHz', other=QUIET),
    'Weather satellites, 1.7 GHz': How('Data (PSK)', '2 to 4.5 MHz', '', 'Choose the output "Weather pictures", and 1700 MHz for Meteor or 1701.3 MHz for MetOp. Put an amplifier and filter for this band at the dish. MetOp is wider than an RTL-SDR can take in, so it needs a stronger signal.', pick={'satellites': KEEP}),
    '1800 MHz mobile, phones': How('Data (GSM, 4G or 5G)', '200 kHz for GSM, 5 to 20 MHz for the others', other=PHONE),
    'Wireless microphones, 1.8 GHz': How('WFM', '100 to 200 kHz', other='Digital microphones only give noise.'),
}


def guide(name: str) -> dict[str, str]:
    """For the page."""
    return GUIDE[name]._asdict()
