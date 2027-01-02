#!/usr/bin/env bash
# Installs, updates or removes SDR WebHeat: heat maps of the radio spectrum with an RTL-SDR dongle.
# Usage: sudo ./install.sh [options]      See --help.
set -euo pipefail

REPO=ReyvanZA/sdr-webheat
APP=/opt/sdr-scan
CONF=/etc/default/sdr-scan
UNIT=/etc/systemd/system/sdr-scan.service
SUDOERS=/etc/sudoers.d/sdr-scan
DATA=/var/lib/sdr-scan
PPA=https://luarvique.github.io/ppa
AIS_SCRIPT=https://raw.githubusercontent.com/jvde-github/AIS-catcher/main/scripts/aiscatcher-install
TMP=''
SRC=''
EXTRA=/var/lib/sdr-webheat-building-tools   # packages that go away again after building
VERSIONS=/var/lib/sdr-webheat-versions     # what each tool was built from. It stays as long as the tools do
SELF=${BASH_SOURCE[0]:-}                   # empty with: curl ... | sudo bash
STOPPED=''
PATH=/usr/local/sbin:/usr/local/bin:$PATH  # where the built tools are. "pct exec" can leave these out

# the tools of the page: name on the command line = its program
declare -A PROGRAM=([rtl433]=rtl_433 [dump1090]=dump1090-fa [ais-catcher]=AIS-catcher [multimon-ng]=multimon-ng
    [radiosonde]=radiosonde-auto-rx [wmbusmeters]=wmbusmeters [acarsdec]=acarsdec
    [redsea]=redsea [dumpvdl2]=dumpvdl2 [direwolf]=direwolf [rxx-lora]=rtl_lora [dec406]=dec406_scan [dsd-fme]=dsd-fme
    [dumphfdl]=dumphfdl [satdump]=satdump [masts]=CellSearch [voracious]=voracious
    [gr-satellites]=gr_satellites [waving-z]=wave-in [dump978]=dump978-fa [dump1030]=dump1030
    [stdcdec]=stdc_parser [gnss-sdr]=gnss-sdr [channels]=rtl_airband)
declare -A PACKAGE=([rtl433]=rtl-433 [dump1090]=dump1090-fa-minimal [multimon-ng]=multimon-ng [acarsdec]=acarsdec
    [redsea]=redsea [dumpvdl2]=dumpvdl2 [dumphfdl]=dumphfdl [direwolf]=direwolf [satdump]=satdump
    [gr-satellites]=gr-satellites [gnss-sdr]=gnss-sdr)
