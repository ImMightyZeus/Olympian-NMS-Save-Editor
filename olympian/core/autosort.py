"""Auto-sort a technology grid: supercharged cells for the chosen priorities, then the best adjacency.

Only moves pieces inside the same grid (nothing is created or removed). The score uses the game's own rules
(techstats): supercharge, adjacency and how each stat adds up.
"""
from __future__ import annotations

import math

from . import techstats as T

PRIORITIES = {
    'hyperdrive': ['Ship_Hyperdrive'],
    'shield': ['Ship_Armour_Shield'],
    'pulse': ['Ship_PulseDrive', 'Ship_Maneuverability'],
    'damage': None,                       # the weapon that gains most (recommended to the user)
}
WEAPON_PREFIX = 'Ship_Weapons'
W_PRIORITY = 1000.0
PAIR_BUDGET = 60000         # two-piece trials per search: keeps big grids to a few seconds, same result every run


def families(grid: T.Grid) -> dict[str, list]:
    out: dict[str, list] = {}
    for xy, (base, stats) in grid._info.items():
        if base and stats:
            out.setdefault(base, []).append(xy)
    return out


SWITCH_ONLY = {'Weapon_Scan_Binoculars', 'Ship_Scan_ConflictFilter'}     # stats that only turn a feature on


def worth_supercharging(grid: T.Grid) -> dict[str, list]:
    """Families a supercharged cell actually improves. Left out: technology with no stat at all (cloaking device,
    gravitino coil, terrain manipulator, survey device, combat scope, forcefield...) and technology whose stats
    only switch a feature on (analysis visor, the freighter's economy scanner).
    shortcut: SWITCH_ONLY is a hand-made list; extend it if another switch-only technology shows up."""
    return {b: c for b, c in families(grid).items() if b not in SWITCH_ONLY and _stats_of(grid, b)}


def _stats_of(grid: T.Grid, base: str) -> list[str]:
    seen = []
    for b, stats in grid._info.values():
        if b == base:
            for s, _v in stats:
                if s != base and s not in seen:          # the root stat (e.g. Ship_Hyperdrive) is only a marker
                    seen.append(s)
    return seen


def family_score(grid: T.Grid, base: str, stats: list[str]) -> float:
    """Log of every stat of a family, so each one counts by its relative change; for stats where less is
    better (multipliers below 1) the sign is reversed."""
    sc = 0.0
    for s in stats:
        t = float(grid.total(s, base))
        if t <= 0:
            continue
        k = T.kind(s)
        sc += math.log(t) if (k == 0 or t >= 1) else -math.log(t)
    return sc


def weapon_dps(grid: T.Grid, base: str) -> float:
    """Rough damage per second of one weapon: damage x fire rate (only to rank weapons)."""
    dmg = [s for s in _stats_of(grid, base) if s.endswith('_Damage')]
    rate = [s for s in _stats_of(grid, base) if s.endswith('_Rate')]
    d = float(grid.total(dmg[0], base)) if dmg else 0.0
    r = float(grid.total(rate[0], base)) if rate else 1.0
    return d * r


