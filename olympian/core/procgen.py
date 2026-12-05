"""What the game generates from a seed instead of storing it: the name, description, rarity, age and value of a
procedural product (PROC_LOOT#01839: a treasure, a fossil, a plant sample...) and the sheet of a squadron pilot.

The rules and the words come from the game's own tables (gamedata.json: 'procproducts' and the texts); this
module only repeats the steps the game takes with the seed, so the result matches what the game shows.
Checked in game (29/nov/2026): two treasures (name, rarity, age, description, value) and a squadron pilot.
"""
from __future__ import annotations

import re
import struct

from . import gamedata

M32 = 0xFFFFFFFF
M64 = (1 << 64) - 1
MWC = 0x5A76F899                    # the game's random generator (multiply with carry)
H128 = 0x9DDFEA08EB382D69           # 128 to 64 bit hash
MIX_A, MIX_B = 0x64DD81482CBD31D7, 0xE36AA5C613612997
SELL = 1.15                         # the inventory shows the product's value this much higher (checked: 2 treasures)
RARITY = ('common', 'uncommon', 'rare')

# product categories the game names with this general rule (the freighter's logs and passwords, salvaged
# freighter technology, dismantled data and the message in a bottle follow rules of their own)
GENERAL = {'Loot', 'Document', 'BioSample', 'Fossil', 'Plant', 'Tool', 'Farm', 'SeaLoot', 'SeaHorror', 'Salvage',
           'Bones', 'SpaceHorror', 'SpaceBones', 'DismantleBio', 'DismantleTech', 'ExhibitFossil'}


class _Rng:
    def __init__(self, state: int, carry: int):
        self.st, self.c = state & M32, carry & M32

    @classmethod
    def seeded(cls, u: int, high: int = 0) -> '_Rng':
        u &= M32
        return cls(u or 1, (((u >> 16) | (u << 16)) & M32) ^ (high & M32) ^ u)

    def step(self) -> int:
        t = self.st * MWC + self.c
        self.st, self.c = t & M32, t >> 32
        return self.st

    def below(self, n: int) -> int:
        return (self.step() * n) >> 32

    def copy(self) -> '_Rng':
        return _Rng(self.st, self.c)


def _wang(s: int) -> int:
    s &= M32
    u = (((s >> 16) ^ s ^ 0x3D) * 9) & M32
    u = (((u >> 4) ^ u) * 0x1B873593) & M32
    return (u >> 15) ^ u


def _mix(lo: int, nxt: int) -> int:
    x = ((nxt >> 1) ^ ((nxt << 32) | lo)) & M64
    x = (x * MIX_A) & M64
    x = (((x >> 33) ^ x) * MIX_B) & M64
    return (x >> 33) ^ x


def _texts(lang: str) -> dict:
    d = gamedata.load() or {}
    tx = d.get('texts') or {}
    return tx.get(lang if lang in tx else 'en') or {}


def _count(tx: dict, key: str) -> int:
    n = 0
    while f'{key}_{n + 1}' in tx:
        n += 1
    return n


def _pick(tx: dict, key: str, r: int) -> str:
    """The text the game picks for a numbered key (KEY_1..KEY_n) with the random value r."""
    if not key:
        return ''
    n = _count(tx, key)
    k = f'{key}_{((r * n) >> 32) + 1}' if n else key
    return tx.get(k, '')


def _clean(t: str) -> str:
    return re.sub(r'[ \t]+\n', '\n', t.replace('&#xA;', '\n')).strip()


def split(item_id: str):
    """'^PROC_LOOT#01839' -> ('PROC_LOOT', 1839); None when it is not a seeded product."""
    m = re.fullmatch(r'\^?([A-Z0-9_]+)#(0x[0-9A-Fa-f]+|0b[01]+|\d+)', item_id or '')
    if not m:
        return None
    v = m.group(2)
    seed = int(v[2:], 16) if v.startswith('0x') else int(v[2:], 2) if v.startswith('0b') else int(v)
    return m.group(1), seed


def product(item_id: str, lang: str = 'es') -> dict | None:
    """{'name', 'desc', 'rarity', 'age', 'value'} the game shows for a seeded procedural product; None when the
    game data has no rule for it."""
    sp = split(item_id)
    pp = ((gamedata.load() or {}).get('procproducts') or {})
    if not sp or sp[0] not in pp or pp[sp[0]].get('cat') not in GENERAL:
        return None
    pid, seed = sp
    t = pp[pid]
    rar = t.get('rar') or []
    if len(rar) != 3:
        return None
    tx = _texts(lang)
    g = _Rng.seeded(_wang(seed))
    r1, r2 = g.step(), g.step()
    after2 = g.copy()
    pick = after2.copy()
    total = sum(x[0] for x in rar)
    v = ((pick.step() * total) >> 32) + 1
    acc, ri = 0, 0
    for i, x in enumerate(rar):
        acc += x[0]
        if v <= acc:
            ri = i
            break
    _w, vmin, vmax, amin, amax, dkey = rar[ri]
    value = ((vmax - vmin + 1) * r1 >> 32) + vmin
    age = ((amax - amin + 1) * r2 >> 32) + amin
    d = after2.copy()
    desc = _pick(tx, dkey, d.step())
    desc = desc.replace('%AGE%', f'{age:,}')
    c = d.copy()
    for key, tag, n in (('PLANT_ROOTS', '%ROOTS%', 50), ('PLANT_FOOD', '%FOOD%', 60), ('PLANT_NOTES', '%NOTES%', 140)):
        k = f'{key}_{c.below(n) + 1}'
        desc = desc.replace(tag, tx.get(k, ''))
    a = d.step()
    b = _Rng(a, d.c).step()
    name = _name(t, tx, _mix(a, b), ri)
    return {'name': _clean(name), 'desc': _clean(desc), 'rarity': RARITY[ri], 'age': age, 'value': int(value * SELL),
            'base_value': value}