# exact versions, so that everybody builds the same: owner/name and the commit
WMBUSMETERS=wmbusmeters/wmbusmeters/archive/80ea82184569412d53060037ed8e9bd3af1b6b05   # 3.1.1
RTL_WMBUS=xaelsouth/rtl-wmbus/archive/05eeda0447f2a9b0a31da4194179a244c4b3ba75         # 1.3.1
RADIOSONDE=projecthorus/radiosonde_auto_rx/archive/b5f4434a2ba09c2892f9cdf209c46f010c5f5c09   # 1.9.1
RXX_LORA=xdab/rxx_lora/archive/e0d8a1b4765ce1dadcf906216f8e61f192213d63
DEC406=moricef/dec406/archive/c4e91f8bac49c0c16f060ba8f556dcd1f98a8431
DSD_FME=lwvmobile/dsd-fme/archive/7dd2a43b4c4c426f6d01c16bf6d08e3716ac20b6
MBELIB=lwvmobile/mbelib/archive/30dc79074ca022366a27d705b8023011d9600339   # its branch ambe_tones, which DSD-FME asks for
WAVING_Z=baol/waving-z/archive/99f3e6ba3d6f338ce79f81171fccb44e12cc7c48
VORACIOUS=0.7.0   # from crates.io, which never changes a version
RUST=1.100.1      # builds it. The checksums are in build_voracious
LTE_SCANNER=JiaoXianjun/LTE-Cell-Scanner/archive/e7f71cbd4fa9f5ee5b97a58b2fb236ac13e4b8b1
DUMP978=flightaware/dump978/archive/f40aa9a0d2d0a0067c0c628b44ba316f7049b8ce           # 11.1
DUMP1030=davidkirberich/dump1030/archive/88fe98b972f79093ce8cfa1dbd73530b4a2027b1
STDCDEC=cropinghigh/stdcdec/archive/4b4ef4a1a6f11d45d44eef82f754598d21f9a525
INMARSATC=cropinghigh/inmarsatc/archive/cda1242e79981d71cd8608e971c8dbc691942b10   # its library
RTLSDR_AIRBAND=rtl-airband/RTLSDR-Airband/archive/4a10fc3090ac4dd75fd8d6b39835638120ded2a7   # 7.0.2
# What each tool is built from. Raise a version above, and the next run of this script replaces the tool.
# The page reads the lines above too, to see if an update is ready: keep each on a line of its own (see sdr-scan/updates.py)
declare -A BUILT_FROM=([wmbusmeters]="$WMBUSMETERS $RTL_WMBUS" [radiosonde]=$RADIOSONDE [rxx-lora]=$RXX_LORA [dec406]=$DEC406 [dsd-fme]="$DSD_FME $MBELIB" [masts]=$LTE_SCANNER [voracious]=$VORACIOUS [waving-z]=$WAVING_Z [dump978]=$DUMP978 [dump1030]=$DUMP1030 [stdcdec]="$STDCDEC $INMARSATC" [channels]=$RTLSDR_AIRBAND)
# Until January 2027 nothing was written down. These are the only versions that were ever used before that. Never change them
declare -A FIRST=(
    [wmbusmeters]='wmbusmeters/wmbusmeters/archive/80ea82184569412d53060037ed8e9bd3af1b6b05 xaelsouth/rtl-wmbus/archive/05eeda0447f2a9b0a31da4194179a244c4b3ba75'
    [radiosonde]=projecthorus/radiosonde_auto_rx/archive/b5f4434a2ba09c2892f9cdf209c46f010c5f5c09
    [rxx-lora]=xdab/rxx_lora/archive/e0d8a1b4765ce1dadcf906216f8e61f192213d63
    [dec406]=moricef/dec406/archive/c4e91f8bac49c0c16f060ba8f556dcd1f98a8431
    [dsd-fme]='lwvmobile/dsd-fme/archive/7dd2a43b4c4c426f6d01c16bf6d08e3716ac20b6 lwvmobile/mbelib/archive/30dc79074ca022366a27d705b8023011d9600339'
    [masts]=JiaoXianjun/LTE-Cell-Scanner/archive/e7f71cbd4fa9f5ee5b97a58b2fb236ac13e4b8b1
    [voracious]=0.7.0
)
PATENTS='Digital voice uses methods that can be under patent. The makers ask you to read this first: https://github.com/lwvmobile/mbelib#readme'
SONDE_DIR=/opt/radiosonde_auto_rx
declare -A QUESTION=(
    [rtl433]='Add rtl_433, for weather sensors and remotes?'
    [dump1090]='Add dump1090, for aircraft?'
    [ais-catcher]='Add AIS-catcher, for ships? It comes from its own website, not from your system.'
    [multimon-ng]='Add multimon-ng, for pagers?'
    [radiosonde]='Add radiosonde_auto_rx, for weather balloons? It is built on this computer. That takes a few minutes.'
    [wmbusmeters]='Add wmbusmeters, for water and heat meters? It is built on this computer. That takes 5 to 15 minutes.'
    [acarsdec]='Add acarsdec, for messages between aircraft and airlines?'
    [redsea]='Add redsea, for the names and text of FM radio stations?'
    [dumpvdl2]='Add dumpvdl2, for the newer kind of messages between aircraft and airlines?'
    [dumphfdl]='Add dumphfdl, for messages of aircraft far away, on shortwave? It needs an RTL-SDR Blog V3.'
    [direwolf]='Add Dire Wolf, for positions of radio amateurs?'
    [satdump]='Add SatDump, for satellites: weather pictures, Orbcomm satellite positions, and messages for ships and aircraft? It takes about 350 MB of disk space. Ubuntu 24.04 does not have it.'
    [gr-satellites]='Add gr-satellites, for the data of small amateur satellites? It needs up to 1 GB of disk space.'
    [gnss-sdr]='Add GNSS-SDR, for GPS and Galileo satellites? It works out where your aerial is, and sends that nowhere.'
    [rxx-lora]='Add rxx_lora, for LoRa packets? It is built on this computer. That takes a few minutes.'
    [dec406]='Add dec406, for emergency beacons? It is built on this computer. That takes a few minutes.'
    [dsd-fme]="Add DSD-FME, for digital voice signals? It is built on this computer. That takes a few minutes. $PATENTS"
    [voracious]='Add voracious, for the navigation beacons of aircraft? It is built on this computer. That takes a few minutes and 1 GB of disk space for that time.'
    [waving-z]='Add waving-z, for smart home devices (Z-Wave)? It is built on this computer. That takes a few minutes.'
    [dump978]='Add dump978, for small aircraft in North America? It is built on this computer. That takes a few minutes.'
    [dump1030]='Add dump1030, for the radar that asks aircraft who they are? It is built on this computer. That takes a few minutes.'
    [stdcdec]='Add stdcdec, for safety messages to ships by satellite? It is built on this computer, in about a minute. It needs an aerial for 1.5 GHz.'
    [channels]='Add RTLSDR-Airband, to listen to a few fixed channels at the same time and record them? It is built on this computer. That takes a few minutes.'
    [masts]='Add Mobile masts, for the masts of 4G, 2G and the railways? It needs about 1 GB, and a part is built on this computer.'
)
# the ones that are built come last
TOOLS=(rtl433 dump1090 ais-catcher multimon-ng acarsdec redsea dumpvdl2 dumphfdl direwolf satdump gr-satellites gnss-sdr radiosonde wmbusmeters rxx-lora dec406 waving-z dsd-fme masts voracious dump978 dump1030 stdcdec channels)

LOG=/var/log/sdr-webheat-install.log
HELP="https://github.com/$REPO/blob/main/docs/install.md"
STEP=''
EXPLAINED=''

say()  { STEP=$*; printf '\n==> %s\n' "$*"; }
warn() { printf 'Note: %s\n' "$*" >&2; }
die()  { printf 'Error: %s\n' "$*" >&2; EXPLAINED=1; exit 1; }
# the technical output goes to a file. The screen shows only what matters
quiet() { "$@" >>"$LOG" 2>&1; }
# waits when the system itself is busy with updates, as it often is just after a start
apt()  {
    local try
    for try in {1..20}; do
        if quiet apt-get -o DPkg::Lock::Timeout=600 "$@"; then return 0; fi
        # the list of packages has a lock of its own, without a waiting time
        if (( try == 20 )) || ! tail -n 5 "$LOG" | grep -q '/var/lib/apt/lists/lock'; then return 1; fi
        (( try > 1 )) || echo 'Your system is busy with its own updates. Waiting.'
        sleep 15
    done
}
failed() {
    printf '\nError: this step did not work: %s\n' "${STEP:-Starting}" >&2
    [[ ! -s $LOG ]] || { echo 'The last lines of the log:' >&2; tail -n 12 "$LOG" | cut -c1-200 | sed 's/^/    /' >&2; }
    printf '%s\n' '' 'Your maps and settings are safe. Check your internet connection and run the same command again.' \
        "The full log is in $LOG. Help: $HELP#when-something-goes-wrong" >&2
}

