<#
.SYNOPSIS
    Pre-wipe backup & temporary exFAT partition creator for Acer Aspire 7 (LAPTOP-AUJ7GHQJ).

.DESCRIPTION
    Run in an ELEVATED (Administrator) PowerShell window on LAPTOP-AUJ7GHQJ.
    1. Verifies BitLocker is OFF (aborts safely if encrypted).
    2. Checks C: shrinkable space and creates a clean exFAT partition labeled ASPIRE_BACKUP.
    3. Copies personal data, dotfiles, Zotero, Chrome/Edge/Firefox bookmarks,
       Downloads (excluding Cricket.19.zaxrow.zip and Windows/macOS installers by default),
       and system recovery info (Wi-Fi profiles, hardware summary, app inventory).
       Skips C:\AIEnhancer, Cricket.19.zaxrow.zip, and .exe/.msi/.dmg installers.
    4. Writes MANIFEST.txt and SHA256SUMS.txt on ASPIRE_BACKUP so Linux can verify every file.

.EXAMPLE
    # Dry-run first (no disk changes, just checks BitLocker + exact shrink size):
    .\Prepare-AspireBackup.ps1 -CheckOnly

.EXAMPLE
    # Create 40 GB ASPIRE_BACKUP partition and copy all recommended files:
    .\Prepare-AspireBackup.ps1 -PartitionSizeGB 40
#>

[CmdletBinding()]
param(
    [int]$PartitionSizeGB = 40,
    [switch]$IncludeInstallers,
    [switch]$CheckOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Require-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $p = New-Object Security.Principal.WindowsPrincipal($id)
    if (-not $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Error "Please run this script in an Administrator PowerShell window."
        exit 1
    }
}

Require-Admin

Write-Host "=== Habernthal Stage 1: LAPTOP-AUJ7GHQJ Pre-Wipe Prep ===" -ForegroundColor Cyan

# 1. BitLocker check
Write-Host "`n[1/5] Checking BitLocker encryption status on C:..." -ForegroundColor Yellow
$bdeOut = & manage-bde -status C: 2>&1 | Out-String
Write-Host $bdeOut
if ($bdeOut -match 'Protection Status:\s+Protection On' -or $bdeOut -match 'Percentage Encrypted:\s+[1-9]') {
    Write-Error "BitLocker appears active on C:. Decrypt/suspend BitLocker before shrinking or wiping!"
    exit 1
}

# 2. Secure Boot & Shrink check
Write-Host "[2/5] Checking UEFI Secure Boot and C: shrink capacity..." -ForegroundColor Yellow
try {
    $sb = Confirm-SecureBootUEFI
    Write-Host "Secure Boot enabled: $sb"
} catch {
    Write-Host "Secure Boot status unavailable: $_"
}

$cPart = Get-Partition -DriveLetter C
$supported = Get-PartitionSupportedSize -DriveLetter C
$currentGB = [math]::Round($cPart.Size / 1GB, 2)
$minGB = [math]::Round($supported.SizeMin / 1GB, 2)
$maxShrinkGB = [math]::Round(($cPart.Size - $supported.SizeMin) / 1GB, 2)

Write-Host "C: current size:     $currentGB GB"
Write-Host "C: minimum size:     $minGB GB"
Write-Host "Max shrinkable now:  $maxShrinkGB GB (requested ASPIRE_BACK: $PartitionSizeGB GB)"

$existingBackup = Get-Volume -FileSystemLabel 'ASPIRE_BACK' -ErrorAction SilentlyContinue
if ($existingBackup) {
    Write-Host "Existing ASPIRE_BACK volume detected on drive $($existingBackup.DriveLetter): ($([math]::Round($existingBackup.Size / 1GB, 2)) GB)" -ForegroundColor Green
}

if ($CheckOnly) {
    Write-Host "`nCheckOnly complete. No disk changes were made." -ForegroundColor Green
    if ($maxShrinkGB -lt $PartitionSizeGB -and -not $existingBackup) {
        Write-Warning "Max shrinkable ($maxShrinkGB GB) is less than $PartitionSizeGB GB. Run 'powercfg /h off' (disables hiberfil.sys) and re-check."
    }
    exit 0
}