def _name(t: dict, tx: dict, seed: int, rarity: int) -> str:
    x = (((seed >> 33) ^ seed) * MIX_A) & M64
    x = (((x >> 33) ^ x) * MIX_B) & M64
    hi = x >> 32
    v = ((hi >> 1) ^ x) & M32
    g = _Rng(v or 1, (((v >> 16) | (v << 16)) & M32) ^ hi ^ v)
    for _ in range(t.get('legacy') or 0):
        g.step()
    reps = []
    for word, unc, rare, key in t.get('words') or []:
        w = {2: rare, 1: unc}.get(rarity) or word
        r = g.step()
        if key:
            reps.append((key, _pick(tx, w, r)))
    s = _pick(tx, t.get('base') or '', g.step())
    for a, b in reps:
        s = s.replace(a, b)
    return s


# ---------------------------------------------------------------------------------------------------------------
# squadron pilot sheet ("Pilot information"): two skills, a virtue and a quirk, each with a grade, confirmed kills
# and a note about the ship. Nothing of it is in the save: the game builds it from TraitsSeed and the pilot rank.
# Checked in game (29/nov/2026, a Vy'keen pilot of rank S).

GRADE_RANGE = ((0.0, 0.7), (0.2, 0.8), (0.4, 0.9), (0.5, 1.0))    # PilotRankTraitRanges, C..S
KILLS = ((0, 5), (5, 25), (25, 100), (100, 250))
KILLS_SALT = 0xA056CACF7374A296


def _hash_text(s: str) -> int:
    b = s.upper().encode('ascii')[:15].ljust(16, b'\0')
    lo, hi = struct.unpack('<QQ', b)
    a = ((lo ^ hi) * H128) & M64
    b2 = (((a >> 47) ^ a ^ lo) * H128) & M64
    return (((b2 >> 47) ^ b2) * H128) & M64


def _with_seed(h: int, seed: int) -> int:
    x = ((h ^ seed) * H128) & M64
    y = (((x >> 47) ^ x ^ h) * H128) & M64
    return (((y >> 47) ^ y) * H128) & M64


def _rng64(r: int) -> _Rng:
    return _Rng.seeded(r & M32, r >> 32)


def _grade(r: int, rank: int) -> int:
    from .techstats import F as f            # float32 steps, as the game does them
    g = _rng64(r)
    v = [f(g.step() * 2.3283064370807974e-10) for _ in range(4)]
    s = f(f(f(v[1] + v[0]) + v[2]) + v[3])
    lo, hi = (f(x) for x in GRADE_RANGE[rank])
    val = f(f(f(s * f(0.25)) * f(hi - lo)) + lo)
    n = 10 - int(float(val) * 10.0)
    return 1 if n < 2 else min(n, 10)


def pilot_sheet(traits_seed, rank: int, lang: str = 'es') -> dict | None:
    """The pilot's sheet as the game shows it; grades go from 1 (best) to 10."""
    try:
        seed = int(traits_seed, 16) if isinstance(traits_seed, str) else int(traits_seed)
        rank = max(0, min(3, int(rank)))
    except (TypeError, ValueError):
        return None
    tx = _texts(lang)
    g = _rng64(_with_seed(_hash_text('CHOOSEPILOTTRAITS'), seed))
    order = list(range(1, 11))
    for i in range(9, 0, -1):
        j = g.below(i + 1)
        order[i], order[j] = order[j], order[i]
    grade = lambda n: {'n': n, 'text': tx.get(f'UI_SQUADRON_FACT_GRADE{n}', str(n))}
    skills = [{'text': tx.get(f'UI_SQUADRON_FACT_PILOT{t}', ''),
               'grade': grade(_grade(_with_seed(_hash_text(f'PILOT_TRAIT{t}'), seed), rank))} for t in order[:2]]
    gt = _rng64(_with_seed(_hash_text('CHOOSEGOODTRAIT'), seed)).below(15) + 1
    virtue = {'text': tx.get(f'UI_SQUADRON_FACT_GOOD{gt}', ''),
              'grade': grade(_grade(_with_seed(_hash_text(f'GOOD_TRAIT{gt}'), seed), rank))}
    rt = _rng64(_with_seed(_hash_text('CHOOSEROGUETRAIT'), seed)).below(20) + 1
    quirk = {'text': tx.get(f'UI_SQUADRON_FACT_ROGUE{rt}', ''),
             'grade': grade(_rng64(_with_seed(_hash_text(f'ROGUE_TRAIT{rt}'), seed)).below(10) + 1)}
    lo, hi = KILLS[rank]
    kills = _rng64(_with_seed(KILLS_SALT, seed)).below(hi - lo + 1) + lo
    sf = _rng64(_with_seed(_hash_text('CHOOSESHIPFACT'), seed)).below(25) + 1
    return {'skills': skills, 'virtue': virtue, 'quirk': quirk, 'kills': kills,
            'kills_label': tx.get('UI_SQUADRON_KILLS_LABEL', ''), 'ship_note': tx.get(f'UI_SQUADRON_SHIP_FACT{sf}', '')}