usage() {
    cat <<'EOF'
Usage: sudo ./install.sh [options]

  --with-openwebrx      install OpenWebRX+ too, for live listening
  --without-openwebrx   no live listening
  --with-rtl433         add rtl_433, for weather sensors and remotes
  --with-dump1090       add dump1090, for aircraft
  --with-ais-catcher    add AIS-catcher, for ships
  --with-multimon-ng    add multimon-ng, for pagers
  --with-radiosonde     add radiosonde_auto_rx, for weather balloons
  --with-wmbusmeters    add wmbusmeters, for water and heat meters
  --with-acarsdec       add acarsdec, for messages between aircraft and airlines
  --with-redsea         add redsea, for the names and text of FM stations
  --with-dumpvdl2       add dumpvdl2, for newer messages between aircraft and airlines
  --with-dumphfdl       add dumphfdl, for messages of aircraft far away, on shortwave
  --with-direwolf       add Dire Wolf, for positions of radio amateurs
  --with-satdump        add SatDump, for satellites: pictures and messages (not on Ubuntu 24.04)
  --with-gr-satellites  add gr-satellites, for the data of small amateur satellites (up to 1 GB)
  --with-gnss-sdr       add GNSS-SDR, for GPS and Galileo satellites
  --with-rxx-lora       add rxx_lora, for LoRa packets
  --with-waving-z       add waving-z, for smart home devices (Z-Wave)
  --with-dec406         add dec406, for emergency beacons
  --with-dsd-fme        add DSD-FME, for digital voice signals
  --with-voracious      add voracious, for the navigation beacons of aircraft
  --with-dump978        add dump978, for small aircraft in North America
  --with-dump1030       add dump1030, for the radar that asks aircraft who they are
  --with-stdcdec        add stdcdec, for safety messages to ships by satellite
  --with-channels       add RTLSDR-Airband, to listen to a few fixed channels at once and record them
  --with-masts          add LTE-Cell-Scanner and gr-gsm, for mobile masts (about 1 GB)
  --port N              port of the web page (default 80)
  --keep-days N         days to keep the raw logs (default 180)
  --live-url URL        address behind the "Open live receiver" button
                        (default ":8073", the OpenWebRX+ port on this computer)
  --yes                 ask nothing; use the options and the defaults
  --uninstall           remove the app; keeps your scans, settings and the tools
  --help                show this text

Run it again to update. It keeps your scans, and your earlier choices are the defaults.
It also builds a tool again when this version of SDR WebHeat uses another version of it.
To add one tool later, give only its option. The script then asks nothing.
EOF
}

is_number() { [[ $1 =~ ^[1-9][0-9]{0,5}$ ]]; }
is_port()   { is_number "$1" && (( $1 <= 65535 )); }
has_openwebrx() { [[ $(dpkg-query -W -f='${db:Status-Status}' openwebrx 2>/dev/null) == installed ]]; }
# one value from the settings file, or the default when it is not there
setting()   { local v; v=$(sed -n "s/^$1=//p" "$CONF" 2>/dev/null | tail -n 1); printf '%s' "${v:-$2}"; }
has_tool()  { command -v "${PROGRAM[$1]}" >/dev/null && { [[ $1 != wmbusmeters ]] || command -v rtl_wmbus >/dev/null; } &&
                { [[ $1 != masts ]] || command -v grgsm_scanner >/dev/null; } && { [[ $1 != dump1030 ]] || command -v dump1030-learn >/dev/null; }; }
built_from() { sed -n "s/^$1=//p" "$VERSIONS" 2>/dev/null | tail -n 1; }
remember()  {   # without a version: forget it
    { grep -v "^$1=" "$VERSIONS" 2>/dev/null || true; [[ -z ${2:-} ]] || echo "$1=$2"; } > "$TMP/versions"
    install -m 644 "$TMP/versions" "$VERSIONS.new" && mv "$VERSIONS.new" "$VERSIONS"
}
# Built by this script, and in its place. A program in another folder is not ours to replace. One that you put in this folder
# yourself before 2027 looks the same as ours
is_ours()   { [[ -n ${BUILT_FROM[$1]:-} && -x /usr/local/bin/${PROGRAM[$1]} ]] && has_tool "$1"; }
outdated()  { is_ours "$1" && [[ -n $(built_from "$1") && $(built_from "$1") != "${BUILT_FROM[$1]}" ]]; }
# questions go to the terminal, so they also work with: curl ... | sudo bash
# fewer than 7 or more than 730 days, as in the page. The value that is there already is no news
risky_days() { [[ $1 != "$2" ]] && (( $1 < 7 || $1 > 730 )); }
ask()       { local a; read -r -p "$1 [$2] " a </dev/tty || a=''; printf '%s' "${a:-$2}"; }

# yes or no, until the answer is clear
ask_yes()   {
    local a
    while true; do
        a=$(ask "$1 yes or no" "$2")
        case ${a,,} in y|yes) echo yes; return ;; n|no) echo no; return ;; esac
    done
}

finish() {
    trap - EXIT
    set +e
    [[ -z $TMP ]] || rm -rf "$TMP"
    if [[ $1 != 0 ]]; then
        # never leave the scans off, or a compiler behind
        [[ -z $STOPPED ]] || systemctl start sdr-scan 2>/dev/null
        if [[ $1 == 129 || $1 == 130 || $1 == 143 ]]; then
            printf '\nStopped. Your maps and settings are safe. Run the same command again to finish.\n' >&2
        elif [[ -z $EXPLAINED ]]; then failed; fi
        sonde_back
        compiler_off
    fi
    exit "$1"
}

# does another program answer on this port? The app itself does not count
port_taken() {
    if systemctl is-active --quiet sdr-scan 2>/dev/null && [[ $1 == "$(setting SDR_PORT 80)" ]]; then return 1; fi
    (: </dev/tcp/127.0.0.1/"$1") 2>/dev/null
}

uninstall() {
    say 'Removing SDR WebHeat'
    systemctl disable --now sdr-scan 2>/dev/null || true
    rm -rf "$APP"
    rm -f "$UNIT" "$SUDOERS"
    systemctl daemon-reload
    echo "Removed. Your scans are still in $DATA and your settings in $CONF."
    echo 'OpenWebRX+ and other tools stay installed.'
    echo "To delete the scans and settings too: sudo rm -rf $DATA $CONF && sudo userdel sdrscan"
}