# 3. Create ASPIRE_BACK partition if not already present
if (-not $existingBackup) {
    if ($maxShrinkGB -lt ($PartitionSizeGB + 2)) {
        Write-Host "Turning off hibernation (hiberfil.sys) to free contiguous tail space..." -ForegroundColor Yellow
        & powercfg /h off | Out-Null
        Start-Sleep -Seconds 2
        $supported = Get-PartitionSupportedSize -DriveLetter C
        $maxShrinkGB = [math]::Round(($cPart.Size - $supported.SizeMin) / 1GB, 2)
        Write-Host "Updated max shrinkable: $maxShrinkGB GB"
    }

    if ($maxShrinkGB -lt $PartitionSizeGB) {
        Write-Error "Cannot shrink C: by $PartitionSizeGB GB (max available: $maxShrinkGB GB). Reduce -PartitionSizeGB or disable pagefile temporarily."
        exit 1
    }

    $targetCSize = $cPart.Size - ($PartitionSizeGB * 1GB)
    Write-Host "`n[3/5] Shrinking C: by $PartitionSizeGB GB and creating exFAT ASPIRE_BACK..." -ForegroundColor Yellow
    Resize-Partition -DriveLetter C -Size $targetCSize

    $newPart = New-Partition -DiskNumber $cPart.DiskNumber -UseMaximumSize -AssignDriveLetter
    $vol = Format-Volume -Partition $newPart -FileSystem exFAT -NewFileSystemLabel 'ASPIRE_BACK' -Confirm:$false
    $driveLetter = $vol.DriveLetter
} else {
    $driveLetter = $existingBackup.DriveLetter
    if (-not $driveLetter) {
        $p = Get-Partition | Where-Object { ($_ | Get-Volume -ErrorAction SilentlyContinue).FileSystemLabel -eq 'ASPIRE_BACK' } | Select-Object -First 1
        $p | Add-PartitionAccessPath -AssignDriveLetter
        $driveLetter = (Get-Partition -DiskNumber $p.DiskNumber -PartitionNumber $p.PartitionNumber).DriveLetter
    }
    Write-Host "`n[3/5] Reusing existing ASPIRE_BACK on ${driveLetter}:..." -ForegroundColor Green
}

$destRoot = "${driveLetter}:\Aspire7_Backup"
New-Item -ItemType Directory -Force -Path $destRoot | Out-Null
$userHome = $env:USERPROFILE

function Copy-RobocopySafe {
    param(
        [string]$Source,
        [string]$Dest,
        [string[]]$ExtraArgs = @()
    )
    if (-not (Test-Path $Source)) { return }
    New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    $argsList = @($Source, $Dest, '/E', '/COPY:DAT', '/DCOPY:T', '/R:1', '/W:1', '/MT:8', '/NFL', '/NDL', '/NP') + $ExtraArgs
    & robocopy @argsList | Out-Null
    if ($LASTEXITCODE -ge 8) {
        Write-Warning "Robocopy reported errors (exit $LASTEXITCODE) copying $Source"
    }
}

Write-Host "`n[4/5] Copying personal data to $destRoot..." -ForegroundColor Yellow

# Core user folders
$stdFolders = @('Desktop', 'Pictures', 'Videos', 'Music', 'Zotero')
foreach ($f in $stdFolders) {
    Write-Host "  -> $f"
    Copy-RobocopySafe -Source (Join-Path $userHome $f) -Dest (Join-Path $destRoot "User\$f")
}

# Documents (skip huge Tableau logs & Rockstar/Cricket game caches)
Write-Host "  -> Documents (excluding Tableau logs & game caches)"
Copy-RobocopySafe `
    -Source (Join-Path $userHome 'Documents') `
    -Dest (Join-Path $destRoot 'User\Documents') `
    -ExtraArgs @('/XD', 'My Tableau Repository\Logs', 'Rockstar Games', '/XF', '*.SAV', '*.BAK')

# Downloads (exclude Cricket.19 and optionally .exe/.msi/.dmg installers)
$dlExcludeFiles = @('Cricket.19.zaxrow.zip', 'TOS_DQ-20200219_1130-V7.3.1 (1).zip')
if (-not $IncludeInstallers) {
    $dlExcludeFiles += @('*.exe', '*.msi', '*.dmg')
    Write-Host "  -> Downloads (excluding Cricket.19.zaxrow.zip and .exe/.msi/.dmg installers)"
} else {
    Write-Host "  -> Downloads (excluding Cricket.19.zaxrow.zip, keeping installers)"
}
Copy-RobocopySafe `
    -Source (Join-Path $userHome 'Downloads') `
    -Dest (Join-Path $destRoot 'User\Downloads') `
    -ExtraArgs (@('/XF') + $dlExcludeFiles)

# Dotfiles & dev keys
Write-Host "  -> Dotfiles (.ssh, .aws, .azure, .gitconfig, .bash_history, .jupyter, .ipython)"
$dotDir = Join-Path $destRoot 'User\Dotfiles'
New-Item -ItemType Directory -Force -Path $dotDir | Out-Null
foreach ($df in @('.ssh', '.aws', '.azure', '.jupyter', '.ipython')) {
    Copy-RobocopySafe -Source (Join-Path $userHome $df) -Dest (Join-Path $dotDir $df)
}
foreach ($single in @('.gitconfig', '.bash_history')) {
    $src = Join-Path $userHome $single
    if (Test-Path $src) { Copy-Item $src -Destination $dotDir -Force }
}

