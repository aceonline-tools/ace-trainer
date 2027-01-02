# AceTrainer

Flies your gear back to the training spot along a route you recorded. Windows, 64-bit SkyClient.

    pip install PySide6
    python run.py

Or without Python: run `build.bat` once on a Windows PC that has it, then start `dist\AceTrainer.exe`. That one file can be
copied to another PC. A guide in Vietnamese: `HUONG_DAN.md`.

First time: the Setup tab shows the steps one by one. Your character ID and one route are needed. After that, only the Train tab and one button.

| Key | What it does |
| --- | --- |
| F7 | Moves the spot here: a new route that ends where the ship is now |
| F8 | Starts recording a route, and saves it. At the spot of the chosen route it makes that one longer |
| Home | Start (F9 opens the game's settings) |
| End | Stops everything. F10 does too, but it also opens a panel of the game |

All but End only count while the game is in front.

Start flies to the end of the chosen route, or stays there if you are within 500 m. From then on:

- When the gear dies, it waits 8 seconds, presses Esc and flies back. If several routes on that map end at the same
  spot, it takes the nearest. After too many deaths in a row it stops; 5 minutes of hunting start the count again.
- When the time runs out and the game pushes you to the city, it accepts the supply panel with Enter, finds an access
  card in the bag and uses it, walks to the warp shop, goes back in and flies the route. If the map does not open, it tries again at the NPC (3
  tries). If the bag, the settings, the friends, the character or the missions are open in the game, it closes them with Esc
  before it clicks, and clicks nothing in them. With no cards left it buys one if that is ticked, else it stops and beeps. "Access cards" on the Train tab turns
  this off.
- When the game asks something in the middle of its window, such as the summons to a war, it closes that with Esc, as the gear
  cannot fire meanwhile. It never accepts anything. It leaves the countdown alone that comes when you quit the game.
- When the bag is nearly full of SPI, it can take it to the warehouse (off at first, see below).
- When the ship cannot be read for a moment on the way (up to a minute), it flies on afterwards.

Moving the spot (Setup tab, "Route to your spot"): the old route is always kept, and the new one is chosen.

- A little: land at the new place and press F7. The new route leaves the old one just before the nearest place and goes
  straight to the new spot, so there must be no hill in between; the app says how long that piece is. The end is put 100 m
  above a landed gear. The app flies such a route up to 60 m from its end, other routes up to 200 m.
- Further: press F8 within 300 m of the old spot, fly to the new one, press F8 again.

The button "More" next to the route renames and deletes it. "Export" writes the chosen route to a file, "Import" reads one, for example on another PC. The file has the name of the
route, its nation, the map and its points, nothing about you.

The app sees by itself whether your character is BCU or ANI; step 1 of the Setup tab shows it. A route belongs to the nation
of the character that recorded it, and the lists only have the routes of your character's nation. Routes from before 0.23
count as BCU. Each nation keeps its own chosen route. If the nation cannot be read, all routes are listed. ANI has not been
tried on the live game yet.

Moving the mouse or pressing other keys does not stop a flight. After it arrives, move the mouse to take over (not while
it farms: then only End stops it). Keep the game in front: it takes no keys and clicks otherwise, and the app waits with
"Click into the game". If Windows runs in a virtual machine, this only counts inside of it: the computer around it is free
for other programs. Training is off each time the app starts.

Farm only on maps where the server allows it: those that need the access card.

"Land and fire (A-gear)" on the Train tab farms at the spot, from the ground. It is off at first. At the end of the route:

1. It presses C to land. The game only lands from less than 180 m above the ground, so while C does nothing it circles down
   by 120 m before each new press. The route has to end above ground where the gear can land.
2. It zooms out (1,000,000 m at first). From that far everything in view is in the middle of the picture, where it keeps
   the cursor.
3. It switches Tấn Công Toàn Diện on and waits until the game lists it as in use, as a second press would switch it off.
   If it ends, it is switched on again.
4. It fires with the left and the right mouse button, for the weapons you chose, until End, a death, or the end of the time.
   The game warms a weapon up while its button is down and cools it while it is up, but looks at the button only when the
   next shot may come. So for a weapon with heat the app reads the time since its last shot every 4 ms, and has the button
   down only from 20 ms before the next one. The Rantea then fires as fast as with the button held down (28 shots a second)
   and does not get hot. The presses are 10 pixels apart by turns, as Windows makes a double click of two at one place,
   which does not fire. If a weapon still gets hot, because it does so very fast or the PC shows less than about 40 pictures
   a second, it fires in bursts: it lets go when 30 % of its fire is left, and goes on when another quarter is back.
   The game itself fires the right one only at what is in its range. If a weapon goes on firing after its button was let
   go, because a panel of the game took that click, the cursor leaves the window for a moment: then the game looks at the
   buttons again.

Meanwhile it uses what is ticked: an ammo box when a weapon is down to 15 % of its shots, and Chống VK cao cấp whenever it
can be used again. All of them have to be on a quick slot, on any page; it turns the pages with Tab. The tab shows the key
of each. Repair and SP kits are left to the pet: "Pet" switches its two sockets on (auto skills, auto supplies) if they are
off. Their keys switch them off as well, so they are only pressed while the game shows that they are off.

The game locks on to the nearest mob in front and keeps it until it is dead, even if it is too far away or behind a hill.
The app leaves a mob that no shot hurts after about half a second of fire, and turns the gear to one that it can kill
soonest: for that it moves the cursor aside for a moment, presses Shift, and moves it back when the gear points the right
way. A mob that stands still behind something is left alone for five minutes. The game gives the items of a mob to whoever
did the most damage to it, not to who fired last. So with "Take mobs other players are shooting" ticked, the app also fires
at those, leaves one that it cannot win any more, and leaves one it has won already if somebody else is about to finish it.
Without the tick it leaves the mobs that others were first at. The window shows how many mobs were killed, and how many of
them were won or lost. If no mob is hurt for a minute, it says so: the spot is a bad one then. Choose an open place, not one
next to a rock. The siege skill is switched off by the app to change a weapon or to take off, as the game allows neither
while it is on.

"Left button" and "Right button" list the weapons you wear and those in your bag, with their names and shots as the game
has them. If you choose one from the bag, it is put on after landing: the app opens the bag and double-clicks it.

"Status on the game" is a small text above the game window. It is a separate window that clicks go through; nothing is
drawn inside the game. It needs the game in a window or borderless; exclusive full screen hides it.

While training is on, it also shows the SPI and the WP in your bag, for example `SPI 1.9B (+12.3M)     WP 2.1M (+3.3K)`. WP is
the sum of all boxes (`Hộp 3WP`, `Hộp 30WP`, `Hộp 300WP`). In brackets: what came in while farming since you pressed
Start. Fees and the warehouse do not change that. K is thousand, M million, B billion; the rest is cut off, not rounded.
Below it: when you pressed Start, by the PC's clock, and how long ago that is: `Started 10:47     2 h 05 min`.

It also shows missiles aimed at you, even when training is off. Each attacker with missiles in the air gets a label at
the game's own warning arrow, or under the attacker if it is in view: distance and seconds until the hit of its most
urgent missile, and how many (×3). The colour follows that distance: green from 1000 m, over yellow to red at 100 m.
Without seconds it is not heading for you at that moment. Labels that would cover each other become one. If the game's camera cannot be read, one line in the status text shows the same with the direction in
words. "Off" hides all of it. It does not dodge. Normal bullets are not shown.

In the city it never clicks right of the middle at the height where the game shows its check-in message, as that has a
button that spends DP.

The app knows the way in both cities, BCU and ANI, as they are since the game's update of 2026-12-30: from anywhere on the
round place to the warp shop, along a circle that leaves out the things in its middle. There is nothing to set up or record.
If the character gets stuck, the app stops and beeps: walk a little by hand, then press Home.

At the warp shop it points at a part of the shop, checks in the game's memory that the cursor is really on it, clicks, and
waits until the shop is open. The game itself keeps a table of what can be clicked in that window and which map it belongs to
(the window of the update of 2027-01-01), so the app finds the training map by its number and clicks the end of its row,
never the star beside the name. Dear maps ask "Bấm lần nữa" (click again), so it clicks a second time after 0.7 seconds
unless the window is gone by then. If the shop does not have the map, it stops. If the city's windows and shops cannot be read for 10 seconds (after a game
update), it stops and clicks nothing.

