#!/bin/bash
# Construit les trois paquets dans paquets/. Il faut Go 1.27 (GO=chemin), curl, tar et python.
# DMODEM=dossier réutilise des fichiers D-Modem déjà téléchargés ; leur empreinte est vérifiée.
set -euo pipefail
cd "$(dirname "$0")"; GO=${GO:-go}; D=${DMODEM:-$(mktemp -d)}; P=paquets; T=$(mktemp -d)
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
printf '#!/bin/sh\ncd "$(dirname "$0")" && exec "./fets-modem-$(uname -m)"\n' > "$M/Modem Fets.command"
for d in $W $L $M; do cp LISEZ-MOI.txt $d/; done
sed -i 's/\r*$/\r/' $W/LISEZ-MOI.txt
mkdir -p $P
# Python plutôt que tar et zip : les droits d'exécution sont justes même construits sous Windows
python - "$T" "$P" <<'Y'
import pathlib, sys, tarfile, zipfile
t, p = map(pathlib.Path, sys.argv[1:])
with zipfile.ZipFile(p / "fets-modem-windows.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted((t / "fets-modem-windows").iterdir()):
        z.write(f, f"fets-modem-windows/{f.name}")
def droits(i):
    i.mode = 0o755 if i.isdir() or not i.name.endswith(".txt") else 0o644
    i.uid = i.gid = 0; i.uname = i.gname = "root"
    return i
for n in "linux", "macos":
    with tarfile.open(p / f"fets-modem-{n}.tar.gz", "w:gz") as a:
        a.add(t / f"fets-modem-{n}", f"fets-modem-{n}", filter=droits)
Y
rm -r "$T"; (cd $P && sha256sum fets-modem-* > SHA256SUMS; ls -l)
