# Flow TV on a Raspberry Pi Zero

![Raspberry Pi Zero with the 3.5 inch screen showing Google Flow](docs/hardware.jpg)

A Raspberry Pi Zero W and a 3.5 inch screen can sit on a desk and play [Google Flow TV](https://labs.google/flow/tv) by themselves. The board is small enough to hide behind the panel. The screen is 480x320. Once the Pi is powered, it joins Wi-Fi, starts the player, and keeps the clips moving. There is no browser, no desktop, and nothing to click.

The idea is simple. Flow TV lives in the cloud. The little television on the desk only has to receive the pictures and show them.

![Google Flow TV travels over Wi-Fi to the Raspberry Pi Zero W mini TV](docs/overview.png)

On the Pi, a Python script gathers the clip list, a service starts that script on every boot, and the screen shows the result. Shuffle All is about 48 channels and a thousand short clips. The player reshuffles them every loop.

![How the build is put together: Flow TV, the Python script, the boot service, and the screen](docs/architecture.jpg)

The script in this repo is `flow_tv.py`. `flow-tv.service` starts it after the network is up. Playback uses ffmpeg and writes straight to the framebuffer, which is the path this Zero W can keep up with. The clips themselves are not stored in the repo. Flow TV hosts them, and the prepare script downloads the ones you choose.

That is the machine as it sits on the desk. First the bare panel, then the same panel in the printed case.

![Pi Zero on the desk, under a monitor, playing Flow TV](docs/desk-playing.jpg)

![Close-up of the 3.5 inch panel](docs/desk.jpg)

![The same panel playing through a clip](docs/playback.gif)

![The finished unit in the printed case, playing on the desk](docs/desk-case.jpg)

The rest of this page is how to build the same thing.

## Hardware

The desk unit uses these two parts:

| Part | What it is | Link |
| --- | --- | --- |
| Board | Raspberry Pi Zero W. 1 GHz single-core ARM11, 512 MB RAM, Wi-Fi, Bluetooth, 40-pin GPIO | [Amazon B0FN4CN7TM](https://www.amazon.com/dp/B0FN4CN7TM) |
| Screen | iUniker 3.5 inch DPI touchscreen, 480x320, 60 fps, brightness knob. It plugs into the 40-pin header | [Amazon B07H8ZY89H](https://www.amazon.com/dp/B07H8ZY89H) |

You also need:

- A microSD card, 16 GB or larger. 32 GB is a comfortable size for the full shuffle set.
- A 5 V micro-USB power supply, 2 A or more. Power the Pi, not the screen's data port.
- A soldering iron, if the Pi does not already have a 40-pin header soldered on. This screen is a HAT that occupies the whole header. iUniker's guide shows the brightness knob on the left when you look at the back, with the Pi's HDMI and USB connectors toward the lower edge. All 40 pins have to go through the matching holes. Power both boards off before soldering.
- A computer with an SD card reader, for flashing the OS and for transcoding. Do the transcode on that computer. The Zero cannot chew through a thousand 1080p files in any reasonable time.

The panel has no speaker. Playback is muted unless you add USB or Bluetooth audio and change `AUDIO` in `flow_tv.py`.

## Case

The printable case is [`case/flow-tv-pi-zero-case.3mf`](case/flow-tv-pi-zero-case.3mf). It is a Bambu Studio project with two plates: a back plate and a front frame that leaves the screen open. The saved profile is Bambu Lab A1 mini, 0.4 mm nozzle, PLA, 0.20 mm layers. Open the file in your slicer and print both plates. If you use a different printer, keep the geometry and reslice with that printer's profile.

## Why it is built this way

A Pi Zero W cannot keep a full browser or a 1080p stream smooth, and this DPI panel does not expose `/dev/dri`, so `mpv` with DRM output has nowhere to draw. The path that holds realtime on the original Zero W is:

1. Transcode each clip to 480x320 H.264 Constrained Baseline.
2. Store those files on the Pi.
3. Decode them with ffmpeg's `h264_mmal` hardware decoder.
4. Write BGRA frames straight to `/dev/fb0`.
5. Leave the desktop off, and set `consoleblank=0` so the console does not black the screen.

That decoder is in the ffmpeg shipped with Raspberry Pi OS Legacy (Bullseye). Newer 64-bit images are the wrong OS for an original Zero, and Bookworm's ffmpeg often has no `h264_mmal`. If hardware decode fails, the player retries in software, which drops frames on this board.

## 1. Flash the OS

Use [Raspberry Pi Imager](https://www.raspberrypi.com/software/) and choose **Raspberry Pi OS (Legacy, 32-bit) Lite**. That is Bullseye. In the imager settings:

- Set a hostname, username, and password.
- Enter your Wi-Fi name and password.
- Enable SSH.

Boot the Pi once with the screen not required yet. HDMI is fine for this first boot if you want to watch it. From your computer:

```bash
ssh <user>@<hostname>.local
```

Confirm the board before going further:

```bash
uname -m          # armv6l on an original Zero W
cat /etc/os-release
```

## 2. Install the screen

Read the model printed on the back of the panel. The two revisions do not share timings.

**MZP351HV00BR** (the revision this desk unit uses). On the Pi:

```bash
cd ~
git clone https://github.com/tianyoujian/MZDPI.git
cd MZDPI/mzp351hv00br
sudo chmod +x mzdpi-hvga-autoinstall
sudo ./mzdpi-hvga-autoinstall
sudo reboot
```

**MZP351HV00BR_2025**. Use iUniker's current installer instead of the commands above:

```bash
curl -fL --retry 3 --retry-all-errors https://raw.githubusercontent.com/iUniker/Pi-Zero-3.5-Inch-Screen-easy-setup/main/install.sh -o ~/iuniker-zero35-install.sh
sudo bash ~/iuniker-zero35-install.sh --screen-model MZP351HV00BR_2025 --reboot
```

Official notes: [iUniker easy setup](https://github.com/iUniker/Pi-Zero-3.5-Inch-Screen-easy-setup) and the [product wiki](https://wiki.iuniker.com/products/mzp351hv00br-pi-zero-3-5-inch-dpi-lcd-with-resistive-touch).

After reboot, SSH back in and check the framebuffer:

```bash
fbset -s
```

You want a `480x320` mode and a writable `/dev/fb0`. Disconnect HDMI for this check so the Pi is actually driving the DPI panel. `boot/mzp351hv00br.txt` in this repo is a copy of the fragment on the working older panel. It is there so you can compare, not so you can paste it onto the 2025 screen.

## 3. Prepare the clips

On your computer, not the Pi, install Python 3, `requests`, and ffmpeg. Then clone this repo and run one of these:

```bash
pip install requests
python scripts/prepare_clips.py --shuffle --out clips
```

One channel instead of the full shuffle:

```bash
python scripts/prepare_clips.py --channel https://labs.google/flow/tv/channel/rebuilding --out clips
```

`--dry-run` prints the URLs and does not download. The script skips files that are already in `clips/`. Each file is named `*-480.mp4`. Shuffle All is on the order of a thousand clips and a few gigabytes. A single channel is usually a few dozen.

Flow TV's "Shuffle All" button is not a channel URL. It walks every channel linked from `https://labs.google/flow/tv/channels`. Some pages, such as Short Films, are not in that index. Point `--channel` at them directly if you want those.

## 4. Copy the player and the clips

From the repo on your computer, with `<user>` and `<host>` replaced:

```bash
ssh <user>@<host> 'mkdir -p ~/flowtv ~/flow_clips'
scp -r flow_tv.py flow-tv.service scripts boot <user>@<host>:~/flowtv/
tar -C clips -cf - . | ssh <user>@<host> 'tar -C ~/flow_clips -xf -'
```

On Windows PowerShell the tar pipe works in the same way if OpenSSH and tar are available:

```powershell
ssh <user>@<host> "mkdir -p ~/flowtv ~/flow_clips"
scp -r flow_tv.py,flow-tv.service,scripts,boot <user>@<host>:~/flowtv/
tar -C clips -cf - . | ssh <user>@<host> "tar -C ~/flow_clips -xf -"
```

## 5. Install the player on the Pi

SSH in and run the installer as the user who should own the player. It installs `ffmpeg` and `python3-requests`, puts that user in the `video` and `render` groups, sets `gpu_mem=128`, adds `consoleblank=0`, turns the graphical desktop off, and enables `flow-tv.service`.

```bash
cd ~/flowtv
bash scripts/install_player.sh
sudo reboot
```

`flow-tv.service` in the repo says `User=pi` only as a template. The installer rewrites the user, home directory, and script path to whoever runs it.

The service starts after the network is online, restarts itself if ffmpeg exits, and conflicts with LightDM so the desktop cannot take the framebuffer back.

## 6. Pick a channel

Edit the top of `flow_tv.py` before you copy it, or edit `~/flow_tv.py` on the Pi and restart the service.

```python
CHANNEL_URL = "https://labs.google/flow/tv/channels"
SHUFFLE = True
AUDIO = "muted"  # "enabled" only if you added a speaker and kept audio in the clips
```

The player prefers `~/flow_clips/*-480.mp4`. If that folder is empty it tries to read MP4 URLs out of `CHANNEL_URL` and play them over the network. Streaming the original 1080p files is what made the first version look slow, so treat the local files as the real setup.

Examples that have been used on this hardware:

| What you want | `CHANNEL_URL` |
| --- | --- |
| Shuffle every channel | `https://labs.google/flow/tv/channels` plus a `clips/` folder built with `--shuffle` |
| Rebuilding | `https://labs.google/flow/tv/channel/rebuilding` |
| Off-Season Santa | `https://labs.google/flow/tv/channel/off-season-santa` |
| Short Films | `https://labs.google/flow/tv/channel/short-films` |

After a change:

```bash
sudo systemctl restart flow-tv.service
journalctl -u flow-tv.service -f
```

A healthy log says the framebuffer is ready, then `Using N local clip(s)`, then `Shuffled N clip(s)`.

## What the boot looks like

1. The Pi joins Wi-Fi.
2. systemd starts `flow-tv.service` as your user.
3. The script waits until `/dev/fb0` is writable and the network answers.
4. It plays every `*-480.mp4` in `~/flow_clips`, shuffled, forever.
5. The screen stays on because `consoleblank=0` is on the kernel command line.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| Backlight on, white or blank panel | The installer model does not match the label on the back, or a solder joint is open. HDMI should be unplugged when you test the panel. |
| Picture works, then goes black after a few minutes | `consoleblank=0` is missing from cmdline. Re-run the installer and reboot. |
| Playback is slideshow-slow | The files are still 1080p, or `gpu_mem` is below 128, or ffmpeg fell back to software decode. `journalctl -u flow-tv.service` will say `MMAL playback failed` when that happens. |
| Service restarts every 10 seconds | `~/flow_clips` is empty and the channel page returned no MP4s. Copy the transcoded files, then restart. |
| `fbset` is not 480x320 | Wrong screen model, or the desktop/HDMI output is the one being measured. |
| SSH works, the panel does not | The DPI overlay never got included. On Bullseye that is `/boot/config.txt` plus `/boot/mzp351hv00br.txt`. On newer images the same files live under `/boot/firmware/`. |

Useful commands:

```bash
systemctl status flow-tv.service
vcgencmd get_mem gpu
ls ~/flow_clips/*-480.mp4 | wc -l
```

`vcgencmd get_mem gpu` should report `gpu=128M` after the reboot. The clip count should match what you copied.

## Files

| File | Role |
| --- | --- |
| `flow_tv.py` | Player. Reads the channel page or, preferably, local clips, and draws them with ffmpeg. |
| `flow-tv.service` | systemd unit template. The installer fills in the user and paths. |
| `scripts/install_player.sh` | Packages, boot tweaks, and the service, run on the Pi. |
| `scripts/prepare_clips.py` | Download and 480x320 transcode, run on a computer. |
| `boot/mzp351hv00br.txt` | Display timings from the working older panel, for comparison. |
| `docs/` | Desk photos, the playback GIF, the hardware photo, and the overview diagrams. |
| `case/flow-tv-pi-zero-case.3mf` | Two-plate case, ready to slice and print. |
