# Habernthal HomeOS Brain (`LAPTOP-AUJ7GHQJ` → `habernthal.local`)

Runbook and provisioning scripts for Stage 1: converting Govind's personal **Acer Aspire 7 (`A715-42G-R0DS`)** from Windows into the pure-headless 24/7 **HomeOS Core Brain** running **Ubuntu 24.04 LTS Server**.

> **Architectural Rules:**
> - **Pure headless server:** No desktop GUI, no HDMI tether to wall displays. Sits silently near `kabelbox.local` / TV cabinet on Gigabit Ethernet and serves HomeOS over LAN (`http://habernthal.local:8080`).
> - **Work/personal separation:** Personal files never touch `govind-ThinkPad-T14-Gen-4`.

---

## Hardware Audit Summary (Verified 2026-12-04)

| Component | Verified Spec | Linux Notes |
| :--- | :--- | :--- |
| **Model / BIOS** | Acer Aspire `A715-42G`, Insyde `V1.11` (UEFI + GPT, Secure Boot ON) | Ubuntu 24.04 signed shim boots cleanly with Secure Boot; disable Secure Boot in BIOS (`F2`) if installing unsigned DKMS/NVIDIA modules later |
| **CPU / GPU** | AMD Ryzen 5 5500U (6c/12t) + Radeon iGPU + NVIDIA GTX 1650 (4 GB CUDA) | Headless `nvidia-headless-550-server` optional for local Whisper/OCR |
| **Storage** | SK hynix `HFM512GD3JX016N` 512 GB NVMe (476.94 GB, Healthy, 272.9 GB free) | Clean ~21–25 GB personal backup fits comfortably in a **40 GB `exFAT` `ASPIRE_BACKUP`** partition |
| **RAM** | 1× 8 GB Kingston DDR4-3200 (`P0 CHANNEL A`) + 1 open slot | ~250 MB idle on Ubuntu Server; optional €15–€20 8 GB stick later |
| **Network** | Intel AX200 (Wi-Fi 6 + BT 5.1) + Realtek PCIe GbE (`r8169`) | Both supported out of the box; use **Ethernet** for installs + real Wake-on-LAN |
| **Windows Key** | Embedded OA3 OEM key in firmware | Always reinstallable if ever needed later |

---

## Step-by-Step Stage 1 Migration

### Step 1 — Pre-Wipe Backup on Windows (`ASPIRE_BACKUP`)
Run [`windows/Prepare-AspireBackup.ps1`](windows/Prepare-AspireBackup.ps1) in an **Administrator PowerShell** window on `LAPTOP-AUJ7GHQJ`:

```powershell
# 1. Dry-run first (checks BitLocker + exact C: shrink limit):
.\Prepare-AspireBackup.ps1 -CheckOnly

# 2. Shrink C: by 40 GB, create exFAT ASPIRE_BACKUP, copy & SHA-256 verify:
.\Prepare-AspireBackup.ps1 -PartitionSizeGB 40
```

- **Included (~21–25 GB):** `Desktop`, `Documents` (minus Tableau logs & game caches), `Downloads` (minus `Cricket.19.zaxrow.zip` & `.exe`/`.msi`/`.dmg` installers), `Pictures`, `Videos`, `Music`, `Zotero`, dotfiles (`.ssh`, `.aws`, `.azure`, `.gitconfig`, `.bash_history`, `.jupyter`, `.ipython`), Chrome/Edge/Firefox bookmarks, saved Wi-Fi profiles, and app inventory. (`C:\AIEnhancer` skipped per user preference.)
- *(Safety tip: if you have a spare USB drive/external disk handy, copying `ASPIRE_BACKUP` there as an extra safety net before wiping is great insurance.)*

### Step 2 — Flash Ubuntu 24.04 LTS Server USB
- Download **Ubuntu 24.04 LTS Server (AMD64)** ISO (`ubuntu-24.04.x-live-server-amd64.iso`) and flash onto a **≥ 4 GB USB stick** (using Rufus on Windows or `dd` / Startup Disk Creator on Linux).

### Step 3 — BIOS & Clean Install (~15 min at the Aspire 7)
1. Plug in **Ethernet** (recommended) + power + the Ubuntu Server USB.
2. Reboot and tap **`F2`** to enter Acer BIOS:
   - Enable **`F12 Boot Menu`** (under *Main*).
   - Optional: disable **Secure Boot** (under *Boot* — requires setting & clearing a temporary Supervisor Password on Acer Insyde BIOS) if you want effortless NVIDIA CUDA driver updates.
   - Save & Exit (`F10`), then tap **`F12`** and pick the Ubuntu USB.
3. In the Ubuntu Server installer:
   - Choose **Ubuntu Server (minimized)** or standard **Ubuntu Server**.
   - **Storage layout → Custom storage layout (CRITICAL!):**
     - **Leave the ~45 GB `exFAT` `ASPIRE_BACKUP` partition UNTOUCHED!**
     - Delete only the old Windows `C:` (`Acer`, ~430 GB), `MSR` (16 MB), and `Recovery` (1 GB) partitions.
     - Reuse or recreate the EFI partition (`/boot/efi`), and format the freed ~431 GB space as `ext4` mounted at `/` (LVM optional).
   - **Profile:** Username `govind`, server name **`habernthal`**.
   - **SSH setup:** Check **Install OpenSSH server** (and import your GitHub SSH key if you push `habernthal` to GitHub first!).
   - Finish install, remove USB, and reboot.

### Step 4 — One-Command Headless Brain Provisioning
SSH into `govind@habernthal.local` (or its LAN IP), clone the private `habernthal` repo, and run:

```bash
git clone git@github.com:hobo-art/habernthal.git ~/habernthal
cd ~/habernthal
sudo bash brain/linux/provision.sh --with-tailscale --with-nvidia
```

This configures:
- Hostname `habernthal` + `avahi-daemon` (`habernthal.local`)
- **24/7 lid-closed mode** (ignores lid switch, masks suspend/hibernate, blanks built-in screen after 60s)
- **Wake-on-LAN** on the Realtek Gigabit Ethernet port
- **UFW firewall** (SSH, LAN `192.168.0.0/24` port `8080`, mDNS, Tailscale)
- **BlueZ**, Python `venv`, SQLite, `restic`, `rclone`, unattended security updates, and optional GTX 1650 headless CUDA + Tailscale

### Step 5 — Restore Personal Files & Reclaim Full 512 GB
```bash
bash ~/habernthal/brain/linux/restore-backup.sh
```
Once `SHA256SUMS.txt` passes and you've checked `~/aspire-windows-backup/`, delete the temporary `ASPIRE_BACKUP` partition and expand `/` to reclaim the full 512 GB NVMe.

### Step 6 — Handover Home Services from Work ThinkPad
1. `scp` non-Git device secrets once over LAN from `govind-ThinkPad-T14-Gen-4` → `habernthal.local`:
   - `~/.local/share/tcl-tv-control/` (TCL 55T8A TLS certs + ADB key)
   - `~/.config/wrist-hub/config.toml`
2. Enable `wrist-hub.service` on the Brain, verify `wristctl status` and `tvctl status`, then disable `wrist-hub.service` on the work ThinkPad.
3. Configure nightly encrypted `restic` backups of `/srv/homeos` to cloud storage (Cloudflare R2 / Hetzner Storage Box / Google Drive via `rclone`).
