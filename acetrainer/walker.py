"""Walking in the city by clicking on the ground, along points where the player has walked before."""
from __future__ import annotations

import math

from acetrainer.lookout import heading, wrap
from acetrainer.pad import on_popup
from acetrainer.route import distance_to_segment
from acetrainer.streets import flat

FAR = 90.0              # never click further ahead than this
STRAIGHT = 8.0          # the straight line to the clicked place stays this close to the way
THERE = 5.0             # close enough to the end
AGAIN = 0.35            # seconds between clicks at least
STILL = 0.8             # seconds without moving after a click: the click did nothing
NEARER = 10.0, 0.0      # after clicks that did nothing: metres ahead on the way itself, as the straight line cut a corner
# then other places: degrees to the side, metres away. The far ones help when a railing hides the near ground.
OTHERS = ((40, 25), (-40, 25), (80, 25), (-80, 25), (0, 60), (60, 60), (-60, 60), (150, 40))
STUCK = 20.0            # seconds without getting nearer to the end
LEFT, RIGHT, TOP, BOTTOM = 0.18, 0.85, 0.16, 0.70       # part of the window without the game's own panels


SHORTEST = 5.0          # never click nearer to the character than this
NEAREST = 12.0          # nor than this, when the place itself is not on the screen
# The game turns the character by the angle to the clicked place. On a turn straight back that can fail for good: the
# character has no direction any more and is not drawn (seen live once). So it turns back in a small curve.
BACKWARDS, CURVE, CURVED = -0.995, 8, 15.0      # cosine of the angle, degrees to the side, metres


class Blocked(Exception):
    """It cannot get any further on this way."""


