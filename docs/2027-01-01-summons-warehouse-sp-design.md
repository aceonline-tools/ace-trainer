# Summons, warehouse and enemy strategy points: design

Agreed with the player on 2027-01-01. A and B are built in 0.20.0, C is not. What is marked "source" comes from the 4.6 source and has
to be checked on the live game.

Order of work: A, B, C. The player can send the live state of each (a summon, a full bag, an enemy SP) only when it happens.

## A. Summon dialog while farming

- The leaders of the nation call players to the war. A box with a countdown opens, several times, with changing text. While it
  is open the gear cannot fire.
- The app sees that the box is open, presses Esc, and goes on. It never accepts. Always on, no tick box.
- Esc only while the box is really open: with nothing open it brings up the settings of the game.
- Live: the open boxes are in the vector at +232 of CINFWindow. A real summons has not been seen yet.
- The countdown to the end of the game (kind 61) is one of these boxes. It is left alone, as Esc would take it back.

## B. SPI is full

- Bag and warehouse hold at most 2,000,000,000 SPI each. Each character of the account has its own warehouse (4 characters:
  8,000,000,000). All of them are filled.
- At 1,900,000,000 in the bag: portal item to the city, warehouse, deposit, back to farming. 50,000,000 stay for fees.
- Each warehouse gets only what still fits, as the game refuses more than that.
- All full: one beep, farming goes on for the items, and the app does not go to the city for this again until there is room.
- Tick box.
- The warehouse window has one tab per character, and a deposit goes to the tab that is open. Live: all four open. If one does
  not, it is left out.
- Live: a click on a clerk only counts from within 50 m and where no player is under the cursor. From straight above a roof
  hides them, so the camera looks down by 25 to 50 degrees there.

## C. Enemy strategy point (SP)

- Only the SP of the enemy. Allied ones are ignored. Each time it is on another map. Attending gives the SP Points that pay
  for the access cards, so it goes before farming.
- Steps: stop farming, portal to the city, take the access card off so that its time stands still, warp shop to the nearest
  map of the own nation, fly through the gates to the SP map, wait, back to the city, card on, back to farming.
- The app only waits there. It does not fire.
- Killed on the SP map: do NOT respawn. A respawn leads to the map before, and on the way back the gear is easy prey. It lies
  there until the SP is destroyed or has run out, then goes to the city. The app's normal Esc after a death has to be off here.
- Killed on the way, before the SP map (my default, not discussed): respawn and try once more, then give up and go back to
  farming.
- Tick box.
- Source: everybody of both nations on the SP map gets the reward when it ends, without having done damage, also as a wreck.
  The one or two maps before it count as well.

Parts, each tested live before the next:
1. Read whether an enemy SP is up, on which map, and when it ends.
2. Gates: read those of the current map and where they lead from the game's memory, and find the way from a map of the warp
   shop. Most map files are scrambled, so they are no source for it.
3. Take the card off and on. Live: dragging it from its place beside the character onto a cell of the bag takes it off.
4. Fly through a chain of gates. It flies straight, as it does now, without going round obstacles.
5. Wait alive or as a wreck, notice the end and the reward, go to the city.
6. The whole round.
