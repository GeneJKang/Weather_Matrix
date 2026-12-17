#!/usr/bin/env python3
"""
Lab status display for two chained 64x32 RGB LED panels (128x32 pixels total).

Uses the weather data from wttr.in.

The icon art is in lab_art.py.

Run normally:
    sudo ~/matrix-env/bin/python ~/lab_display.py
Debug:
    Iterate through all icon art in lab_art.py:
        sudo ~/matrix-env/bin/python ~/lab_display.py --art-test
    Stay on one icon to edit:
        sudo ~/matrix-env/bin/python ~/lab_display.py --art-test rain
"""

import argparse
import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
import threading

from rgbmatrix import RGBMatrix, RGBMatrixOptions, graphics

from lab_art import PALETTE, SPRITES


# Editable settings

LOCATION = "Chicago"    # Any place name or ZIP code wttr.in 
WEATHER_REFRESH_SECONDS = 300 # How often to download new weather data (in seconds)
WEATHER_RETRY_SECONDS = 60 # Retry time after download fail
STALE_AFTER_SECONDS = 3600 # Older weather than this is drawn in gray
UNIT_SWITCH_SECONDS = 5 # How long till F/C temp unit swaps (in seconds)
ART_TEST_SECONDS = 4 # How long each icon is shown in --art-test (in seconds)
FONT_DIR = "/home/gene217/rpi-rgb-led-matrix/fonts" # Change the directory to whereever your font resides
BRIGHTNESS = 50 # Percent, 1 to 100

# Any pixel whose letter is missing from PALETTE is drawn in this bright
# magenta, this prevents the matrix from crashing if there is a typo
UNKNOWN_COLOR = (255, 0, 255)

# Short words shown next to the temperature for each icon.
LABELS = {
    "clear_day": "SUNNY",
    "clear_night": "CLEAR",
    "partly_day": "PT CLOUDY",
    "partly_night": "PT CLOUDY",
    "cloudy": "CLOUDY",
    "fog": "FOG",
    "rain": "RAIN",
    "snow": "SNOW",
    "storm": "STORM",
    "unknown": "NO DATA",
}

# wttr.in reports conditions as numeric weather codes. These sets sort the codes into the icon groups above. 
# Codes 113 (clear), 116 (partly cloudy), and 119/122 (cloudy/overcast) are handled directly in pick_icon().
FOG_CODES = {143, 248, 260}
RAIN_CODES = {176, 185, 263, 266, 281, 284, 293, 296, 299, 302, 305, 308, 311, 314, 353, 356, 359}
SNOW_CODES = {179, 182, 227, 230, 317, 320, 323, 326, 329, 332, 335, 338, 350, 362, 365, 368, 371, 374, 377}
STORM_CODES = {200, 386, 389, 392, 395}



# Setup

def load_fonts():
    #Loads the three fonts that the layout uses and returns them in a dictionary
    # This must be run before the matrix is created or the code crashes because the library wont have permission to read files in the home directory after the matrix starts
    fonts = {}
    for name, filename in [("big", "9x18B.bdf"), ("medium", "6x10.bdf"), ("small", "5x7.bdf")]:
        font = graphics.Font()
        font.LoadFont(f"{FONT_DIR}/{filename}")
        fonts[name] = font
    return fonts


def make_matrix():
    # Creates a matrix object with settings that work with a two changed 64x32 P2.5 panels on the SEENGREAT adapter and a Pi 4 model B.
    options = RGBMatrixOptions()
    options.rows = 32 # Height of one panel in pixels
    options.cols = 64 # Width of one panel in pixels
    options.chain_length = 2 # Two panels connected output-to-input
    options.gpio_slowdown = 2 # Slows the Pi 4's pin output so the panels can keep up
    options.led_rgb_sequence = "RBG" # This panel model has green and blue swapped
    options.brightness = BRIGHTNESS
    return RGBMatrix(options=options)


# Weather

def fetch_weather():
    # Download the current weather conditions from wttr.in and parse only the values the display uses
    # If download or parsing fails, an exception is raised
    url = f"https://wttr.in/{urllib.parse.quote(LOCATION)}?format=j1"
    request = urllib.request.Request(url, headers={"User-Agent": "lab-led-display"})
    with urllib.request.urlopen(request, timeout=10) as response:
        data = json.load(response)

    current = data["current_condition"][0]
    today = data["weather"][0]
    astronomy = today["astronomy"][0]
    return {
        "temp_f": int(current["temp_F"]),
        "temp_c": int(current["temp_C"]),
        "code": int(current["weatherCode"]),
        "high_f": int(today["maxtempF"]),
        "low_f": int(today["mintempF"]),
        "sunrise": astronomy["sunrise"], # Text like "07:12 AM"
        "sunset": astronomy["sunset"],
    }