class Walker:
    def __init__(self, points, now, trace=None, side=1, lookout=None, close=0.0, patience=None):
        """side: which way round to turn back, 1 or -1. lookout: turns the camera to the way when standing still.
        close: this near to the end, a click that does nothing is the end as well: perhaps it opened the NPC's window.
        patience: clicks that may do nothing before it is Blocked.
        """
        self.close, self.short = close, False           # short: it ended that way
        self.patience = patience or 1 + len(NEARER) + len(OTHERS)
        self.side, self.lookout = side, lookout
        self.points, self.at, self.trace = points, 0, trace if trace is not None else []
        self.left = [0.0]
        for a, b in zip(points[::-1], points[-2::-1]):
            self.left.append(self.left[-1] + math.dist(a, b))
        self.left.reverse()                     # distance to the end from each point
        self.best, self.best_at = math.inf, now
        self.clicked_at, self.clicked, self.clicked_from, self.misses = -math.inf, None, None, 0
        self.last, self.moved_at = None, now
        self.clicks, self.size = 0, (1008, 729)

    def step(self, state, view, pad, now):
        """Returns True when it stands at the end. Raises Blocked."""
        pos = state.pos
        moving = self.last is not None and flat(pos, self.last) > 1
        if moving or self.last is None:
            self.moved_at = now
        self.last = pos
        self._progress(pos, now)
        end = self.points[-1]
        if flat(pos, end) <= THERE and self.at >= len(self.points) - 1 - THERE:
            return now - self.moved_at > 0.25           # wait until it stands still
        if now - self.clicked_at < AGAIN:
            return False
        target = self._ahead(pos)
        if moving:
            if self.clicked and flat(target, self.clicked) < 15:
                return False                            # already on its way there
        elif self.clicked_at == -math.inf:
            if not self._look_at(target, pos, view, pad, now):
                return False
        else:
            if now - max(self.clicked_at, self.moved_at) < STILL:
                return False
            if flat(pos, end) <= self.close and flat(pos, self.clicked_from) <= 3:
                self.short = True
                return True
            if not self._look_at(target, pos, view, pad, now):
                return False
            self.misses = 0 if flat(pos, self.clicked_from) > 3 else self.misses + 1
            if self.misses >= self.patience:
                raise Blocked()
        self._click(state, target, view, pad, now)
        return False

    def _look_at(self, target, pos, view, pad, now):
        """The game turns the camera only while walking. The way is easier to click when it lies ahead."""
        if not self.lookout or flat(target, pos) < SHORTEST:
            return True
        wanted = heading(target[0] - pos[0], target[2] - pos[2])
        return self.lookout.turn(wrap(wanted - heading(view.m[2], view.m[10])), view, pad, now)

    def _progress(self, pos, now):
        ahead = range(self.at, min(len(self.points), self.at + 13))
        near = min(ahead, key=lambda i: (flat(self.points[i], pos) + abs(self.points[i][1] - pos[1]), -i))
        if flat(self.points[near], pos) < 25:
            self.at = near
        left = self.left[self.at] + flat(self.points[self.at], pos)
        if left < self.best - 5:
            self.best, self.best_at = left, now
        elif now - self.best_at > STUCK:
            raise Blocked()

    def _ahead(self, pos):
        """The furthest point that can be reached in a straight line without leaving the way."""
        best = self.points[min(self.at + 1, len(self.points) - 1)]
        if flat(pos, self.points[self.at]) > 2 * STRAIGHT:
            return self.points[self.at]                 # not on the way yet
        for j in range(self.at + 1, len(self.points)):
            p = self.points[j]
            if flat(pos, p) > FAR or any(distance_to_segment(q, pos, p)[0] > STRAIGHT
                                         for q in self.points[self.at + 1:j]):
                break
            best = p
        return best

    def _on_way(self, pos, ahead):
        """The first point of the way from here on that is this far ahead, and not too near to click."""
        points = self.points[self.at:]
        return next((p for p in points if flat(p, points[0]) >= ahead and flat(p, pos) >= SHORTEST), points[-1])

    def _click(self, state, target, view, pad, now):
        self.size = pad.size() or self.size
        pos, on_way = state.pos, self.misses <= len(NEARER)
        if on_way and self.misses:
            target = self._on_way(pos, NEARER[self.misses - 1])
        dx, dz = target[0] - pos[0], target[2] - pos[2]
        length = math.hypot(dx, dz) or 1.0
        if on_way:
            side, reach = 0, max(length, SHORTEST)
            if (dx * state.dir[0] + dz * state.dir[2]) / length < BACKWARDS:
                side, reach = CURVE * self.side, min(reach, CURVED)
        else:
            side, reach = OTHERS[self.misses - 1 - len(NEARER)]
        a = math.atan2(dx, dz) + math.radians(side)
        goal = (pos[0] + math.sin(a) * reach, pos[1] + (target[1] - pos[1]) * min(1.0, reach / length),
                pos[2] + math.cos(a) * reach)
        spot, going = view.project(goal), target
        if on_way:
            share = 0.9
            while not self._free(spot) and share * reach >= NEAREST:        # as far that way as can be seen
                going = tuple(p + (g - p) * share for p, g in zip(pos, goal))
                spot, share = view.project(going), share - 0.1
        if not self._free(spot):
            spot, going = self._towards(state, a, view), target
        self.clicked, self.clicked_at, self.clicked_from = going, now, pos
        self.clicks += 1
        self.trace.append((round(now, 1), *(round(v) for v in pos), *(round(v, 2) for v in state.dir[::2]),
                           round(target[0]), round(target[2]), round(self.left[self.at]), self.misses,
                           *(round(v, 3) for v in spot)))
        pad.click(*spot)

    def _free(self, spot):
        return spot and LEFT <= spot[0] <= RIGHT and TOP <= spot[1] <= BOTTOM and not on_popup(spot, self.size)

    def _towards(self, state, angle, view):
        """The place is not on the screen: the free part of the screen that leads most nearly that way."""
        pos, best, score = state.pos, (0.5, 0.4), math.inf
        for i in range(12):
            for j in range(10):
                x, y = LEFT + (RIGHT - LEFT) * i / 11, TOP + (BOTTOM - TOP) * j / 9
                p = view.on_ground(x, y, pos[1])
                if p is None or not NEAREST <= flat(p, pos) <= FAR or on_popup((x, y), self.size):
                    continue
                along = (p[0] - pos[0]) * state.dir[0] + (p[2] - pos[2]) * state.dir[2]
                if along / flat(p, pos) < BACKWARDS:
                    continue
                off = abs((math.atan2(p[0] - pos[0], p[2] - pos[2]) - angle + math.pi) % (2 * math.pi) - math.pi)
                if off < score:
                    best, score = (x, y), off
        return best