class Problem:
    def __init__(self, grid: T.Grid, valid: set, fixed: set, weights: dict[str, float], pairs: bool = False,
                 quota: list | None = None):
        self.grid, self.valid, self.fixed, self.weights = grid, set(valid), set(fixed), weights
        self.pairs = pairs
        # quota: [(families, n)]: exactly n supercharged cells hold pieces of those families (the user's split)
        self.quota = quota or None
        self.sc = (set(grid.special) & self.valid) - self.fixed
        self.budget = PAIR_BUDGET
        self.stats = {b: _stats_of(grid, b) for b in weights}

    def score(self, g: T.Grid) -> float:
        # a tiny cost per moved piece: pieces that gain nothing stay where they were
        moved = sum(1 for xy, i in g.cells.items() if self.grid.cells.get(xy) != i)
        return sum(w * family_score(g, b, self.stats[b]) for b, w in self.weights.items() if w) - 1e-4 * moved

    def solve(self, passes: int = 40) -> tuple[T.Grid, float]:
        """Swap pairs of cells while the score improves. Each trial swaps in place and rescores only the
        families of the two pieces (adjacency only counts pieces of the same family), then undoes the swap."""
        g = self.grid.moved(dict(self.grid.cells))
        cells, info = g.cells, g._info
        orig = self.grid.cells
        fs = {b: family_score(g, b, self.stats[b]) for b, w in self.weights.items() if w}
        moved = 0
        best = sum(w * fs[b] for b, w in self.weights.items() if w) - 1e-4 * moved
        movable = sorted(c for c in self.valid if c not in self.fixed)

        def put(xy, iid, inf):
            if iid is None:
                cells.pop(xy, None); info.pop(xy, None)
            else:
                cells[xy], info[xy] = iid, inf

        if self.quota:
            if not self._seed_quota(g, fs, movable, put):
                self.quota = None                     # cannot be met: the search decides on its own
            moved = self._moved(g)
            best = sum(w * fs[b] for b, w in self.weights.items() if w) - 1e-4 * moved

        for _ in range(passes):
            improved = False
            for i, a in enumerate(movable):
                for b in movable[i + 1:]:
                    ia, ib = cells.get(a), cells.get(b)
                    if ia == ib:
                        continue
                    na, nb = info.get(a), info.get(b)
                    fams = {x[0] for x in (na, nb) if x and x[0] in fs}
                    # moved pieces: occupied cells that hold something other than at the start
                    dm = sum((new is not None and orig.get(xy) != new) - (old is not None and orig.get(xy) != old)
                             for xy, old, new in ((a, ia, ib), (b, ib, ia)))
                    put(a, ib, nb); put(b, ia, na)
                    if self.quota and (a in self.sc or b in self.sc) and not self._quota_ok(g):
                        put(a, ia, na); put(b, ib, nb)
                        continue
                    new_fs = {f: family_score(g, f, self.stats[f]) for f in fams}
                    # same sum, in the same order, as score(): the search takes the same path as a full rescore
                    sc = sum(w * new_fs.get(f, fs[f]) for f, w in self.weights.items() if w) - 1e-4 * (moved + dm)
                    if sc > best + 1e-9:
                        fs.update(new_fs); best, moved, improved = sc, moved + dm, True
                    else:
                        put(a, ia, na); put(b, ib, nb)
            if not improved:
                if self.pairs and self._pair_moves(g, fs, movable, put):
                    moved = self._moved(g)
                    best = sum(w * fs[b] for b, w in self.weights.items() if w) - 1e-4 * moved
                    continue
                break
        return g, best

    def _count(self, g: T.Grid, fams) -> int:
        return sum(1 for xy in self.sc if (g._info.get(xy) or (None,))[0] in fams)

    def _quota_ok(self, g: T.Grid) -> bool:
        return all(self._count(g, fams) == n for fams, n in self.quota)

    def _seed_quota(self, g: T.Grid, fs: dict, movable: list, put) -> bool:
        """Start from an arrangement that meets the split: one swap at a time, the best-scoring swap that brings
        a short group onto a supercharged cell (or takes an extra one off). False if it cannot be met."""
        info, cells = g._info, g.cells
        w = self.weights
        group = {}
        for gi, (fams, _n) in enumerate(self.quota):
            for f in fams:
                group[f] = gi
        normal = [c for c in movable if c not in self.sc]
        for _ in range(4 * len(self.sc) + 8):
            cnt = [self._count(g, fams) for fams, _n in self.quota]
            if all(c == n for c, (_f, n) in zip(cnt, self.quota)):
                return True
            gid = lambda xy: group.get((info.get(xy) or (None,))[0])
            cands = []
            for gi, (fams, n) in enumerate(self.quota):
                if cnt[gi] < n:          # a piece of this group goes onto a supercharged cell
                    srcs = [c for c in normal if gid(c) == gi]
                    dsts = [c for c in self.sc if gid(c) != gi and (gid(c) is None or cnt[gid(c)] > self.quota[gid(c)][1])]
                elif cnt[gi] > n:        # one of its pieces leaves a supercharged cell
                    srcs = [c for c in self.sc if gid(c) == gi]
                    dsts = [c for c in normal if gid(c) is None or cnt[gid(c)] < self.quota[gid(c)][1]]
                else:
                    continue
                cands += [(a, b) for a in srcs for b in dsts]
            best = None
            for a, b in cands:
                ia, ib, na, nb = cells.get(a), cells.get(b), info.get(a), info.get(b)
                fams = {x[0] for x in (na, nb) if x and x[0] in fs}
                put(a, ib, nb); put(b, ia, na)
                new = {f: family_score(g, f, self.stats[f]) for f in fams}
                sc = sum(w.get(f, 0) * (new[f] - fs[f]) for f in fams)
                put(a, ia, na); put(b, ib, nb)
                if best is None or sc > best[0]:
                    best = (sc, a, b, new)
            if best is None:
                return False
            _sc, a, b, new = best
            ia, ib, na, nb = cells.get(a), cells.get(b), info.get(a), info.get(b)
            put(a, ib, nb); put(b, ia, na)
            fs.update(new)
        return self._quota_ok(g)

    def _moved(self, g: T.Grid) -> int:
        return sum(1 for xy, i in g.cells.items() if self.grid.cells.get(xy) != i)

    def _pair_moves(self, g: T.Grid, fs: dict, movable: list, put) -> bool:
        """Move two pieces of the same family at once (one swap alone can lower the score, so single swaps
        never reach it: e.g. a row of four becoming a 2x2 block). Targets are cells next to the family.
        Returns True when it found a better arrangement (applied in place)."""
        cells, info = g.cells, g._info
        mov = set(movable)
        w = self.weights

        def total():
            return sum(w[b] * fs[b] for b in fs if w.get(b)) - 1e-4 * self._moved(g)

        best = total()
        for fam in sorted(fs):
            if not w.get(fam):
                continue
            pieces = sorted(xy for xy, inf in info.items() if inf and inf[0] == fam and xy in mov)
            if len(pieces) < 3:
                continue
            pset = set(pieces)
            # only loose pieces move (2 or fewer neighbours of the family): the ends of a row, a stray piece
            loose = [xy for xy in pieces
                     if sum((xy[0] + dx, xy[1] + dy) in pset for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))) <= 2]
            ring = {(x + dx, y + dy) for x, y in pieces for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))}
            targets = sorted(c for c in ring & mov if c not in pset)
            for i, p1 in enumerate(loose):
                for p2 in loose[i + 1:]:
                    for j, t1 in enumerate(targets):
                        for t2 in targets[j + 1:]:
                            for a1, a2 in ((t1, t2), (t2, t1)):
                                self.budget -= 1
                                if self.budget < 0:
                                    return False
                                saved = [(xy, cells.get(xy), info.get(xy)) for xy in (p1, p2, a1, a2)]
                                # swap p1<->a1, then p2<->a2
                                put(p1, saved[2][1], saved[2][2]); put(a1, saved[0][1], saved[0][2])
                                put(p2, saved[3][1], saved[3][2]); put(a2, saved[1][1], saved[1][2])
                                if self.quota and any(xy in self.sc for xy in (p1, p2, a1, a2)) \
                                        and not self._quota_ok(g):
                                    for xy, iid, inf in saved:
                                        put(xy, iid, inf)
                                    continue
                                fams = {inf[0] for _xy, _i, inf in saved if inf and inf[0] in fs}
                                new = {f: family_score(g, f, self.stats[f]) for f in fams}
                                gain = sum(w.get(f, 0) * (new[f] - fs[f]) for f in fams)
                                if gain > 1e-9:
                                    old = {f: fs[f] for f in fams}
                                    fs.update(new)
                                    if total() > best + 1e-9:
                                        return True
                                    fs.update(old)
                                for xy, iid, inf in saved:
                                    put(xy, iid, inf)
        return False