def is_night(weather, now):
    # Decide whether to show night time version of the icons by comparing the current time with today's sunrise and sunset from wttr.in
    # If those times can't be read then an exception is raised and the values fall back to 6PM to 6AM as night
    try:
        sunrise = datetime.strptime(weather["sunrise"], "%I:%M %p").time()
        sunset = datetime.strptime(weather["sunset"], "%I:%M %p").time()
        return not (sunrise <= now.time() < sunset)
    except (KeyError, ValueError): #Fallback
        return now.hour < 6 or now.hour >= 18


def pick_icon(weather, now):
    #converts weather codes into readable names for the sprites
    if weather is None:
        return "unknown"
    code = weather["code"]
    night = is_night(weather, now)
    if code == 113:
        return "clear_night" if night else "clear_day"
    if code == 116:
        return "partly_night" if night else "partly_day"
    if code in STORM_CODES:
        return "storm"
    if code in SNOW_CODES:
        return "snow"
    if code in RAIN_CODES:
        return "rain"
    if code in FOG_CODES:
        return "fog"
    return "cloudy" # 119, 122, and any code not listed above


# Color gradient for the temperature values
# Written as: (degrees F, (red, green, blue)).
# A temperature between two gradient values gets a color blended between them and anything colder than the first gradient or hotter than the last one uses that end color.
TEMP_COLOR_STOPS = [
    (0, (150, 90, 255)), # Violet (super cold)
    (20, (60, 110, 255)), # Blue (very cold)
    (40, (60, 200, 255)), # Light blue (freezing)
    (60, (80, 230, 120)), # Green (mild)
    (75, (255, 220, 60)), # Yellow (warm)
    (90, (255, 120, 30)), # Orange (hot)
    (100, (255, 40, 30)),  # Red (very hot)
]


def temperature_color(temp_f):
    #Picks a temperature color from a smooth gradient from the list above
    #It uses two entries and blends both colors based on how close it is to the next entry
    # It uses the Fahrenheit value so the color stays the same when swapping between F and C
    first_temp, first_color = TEMP_COLOR_STOPS[0]
    if temp_f <= first_temp:
        return graphics.Color(*first_color)

    # Iterate through neighboring pairs of stops until a pair is found that temp_f falls between.
    for (low_temp, low_color), (high_temp, high_color) in zip(TEMP_COLOR_STOPS, TEMP_COLOR_STOPS[1:]):
        if temp_f <= high_temp:
            # fraction is 0.0 at the lower gradient and 1.0 at the upper gradient.
            fraction = (temp_f - low_temp) / (high_temp - low_temp)
            blended = [round(low + (high - low) * fraction)
                       for low, high in zip(low_color, high_color)]
            return graphics.Color(*blended)

    last_color = TEMP_COLOR_STOPS[-1][1]
    return graphics.Color(*last_color)


# Drawing

def draw_sprite(canvas, frames, frame_number, x0, y0, scale):
    # Draws one frame of the pixel art icon with its top left corner at x0, y0
    # Each pixel is a scalable square of LEDs
    frame = frames[frame_number % len(frames)]
    for row, line in enumerate(frame):
        for col, char in enumerate(line):
            if char == ".": #Blank pixel
                continue
            r, g, b = PALETTE.get(char, UNKNOWN_COLOR) #Pixel with color
            for dy in range(scale):
                for dx in range(scale):
                    canvas.SetPixel(x0 + col * scale + dx, y0 + row * scale + dy, r, g, b)


def text_width(font, text):
    # Measure how many pixels wide a string is for a given font
    # This allows the clock to be centered before it is displayed
    return sum(font.CharacterWidth(ord(c)) for c in text)


