# AceTrainer

Flies your gear back to the training spot along a route you recorded. Windows, 64-bit SkyClient.

    pip install PySide6
    python run.py

First time: the Setup tab shows the steps one by one. Your character ID and one route are needed; the city trips are
only for access cards. After that, only the Train tab and one button.

| Key | What it does |
| --- | --- |
| F7 | Records a city trip, or gives it up |
| F8 | Starts recording a route, and saves it |
| Home | Start (F9 opens the game's settings) |
| F10 | Stops everything |

All but F10 only count while the game is in front.

Start flies to the end of the chosen route, or stays there if you are within 500 m. From then on:

- When the gear dies, it waits 8 seconds, presses Esc and flies back. If several routes on that map end at the same
  spot, it takes the nearest. After too many deaths in a row it stops; 5 minutes of hunting start the count again.
- When the time runs out and the game pushes you to the city, it accepts the supply panel with Enter, finds an access
  card in the bag and uses it, walks to the warp shop, goes back in and flies the route. If the map does not open, it tries again at the NPC (3
  tries). With no cards left it stops and beeps. "Access cards" on the Train tab turns this off.
- When the ship cannot be read for a moment on the way (up to a minute), it flies on afterwards.

Moving the mouse or pressing other keys does not stop a flight. After it arrives, move the mouse to take over. Keep the
game in front. Training is off each time the app starts.

"Status on the game" is a small text above the game window. It is a separate window that clicks go through; nothing is
drawn inside the game. It needs the game in a window or borderless; exclusive full screen hides it.

It also shows missiles aimed at you, even when training is off. Each attacker with missiles in the air gets a label at
the game's own warning arrow, or under the attacker if it is in view: distance and seconds until the hit of its most
urgent missile, and how many (×3). The colour follows that distance: green from 1000 m, over yellow to red at 100 m.
Without seconds it is not heading for you at that moment. Labels that would cover each other become one. If the game's camera cannot be read, one line in the status text shows the same with the direction in
words. "Off" hides all of it. It does not dodge. Normal bullets are not shown.

City trips: record one in each city. More trips from other arrival places make it surer.

At the warp shop it points at a part of the shop, checks in the game's memory that the cursor is really on it, clicks, and
waits until the shop is open. It finds the training map in the list by its number, scrolls to it if needed, clicks it once,
and double-clicks only when the game shows it as chosen. So its place in the list and the size of the window do not matter.
If the list does not have the map, it stops. If the shop cannot be read (after a game update), it repeats the clicks of the
recorded trip instead, and then the game window must have the same size as in the recording.

Access cards: it reads the bag from the game's memory, so a card can be in any cell, and the Train tab shows how many
are left. It knows them by name ("Vào Map Cho Phép Auto", any duration). It opens the bag, scrolls to the first card,
double-clicks it and checks that the card is gone. If the double click changed another item instead, it stops at once.
The whole bag window must be inside the game window. Of the other game windows it sees only the shops.

In the city it uses the game's own camera controls: the wheel to move the camera back after arriving, and the right
mouse button to look down from above while walking, so that less hides the ground, to turn the camera towards the way when
the character stands still, and, only when it repeats recorded clicks, back to the recorded view for the NPC.

The Camera tab changes the view: field of view, distance (60 m is the game's own, up to 10,000,000 m) and angle (88°
looks straight down). Moving a slider ticks it. Distance ticks Angle too, so zooming out looks down on the ship; untick
Angle to look from behind. What is ticked is remembered and comes on by itself once you are in the game, also without
Start. It pauses in the cities, because walking there needs the game's own view. "Back to normal view" also repairs a
view that was left changed because the app was killed. Aiming and the game's warning arrows still belong to the game's
own camera, so at long distances aiming is off and the arrows sit near the middle.
Do not hold a view with another tool at the same time.

Everything but the Camera tab only reads the game's memory; it steers with normal mouse and keys. The Camera tab writes
up to eight numbers of the game's camera while something is ticked (`acetrainer/zoom.py`). If the game complains, untick it
all; there is no way around that here. Many servers ban bots and changes to the game.

Routes, trips and settings are in `%APPDATA%\AceTrainer`. "Copy report" copies what happened, without your ID.

Tests: `python -m unittest tests.test_route tests.test_flight tests.test_game tests.test_worker tests.test_return
tests.test_city tests.test_shop tests.test_bag tests.test_threats tests.test_window tests.test_zoom`

All measured addresses and offsets of the client: `data/skyclient_dx11_addresses.json`. The app does not use this file.