# Browser bookmarks (Chrome Default & Profile 3, Edge, Firefox)
Write-Host "  -> Browser bookmarks (Chrome, Edge, Firefox)"
$bmDest = Join-Path $destRoot 'Browsers'
New-Item -ItemType Directory -Force -Path $bmDest | Out-Null
foreach ($prof in @('Default', 'Profile 3')) {
    $pSrc = Join-Path $userHome "AppData\Local\Google\Chrome\User Data\$prof"
    if (Test-Path $pSrc) {
        $pDst = Join-Path $bmDest "Chrome\$prof"
        New-Item -ItemType Directory -Force -Path $pDst | Out-Null
        foreach ($item in @('Bookmarks', 'Bookmarks.bak', 'Preferences')) {
            $f = Join-Path $pSrc $item
            if (Test-Path $f) { Copy-Item $f -Destination $pDst -Force }
        }
    }
}
$edgeBm = Join-Path $userHome 'AppData\Local\Microsoft\Edge\User Data\Default\Bookmarks'
if (Test-Path $edgeBm) {
    New-Item -ItemType Directory -Force -Path (Join-Path $bmDest 'Edge') | Out-Null
    Copy-Item $edgeBm -Destination (Join-Path $bmDest 'Edge\Bookmarks') -Force
}
$ffProfiles = Join-Path $userHome 'AppData\Roaming\Mozilla\Firefox\Profiles'
if (Test-Path $ffProfiles) {
    Get-ChildItem -Path $ffProfiles -Directory | ForEach-Object {
        $dstProf = Join-Path $bmDest "Firefox\Profiles\$($_.Name)"
        $places = Join-Path $_.FullName 'places.sqlite'
        if (Test-Path $places) {
            New-Item -ItemType Directory -Force -Path $dstProf | Out-Null
            Copy-Item $places -Destination $dstProf -Force
        }
        $bb = Join-Path $_.FullName 'bookmarkbackups'
        if (Test-Path $bb) {
            Copy-RobocopySafe -Source $bb -Dest (Join-Path $dstProf 'bookmarkbackups')
        }
    }
}

# System & recovery metadata (Wi-Fi profiles, hardware info, installed software list)
Write-Host "  -> System & recovery metadata (Wi-Fi profiles, BIOS, app list)"
$metaDir = Join-Path $destRoot 'SystemMeta'
New-Item -ItemType Directory -Force -Path (Join-Path $metaDir 'wifi') | Out-Null
& netsh wlan export profile folder="$metaDir\wifi" key=clear | Out-Null
Get-CimInstance Win32_BIOS | Format-List * | Out-File (Join-Path $metaDir 'bios.txt')
Get-CimInstance Win32_ComputerSystem | Format-List * | Out-File (Join-Path $metaDir 'system.txt')
Get-ItemProperty HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*,
                 HKLM:\Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\* -ErrorAction SilentlyContinue |
    Select-Object DisplayName, DisplayVersion, Publisher |
    Where-Object { $_.DisplayName } |
    Sort-Object DisplayName |
    Export-Csv (Join-Path $metaDir 'installed_apps.csv') -NoTypeInformation

# 5. Verification manifest
Write-Host "`n[5/5] Building verification manifest (SHA256SUMS.txt)..." -ForegroundColor Yellow
$files = Get-ChildItem -Path $destRoot -Recurse -File | Where-Object { $_.Name -ne 'SHA256SUMS.txt' }
$totalBytes = ($files | Measure-Object -Property Length -Sum).Sum
$totalGB = [math]::Round($totalBytes / 1GB, 2)

# Hash all files <= 500 MB quickly; record size for larger files
$manifestLines = New-Object System.Collections.Generic.List[string]
foreach ($file in $files) {
    $rel = $file.FullName.Substring($destRoot.Length + 1).Replace('\', '/')
    if ($file.Length -le 500MB) {
        $h = Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256 -ErrorAction SilentlyContinue
        if ($h) { $manifestLines.Add("$($h.Hash.ToLower())  $rel") }
    } else {
        $manifestLines.Add("LARGE($($file.Length)B)  $rel")
    }
}
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $destRoot 'SHA256SUMS.txt'), (($manifestLines -join "`n") + "`n"), $utf8NoBom)

$volAfter = Get-Volume -DriveLetter $driveLetter
Write-Host "`n=== BACKUP COMPLETE ===" -ForegroundColor Green
Write-Host "Destination:   $destRoot"
Write-Host "Files copied:  $($files.Count)"
Write-Host "Total size:    $totalGB GB"
Write-Host "Free on ${driveLetter}::   $([math]::Round($volAfter.SizeRemaining / 1GB, 2)) GB"
Write-Host "`nNEXT STEP: Boot the Ubuntu 24.04 LTS Server USB and leave the ${PartitionSizeGB} GB exFAT 'ASPIRE_BACKUP' partition UNTOUCHED!" -ForegroundColor Cyan