Access cards: it reads the bag from the game's memory, so a card can be in any cell, and the Train tab shows how many
are left. It knows them by name ("Vào Map Cho Phép Auto", any duration). It opens the bag, scrolls to the first card,
double-clicks it and checks that the card is gone. If the double click changed another item instead, it stops at once.
The whole bag window must be inside the game window. 

"Buy one when the bag has none" is off at first. Then, only when there is no card in the bag and none in use, the app opens
the shop behind the game's `Cửa Hàng` button (bottom right), without walking anywhere, types "auto" in its search box and
buys one 3 hour card for 2 SP Points. The item, its price, what it is paid with and how many are read from the game's
memory, and before each click the game itself has to report the right button or tile under the cursor. So it confirms only
exactly one card for at most 2 SP Points, never DP or anything else. Once the game has been told to buy, it does not try a
second time: if no card comes, it stops and beeps. With fewer than 2 SP Points it stops as well. Tried live up to the last
click, which confirms the purchase; only with the game window at 1008 x 729.

"Take it to the warehouse when nearly full" is off at first. Bag and warehouse hold 2,000,000,000 SPI each, and each
character of the account has its own warehouse. At 1,900,000,000 in the bag the app stops firing, uses a portal item, walks
to the warehouse, fills the warehouses one after the other, and goes back to farming with the access card in use or the next
one. 50,000,000 stay in the bag; each deposit costs 30 SPI. It types the amount and presses Enter only when the game's memory
shows that very amount in that very question. If the SPI does not move then, it does not try again on that trip. Whatever
goes wrong there, it goes back to farming, beeps, and tries again after an hour. Once all warehouses are full it beeps and
farms on for the items. It needs a portal item in the bag and "Access cards" ticked. If the time of the card runs out with the
bag that full, it uses that trip.

In the city it uses the game's own camera controls: the wheel to move the camera back after arriving, and the right
mouse button to look down from above while walking, so that less hides the ground, and to turn the camera towards the way
when the character stands still.

The far view while farming is made by changing how the game draws its picture: up to eight numbers of its camera
(`acetrainer/zoom.py`). It is held only on the ground while farming, and the normal view comes back afterwards; if the app
was killed meanwhile, at its next start. Everything else only reads the game's memory; it steers with normal mouse and
keys. If the game complains, untick "Land and fire"; there is no way around that here. Many servers ban bots and changes
to the game.

Routes and settings are in `%APPDATA%\AceTrainer`. "Copy report" copies what happened, without your ID.

Tests: `python -m unittest tests.test_route tests.test_flight tests.test_game tests.test_worker tests.test_return
tests.test_city tests.test_farm tests.test_shop tests.test_bag tests.test_threats tests.test_window tests.test_zoom
tests.test_prey tests.test_questions tests.test_store`

All measured addresses and offsets of the client: `data/skyclient_dx11_addresses.json`. The app does not use this file. If an
update of the game moves the addresses in the exe, the app finds them again by the class names. If it changes the inside of an
object, that has to be measured again.
