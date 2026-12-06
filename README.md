# flux-pro-display

Shows your CPU and GPU temperature on the built-in display of the **Antec Flux Pro** case, on Linux.

Antec's own software is Windows-only. This is a single Python script that runs as a systemd service. It needs no Python packages, only `libusb`.

- CPU: AMD (`k10temp`, `zenpower`) and Intel (`coretemp`), detected automatically
- GPU: NVIDIA (through the driver's NVML library), AMD (`amdgpu`) and Intel Arc, detected automatically
- Reconnects on its own if the display drops off USB, and waits for sensor drivers that load late at boot

## Install

### Arch / CachyOS / EndeavourOS / Manjaro

```bash
git clone https://github.com/mattcarney/flux-pro-display
cd flux-pro-display/packaging/arch
makepkg -si
sudo systemctl enable --now flux-pro-display
```

### Any other distro (Fedora, Ubuntu, Debian, openSUSE, …)

Install `libusb` first (`libusb-1.0-0` on Debian/Ubuntu, `libusb1` on Fedora). Then:

```bash
git clone https://github.com/mattcarney/flux-pro-display
cd flux-pro-display
./install.sh
```

To remove it, run `./uninstall.sh`.

## Configure

Settings live in `/etc/flux-pro-display.conf`:

```sh
FLUX_ARGS="--cpu auto --gpu auto --interval 1"
```

To see which sensors your machine has:

```bash
flux-pro-display --list-sensors
```

Use any listed sensor as `CHIP:LABEL`, for example `--cpu k10temp:Tccd1` or `--gpu amdgpu:junction`. Use `--gpu none` to blank the GPU readout. Then restart the service:

```bash
sudo systemctl restart flux-pro-display
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| Display stays blank | Check the logs with `journalctl -u flux-pro-display -e`. Make sure `lsusb` lists `2022:0522`. |
| `claim_interface failed: LIBUSB_ERROR_BUSY` | Another copy is running. Stop the service before running the script by hand. |
| One readout shows dashes or nothing | That sensor wasn't found. Run `--list-sensors` and set it explicitly. |
| `LIBUSB_ERROR_ACCESS` when running by hand | Only the service's user can reach the display. Use `sudo`, or join the group: `sudo usermod -aG flux-pro-display $USER`, then log out and back in. |

To check the display without reading any sensors, run `sudo flux-pro-display --test 12.3 45.6`. It shows those numbers for 5 seconds. Stop the service first.

## Security

The service is locked down, and `systemd-analyze security flux-pro-display` rates it **0.6 SAFE** (lower is better):

- It runs as its own unprivileged `flux-pro-display` user, with no root and no capabilities.
- It has no network access, and its filesystem is read-only.
- It can reach only two devices: the case display and NVIDIA's monitoring device.
- A system-call filter limits it to what an ordinary service needs.
- The udev rule lets only that user write to the display, not any program running as you.

## How it works

The display is a USB HID device (`2022:0522`) with one interrupt OUT endpoint (`0x03`). Each update is a 12-byte packet:

```
55 AA 01 01 06 | C1 C2 C3 | G1 G2 G3 | SUM
```

- `C1 C2 C3` / `G1 G2 G3` are the tens, units and tenths digits of the CPU and GPU temperature.
- `EE EE EE` means no reading for that side.
- `SUM` is the sum of the first 11 bytes, mod 256.
- The display only shows values while it receives a steady stream of packets. A single packet does nothing.

## Credits

The protocol was first reverse-engineered by [nishtahir/antec-flux-pro-display](https://github.com/nishtahir/antec-flux-pro-display) and [Reikooters/antec-flux-pro-display](https://github.com/Reikooters/antec-flux-pro-display). This project is a separate implementation.

Not affiliated with Antec.

## License

MIT