def supercharged_count(grid: T.Grid, valid: set) -> int:
    """Supercharged cells the auto-sort can use (not under a damaged piece)."""
    return len((set(grid.special) & set(valid)) - set(grid.damaged))


def split_choices(n: int) -> list[int]:
    """Cells for the first of two priorities that the user can choose: 25 % to 75 % of the n supercharged cells.
    Fewer than 3 cells: no choice (the search shares them out by itself)."""
    if n < 3:
        return []
    return [k for k in range(1, n) if 0.25 - 1e-9 <= k / n <= 0.75 + 1e-9]


def plan(grid: T.Grid, valid: set, priorities: list[str], base_values: dict | None = None,
         split: int | None = None) -> dict:
    """Best arrangement for 1 or 2 priorities. Returns the new cells, the moves and before/after values.
    split: with two priorities, how many supercharged cells the first one gets (the second gets the rest);
    only one of split_choices(). Adjacency then favours both priorities, and lastly everything else."""
    fams = families(grid)
    # the user's picks in order: ship stats (damage, shield...) or a technology family of any grid ("fam:<base>")
    picked = [p for p in priorities if isinstance(p, str) and (p in PRIORITIES or p[4:] in fams and p[:4] == 'fam:')][:2]
    prios = [p for p in picked if p in PRIORITIES]
    fixed = {xy for xy in grid.cells if xy in grid.damaged}
    weapons = [b for b in fams if b.startswith(WEAPON_PREFIX)]
    nsc = supercharged_count(grid, valid)
    if len(picked) != 2 or split not in split_choices(nsc):
        split = None

    def group_of(p: str, weapon: str | None) -> set:
        if p.startswith('fam:'):
            return {p[4:]}
        if p == 'damage':
            return {weapon} if weapon else set()
        return {b for b in fams if any(b == x or b.startswith(x) for x in PRIORITIES[p])}

    def quota_for(weapon: str | None):
        if split is None:
            return None
        groups = [group_of(p, weapon) for p in picked]
        pieces = [sum(1 for b in gr for xy in fams.get(b, []) if xy not in fixed and xy in valid) for gr in groups]
        want = [split, nsc - split]
        # a group with fewer pieces than its share gives the rest to the other one
        for i in (0, 1):
            if want[i] > pieces[i]:
                want[1 - i] = min(pieces[1 - i], want[1 - i] + want[i] - pieces[i])
                want[i] = pieces[i]
        return [(frozenset(gr), n) for gr, n in zip(groups, want)]

    def weights_for(targets: set) -> dict:
        return {b: (W_PRIORITY if b in targets else 1.0) for b in fams}

    targets = {p[4:] for p in picked if p.startswith('fam:')}
    for p in prios:
        if p != 'damage':
            targets |= {b for b in fams if any(b == x or b.startswith(x) for x in PRIORITIES[p])}
    recommend = None
    if 'damage' in prios and weapons:
        # try each weapon as the damage priority and keep the one with the highest damage per second
        best = None
        for wb in weapons:
            g, _sc = Problem(grid, valid, fixed, weights_for(targets | {wb}), quota=quota_for(wb)).solve()
            dps = weapon_dps(g, wb)
            if best is None or dps > best[0]:
                best = (dps, wb, g)
        recommend = best[1]
        targets |= {recommend}
    # final search from the start with two-piece moves too (slower, so only once)
    prob = Problem(grid, valid, fixed, weights_for(targets), pairs=True, quota=quota_for(recommend))
    new, _sc = prob.solve()
    quota = prob.quota                     # None if the split could not be met

    moves = []
    free = {}
    for xy, iid in grid.cells.items():
        if new.cells.get(xy) != iid:
            free.setdefault(iid, []).append(xy)
    for xy, iid in sorted(new.cells.items()):
        if grid.cells.get(xy) != iid:
            moves.append([list(free[iid].pop(0)), list(xy)])

    def values(g: T.Grid) -> dict:
        out = T.ship_display(g, base_values or {})
        for wb in weapons:
            out['dps:' + wb] = round(weapon_dps(g, wb), 2)
        for b in fams:
            out['score:' + b] = round(family_score(g, b, _stats_of(g, b)), 6)
        return out

    names = {}
    for b in fams:
        ids = [grid.cells[xy] for xy in fams[b]]
        names[b] = next((i for i in ids if '#' not in i and not i.startswith('UT_')), ids[0])
    return {'cells': {f'{x},{y}': i for (x, y), i in new.cells.items()}, 'moves': moves, 'names': names,
            'before': values(grid), 'after': values(new), 'recommend': recommend, 'priorities': picked,
            'supercharged': nsc, 'split': [n for _f, n in quota] if quota else None}


