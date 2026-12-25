# Ouvre l'ecran SPICE du PC d'essai (machine 117) dans virt-viewer. La demarre si elle est arretee.
param([string]$Proxmox = '10.19.255.1', [int]$Vm = 117)

$viewer = Get-ChildItem "$env:ProgramFiles\VirtViewer*\bin\remote-viewer.exe" | Select-Object -Last 1
if (-not $viewer) { throw "virt-viewer n'est pas installe : winget install RedHat.VirtViewer" }

$commande = "qm status $Vm | grep -q running || { qm start $Vm >/dev/null 2>&1; sleep 5; }; " +
            "pvesh create /nodes/`$(hostname)/qemu/$Vm/spiceproxy --proxy $Proxmox --output-format json"
$json = ssh -o BatchMode=yes "root@$Proxmox" $commande
if ($LASTEXITCODE -ne 0) { throw "Le Proxmox n'a pas ouvert l'ecran de la machine $Vm." }

# Billet valable quelques secondes ; virt-viewer efface le fichier apres lecture
$lignes = @('[virt-viewer]')
($json | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $lignes += "$($_.Name)=$($_.Value)" }
$fichier = Join-Path $env:TEMP "fets-$PID.vv"
[IO.File]::WriteAllLines($fichier, $lignes)
Start-Process $viewer.FullName -ArgumentList "`"$fichier`""