check_system() {
    [[ -r /etc/os-release ]] || die 'This script needs Debian 13 or Ubuntu 24.04.'
    # shellcheck disable=SC1091
    . /etc/os-release
    case "${ID:-}:${VERSION_ID:-}" in
        debian:13|raspbian:13) SUITE=trixie ;;
        ubuntu:24.04)          SUITE=noble ;;
        *) die "This script supports Debian 13, Raspberry Pi OS 13 and Ubuntu 24.04. This is ${PRETTY_NAME:-another system}." ;;
    esac
    command -v systemctl >/dev/null || die 'This script needs systemd.'
}

install_openwebrx() {
    if has_openwebrx; then
        echo 'OpenWebRX+ or OpenWebRX is already installed. Leaving it as it is.'
        return
    fi
    say 'Installing OpenWebRX+ (this can take a few minutes)'
    add_source
    apt install -y openwebrx
}

# the software source of OpenWebRX+. It also has the programs for aircraft
add_source() {
    if grep -rqs "${PPA#https://}" /etc/apt/sources.list /etc/apt/sources.list.d; then return 0; fi   # twice would break apt
    local key=/etc/apt/trusted.gpg.d/openwebrx-plus.gpg
    apt install -y curl ca-certificates gpg || return 1
    curl -fsSL "$PPA/openwebrx-plus.gpg" -o "$TMP/key" || return 1
    gpg --batch --yes --dearmor -o "$key" "$TMP/key" && chmod 644 "$key" || return 1
    echo "deb [signed-by=$key] $PPA/$SUITE ./" > /etc/apt/sources.list.d/openwebrx-plus.list
    apt update
}

# a fixed version of a program from GitHub, in its own folder
fetch() {
    mkdir -p "$2"
    curl -fsSL "https://github.com/$1.tar.gz" -o "$TMP/part.tar.gz" && tar -xzf "$TMP/part.tar.gz" -C "$2" --strip-components=1
}

# with little memory, more than one job at a time can stop the computer
jobs_at_once() { if (( $(awk '/MemTotal/ {print int($2 / 1024)}' /proc/meminfo) < 3000 )); then echo 1; else nproc; fi; }

# Building needs a compiler. It goes away again afterwards, to keep the computer light.
# The list of what to remove is in a file, so that it also works after a stop halfway.
compiler_on() {   # and what one program needs besides
    local parts=(build-essential pkg-config librtlsdr-dev libusb-1.0-0-dev libxml2-dev "$@")
    touch "$EXTRA"
    # "Inst name (version" is new; "Inst name [old version]" was there already
    apt-get -s install --no-install-recommends "${parts[@]}" 2>>"$LOG" | awk '$1 == "Inst" && $3 !~ /^\[/ {print $2}' | sort -u - "$EXTRA" -o "$EXTRA"
    apt install -y --no-install-recommends "${parts[@]}"
}