def from_save(f, ship) -> tuple[T.Grid, set, dict, str]:
    """Technology grid of one ship (index) or of another grid (container id: suittech, freightertech, mt0...)
    of a loaded save: (grid, valid cells, class bonuses, container id)."""
    from . import inventories
    k = f.keys
    cid = ship if isinstance(ship, str) else f'shiptech{ship}'
    c = next((c for c in inventories.containers(f, tech=True) if c['id'] == cid), None)
    if c is None:
        raise LookupError(cid)
    cells, damaged = {}, set()
    for it in c['inv'].get(k.s('Slots')) or []:
        xy = (it[k.s('Index')][k.s('X')], it[k.s('Index')][k.s('Y')])
        cells[xy] = str(it.get(k.s('Id')) or '').lstrip('^')
        if float(it.get(k.s('DamageFactor')) or 0) > 0 or str(cells[xy]).startswith('SHIPSLOT_DMG'):
            damaged.add(xy)
    if c.get('blocked'):
        raise PermissionError(c['blocked'])
    if not cid.startswith('shiptech'):
        return T.Grid(cells, c['special'], damaged), set(c['valid']), {}, cid
    s = f.psd()[k.s('ShipOwnership')][ship]
    bsv = {}
    for b in (s.get(k.s('Inventory')) or {}).get(k.s('BaseStatValues')) or []:
        if isinstance(b, dict):
            bsv[str(b.get(k.s('BaseStatID')))] = float(b.get(k.s('Value')) or 0)
    return T.Grid(cells, c['special'], damaged), set(c['valid']), bsv, cid
