# Access card and city trip: design

Status: approved 2026-12-29 and built (version 0.3). Tested in a fake city only; the first real run is still to come.

## Why

The training map (9011) needs an access card that lasts 3 hours. When it ends, the game pushes the player to the
city and training stops. The app should use the next card, walk to the NPC, enter the map again and fly to the spot.

## Measured on the live client, 2026-12-29

One trip done by hand, recorded with `spike/city.py`, window 1008 x 729.

| | |
|---|---|
| Map numbers | training 9011, city 1051 (1052 is the other city map, not seen yet) |
| Reading in the city | works without a gap; the ship's position and direction follow the character |
| Arrival in the city | 851, 307, 5269 on this trip; the player says it can be at other places too |
| Walking | left click on the ground; about 125 units per second; stops at the clicked place |
| Way to the NPC | about 690 units, 10 clicks, ends near 1214, 374, 5625 |
| Camera | swings round behind the character while walking (also in the ao-4.6 source, `CCamera::SetCamMove`) |
| Camera | read from memory (`game.py`, `Camera`; view matrix at +80), so the app works out exactly where to click. Not yet tried in the city |
| Click to direction, without the camera | a simple camera model predicts the walking direction of 9 clicks within 11 degrees, within 13 when it had not seen the click |
| Entering | about 0.1 seconds after the double click at the NPC; appears at 800, 1000, 9440 on map 9011 |

## What it does

1. **Notice.** With "Use the next access card" ticked, when the map number becomes a city with a recorded trip, the app
   beeps and counts down 10 seconds. F10 cancels, for when the player went to the city on purpose. A city without a
   recorded trip: stop and beep.
