# Lab Matrix Display
A clock and weather display for the Elevate Underground basement lab at IIT Chicago. It has no windows so it is difficult to tell the time or weather. This runs on a Raspberry Pi 4 Model B 
(but can run on any raspberry pi/linux device really) and two 64x32 RGB LED panels. It shows the time, current temperature and conditions, and the date with today's high and low, next to a
pixel-art weather icon.

## Features
+ Clock with a blinking colon, so you can tell at a glance it is still running.
+ Current weather from wttr.in, refreshes every 5 minutes in a background thread.
+ Temperature alternates between F and C, and is colored on a gradient from violet (cold) to red (hot).
+ 16 x 16 pixel-art icons for sun, moon, clouds, fog, rain, snow, and storms and with simple two-frame animations.
+ Weather text turns gray if updates have been failing for an hour so it is obvious the data is stale.
+ An art test mode for checking and editing the icons directly on the panels.

## Hardware
| Part | Notes |
| --- | --- |
| Raspberry Pi 4 Model B | Running Raspberry Pi OS Lite (64-bit) |
| 2x Adafruit 64x32 RGB LED Matrix, 2.5 mm pitch (#5036) | Chained together for 128x32 display |
| SEENGREAT RGB Matrix Adapter Board | Uses the library's default GPIO map |
| 5V Barrel Power Supply | The entire setup is powered by the adapter's barrel port |

The 2.5mm panels have their green, and blue channels swapped, so the code sets the color order to RBG.

## Setup
Turn off processes that interfere with timing.

```bash
# Turn off onboard audio
sudo sed -i 's/^dtparam=audio=on/dtparam=audio=off/' /boot/firmware/config.txt
echo "blacklist snd_bcm2835" | sudo tee /etc/modprobe.d/blacklist-rgb-matrix.conf
sudo update-initramfs -u
```

Also turn off 1-Wire with `sudo raspi-config` (Interface Options -> 1-Wirte), since it uses the same pin as the panel's latch line. 

Then reboot.

Install the matrix library
This project uses [hzeller/rpi-rgb-led-matrix](https://github.com/hzeller/rpi-rgb-led-matrix) for the panel driver and its fonts.

```bash
sudo apt install git python3-dev python3-venv python3-pil cython3 cmake
git clone https://github.com/hzeller/rpi-rgb-led-matrix ~/rpi-rgb-led-matrix
python3 -m venv --system-site-packages ~/matrix-env
~/matrix-env/bin/pip install git+https://github.com/hzeller/rpi-rgb-led-matrix
```

Get this project.
```bash
git clone https://github.com/GeneJKang/lab-display ~/lab-display
```

Open `lab_display.py` and update the settings near the top. `FONT_DIR` should point to the `fonts` folder in your copy of the library.
`LOCATION` can be any city or ZIP code that wttr.in understands.

And then run it. It needs sudo because the driver controls the GPIO pins directly.

```bash
sudo ~/matrix-env/bin/python ~/lab-display/lab_display.py
```

## Editing the pixel art

All the icons are in `lab_art.py`. Each icon is 16 rows of 16 characters, where `.` is an unlit pixel and each letter is a color for `PALETTE`. Icons with multiple frames alternate every second.

To check your changes on the panels:

```bash
# Cycle through every icon
sudo ~/matrix-env/bin/python ~/lab-display/lab_display.py --art-test

# Hold one icon on screen
sudo ~/matrix-env/bin/python ~/lab-display/lab_display.py --art-test rain
```

In art test mode, the bottom line shows the icon's name and the line in `lab_art.py` where it starts. Any letter that isn't in the palette is drawn in magenta.

## Demo

Here is the hardware running with the code:

<img width="854" height="480" alt="8mb video-OTC-wR4D551C-ezgif com-target-size-compressor" src="https://github.com/user-attachments/assets/e85a2255-1116-4a86-9d02-f428107bd2b5" />

# Credits
+ Panel driver and fonts: [rpi-rgb-led-matrix](https://github.com/hzeller/rpi-rgb-led-matrix) by Henner Zeller
+ Weather data: [wttr.in](https://github.com/chubin/wttr.in)
