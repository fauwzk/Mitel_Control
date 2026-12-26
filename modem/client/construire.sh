#!/bin/bash
# Construit les paquets dans paquets/. Il faut Go 1.27 (GO=chemin), curl, tar et python.
# High Sierra, facultatif : GO120=chemin de Go 1.20 et DMODEMD_1013=dossier contenant dmodemd et SHA256SUMS,
#   pris dans le résultat de .github/workflows/dmodemd-high-sierra.yml.
# DMODEM=dossier réutilise des fichiers D-Modem déjà téléchargés ; leur empreinte est vérifiée.
set -euo pipefail
cd "$(dirname "$0")"; GO=${GO:-go}; D=${DMODEM:-$(mktemp -d)}; P=paquets; T=$(mktemp -d)
N=$(sed -n 's/^const version = "\(.*\)"/\1/p' config.go)
B=https://github.com/D-Modem/D-Modem/releases/download/nightly
[ -f "$D/SHA256SUMS" ] || curl -sfL $B/SHA256SUMS -o "$D/SHA256SUMS"
for f in dmodemd-win7-x64.exe dmodem-linux-x86_64.tar.gz dmodemd-macos-universal.tar.gz; do
  [ -f "$D/$f" ] || curl -sfL $B/$f -o "$D/$f"
  [ "$(sha256sum < "$D/$f" | cut -d' ' -f1)" = "$(awk -v f=$f '$2==f{print $1}' "$D/SHA256SUMS")" ] || { echo "Empreinte fausse : $f"; exit 1; }
done
export CGO_ENABLED=0
faire(){ GOOS=$1 GOARCH=$2 "$GO" build -trimpath -ldflags "-s -w $4" -o "$3" .; }
W=$T/fets-modem-windows L=$T/fets-modem-linux M=$T/fets-modem-macos; mkdir $W $L $M
faire windows amd64 $W/fets-modem.exe "-H windowsgui" & faire linux amd64 $L/fets-modem "" &
faire darwin arm64 $M/fets-modem-arm64 "" & faire darwin amd64 $M/fets-modem-x86_64 "" &
for j in $(jobs -p); do wait $j; done
cp "$D/dmodemd-win7-x64.exe" $W/dmodemd.exe
tar xz -C $L --strip-components=1 dmodem-linux-x86_64/dmodemd < "$D/dmodem-linux-x86_64.tar.gz"
tar xz -C $M --strip-components=1 dmodemd-macos-universal/dmodemd < "$D/dmodemd-macos-universal.tar.gz"
# Application sans fenêtre de Terminal ni icône dans le Dock : seulement la barre des menus
application(){ # dossier version-minimale
  local A="$1/Modem Fets.app/Contents"; mkdir -p "$A/MacOS"; mv "$1"/fets-modem-* "$1/dmodemd" "$A/MacOS/"
  printf '#!/bin/sh\ncd "$(dirname "$0")" && exec "./fets-modem-$(uname -m)"\n' > "$A/MacOS/lancer"
  cat > "$A/Info.plist" <<X
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>lancer</string>
<key>CFBundleIdentifier</key><string>fets.modem</string>
<key>CFBundleName</key><string>Modem Fets</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$N</string>
<key>CFBundleVersion</key><string>$N</string>
<key>LSMinimumSystemVersion</key><string>$2</string>
<key>LSUIElement</key><true/>
</dict></plist>
X
}
application $M 13.0
V=
if [ -n "${GO120:-}" ]; then
  V=$T/fets-modem-high-sierra; mkdir $V
  [ "$(sha256sum < "$DMODEMD_1013/dmodemd" | cut -d' ' -f1)" = "$(awk '$2=="dmodemd"{print $1}' "$DMODEMD_1013/SHA256SUMS")" ] || { echo "Empreinte fausse : dmodemd 10.13"; exit 1; }
  cp "$DMODEMD_1013/dmodemd" $V/
  GOOS=darwin GOARCH=amd64 "$GO120" build -modfile=ancien.mod -tags ancien -trimpath -ldflags "-s -w" -o $V/fets-modem-x86_64 .
  application $V 10.13
fi
for d in $W $L $M $V; do cp LISEZ-MOI.txt $d/; done
sed -i 's/\r*$/\r/' $W/LISEZ-MOI.txt
mkdir -p $P
# Python plutôt que tar et zip : les droits d'exécution sont justes même construits sous Windows
python - "$T" "$P" "$N" <<'Y'
import pathlib, sys, tarfile, zipfile
t, p = map(pathlib.Path, sys.argv[1:3])
v = sys.argv[3]
with zipfile.ZipFile(p / "fets-modem-windows.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted((t / "fets-modem-windows").iterdir()):
        z.write(f, f"fets-modem-windows-{v}/{f.name}")
def droits(i):
    i.mode = 0o755 if i.isdir() or not i.name.endswith((".txt", ".plist")) else 0o644
    i.uid = i.gid = 0; i.uname = i.gname = "root"
    return i
for n in "linux", "macos", "high-sierra":
    if not (t / f"fets-modem-{n}").exists():
        continue
    with tarfile.open(p / f"fets-modem-{n}.tar.gz", "w:gz") as a:
        a.add(t / f"fets-modem-{n}", f"fets-modem-{n}-{v}", filter=droits)
Y
rm -r "$T"; (cd $P && sha256sum fets-modem-* > SHA256SUMS; ls -l)