def render_frame(canvas, fonts, weather, weather_age, now, icon=None, bottom_text=None):
    #Render one complete frame onto the matrix (icon, clock, weather, and data lines)
    #weather_age is how many seconds old the weather data is and is used to gray out the wather when updates keep failing
    #icon and bottom_text are only used in --art-test to force a specific icon
    canvas.Clear()

    # Weather icon (uses all 32 pixel height and is on the left side of the matrix)
    if icon is None:
        icon = pick_icon(weather, now)
    draw_sprite(canvas, SPRITES[icon], now.second, 0, 0, scale=2)

    # Everything else that isnt the icon (right and middle side of the matrix)
    text_left = 34
    text_area_width = canvas.width - text_left

    # Clock. The colon is drawn every even second to blink (on the top of the matrix)
    hour = now.strftime("%I").lstrip("0")
    colon = ":" if now.second % 2 == 0 else " "
    clock = f"{hour}{colon}{now:%M}"
    am_pm = now.strftime("%p")
    total_width = text_width(fonts["big"], clock) + 2 + text_width(fonts["medium"], am_pm)
    x = text_left + (text_area_width - total_width) // 2
    x += graphics.DrawText(canvas, fonts["big"], x, 13, graphics.Color(255, 255, 255), clock)
    graphics.DrawText(canvas, fonts["medium"], x + 2, 13, graphics.Color(160, 160, 160), am_pm)

    # Temperature and weather condition (middle). The temperature shows F value for UNIT_SWITCH_SECONDS, then C for the same time, and then repeats.
    gray = graphics.Color(110, 110, 110)
    if weather is None:
        graphics.DrawText(canvas, fonts["medium"], text_left, 23, gray, LABELS["unknown"])
    else:
        temp_f_text = f"{weather['temp_f']}°F"
        temp_c_text = f"{weather['temp_c']}°C"
        show_celsius = (int(time.time()) // UNIT_SWITCH_SECONDS) % 2 == 1
        temp_text = temp_c_text if show_celsius else temp_f_text

        stale = weather_age > STALE_AFTER_SECONDS
        temp_color = gray if stale else temperature_color(weather["temp_f"])
        label_color = gray if stale else graphics.Color(180, 200, 220)

        graphics.DrawText(canvas, fonts["medium"], text_left, 23, temp_color, temp_text)
        widest_temp = max(text_width(fonts["medium"], temp_f_text),
                          text_width(fonts["medium"], temp_c_text))
        label_x = text_left + widest_temp + 6
        graphics.DrawText(canvas, fonts["medium"], label_x, 23, label_color, LABELS[icon])

    # Date and today's high and low if we have weather. (bottom of matrix)
    if bottom_text is not None:
        graphics.DrawText(canvas, fonts["small"], text_left, 31,
                          graphics.Color(255, 0, 255), bottom_text)
        return
    date_text = now.strftime("%a %m/%d").upper()
    x = text_left
    x += graphics.DrawText(canvas, fonts["small"], x, 31, graphics.Color(140, 140, 140), date_text)
    if weather is not None:
        high_low = f" H{weather['high_f']} L{weather['low_f']}"
        graphics.DrawText(canvas, fonts["small"], x, 31, graphics.Color(100, 100, 100), high_low)


# Art test mode

def find_sprite_lines():
    #Looks through lab_art.py and records which line each icon starts on
    art_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lab_art.py")
    lines = {}
    with open(art_path) as art_file:
        for number, line in enumerate(art_file, start=1):
            for name in SPRITES:
                if line.strip().startswith(f'"{name}":'):
                    lines[name] = number
    return lines


def run_art_test(matrix, fonts, sprite_lines, only_icon):
    #Shows the icons on the matrix panels with the normal layout but no icon name
    #Cycles through each icon in lab_art.py
    names = [only_icon] if only_icon else list(SPRITES)
    fake_weather = {"temp_f": 28, "temp_c": -2, "code": 0, "high_f": 34, "low_f": 21}
    canvas = matrix.CreateFrameCanvas()
    start = time.time()

    while True:
        index = int((time.time() - start) // ART_TEST_SECONDS) % len(names)
        name = names[index]
        bottom_text = f"{name} L{sprite_lines.get(name, '?')}"
        render_frame(canvas, fonts, fake_weather, 0, datetime.now(),
                     icon=name, bottom_text=bottom_text)
        canvas = matrix.SwapOnVSync(canvas)
        time.sleep(1 - (time.time() % 1))


# Main loop

# Newest weather data from the background thread and is stored as (weather, time_downloaded)
# This is to prevent the clock from stalling if the program is unable to download weather data
# Until the first download succeeds it will display NO DATA (None, 0.0) until a download works on startup
latest_weather = (None, 0.0)


def weather_worker():
    #Download weather data forever on a background thread
    #After success it waits WEATHER_REFRESH_SECONDS and after failure it waits WEATHER_RETRY_SECONDS while keeping old weather data
    global latest_weather
    while True:
        try:
            latest_weather = (fetch_weather(), time.time())
            delay = WEATHER_REFRESH_SECONDS
        except Exception as error:
            # Print messages will show up in jourtalctl -u lab-display
            print(f"Weather download failed: {error}", flush=True)
            delay= WEATHER_RETRY_SECONDS
        time.sleep(delay)




def run_display(matrix, fonts):
    #Redraw the normal display once per second forever and start the weather thread

    threading.Thread(target=weather_worker, daemon=True).start()
    canvas = matrix.CreateFrameCanvas()

    while True:
        weather, last_success = latest_weather
        render_frame(canvas, fonts, weather, time.time() - last_success, datetime.now())
        canvas = matrix.SwapOnVSync(canvas)

        # Sleep until the start of the next second so the clock ticks evenly.
        time.sleep(1 - (time.time() % 1))


def main():
    #Read the cmdline options, set up the matrix panels, and start either the normal display or tests
    parser = argparse.ArgumentParser(description="Lab clock and weather display")
    parser.add_argument(
        "--art-test", nargs="?", const="", metavar="ICON",
        choices=[""] + list(SPRITES),
        help="cycle through every icon, or hold one icon if a name is given")
    args = parser.parse_args()

    # Files have to be read before make_matrix(), because the library gives up permission to read your home folder once the matrix starts.
    fonts = load_fonts()
    sprite_lines = find_sprite_lines() if args.art_test is not None else {}
    matrix = make_matrix()

    if args.art_test is not None:
        run_art_test(matrix, fonts, sprite_lines, args.art_test or None)
    else:
        run_display(matrix, fonts)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass   # Ctrl+C exits and doesnt print traceback.