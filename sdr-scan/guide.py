"""How to listen to each signal of the index: mode, bandwidth and what else to set. The names are those in known.py.

The live receiver gets its numbers from OpenWebRX+ itself: owrx/modes.py for the modes, and its bookmarks for how far below a data signal to tune.
"""
from typing import NamedTuple


class How(NamedTuple):
    mode: str
    width: str                                      # bandwidth: how wide to set the filter
    live: str = ''                                  # what else to set in the live receiver
    tool: str = ''                                  # what to set in the decoder of this app
    scan: str = ''                                  # what to set in the voice scanner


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
                                                'Direct sampling must be on for this dongle, in Settings. Choose 8 or 10 MHz to start, 11 MHz and higher by day, and 6 MHz and lower at night. Gain does nothing here.'),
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
        scan='Choose 26.965 to 27.405 MHz. It plays FM. For AM, choose it at Kind of sound.'),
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
    'FM radio': How('WFM', '150 to 200 kHz', 'Stations are on steps of 0.1 MHz.', 'Choose the station as the frequency. It must come in well, because the text (RDS) needs a stronger signal than the sound.'),
    'Navigation beacons (VOR)': How('AM', '22 kHz', '', 'Choose the channel of a beacon as the frequency. To hear only its Morse code in another program, 8 kHz is enough.'),
    'Air traffic control, voice': How('AM', AIR, 'Channels in Europe are 8.33 kHz apart, so tune in small steps. Set the squelch just above the noise.',
        scan='Choose 118 to 137 MHz.'),
    'Aircraft emergency channel': How('AM', AIR, 'Set the squelch just above the noise: it is silent most of the time.',
        scan='Choose 118 to 137 MHz for 121.5 MHz. For 243 MHz, choose 225 to 380 MHz. To hear only this channel, press Hold when it stops there.'),
    'Aircraft messages (ACARS)': How('AM', '12 kHz', 'Choose ACARS. ' + DATA, 'Choose the channels of Europe or America. Own frequencies: at most 8, within 2 MHz.'),
    'Aircraft data link (VDL2)': How('Data (D8PSK)', '25 kHz', 'Choose VDL2. ' + DATA, 'Start with 136.975 MHz. The gain that its maker advises is about 40 dB.'),
    # ---- 137 to 174 MHz
    'Weather satellites, pictures (Meteor)': How('Data (QPSK)', '150 kHz', '', 'Choose 137.9 or 137.1 MHz, and the standard kind of signal (72k). You need an aerial with a free view of the sky, such as a V-shaped dipole.'),
    'Military and land mobile, 138 to 144 MHz': How('AM', AIR, 'Two-way radio on the ground uses NFM, 12.5 kHz wide.'),
    'Space radar GRAVES': How('USB', SSB, 'Tune 1 kHz below it, to 143.049 MHz. You then hear each meteor as a tone.'),
    'Amateur 2 m': How('NFM', FM, 'For far contacts around 144.3 MHz, choose USB, 2.7 kHz wide. ' + DIGITAL, OWN,
        scan='Choose 144 to 146 MHz.'),
    'Amateur radio positions (APRS)': How('NFM', FM, 'Choose Packet. ' + DATA, 'Choose 144.8 MHz in Europe, or 144.39 MHz in North America.'),
    'Space station, amateur radio': How('NFM', '16 kHz', 'Choose Packet on 145.825 MHz, and SSTV with FM for pictures. The frequency shifts up to 3.5 kHz during a pass.'),
    'Amateur satellites': How('NFM, USB or CW', '16 kHz in NFM, 2.7 kHz in USB', 'It differs for each satellite. The frequency shifts during a pass: up to 3.5 kHz on 145 MHz and 10 kHz on 435 MHz. Keep retuning in USB and CW.'),
    'Land mobile, 2 m band': How('NFM', FM, 'Set the squelch just above the noise. For digital voice, choose DMR or NXDN instead.', OWN,
        scan='Choose 146 to 156 MHz. For 162 to 174 MHz, choose Own range.'),
    'Pagers, other channels': How('NFM', FM, '', 'Choose Own frequency and fill in the channel. Leave Kind of messages on FLEX and POCSAG.'),
    'Ships and ports, voice': How('NFM', '16 kHz', 'Channels are 25 kHz apart. Set the squelch just above the noise.',
        scan='Choose 156 to 162 MHz.'),
    'Distress calls nearby, data (DSC)': How('NFM', '16 kHz', 'You hear the calls as short rasps. The DSC decoder of the live receiver is only for the slower calls on shortwave.'),
    'Ship positions (AIS)': How('NFM', '12.5 to 25 kHz', 'Choose AIS. ' + DATA, 'It hears both channels at the same time. Start with gain on Automatic, RTL AGC on, and a tuner bandwidth of 192 kHz.'),
    'Weather radio, North America': How('NFM', '16 kHz', 'Channels are 25 kHz apart.'),
    'Emergency service pagers': How('NFM', FM, 'Choose Page. ' + DATA, 'Choose 169.65 MHz, and leave Kind of messages on FLEX and POCSAG.'),
    'Wireless microphones and hearing aids': How('WFM', '100 to 200 kHz', 'Use NFM for hearing aids with a narrow signal.'),
    # ---- 174 to 470 MHz
    'Digital radio (DAB+)': How('DAB', '1.5 MHz', 'Tune to the middle of a block, such as 174.928 MHz for block 5A. The profile needs a sample rate of at least 2.048 MHz.'),
    'Military aircraft': How('AM', AIR, 'Channels are 25 kHz apart. Set the squelch just above the noise.',
        scan='Choose 225 to 380 MHz. For 380 to 400 MHz, choose Own range, and AM at Kind of sound.'),
    'Military satellites': How('NFM', '16 to 25 kHz', 'You need an aerial with a free view of the sky.'),
    'Remotes and tyre sensors, 315 MHz': How('Data (OOK or FSK)', '250 kHz', '', 'Choose Own frequency and fill in 315.'),
    'Alarm sensors, 345 MHz': How('Data (OOK)', '250 kHz', '', 'Choose Own frequency and fill in 345.'),
    'Weather balloons': How('NFM', '12.5 kHz, or 25 kHz for the types M10 and M20', '', 'It searches the whole band and finds the type by itself. Fill in a frequency of your own only when you know where a balloon is.'),
    'Emergency beacons (406 MHz)': How('Data (phase modulation)', '3 kHz for each channel', '', 'It scans the whole band, so there is nothing to choose. It works only with one dongle.'),
    'Land mobile, 70 cm band': How('NFM', FM, 'Set the squelch just above the noise. For digital voice, choose DMR or NXDN instead.', OWN,
        scan='Choose 440 to 470 MHz. For 406 to 430 MHz, choose Own range.'),
    'Amateur 70 cm': How('NFM', FM, 'For far contacts around 432.2 MHz, choose USB, 2.7 kHz wide. ' + DIGITAL, OWN,
        scan='Choose 430 to 440 MHz.'),
    'Sensors and remotes, 433 MHz': How('Data (OOK or FSK)', '250 kHz', 'Choose ISM on 433.92 MHz. ' + DATA, 'Choose 433.92 MHz. Start with gain on Automatic. If you miss a sensor, try another choice at Finding signals.'),
    'LoRa positions, 433 MHz': How('LoRa, SF12', '125 kHz', '', 'Choose APRS positions, 433.775 MHz. ' + LORA),
    'Amateur pagers (DAPNET)': How('NFM', FM, 'Choose Page. ' + DATA),
    'Walkie-talkies (PMR446)': How('NFM', FM, 'The channels are 12.5 kHz apart, from 446.00625 MHz. For digital ones, choose DMR.',
                                   'Choose one of the 16 channels. Digital walkie-talkies use DMR without a base station or dPMR: choose that as the kind of signal.',
        scan='Choose 446 to 446.2 MHz.'),
    'Radios on board ships': How('NFM', FM,
        scan='Choose 440 to 470 MHz.'),
    'Walkie-talkies, North America (FRS and GMRS)': How('NFM', '12.5 to 20 kHz',
        scan='Choose 440 to 470 MHz.'),
    # ---- 470 MHz to 1.8 GHz
    'Wireless microphones, TV band': How('WFM', '100 to 200 kHz', 'Digital microphones only give noise.'),
    '700 MHz mobile, masts': How('Data (4G)', '5 to 20 MHz for each network', '', MASTS),
    '800 MHz mobile, masts': How('Data (4G)', '5 to 20 MHz for each network', '', MASTS),
    'Cordless headphones': How('WFM', '150 kHz'),
    'Small devices, 863 to 870 MHz': How('Data (FSK, OOK or LoRa)', '25 to 250 kHz', 'Choose ISM on 868.3 MHz for sensors. ' + DATA),
    'Sensors, 868 MHz': How('Data (FSK)', '250 kHz to 1 MHz', 'Choose ISM on 868.3 MHz. ' + DATA,
                            'Choose 868.3 MHz. The tool then listens 1 MHz wide. If you miss a sensor, choose "Adapts, and other detector for 868 MHz sensors" at Finding signals.'),
    'LoRaWAN': How('LoRa, SF7 to SF12', '125 kHz', '', 'Choose 868.1 MHz, SF7 for sensors nearby or SF12 for those far away. ' + LORA),
    'Water and heat meters': How('Data (FSK)', '250 kHz', '', 'Only 868.95 MHz, so there is no frequency to choose. Start with gain on Automatic.'),
    'Meshtastic': How('LoRa, SF11 for LongFast, SF9 for MediumFast', '250 kHz', '', 'Choose LongFast first, because that is what Meshtastic starts with. ' + LORA),
    'Sensors and meters, North America': How('Data (OOK or FSK)', '250 kHz to 1 MHz', '', 'Choose Own frequency and fill in 915. The tool then listens 1 MHz wide.'),
    'Railway (GSM-R), masts': How('Data (GSM)', '200 kHz for each channel', '', 'Choose Railway (GSM-R). The tool goes through all channels by itself.'),
    '900 MHz mobile, masts': How('Data (GSM)', '200 kHz for each channel', '', 'Choose 2G. The tool goes through all channels by itself.'),
    'Aircraft positions (ADS-B)': How('Data (pulses)', '2 MHz', 'Choose ADSB on 1090 MHz. The profile needs a sample rate of 2.4 MHz.', 'Only 1090 MHz, so there is no frequency to choose. Turn on Gain that adapts.'),
    'Amateur 23 cm': How('NFM', FM, 'For far contacts around 1296.2 MHz, choose USB, 2.7 kHz wide.'),
    '1400 MHz mobile, masts': How('Data (4G)', '5 to 20 MHz for each network', '', MASTS),
}


def guide(name: str) -> dict[str, str] | None:
    """For the page. None when the app has no tool for this signal."""
    return GUIDE[name]._asdict() if name in GUIDE else None