2. **Supply panel.** It presses Enter, which is the same as the tick (since 0.7.1; before, it repeated the player's click).
3. **Walk.** The character can appear at different places. The app goes to the nearest point of any recorded way, then
   takes the shortest way to the NPC over all of them. It follows it like a flight route: click on the ground towards a point a little further
   along, look which way the character really went, correct the next click.
4. **At the NPC.** It repeats the clicks and keys from there: use the card, open the NPC, choose the map.
5. **Check.** The map number must become the route's map within 20 seconds. If not, it walks back to the NPC place if
   needed and repeats step 4, 3 tries in all (6 for clicks that miss the NPC), then stops and beeps. The same happens when the cards run out.
6. **Fly.** It flies the route to the spot, like after a death.

**Changed in 0.7, after a review with the user:** the order is supply panel, card, walk, NPC, map, whatever the order in
the recording was. If the character walks when the card is clicked, the bag was not open: 3 tries, then the walk. At
the NPC the card is only used if that did not work, or again after the map did not open (not the last card). A trip in
which no card was used only adds a way. A flight that is part of the training goes on if the ship was gone for less than
a minute.

**Changed in 0.9:** the card is found by reading the bag, so the clicks on it in a recording are no longer used. It is
matched by name, in any cell; the bag is opened with I and scrolled with the wheel. After the double click the card must
be gone or worn; if another item changed instead, it stops without a second try. The number of cards is read every 2
seconds, and a tick box replaces the typed number. Places in memory: `acetrainer/bag.py`.

**First live run, 2026-12-30 (0.9):** one whole trip worked: card found in cell 53 and used, walk, NPC, map, flight to
the spot. On a second trip the ship object kept the direction (0, 0, 0) near the NPC: the character was not drawn any
more, only its name, and the app refused to read it. Since 0.9.1 such a character is read; the app goes on at the NPC.
The likely trigger is a turn straight back (the 4.6 source takes the arc cosine of a number that can be a little below
-1), so the app now turns back in a small curve. Not proven. In fast flight turns the up direction is shorter than 1
(0.40 seen), which was wrongly refused as well.

**Changed in 0.9.2 (asked for by the user):** before walking, the wheel moves the camera back to 100 m or as far as the
game allows, and a right drag turns it to the way whenever the character stands still. While it walks the game turns the
camera itself. The 4.6 source resets the zoom on every arrival (`CharacterChild.cpp`, `_NCITYIN`), so the app had walked
with a closer camera than the player who recorded. Normal mouse only, no memory writes; it looks at the camera after
each movement (`lookout.py`). At the NPC, a camera that looks from another side is turned instead of walking away and
back; the zoom no longer matters there. In the fake city with a close camera: at most 17 clicks and never stuck, before
up to 87 clicks and 8 times stuck in 28 trips.

**Changed in 0.9.3, after the second live test:** Esc without an open window opens the game's settings, which then take
all clicks. The app no longer presses it on every doubt: only when clicks do nothing twice in one place, or on a stretch
just walked, and again after 3 more clicks without effect. A walking click can hit the NPC and open the warp shop before
the end of the way: within 20 units of the end, a click without effect now counts as arrived, and the NPC click and the
map double click follow, which work whether the shop is open or not. Start is the Home key, as F9 is the game's settings.

**Changed in 0.9.5, after the third live test:** the user reports that everything works, but that opening the training map
at the warp shop is unreliable. No report of a failed try yet, so the cause is not proven. The app cannot see whether the
shop is open: it double-clicked the map 1 second after the NPC, and if that did nothing it waited 20 seconds, walked 100
units away and came back. Now it gives the shop 2 seconds, and if the map has not changed after 5 more, it clicks the NPC
and the map again from the same place, twice, before it walks away. Copy report now says where the NPC was clicked. If it
stays unreliable, the next step is to read the shop window (`CINFCityWarp`) from memory, like the bag.

**Changed in 0.9.6 (asked for by the user):** the app walks with the camera above the character, looking down by about 80
degrees, so that walls, railings and people hide less of the ground. It is a right drag up or down, as a player does it; no
memory writes. In the 4.6 source the game allows it (`CCamera::RotationLocal3X`, `ANGLE_X_DOWN`) and keeps the tilt while
walking (`SetCamMove`). Less of the way ahead is on the screen, so each click goes as far as can be seen. At the NPC the
camera goes back to the recorded side and steepness, because the NPC is only known to be somewhere on the recorded line of
sight. Where the character gets stuck, for example under a roof, the app changes to the normal view and back. If the shop
opens so late that the double click makes the character walk, it now clicks again from there. Fake
city with 45 obstacles, 60 trips, the same code with the normal view and from above: 337 and 173 clicks that did nothing,
16 and 2 times blocked, 2 and 0 trips failed; 60 degrees is worse than 80. After a click without effect it now goes back
onto the recorded line instead of trying the same direction again. Not run live yet.

## Recording a trip

The player presses "Record city trip" on arrival, does the trip once by hand, and it ends by itself on the training
map.

- Trips are added together into a street map for each city map: ways that pass within 10 units of each other, at the
  same height, are joined. So one longer walk through the main streets, ending at the NPC, can cover many arrival
  places. It never forgets a way unless the player deletes the city's trips.
- When it arrives somewhere far from every known way, it walks straight towards the nearest one. If a wall stops it,
  it tries a little to each side, then stops, beeps and shows the place, so the player can record a trip from there.
- The clicks at the NPC are taken from the newest trip.

- A click that makes the character walk becomes part of the way. Every other click or key (I, Enter, Esc) becomes an
  action at that place, with its pause. No other key is looked at.
- Clicks are saved as places in the game window. With another window size they are not repeated (since 0.9.7 only a
  matter when the shop cannot be read).
- The card may be in any cell (since 0.9).

## Stairs, walls and railings

The two cities are built differently, so each has its own street map and needs at least one recorded trip. In 1051 the
recorded trip climbs stairs from height 303 to 374.

- The app does not know where walls are. It knows where the player has walked, and stays there.
- No cutting corners: it aims at the furthest point ahead that keeps the straight line within 8 units of the recorded
  way. On long straight parts that is far, at a bend or on stairs it is near.
- It never joins or changes ways across a height difference of more than 10 units, so it does not try to climb a wall
  to a street above it.
- The game ignores clicks on steep things such as walls and railings (ao-4.6 `CharacterChild.cpp`, normal.y > 0.7). If
  the character does not move after a click, the app clicks nearer to the character on the same way, then a little to
  the side.

## Arrival places

The ao-4.6 server does not pick any point at random: it goes through a fixed list of arrival points
(`FieldMapProject.cpp`, `GetRandomWarpTargetEventIndex`). The live server may differ, so the app writes down every
arrival place it sees, for Copy report.

## Changed in 0.9.7: the warp shop is read

The recorded click on the NPC was a guess: she moves, and the camera stands differently each time. Now the app reads (measured live on
2026-12-30, `acetrainer/shop.py`):

- which objects of the city open a shop, and where they stand (a shop has several; the warp shop has three),
- which object is under the cursor, so nothing is clicked before the game itself says it is the shop,
- whether a shop is open, and whether it is the warp shop; another one is closed with Esc,
- the list: map numbers, its place on the screen, scrolling, the chosen entry.

The nearest shop to the end of the recorded way is tried first. The map is found by the number of the route's map. The
double click comes only after a single click has made the entry the chosen one. If the map is not in the list the app stops;
it never falls back to a blind click then. If the shop cannot be read or pointed at, the recorded clicks are used as before.

Checked live without the last double click: 6 of 6 openings from five camera views, right entry chosen each time.

## Limits

- It uses cards until none is left in the bag, then it stops.
- It does not buy cards. The only thing it pays for is the supply panel, whose price it cannot read.
- It cannot see windows or menus, except the bag and, since 0.9.7, the shops. It knows only the map number and whether the character moved. If a click meant for the
  NPC makes the character walk, it missed. It then goes back 100 units and returns, so the camera stands as recorded,
  and tries another distance along the recorded line of sight.
- When clicks do nothing, a window may be open; see "Changed in 0.9.3".
- Other players or shops standing in the way can catch a click. If the character does not move, it clicks elsewhere;
  after 60 seconds without progress it stops and beeps.
- The game must stay in front. No writes to the game's memory.

## Approaches

| | Trade-off | |
|---|---|---|
| A. Recorded way with correction, recorded clicks at the NPC | Copes with a turned camera and a different start; the card must stay in its slot | **Suggested** |
| B. Repeat all recorded clicks blindly | Smallest; one different camera angle and every later click is wrong | |
| C. Read inventory, NPC and menus from memory | Copes with a moved card; much more to measure | the bag only, since 0.9 |

## Checks

A fake city that walks like the measured one, with walls, a camera, an NPC, a card stack and a clock for the card: normal
trip, arrival on, near and far from the known ways, arrival behind a wall or on another level, stairs with
railings, two trips joined at a crossing,
turned camera, start a little off, a blocked click, a missed NPC, no cards left, another window size, F10 in every
step, the time running out while dead or on the way back. The hand-made trip above is used as test data.
On the real game: one trip watched by the player before it is left alone.