compiler_off() {
    [[ -s $EXTRA ]] || { rm -f "$EXTRA"; return 0; }
    local new needed=()
    # what the built programs need to run stays, also when the system tidies up later
    local p built=()
    for p in wmbusmeters rtl_lora dec406_scan dsd-fme CellSearch voracious wave-in dump978-fa dump1030 stdc_decoder stdc_parser rtl_airband; do [[ ! -x /usr/local/bin/$p ]] || built+=("/usr/local/bin/$p"); done
    if (( ${#built[@]} )); then
        mapfile -t needed < <(ldd "${built[@]}" | awk '/=>/ {print $3}' | xargs -r readlink -f | xargs -r dpkg -S 2>/dev/null | cut -d: -f1 | sort -u)
    fi
    # and so do these, which can share parts with a compiler
    ! command -v grgsm_scanner >/dev/null || needed+=(gr-gsm)
    ! command -v gr_satellites >/dev/null || needed+=(gr-satellites gnuradio)
    if (( ${#needed[@]} )); then
        quiet apt-mark manual "${needed[@]}" || true
        mapfile -t needed < <(apt-cache depends --recurse --installed --no-recommends --no-suggests --no-breaks --no-conflicts \
            --no-replaces --no-enhances "${needed[@]}" | sed -n 's/^\([a-z0-9][^: ]*\).*/\1/p' | sort -u)
    fi
    new=$(comm -23 "$EXTRA" <(printf '%s\n' "${needed[@]}" | sort -u))
    say 'Removing the building tools again'
    # shellcheck disable=SC2086
    if [[ -z $new ]] || apt purge -y $new; then rm -f "$EXTRA"; else warn 'the building tools could not be removed. Run this script again later.'; fi
    apt clean || true
}

# Puts programs in their place, all or none. The old ones stay until the new ones are complete, also when the disk is full
put() {
    local f
    for f in "$@"; do install -m 755 "$f" "/usr/local/bin/${f##*/}.new" || { rm -f "/usr/local/bin/${f##*/}.new"; return 1; }; done
    for f in "$@"; do mv -f "/usr/local/bin/${f##*/}.new" "/usr/local/bin/${f##*/}" || return 1; done
}

build_wmbusmeters() {
    compiler_on || return 1
    fetch "$RTL_WMBUS" "$TMP/rtl_wmbus" && quiet make -C "$TMP/rtl_wmbus" release || return 1
    fetch "$WMBUSMETERS" "$TMP/wmbusmeters" || return 1
    ( cd "$TMP/wmbusmeters" && quiet ./configure && quiet make -j"$(jobs_at_once)" build/wmbusmeters ) || return 1
    put "$TMP/rtl_wmbus/build/rtl_wmbus" "$TMP/wmbusmeters/build/wmbusmeters"
}

# the tracker that was there before, when a newer one did not get finished
sonde_back() { [[ ! -d $SONDE_DIR.old ]] || { rm -rf "$SONDE_DIR"; mv "$SONDE_DIR.old" "$SONDE_DIR"; }; }

build_radiosonde() {
    sonde_back        # after a power cut halfway
    compiler_on || return 1
    fetch "$RADIOSONDE" "$TMP/sonde" && ( cd "$TMP/sonde/auto_rx" && quiet bash build.sh ) || return 1
    [[ ! -d $SONDE_DIR ]] || mv "$SONDE_DIR" "$SONDE_DIR.old" || return 1
    place_radiosonde || { sonde_back; return 1; }
    # first another name: a stop halfway through deleting must not bring half a tracker back
    mv "$SONDE_DIR.old" "$SONDE_DIR.gone" 2>/dev/null || true
    rm -rf "$SONDE_DIR.gone"
}

place_radiosonde() {
    mkdir -p "$SONDE_DIR"
    cp -r "$TMP/sonde/auto_rx" "$TMP/sonde/LICENSE" "$SONDE_DIR/" || return 1
    rm -rf "$SONDE_DIR/auto_rx/test"
    # it uses the numpy of the system, and nothing for sending notifications
    python3 -m venv --system-site-packages "$SONDE_DIR/venv" || return 1
    quiet "$SONDE_DIR/venv/bin/pip" install -q --no-cache-dir --no-deps -r "$SRC/setup/radiosonde-requirements.txt" || return 1
    quiet "$SONDE_DIR/venv/bin/pip" uninstall -q -y pip || true
    printf '#!/bin/sh\ncd %s/auto_rx && exec %s/venv/bin/python auto_rx.py "$@"\n' "$SONDE_DIR" "$SONDE_DIR" > "$TMP/radiosonde-auto-rx"
    put "$TMP/radiosonde-auto-rx"
}

# The programs below normally use every instruction of this processor. A container can move to another computer, so these do not.
build_rxx-lora() {
    compiler_on libfftw3-dev || return 1
    fetch "$RXX_LORA" "$TMP/lora" && quiet make -C "$TMP/lora" rtl RTL=1 CFLAGS='-O3 -I./include' || return 1
    put "$TMP/lora/bin/rtl_lora"
}

build_dec406() {
    compiler_on || return 1
    fetch "$DEC406" "$TMP/dec406" && quiet make -C "$TMP/dec406" build/dec406_scan ARCH_FLAGS= HAVE_AIRSPY=0 HAVE_PLUTO=0 HAVE_HACKRF=0 || return 1
    put "$TMP/dec406/build/dec406_scan"
}

build_waving-z() {
    compiler_on libboost-program-options-dev || return 1
    # only the part that listens. The other part makes messages to send, and the page has no use for that
    fetch "$WAVING_Z" "$TMP/waving" && quiet g++ -O3 -DNDEBUG -std=c++11 -o "$TMP/waving/wave-in" "$TMP/waving/wave-in.cpp" "$TMP/waving/wavingz.cpp" \
        -l:libboost_program_options.a || return 1
    put "$TMP/waving/wave-in"
}

build_channels() {
    compiler_on cmake libmp3lame-dev libshout3-dev libconfig++-dev libfftw3-dev || return 1
    # it reads its version from the name of its folder
    local src="$TMP/RTLSDR-Airband-7.0.2"
    fetch "$RTLSDR_AIRBAND" "$src" && quiet cmake -S "$src" -B "$TMP/airband" -DCMAKE_BUILD_TYPE=Release -DNFM=ON -DPLATFORM=generic -DSOAPYSDR=OFF -DMIRISDR=OFF -DPULSEAUDIO=OFF || return 1
    quiet make -C "$TMP/airband" -j"$(jobs_at_once)" rtl_airband || return 1
    put "$TMP/airband/src/rtl_airband"
}

build_dsd-fme() {
    warn "$PATENTS"
    compiler_on cmake libsndfile1-dev libncurses-dev libpulse-dev || return 1
    # the voice library goes inside the program, so that nothing else stays behind
    fetch "$MBELIB" "$TMP/mbelib" && quiet cmake -S "$TMP/mbelib" -B "$TMP/mbelib/b" -DCMAKE_INSTALL_PREFIX="$TMP/mbe" -DCMAKE_POSITION_INDEPENDENT_CODE=ON || return 1
    quiet make -C "$TMP/mbelib/b" install || return 1
    find "$TMP/mbe" -name 'libmbe.so*' -delete
    fetch "$DSD_FME" "$TMP/dsd" && quiet cmake -S "$TMP/dsd" -B "$TMP/dsd/b" -DCMAKE_PREFIX_PATH="$TMP/mbe" -DCOLORSLOGS=OFF || return 1
    quiet make -C "$TMP/dsd/b" -j"$(jobs_at_once)" || return 1
    put "$TMP/dsd/b/dsd-fme"
}

build_dump978() {
    compiler_on libsoapysdr-dev libboost-program-options-dev libboost-regex-dev libboost-filesystem-dev || return 1
    fetch "$DUMP978" "$TMP/dump978" && quiet make -C "$TMP/dump978" -j"$(jobs_at_once)" dump978-fa VERSION=11.1 || return 1
    put "$TMP/dump978/dump978-fa"
}

build_dump1030() {
    compiler_on || return 1
    fetch "$DUMP1030" "$TMP/dump1030" && quiet make -C "$TMP/dump1030" || return 1
    # the part that learns how the dongle bends the signal. It uses the numpy of the system
    sed '1s/.*/#!\/usr\/bin\/python3/' "$TMP/dump1030/tools/p6sim.py" > "$TMP/dump1030-learn" || return 1
    put "$TMP/dump1030/dump1030" "$TMP/dump1030-learn"
}

build_voracious() {
    local arch sums part
    arch=$(dpkg --print-architecture)      # of the system. The processor itself can be 64-bit under a 32-bit system
    case $arch in
        amd64) arch=x86_64
            sums=(e8e8f0a79da23a7526aea34f2da59e96ea8f51e4ef5e5a3831f71f41e63a495e f0a81f7ea2e3238e85fadb3b9f5bc03111ed368697a04dd350567f6ed836d638 27c6ff8ce7d6a968dc98c74e0c214a92a1e7b61d7c2b027189040bc649a4bdc1) ;;
        arm64) arch=aarch64
            sums=(1c195c642704e29d908f784e4df6b3fd90bc792f8ac8a1b222b1dfa36c8f9e40 c1996df187de68a3b637a211424ad17988c78eed483199067333081f38989ee9 0d3133492cb063e54073458f05dc59d7ec05a944f6942f47854b6aef74b6ec26) ;;
        *) warn "voracious cannot be built on this kind of system ($arch)."; return 1 ;;
    esac
    compiler_on libasound2-dev xz-utils || return 1
    # the Rust compiler of Debian and Ubuntu is too old for it. This one stays in the temporary folder, and goes away with it
    mkdir -p "$TMP/rust"
    for part in rustc cargo rust-std; do
        curl -fsSL "https://static.rust-lang.org/dist/$part-$RUST-$arch-unknown-linux-gnu.tar.xz" -o "$TMP/part.tar.xz" || return 1
        quiet sha256sum -c - <<<"${sums[0]}  $TMP/part.tar.xz" || return 1
        tar -xJf "$TMP/part.tar.xz" -C "$TMP/rust" --strip-components=2 || return 1
        sums=("${sums[@]:1}")
    done
    PATH="$TMP/rust/bin:$PATH" CARGO_HOME="$TMP/cargo" quiet cargo install --locked --version "=$VORACIOUS" --jobs "$(jobs_at_once)" \
        --root "$TMP/voracious" --target-dir "$TMP/voracious-build" voracious || return 1
    put "$TMP/voracious/bin/voracious"
}

# GNU Radio is large, and below 2 GB the app deletes the oldest raw logs
room_for() {
    (( $(df -Pk /usr | awk 'NR == 2 {print int($4 / 1048576)}') < 4 )) || return 0
    warn "$1 needs 1 GB, and less than 4 GB of disk space is free. Below 2 GB, the app deletes the oldest raw logs. So it was not installed. Make more room first."
    return 1
}

build_stdcdec() {
    compiler_on || return 1
    fetch "$STDCDEC" "$TMP/stdcdec" && fetch "$INMARSATC" "$TMP/inmarsatc" || return 1
    # they listen on every network connection of the computer. Here only this computer may reach them
    sed -i 's/INADDR_ANY/htonl(INADDR_LOOPBACK)/' "$TMP/stdcdec/stdc_decoder.cpp" "$TMP/stdcdec/stdc_parser.cpp" || return 1
    local part
    for part in decoder parser; do       # the library goes inside the program. Its stdc_demod is not used: see sdr-scan/inmarsat.py
        grep -q INADDR_LOOPBACK "$TMP/stdcdec/stdc_$part.cpp" || return 1
        quiet g++ -O2 -std=c++11 -DINMARSATC_LIBRARY -I"$TMP/inmarsatc" -I"$TMP/stdcdec" -o "$TMP/stdc_$part" \
            "$TMP/stdcdec/stdc_$part.cpp" "$TMP/inmarsatc/inmarsatc_$part.cpp" || return 1
    done
    put "$TMP/stdc_decoder" "$TMP/stdc_parser"
}

build_masts() {
    room_for 'Mobile masts' || return 1
    # only its building blocks are used: see sdr-scan/masts.py
    apt install -y --no-install-recommends gr-gsm || return 1
    compiler_on cmake libitpp-dev libboost-thread-dev libboost-system-dev libncurses-dev libfftw3-dev libblas-dev liblapack-dev || return 1
    fetch "$LTE_SCANNER" "$TMP/lte" && quiet cmake -S "$TMP/lte" -B "$TMP/lte/b" -DUSE_OPENCL=0 || return 1
    quiet make -C "$TMP/lte/b" -j"$(jobs_at_once)" CellSearch || return 1
    quiet strip "$TMP/lte/b/src/CellSearch"
    put "$TMP/lte/b/src/CellSearch"
}

# a tool that cannot be installed must not stop the heat maps from working
install_tool() {
    local t=$1 old=''
    if outdated "$t"; then
        old=1
        say "Updating ${PROGRAM[$t]} to the version that fits this SDR WebHeat (this can take a few minutes)"
    elif has_tool "$t"; then
        echo "${PROGRAM[$t]} is already installed. Leaving it as it is."
        return
    else
        say "Installing ${PROGRAM[$t]}"
    fi
    if [[ $t == ais-catcher ]]; then
        apt install -y curl ca-certificates
        # no service of its own: that would keep the dongle for itself
        if ! curl -fsSL "$AIS_SCRIPT" -o "$TMP/ais" || ! quiet bash "$TMP/ais" --package --no-systemd --no-user </dev/null; then
            warn 'AIS-catcher could not be installed. The rest works without it. See the log.'
        fi
        return
    fi
    if [[ $(type -t "build_$t") == function ]]; then
        # what it needs to run. The rest is only for building
        apt install -y curl ca-certificates || true
        [[ $t != radiosonde ]] || apt install -y --no-install-recommends python3-venv usbutils sox || true
        if "build_$t"; then remember "$t" "${BUILT_FROM[$t]}"
        elif [[ -n $old ]]; then warn "${PROGRAM[$t]} could not be updated. The one that you have stays and still works. See $LOG."
        else warn "${PROGRAM[$t]} could not be built. The rest works without it. See $LOG."; fi
        return
    fi
    if [[ $t == dump1090 || $t == acarsdec || $t == redsea || $t == dumpvdl2 || $t == dumphfdl ]]; then
        apt-cache show "${PACKAGE[$t]}" >/dev/null 2>&1 || add_source || true   # with OpenWebRX+, the source is already there
    fi
    # what these only recommend is for their own windows, which the page does not use
    local less=() more=(); [[ $t != satdump && $t != gnss-sdr ]] || less=(--no-install-recommends)
    if [[ $t == gr-satellites ]]; then
        room_for gr-satellites || return 0
        less=(--no-install-recommends) more=(gnuradio)      # its package forgets to ask for the Python part of GNU Radio
    fi
    apt install -y "${less[@]}" "${PACKAGE[$t]}" "${more[@]}" || warn "${PROGRAM[$t]} could not be installed. Your system may not have it. The rest works without it."
    # no service of its own: that would keep the dongle for itself, or the sound card
    [[ $t != direwolf ]] || quiet systemctl disable --now direwolf || true
}

check_dongle() {
    local v found=0 out
    for v in /sys/bus/usb/devices/*/idVendor; do
        [[ -r $v && $(<"$v") == 0bda && $(<"${v%idVendor}idProduct") == 283[28] ]] && found=1
    done
    if (( ! found )); then
        warn 'no RTL-SDR dongle found. Plug it in; the page works without it, but scans will not.'
        return
    fi
    out=$(runuser -u sdrscan -- timeout 15 rtl_test -t 2>&1 || true)
    case $out in
        *'Found Rafael'*|*'Found Fitipower'*|*'Found Elonics'*|*'Found FCI'*) echo 'The dongle works.' ;;
        *usb_claim_interface*) warn 'the dongle is in use by another program or a TV driver. Close that program, or restart the computer once.' ;;
        *) warn 'the dongle is plugged in, but the app cannot open it. Unplug it and plug it in again. In a container, check that the USB device is passed through.' ;;
    esac
}

main() {
    local owrx='' port='' keep='' live='' yes=0 remove=0 src arg t only=0
    local -A want=()
    SUITE=''
    while (( $# )); do
        arg=$1; shift
        case $arg in
            --with-openwebrx)    owrx=yes only=1 ;;
            --with-rtl433|--with-dump1090|--with-ais-catcher|--with-multimon-ng|--with-radiosonde|--with-wmbusmeters|--with-acarsdec|\
            --with-redsea|--with-dumpvdl2|--with-dumphfdl|--with-direwolf|--with-satdump|--with-gr-satellites|--with-gnss-sdr|--with-rxx-lora|--with-dec406|--with-dsd-fme|--with-masts|--with-voracious|--with-waving-z|--with-dump978|--with-dump1030|--with-stdcdec|--with-channels) want[${arg#--with-}]=yes only=1 ;;
            --without-openwebrx) owrx=no ;;
            --port|--keep-days|--live-url)
                (( $# )) || die "$arg needs a value."
                case $arg in
                    --port) port=$1 ;;
                    --keep-days) keep=$1 ;;
                    --live-url) live=$1 ;;
                esac
                shift ;;
            --yes|-y)    yes=1 ;;
            --uninstall) remove=1 ;;
            --help|-h)   usage; return ;;
            *) die "Unknown option: $arg. See --help." ;;
        esac
    done
    [[ -z $port ]] || is_port "$port" || die 'The port must be a number from 1 to 65535.'
    [[ -z $keep ]] || is_number "$keep" || die 'The number of days must be 1 or more.'
    [[ -z $live || $live =~ ^(https?://|/|:[0-9])[^[:space:]\"\'\\]*$ ]] || die 'The live URL must start with http://, https://, / or a port such as :8073.'
    (( EUID == 0 )) || die 'This needs administrator rights. Run the same command with "sudo" in front of "bash" or "./install.sh".'
    if (( remove )); then uninstall; return; fi
    check_system

    : > "$LOG"
    trap 'finish $?' EXIT
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM

    # adding something to an existing installation: keep the rest as it is
    if (( only )) && [[ -f $CONF && -f $APP/app.py ]]; then yes=1; fi

    # earlier choices, then a guess from what is installed
    local d_owrx=no d_port d_keep since
    has_openwebrx && d_owrx=yes
    grep -q '^SDR_LIVE=$' "$CONF" 2>/dev/null && d_owrx=no
    d_port=$(setting SDR_PORT 80)
    d_keep=$(setting SDR_KEEP_DAYS 180)
    # a number given here counts more than an earlier choice in the page
    since=$(setting SDR_KEEP_SINCE '')
    [[ -z $keep ]] || since=$(date +%s)
    if (( ! yes )) && { : </dev/tty; } 2>/dev/null; then
        echo 'Not sure about a question? Press Enter. You can change everything later.'
        if [[ -f $APP/app.py ]]; then t='Add more tools?'; else t='Add extra tools now, such as a live receiver, aircraft or weather balloons? You can also do this later.'; fi
        if (( only )) || [[ $(ask_yes "$t" no) == yes ]]; then
            [[ -n $owrx ]] || owrx=$(ask_yes 'Use OpenWebRX+ for live listening?' "$d_owrx")
            for t in "${TOOLS[@]}"; do
                [[ -n ${want[$t]:-} ]] || has_tool "$t" || want[$t]=$(ask_yes "${QUESTION[$t]}" no)
            done
        fi
        for t in "$d_port" 8080 {8081..8099}; do
            if ! port_taken "$t"; then d_port=$t; break; fi
        done
        while ! is_port "$port" || port_taken "$port"; do
            [[ -z $port ]] || echo "Port $port is not free. Choose another number."
            port=$(ask 'Port of the web page?' "$d_port")
        done
        while ! is_number "$keep"; do keep=$(ask 'How many days to keep the raw logs? (a full day is about 60 MB)' "$d_keep"); done
        if risky_days "$keep" "$d_keep" && [[ $(ask_yes "Logs older than $keep days are deleted for good, or can fill the disk. 180 is recommended. Are you sure?" no) == no ]]; then
            keep=$d_keep since=$(setting SDR_KEEP_SINCE '')
        fi
    elif (( ! yes )) && [[ -n $keep ]] && risky_days "$keep" "$d_keep"; then
        die "$keep days is a risk: older logs are deleted for good, or can fill the disk. 180 is recommended. Add --yes if you are sure."
    fi
    owrx=${owrx:-$d_owrx} port=${port:-$d_port} keep=${keep:-$d_keep}
    ! port_taken "$port" || die "Another program uses port $port. Nothing was changed. Run this again with another port, for example: --port 8080"
    [[ $owrx != yes ]] || live=${live:-$(setting SDR_LIVE :8073)}   # without it here, only an address that you give

    TMP=$(mktemp -d -p /var/tmp)      # on the disk. /tmp can be in memory, and building needs up to 1 GB
    export DEBIAN_FRONTEND=noninteractive

    say 'Installing the needed packages (this can take a few minutes)'
    apt update
    apt install -y rtl-sdr python3 python3-numpy python3-pil gzip
    # use the files next to this script, or download them
    src=$(dirname "$(readlink -f "${SELF:-/nowhere/x}")")
    if [[ -z $SELF || ! -f $src/setup/sdr-scan.service ]]; then
        say 'Downloading SDR WebHeat'
        apt install -y curl ca-certificates
        curl -fsSL "https://github.com/$REPO/archive/refs/heads/main.tar.gz" -o "$TMP/src.tar.gz"
        mkdir "$TMP/src"
        tar -xzf "$TMP/src.tar.gz" -C "$TMP/src" --strip-components=1
        src=$TMP/src
    fi
    SRC=$src

    [[ $owrx == no ]] || install_openwebrx
    for t in "${!FIRST[@]}"; do      # built before this script wrote it down
        if is_ours "$t" && [[ -z $(built_from "$t") ]]; then remember "$t" "${FIRST[$t]}"; fi
    done
    for t in "${!BUILT_FROM[@]}"; do # removed by hand. The page must not say that an update is ready for it
        if [[ -n $(built_from "$t") ]] && ! is_ours "$t"; then remember "$t"; fi
    done
    for t in "${TOOLS[@]}"; do
        if [[ ${want[$t]:-no} != no ]] || outdated "$t"; then install_tool "$t"; fi
    done
    compiler_off

    say 'Installing SDR WebHeat'
    id sdrscan >/dev/null 2>&1 || useradd --system --home-dir "$DATA" --shell /usr/sbin/nologin sdrscan
    getent group plugdev >/dev/null && usermod -aG plugdev sdrscan
    if [[ $owrx == yes ]]; then
        apt install -y sudo
        visudo -cqf "$src/setup/sdr-scan.sudoers" || die 'The sudo rule is not valid. Nothing was changed.'
    fi
    if systemctl is-active --quiet sdr-scan 2>/dev/null; then STOPPED=1; fi
    systemctl stop sdr-scan 2>/dev/null || true
    install -d "$APP"
    install -m 644 "$src"/sdr-scan/{*.py,index.html} "$APP/"
    install -m 644 "$src/setup/sdr-scan.service" "$UNIT"
    {
        echo '# Written by install.sh. After a change: sudo systemctl restart sdr-scan'
        echo "SDR_PORT=$port"
        echo "SDR_KEEP_DAYS=$keep"
        [[ -z $since ]] || echo "SDR_KEEP_SINCE=$since"
        echo "SDR_LIVE=$live"
        if [[ $owrx == yes ]]; then
            echo 'SDR_RELEASE=sudo -n /usr/bin/systemctl restart openwebrx'
        else
            echo 'SDR_RELEASE='
        fi
        # settings that you added yourself
        grep -vE '^(#|$|SDR_(PORT|KEEP_DAYS|KEEP_SINCE|LIVE|RELEASE)=)' "$CONF" 2>/dev/null || true
    } > "$TMP/conf"
    install -m 644 "$TMP/conf" "$CONF"
    if [[ $owrx == yes ]]; then
        # lets the app restart OpenWebRX+ after a scan, and nothing else
        install -m 440 "$src/setup/sdr-scan.sudoers" "$SUDOERS"
    else
        rm -f "$SUDOERS"
    fi

    t=$(df -Pk "$(dirname "$DATA")" | awk 'NR == 2 {print int($4 / 1048576)}')
    (( t >= 5 )) || warn "only $t GB of disk space is free. Below 2 GB, the app deletes the oldest raw logs, and keeps the pictures."

    say 'Checking the dongle'
    check_dongle

    say 'Starting'
    systemctl daemon-reload
    quiet systemctl enable sdr-scan
    systemctl restart sdr-scan
    local ok=0
    for _ in 1 2 3 4 5 6 7 8 9 10; do
        sleep 1
        if python3 -c 'import sys,urllib.request as u; sys.exit(b"\"maps\"" not in u.urlopen("http://127.0.0.1:%s/state" % sys.argv[1], timeout=3).read())' "$port" 2>/dev/null \
            && systemctl is-active --quiet sdr-scan; then ok=1; break; fi
    done
    (( ok )) || die "The page did not start. Is port $port already in use? See: journalctl -u sdr-scan -n 30"

    local ip
    ip=$(hostname -I 2>/dev/null | awk '{print $1}')
    say 'Done'
    t=http://${ip:-localhost}
    [[ $port == 80 ]] || t+=:$port
    echo
    echo "    Open this in your browser:  $t/"
    echo
    if [[ $owrx == yes ]]; then
        if [[ $live == :* ]]; then echo "Live receiver:  http://${ip:-localhost}$live/"; else echo "Live receiver:  $live"; fi
        echo 'To change the receiver settings, first make an admin: sudo openwebrx admin adduser admin'
    fi
    for t in "${TOOLS[@]}"; do
        if has_tool "$t"; then echo "Tool:           ${PROGRAM[$t]} is ready, on the Tools page"; fi
    done
    echo
    echo 'What now?'
    echo '  1. Open the page. Choose "Scans" and then "Scan now" for a first map. It appears after a minute or so.'
    echo '  2. Choose "Scans" and then "Daily scan" to scan every day. It is off until you turn it on.'
    echo "  3. To add a tool later, open Tools and then the tool. Help: $HELP"
    echo 'The page has no login. Keep it on your own network, or put a login in front of it.'
}

main "$@"
