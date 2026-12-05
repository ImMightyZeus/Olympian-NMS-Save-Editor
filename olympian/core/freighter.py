"""Freighter section (v0.11.0): the freighter, its fleet of frigates and their expeditions, the squadron, the ship
storage and the specialists of the freighter base. Read only for now; edits go through the existing plans.

Field names come from the game's own save layout (MBINCompiler mapping); a save with obfuscated keys is read
through that mapping, so this module only uses readable names.
"""
from __future__ import annotations

import re

from . import gamedata, keys as K, procgen, techstats
from .ops import ship_type
from .savefile import SaveFile

# GcFrigateStatType, in the order the save lists Stats
FRIGATE_STATS = ('combat', 'exploration', 'mining', 'diplomacy', 'fuel_burn', 'fuel_capacity', 'speed',
                 'extra_loot', 'repair', 'invulnerable', 'stealth')
# NPCWorkers holds one entry per kind of specialist, in the order of the game's NPC_HIRE_* interactions
# (Weapons, Farmer, Builder, Vehicles, Scientist); each kind has its own mission chain
STAFF = (('weapons', 'WEAPGUY'), ('farmer', 'FARMER'), ('builder', 'OVERSEER'), ('vehicles', 'EXOTUT'),
         ('scientist', 'SCIENTIST'))
NPC_RACE = {'GEK': 'gek', 'VYKEEN': 'vykeen', 'KORVAX': 'korvax', 'FOURTH': 'traveller', 'TRAVELLER': 'traveller',
            'ASTRONAUT': 'anomaly', 'BUILDERS': 'autophage'}


def plain(o, m=None):
    """A copy of part of the save with readable keys (the game's names)."""
    m = m if m is not None else K.mapping()
    if isinstance(o, dict):
        return {m.get(a, a): plain(v, m) for a, v in o.items()}
    if isinstance(o, list):
        return [plain(x, m) for x in o]
    return o


def _psd(f: SaveFile) -> dict:
    p = f.psd()
    if not f.keys.obfuscated:
        return p
    m = K.mapping()
    return {m.get(a, a): v for a, v in p.items()}


def _get(psd: dict, name: str, default=None):
    v = psd.get(name, default)
    return plain(v) if v is not default else default


def npc_race(filename: str) -> str | None:
    """'MODELS/.../NPCVYKEEN.SCENE.MBIN' -> 'vykeen'."""
    m = re.search(r'/NPC([A-Z]+)\.SCENE', (filename or '').upper())
    return NPC_RACE.get(m.group(1)) if m else None


def freighter_kind(filename: str) -> str:
    fn = (filename or '').upper()
    if not fn:
        return 'none'
    if 'PIRATEFREIGHTER' in fn:
        return 'pirate'
    if 'CAPITAL' in fn:
        return 'capital'
    return 'standard'


def _enum(v, key: str):
    return v.get(key) if isinstance(v, dict) else v


def _seed(v) -> str | None:
    return v[1] if isinstance(v, list) and len(v) == 2 and v[0] else None


def _inv(inv: dict | None) -> dict | None:
    if not isinstance(inv, dict):
        return None
    return {'w': inv.get('Width') or 0, 'h': inv.get('Height') or 0,
            'open': len(inv.get('ValidSlotIndices') or []), 'used': len(inv.get('Slots') or []),
            'cls': _enum(inv.get('Class'), 'InventoryClass')}


def _addr(ua: dict | None) -> dict | None:
    if not isinstance(ua, dict):
        return None
    g = ua.get('GalacticAddress') or {}
    gi = ua.get('RealityIndex')
    try:
        from .coords import galaxies
        gname = next((x.get('name') for x in galaxies() if x.get('ri') == gi), None)
    except Exception:            # the name is only a convenience
        gname = None
    return {'galaxy': gi, 'galaxy_name': gname, 'x': g.get('VoxelX'), 'y': g.get('VoxelY'), 'z': g.get('VoxelZ'),
            'system': g.get('SolarSystemIndex'), 'planet': g.get('PlanetIndex')}


def _missions(psd: dict, lang: str) -> dict:
    """Per specialist: its research chain as the save holds it (mission id, step reached, steps)."""
    from . import missions as MS
    out = {}
    prog = _get(psd, 'MissionProgress') or []
    for role, prefix in STAFF:
        rows = []
        for m in prog:
            mid = str(m.get('Mission') or '').lstrip('^')
            mm = re.fullmatch(prefix + r'(\d+|_LOOP)', mid)
            if not mm:
                continue
            p = m.get('Progress')
            d = MS.info('^' + mid) or {}
            rows.append({'id': mid, 'step': p, 'state': MS.state(p), 'n': d.get('n'), 'loop': mm.group(1) == '_LOOP',
                         'title': MS._text(d.get('t', ''), lang), 'sub': MS._text(d.get('s', ''), lang),
                         'num': 999 if mm.group(1) == '_LOOP' else int(mm.group(1))})
        rows.sort(key=lambda r: r['num'])
        out[role] = rows
    return out


def trait(tid: str, lang: str) -> dict:
    """A frigate trait with the game's name, the stat it changes and whether it is a bad one."""
    tr = ((gamedata.load() or {}).get('fleet') or {}).get('traits', {}).get(tid) or {}
    st = tr.get('str') or ''
    return {'id': tid, 'name': gamedata.text(tr.get('n'), lang) if tr.get('n') else tid, 'stat': tr.get('stat'),
            'strength': st, 'bad': st.startswith('Negative'), 'primary': st == 'Primary'}


FLEET_STATS = ['Freighter_Fleet_Speed', 'Freighter_Fleet_Fuel', 'Freighter_Fleet_Combat',
               'Freighter_Fleet_Trade', 'Freighter_Fleet_Explore', 'Freighter_Fleet_Mine']
WARP_CELL_CHARGE = 24        # shortcut: HYPERFUEL1 ChargeValue from the game's product table, read it from gamedata if it changes


def _tech_grid(inv: dict | None):
    """techstats.Grid of the technology in one inventory (plain names), with its supercharged and damaged cells."""
    if not isinstance(inv, dict):
        return None
    cells = {}
    for s in inv.get('Slots') or []:
        if _enum(s.get('Type'), 'InventoryType') == 'Technology':
            ix = s.get('Index') or {}
            cells[(ix.get('X'), ix.get('Y'))] = str(s.get('Id') or '').lstrip('^')
    special = {}
    for c in inv.get('SpecialSlots') or []:
        ix = c.get('Index') or {}
        special.setdefault(_enum(c.get('Type'), 'InventorySpecialSlotType'), set()).add((ix.get('X'), ix.get('Y')))
    return techstats.Grid(cells, special.get('TechBonus'), special.get('BlockedByBrokenTech'))


def stats(psd: dict) -> dict | None:
    """The four values of the game's freighter screen (NMS.exe: freighter branch of the ship-screen stats).
    The game reads technology from both freighter inventories and applies the class bonus of the tech inventory."""
    tech, cargo = _get(psd, 'FreighterInventory_TechOnly'), _get(psd, 'FreighterInventory')
    grids = [g for g in (_tech_grid(tech), _tech_grid(cargo)) if g]
    if not grids:
        return None
    base = {str(b.get('BaseStatID')): float(b.get('Value') or 0) for b in (tech or {}).get('BaseStatValues') or []}

    def val(stat):
        tot = None
        for g in grids:
            v = g.total(stat)
            tot = v if tot is None else tot * v if techstats.kind(stat) in (1, 3) else tot + v
        return techstats.with_class(tot, stat, base)
    jpc = max(1, int(val('Freighter_Hyperdrive_JumpsPerCell')))
    return {'hyperdrive': round(val('Freighter_Hyperdrive_JumpDistance') + 1.0, 1),
            'warp': round(8.0 / max(1, WARP_CELL_CHARGE // jpc), 1),
            'storage': len((cargo or {}).get('ValidSlotIndices') or []),
            'fleet': round(20.0 * sum(val(s) for s in FLEET_STATS) / 6.0, 1)}


def squadron(psd: dict, lang: str = 'es') -> list[dict]:
    """The squadron pilots as the freighter screen lists them (psd with readable keys, see _psd)."""
    unlocked = list(_get(psd, 'SquadronUnlockedPilotSlots') or [])
    out = []
    for i, p in enumerate(_get(psd, 'SquadronPilots') or []):
        npcr = (p.get('NPCResource') or {}).get('Filename') or ''
        shr = (p.get('ShipResource') or {}).get('Filename') or ''
        ts = p.get('TraitsSeed')
        ts = _seed(ts) if isinstance(ts, list) else (ts if isinstance(ts, str) and ts not in ('', '0x0') else None)
        sheet = None
        if npcr and ts:
            try:
                sheet = procgen.pilot_sheet(ts, p.get('PilotRank') or 0, lang)
            except Exception:                    # the sheet is extra information; the pilot is still listed
                sheet = None
        out.append({'i': i, 'unlocked': bool(unlocked[i]) if i < len(unlocked) else False, 'empty': not npcr,
                    'race': npc_race(npcr), 'rank': p.get('PilotRank'),
                    'ship_type': ship_type(shr) if shr else None, 'ship_model': shr,
                    'seed': _seed((p.get('NPCResource') or {}).get('Seed')),
                    'ship_seed': _seed((p.get('ShipResource') or {}).get('Seed')), 'sheet': sheet})
    return out


def describe(files: list[SaveFile], lang: str = 'es') -> dict:
    f = files[0]
    psd = _psd(f)
    fr = _get(psd, 'CurrentFreighter') or {}
    fn = fr.get('Filename') or ''
    npc = _get(psd, 'CurrentFreighterNPC') or {}
    base = None
    rooms: dict[str, int] = {}
    for b in _get(psd, 'PersistentPlayerBases') or []:
        if _enum(b.get('BaseType'), 'PersistentBaseTypes') == 'FreighterBase':
            base = b
            for o in b.get('Objects') or []:
                oid = str(o.get('ObjectID') or '').lstrip('^')
                rooms[oid] = rooms.get(oid, 0) + 1
            break
    inv = _get(psd, 'FreighterInventory')
    freighter = None
    if fn:
        freighter = {
            'name': psd.get('PlayerFreighterName') or '', 'kind': freighter_kind(fn), 'model': fn,
            'seed': _seed(fr.get('Seed')), 'home_seed': _seed(psd.get('CurrentFreighterHomeSystemSeed')),
            'captain': {'race': npc_race(npc.get('Filename')), 'seed': _seed(npc.get('Seed'))},
            'address': _addr(_get(psd, 'FreighterUniverseAddress')), 'dismissed': bool(psd.get('FreighterDismissed')),
            'cls': (_inv(inv) or {}).get('cls'),
            'inv': {'cargo': _inv(inv), 'tech': _inv(_get(psd, 'FreighterInventory_TechOnly'))},
            'rooms': rooms, 'base_parts': sum(rooms.values()),
            'stats': stats(psd),
            # storage rooms N open the storage containers N (the same ones as on planet bases: Chest{N+1})
            'storage': [dict(n=n, cid=f'chest{n + 1}',
                             name=((_get(psd, f'Chest{n + 1}Inventory') or {}).get('Name') or '').replace('BLD_STORAGE_NAME', ''),
                             **(_inv(_get(psd, f'Chest{n + 1}Inventory')) or {}))
                        for n in range(10) if f'FRE_ROOM_STORE{n}' in rooms],
        }

    expeditions = []
    on_exp: dict[int, int] = {}
    for i, e in enumerate(_get(psd, 'FleetExpeditions') or []):
        ev = e.get('Events') or []
        allf = list(e.get('AllFrigateIndices') or [])
        for j in allf:
            on_exp[j] = i
        expeditions.append({
            'i': i, 'name': e.get('CustomName') or '', 'cat': _enum(e.get('ExpeditionCategory'), 'ExpeditionCategory'),
            'dur': _enum(e.get('ExpeditionDuration'), 'ExpeditionDuration'), 'start': e.get('StartTime'),
            'pause': e.get('PauseTime'), 'speed': e.get('SpeedMultiplier'),
            'powerups': [p.lstrip('^') for p in e.get('Powerups') or [] if p and p != '^'],
            'frigates': allf, 'active': list(e.get('ActiveFrigateIndices') or []),
            'damaged': list(e.get('DamagedFrigateIndices') or []), 'destroyed': list(e.get('DestroyedFrigateIndices') or []),
            'events': len(ev), 'next': e.get('NextEventToTrigger'),
            'ok': e.get('NumberOfSuccessfulEventsThisExpedition'), 'failed': e.get('NumberOfFailedEventsThisExpedition'),
            'interventions': sum(1 for x in ev if x.get('IsInterventionEvent')),
            'log': [{'id': str(x.get('EventID') or '').lstrip('^'), 'done': j < (e.get('NextEventToTrigger') or 0),
                     'ok': bool(x.get('Success')), 'intervention': bool(x.get('IsInterventionEvent')),
                     'avoided': bool(x.get('AvoidedIntervention')),
                     'reward': gamedata.text(str(x.get('OverriddenRewardDescription') or '').lstrip('^'), lang)}
                    for j, x in enumerate(ev)],
        })

    frigates = []
    for i, g in enumerate(_get(psd, 'FleetFrigates') or []):
        st = list(g.get('Stats') or [])
        frigates.append({
            'i': i, 'name': g.get('CustomName') or '', 'cls': _enum(g.get('FrigateClass'), 'FrigateClass'),
            'race': _enum(g.get('Race'), 'AlienRace'), 'grade': _enum(g.get('InventoryClass'), 'InventoryClass'),
            'traits': [trait(t.lstrip('^'), lang) for t in g.get('TraitIDs') or [] if t and t != '^'],
            'stats': {n: (st[j] if j < len(st) else None) for j, n in enumerate(FRIGATE_STATS)},
            'expeditions': g.get('TotalNumberOfExpeditions'), 'ok': g.get('TotalNumberOfSuccessfulEvents'),
            'failed': g.get('TotalNumberOfFailedEvents'), 'damaged_times': g.get('NumberOfTimesDamaged'),
            'repairs': g.get('RepairsMade'), 'damage': g.get('DamageTaken'),
            'seed': _seed(g.get('ResourceSeed')), 'expedition': on_exp.get(i),
        })

    archive = []
    raw_arch = psd.get('ArchivedShipOwnership') or []
    for i, a in enumerate(_get(psd, 'ArchivedShipOwnership') or []):
        own = a.get('Ownership') or {}
        afn = (own.get('Resource') or {}).get('Filename') or ''
        real = {}
        if afn:
            try:                                 # the same values the Ships view shows (ship screen of the game)
                from .ships import _real_values
                real = _real_values((raw_arch[i] or {})[f.keys.s('Ownership')], f.keys)[1]
            except Exception:
                real = {}
        bstats = {str(b.get('BaseStatID') or '').lstrip('^'): b.get('Value')
                for b in ((own.get('Inventory') or {}).get('BaseStatValues') or []) if isinstance(b, dict)}
        archive.append({'i': i, 'empty': not afn, 'name': a.get('ArchivedName') or own.get('Name') or '',
                        'type': ship_type(afn) if afn else None, 'model': afn,
                        'ship_class': _enum(a.get('ArchivedClass'), 'ShipClass'),
                        'cls': _enum(a.get('ArchivedInventoryClass'), 'InventoryClass'),
                        'tech': len(((own.get('Inventory_TechOnly') or {}).get('Slots')) or []),
                        'cargo': len(((own.get('Inventory') or {}).get('Slots')) or []),
                        'real': {k2: v for k2, v in real.items() if k2 in ('damage', 'shield', 'hyperdrive', 'agile')},
                        'base': {k2: round(float(v), 1) for k2, v in bstats.items() if isinstance(v, (int, float))}})

    workers = _get(psd, 'NPCWorkers') or []
    chains = _missions(psd, lang)
    staff = []
    for j, (role, _) in enumerate(STAFF):
        w = workers[j] if j < len(workers) else {}
        hired = bool(w.get('HiredWorker'))
        if not hired:
            continue
        staff.append({'role': role, 'race': npc_race((w.get('ResourceElement') or {}).get('Filename')),
                      'freighter': bool(w.get('FreighterBase')), 'missions': chains.get(role) or []})

    refiners, extractor = machines(psd, base)
    return {'freighter': freighter, 'frigates': frigates, 'expeditions': expeditions, 'squadron': squadron(psd, lang),
            'archive': archive, 'staff': staff, 'has_base': base is not None,
            'refiners': refiners, 'extractor': extractor}


# ---------------------------------------------------------------------------------------------------------------
# Refiners and the stellar extractor of the freighter (checked in game, 29/nov/2026: an item refined, then taken out)
#
# Their contents are not in the base objects but in RefinerBufferData, matched by position through
# RefinerBufferKeys (same index). Location 2 = freighter; entries of earlier freighters stay in the list at
# other positions, so the rooms of the current freighter base are matched with one common offset
# (key x = -room x + ox, key y = room y + oy, key z = room z + oz).

FREIGHTER_LOC = 2
TOL = 0.6


def _pos(o) -> tuple | None:
    p = o.get('Position') if isinstance(o, dict) else None
    return tuple(float(v) for v in p[:3]) if isinstance(p, list) and len(p) >= 3 else None


def _slots(d: dict) -> list:
    out = []
    for x in ((d.get('InventoryContainer') or {}).get('Slots') or []):
        iid = str(x.get('Id') or '').lstrip('^')
        out.append({'id': iid, 'amount': x.get('Amount'), 'max': x.get('MaxAmount'),
                    'x': (x.get('Index') or {}).get('X'), 'maint': iid.startswith('MAINT_')})
    return out


def machines(psd: dict, base: dict | None) -> tuple[list, dict | None]:
    if not base:
        return [], None
    keys = _get(psd, 'RefinerBufferKeys') or []
    data = _get(psd, 'RefinerBufferData') or []
    cand = [(i, _pos(k)) for i, k in enumerate(keys) if isinstance(k, dict) and k.get('Location') == FREIGHTER_LOC
            and _pos(k) and i < len(data)]
    rooms = [(str(o.get('ObjectID') or '').lstrip('^'), _pos(o)) for o in base.get('Objects') or []]
    ref_rooms = [p for oid, p in rooms if oid == 'FRE_ROOM_REFINE' and p]
    ext_room = next((p for oid, p in rooms if oid == 'FRE_ROOM_EXTR' and p), None)

    def near(a, b):
        return all(abs(x - y) < TOL for x, y in zip(a, b))

    def at(off, room):
        return (-room[0] + off[0], room[1] + off[1], room[2] + off[2])

    best, best_n = None, 0
    for r in ref_rooms:
        for _i, kp in cand:
            off = (kp[0] + r[0], kp[1] - r[1], kp[2] - r[2])
            n = sum(1 for rr in ref_rooms if any(near(at(off, rr), p) for _j, p in cand))
            if n > best_n:
                best, best_n = off, n
    updated = lambda i: data[i].get('LastUpdateTimestamp') or 0
    refiners = []
    if best is not None:
        for n, r in enumerate(sorted(ref_rooms, key=lambda p: (p[0], p[2]))):
            hits = [i for i, p in cand if near(at(best, r), p)]
            if not hits:
                continue
            i = max(hits, key=updated)
            sl = _slots(data[i])
            out = next((x for x in sl if x['x'] == 0 and not x['maint'] and (x['amount'] or 0) > 0), None)
            ins = [x for x in sl if x['x'] in (1, 2, 3) and not x['maint'] and (x['amount'] or 0) > 0]
            refiners.append({'n': n + 1, 'room': list(r), 'input': ins, 'output': out,
                             'state': 'working' if ins else 'done' if out else 'idle',
                             'last_done': data[i].get('LastCompletedTimestamp') or None, 'updated': updated(i)})
    extractor = None
    hoover = [(i, p) for i, p in cand if any(x['id'] == 'MAINT_HOOVER' for x in _slots(data[i]))]
    if hoover:
        if best is not None and ext_room:
            target = at(best, ext_room)
            i = min(hoover, key=lambda ip: (sum((a - b) ** 2 for a, b in zip(ip[1], target)), -updated(ip[0])))[0]
        else:
            i = max(hoover, key=lambda ip: updated(ip[0]))[0]
        sl = _slots(data[i])
        extractor = {'items': [x for x in sl if not x['maint'] and x['x'] not in (0, None) and (x['amount'] or 0) >= 0],
                     'updated': updated(i)}
    return refiners, extractor


# ---------------------------------------------------------------------------------------------------------------
# Edits (staged like every other change: preview, pending changes, written on Save)

NAME_MAX = 42                             # the game's freighter name field
F_GRIDS = ('FreighterInventory', 'FreighterInventory_TechOnly')   # FreighterInventory_Cargo is legacy (unused)
F_MAX = {'FreighterInventory': (10, 12), 'FreighterInventory_TechOnly': (10, 6)}   # what the game reaches buying slots


def _grid(w: int, h: int, k) -> list:
    return [{k.s('X'): x, k.s('Y'): y} for y in range(h) for x in range(w)]


def plan_freighter(folder, slot: int, action: str, params: dict | None = None, files: list[SaveFile] | None = None):
    from .ops import Plan, _common_checks, load_slot, manual_only, msg
    from .pathedit import PathEdit
    from .savefile import file_names
    params = params or {}
    if action not in ('rename', 'unlock', 'expand'):
        raise LookupError(action)
    plan = Plan('fr_' + action, folder.path, staged=files is not None)
    files = files if files is not None else load_slot(folder, slot)
    _common_checks(plan, files, check_game=not plan.staged)
    k0 = files[0].keys
    if not (files[0].psd().get(k0.s('CurrentFreighter')) or {}).get(k0.s('Filename')):
        plan.messages.append(msg('block', 'fr_none'))
        return plan

    def state(f):
        k, p = f.keys, f.psd()
        return (p.get(k.s('PlayerFreighterName')),
                [(p[k.s(g)][k.s('Width')], p[k.s(g)][k.s('Height')], len(p[k.s(g)][k.s('ValidSlotIndices')])) for g in F_GRIDS])
    kept = manual_only(plan, files, lambda f: state(f) != state(files[0]))
    if kept is not None:
        files = kept
    old = files[0].psd().get(k0.s('PlayerFreighterName')) or ''
    if action == 'rename':
        name = ' '.join(str(params.get('name') or '').split())
        if not name or len(name) > NAME_MAX or any(ord(c) < 32 for c in name):
            plan.messages.append(msg('block', 'fr_name_invalid', max=NAME_MAX))
            return plan
        if name == old:
            plan.messages.append(msg('block', 'fr_nothing'))
            return plan
    if action == 'expand':
        cls = ((files[0].psd()[k0.s('FreighterInventory')].get(k0.s('Class')) or {}).get(k0.s('InventoryClass')))
        if cls != 'S':
            plan.messages.append(msg('block', 'fr_expand_class', cls=cls or '—'))
            return plan

    from .ops import FileChange
    opened = 0
    for f in files:
        k, p = f.keys, f.psd()
        fname = file_names(f.file_index)[0]
        pe = PathEdit(f)
        if action == 'rename':
            pe.set(k.psd + [k('PlayerFreighterName')], name)
        else:
            n_file = 0
            for g in F_GRIDS:
                inv = p[k.s(g)]
                w, h = inv[k.s('Width')], inv[k.s('Height')]
                W, H = F_MAX[g] if action == 'expand' else (w, h)
                if w > W or h > H:
                    plan.messages.append(msg('block', 'fr_grid_bigger'))
                    return plan
                have = len(inv[k.s('ValidSlotIndices')])
                if (w, h) == (W, H) and have == W * H:
                    continue
                if (w, h) != (W, H):
                    pe.set(k.psd + [k(g), k('Width')], W)
                    pe.set(k.psd + [k(g), k('Height')], H)
                pe.set(k.psd + [k(g), k('ValidSlotIndices')], _grid(W, H, k))
                n_file += W * H - have
            if not n_file:
                continue
            opened = max(opened, n_file)
            plan.messages.append(msg('info', 'fr_cells_what', file=fname, opened=n_file))
        fc = FileChange(f.file_index, f, pe.result())
        fc.json = pe.patched_json()
        plan.changes.append(fc)
    if action == 'rename':
        plan.messages.append(msg('info', 'fr_rename_what', old=old or '—', new=name))
        plan.summary = msg('info', 'chg_fr_rename', old=old or '—', new=name)
    elif not plan.changes:
        plan.messages.append(msg('block', 'fr_cells_nothing' if action == 'unlock' else 'fr_expand_nothing'))
    else:
        plan.summary = msg('info', 'chg_fr_' + action, opened=opened)
    return plan


# ---------------------------------------------------------------------------------------------------------------
# Squadron (dismiss / copy / swap pilots) and ship storage (store a ship / take it out), staged like any edit.
#
# Storage rules seen in the game (user, 23-24/nov): storing goes to the first free entry, the cargo is lost and
# the technology kept; the ship slot is left empty; if it was the primary ship, the next active ship becomes
# primary. Taking a ship out removes its entry and the next ones move up one place (an empty one is added last).

EMPTY_RES = None          # built per file from its keys (see _empty_resource)


def _empty_resource(k) -> dict:
    return {k.s('Filename'): '', k.s('Seed'): [False, '0x0'], k.s('ProceduralTexture'): {k.s('Samplers'): []},
            k.s('AltId'): ''}


def _ship_class_of(filename: str) -> str:
    from .ships import _SHIP_CLASS
    return _SHIP_CLASS.get(ship_type(filename), 'Fighter')


def plan_fleet(folder, slot: int, action: str, params: dict | None = None, files: list[SaveFile] | None = None):
    """action: sq_dismiss {i}, sq_copy {i, to}, sq_swap {i, to}, sq_import {to, pilot, pilot_obfuscated} (a pilot entry
    of another save, copied as the game stored it), ar_store {ship, cargo_to?}, ar_take {i},
    fg_rename {i, name} (a frigate's own name; empty = the game's generated name)."""
    import copy as _copy
    from .ops import Plan, FileChange, _common_checks, load_slot, manual_only, msg
    from .pathedit import PathEdit
    from .savefile import file_names
    from .ships import EMPTY_SHIP, _cc_index
    from . import jspan
    params = params or {}
    if action not in ('sq_dismiss', 'sq_copy', 'sq_swap', 'sq_import', 'ar_store', 'ar_take', 'fg_rename'):
        raise LookupError(action)
    plan = Plan('fl_' + action, folder.path, staged=files is not None)
    files = files if files is not None else load_slot(folder, slot)
    _common_checks(plan, files, check_game=not plan.staged)
    k0 = files[0].keys
    if action.startswith('ar_') and not k0.obfuscated:
        plan.messages.append(msg('block', 'ship_old_format'))
        return plan

    def touched(f):
        k, p = f.keys, f.psd()
        if action.startswith('sq_'):
            return jspan.dumps_value(p.get(k.s('SquadronPilots')))
        if action == 'fg_rename':
            return jspan.dumps_value(p.get(k.s('FleetFrigates')))
        return (jspan.dumps_value(p.get(k.s('ArchivedShipOwnership'))), jspan.dumps_value(p.get(k.s('ShipOwnership'))),
                p.get(k.s('PrimaryShip')))
    kept = manual_only(plan, files, lambda f: touched(f) != touched(files[0]))
    if kept is not None:
        files = kept

    def ii(name):
        try:
            return int(params.get(name))
        except (TypeError, ValueError):
            return -1

    summary = None
    for f in files:
        k, p = f.keys, f.psd()
        fname = file_names(f.file_index)[0]
        pe = PathEdit(f)
        P = k.psd
        if action == 'fg_rename':
            frig = p.get(k.s('FleetFrigates')) or []
            i, name = ii('i'), ' '.join(str(params.get('name') or '').split())
            if not (0 <= i < len(frig)) or len(name) > NAME_MAX or any(ord(c) < 32 for c in name):
                plan.messages.append(msg('block', 'fr_name_invalid', max=NAME_MAX))
                return plan
            if name == (frig[i].get(k.s('CustomName')) or ''):
                plan.messages.append(msg('block', 'fr_nothing'))
                return plan
            pe.set(P + [k('FleetFrigates'), i, k('CustomName')], name)
            plan.messages.append(msg('info', 'fg_rename_what', file=fname, n=i + 1, name=name or '—'))
            summary = msg('info', 'chg_fg_rename', n=i + 1, name=name or '—')
        elif action.startswith('sq_'):
            pilots = p.get(k.s('SquadronPilots')) or []
            unlocked = p.get(k.s('SquadronUnlockedPilotSlots')) or []
            i, to = ii('i'), ii('to')
            filled = lambda j: bool(((pilots[j].get(k.s('NPCResource')) or {}).get(k.s('Filename'))))
            if action == 'sq_import':
                pilot = params.get('pilot')
                # shortcut: keys are not translated between plain and obfuscated saves; both are obfuscated today
                if params.get('pilot_obfuscated') != k.obfuscated:
                    plan.messages.append(msg('block', 'sq_import_format'))
                    return plan
                if not isinstance(pilot, dict) or not (pilot.get(k.s('NPCResource')) or {}).get(k.s('Filename')):
                    plan.messages.append(msg('block', 'sq_empty'))
                    return plan
                if not (0 <= to < len(pilots)):
                    plan.messages.append(msg('block', 'sq_bad'))
                    return plan
                if to < len(unlocked) and not unlocked[to]:
                    plan.messages.append(msg('block', 'sq_locked', n=to + 1))
                    return plan
                pe.set(P + [k('SquadronPilots'), to], _copy.deepcopy(pilot))
                plan.messages.append(msg('danger' if filled(to) else 'info', 'sq_import_what', file=fname, to=to + 1,
                                         replaced=1 if filled(to) else 0))
                summary = msg('info', 'chg_sq_import', to=to + 1)
            elif not (0 <= i < len(pilots)) or (action != 'sq_dismiss' and not (0 <= to < len(pilots))) or i == to:
                plan.messages.append(msg('block', 'sq_bad'))
                return plan
            elif action == 'sq_dismiss':
                if not filled(i):
                    plan.messages.append(msg('block', 'sq_empty'))
                    return plan
                new = _copy.deepcopy(pilots[i])
                new[k.s('NPCResource')] = _empty_resource(k)
                new[k.s('ShipResource')] = _empty_resource(k)
                new[k.s('TraitsSeed')] = '0x0' if isinstance(pilots[i].get(k.s('TraitsSeed')), str) else [False, '0x0']
                new[k.s('PilotRank')] = 0
                pe.set(P + [k('SquadronPilots'), i], new)
                plan.messages.append(msg('danger', 'sq_dismiss_what', file=fname, n=i + 1))
                summary = msg('info', 'chg_sq_dismiss', n=i + 1)
            else:
                if not filled(i):
                    plan.messages.append(msg('block', 'sq_empty'))
                    return plan
                if to < len(unlocked) and not unlocked[to]:
                    plan.messages.append(msg('block', 'sq_locked', n=to + 1))
                    return plan
                if action == 'sq_copy':
                    pe.set(P + [k('SquadronPilots'), to], _copy.deepcopy(pilots[i]))
                    plan.messages.append(msg('danger' if filled(to) else 'info', 'sq_copy_what', file=fname, n=i + 1, to=to + 1,
                                             replaced=1 if filled(to) else 0))
                    summary = msg('info', 'chg_sq_copy', n=i + 1, to=to + 1)
                else:
                    pe.set(P + [k('SquadronPilots'), to], _copy.deepcopy(pilots[i]))
                    pe.set(P + [k('SquadronPilots'), i], _copy.deepcopy(pilots[to]))
                    plan.messages.append(msg('info', 'sq_swap_what', file=fname, n=i + 1, to=to + 1))
                    summary = msg('info', 'chg_sq_swap', n=i + 1, to=to + 1)
        else:
            ships = p.get(k.s('ShipOwnership')) or []
            arch = p.get(k.s('ArchivedShipOwnership')) or []
            cc = p.get(k.s('CharacterCustomisationData')) or []
            legacy = p.get(k.s('ShipUsesLegacyColours'))
            fn = lambda o: ((o or {}).get(k.s('Resource')) or {}).get(k.s('Filename')) or ''
            a_used = lambda a: bool(fn(a.get(k.s('Ownership'))))
            empty_arch = next((a for a in arch if not a_used(a)), None)
            if action == 'ar_store':
                s = ii('ship')
                if not (0 <= s < len(ships)) or not fn(ships[s]):
                    plan.messages.append(msg('block', 'ar_bad'))
                    return plan
                if ship_type(fn(ships[s])) == 'corvette':
                    plan.messages.append(msg('block', 'ar_corvette'))
                    return plan
                active = [j for j, x in enumerate(ships) if fn(x)]
                if len(active) <= 1:
                    plan.messages.append(msg('block', 'ship_last'))
                    return plan
                j = next((j for j, a in enumerate(arch) if not a_used(a)), None)
                if j is None:
                    plan.messages.append(msg('block', 'ar_full', max=len(arch)))
                    return plan
                cbases = [b for b in p.get(k.s('PersistentPlayerBases'), [])
                          if (b.get(k.s('BaseType')) or {}).get(k.s('PersistentBaseTypes')) == 'PlayerShipBase'
                          and b.get(k.s('UserData')) == s]
                if cbases:
                    plan.messages.append(msg('block', 'ar_corvette'))
                    return plan
                ship = _copy.deepcopy(ships[s])
                name = ship.get(k.s('Name')) or ''
                cargo = list((ship.get(k.s('Inventory')) or {}).get(k.s('Slots')) or [])
                dest = params.get('cargo_to')
                moved = 0
                if cargo and dest not in (None, '', 'lose'):
                    d = int(dest)
                    if not (0 <= d < len(ships)) or d == s or not fn(ships[d]):
                        plan.messages.append(msg('block', 'ar_cargo_dest'))
                        return plan
                    dinv = ships[d][k.s('Inventory')]
                    valid = [(c[k.s('X')], c[k.s('Y')]) for c in dinv.get(k.s('ValidSlotIndices')) or []]
                    usedc = {(x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]) for x in dinv.get(k.s('Slots')) or []}
                    free = [c for c in sorted(valid, key=lambda c: (c[1], c[0])) if c not in usedc]
                    if len(free) < len(cargo):
                        plan.messages.append(msg('block', 'ar_cargo_nofit', need=len(cargo), free=len(free)))
                        return plan
                    new_slots = list(dinv.get(k.s('Slots')) or [])
                    for it, (x, y) in zip(cargo, free):
                        it = _copy.deepcopy(it)
                        it[k.s('Index')] = {k.s('X'): x, k.s('Y'): y}
                        new_slots.append(it)
                    pe.set(P + [k('ShipOwnership'), d, k('Inventory'), k('Slots')], new_slots)
                    moved = len(cargo)
                ship[k.s('Inventory')][k.s('Slots')] = []          # the game drops the cargo
                ship[k.s('Name')] = ''
                entry = _copy.deepcopy(arch[j])
                entry[k.s('Ownership')] = ship
                entry[k.s('ArchivedName')] = name
                entry[k.s('ArchivedClass')] = {k.s('ShipClass'): _ship_class_of(fn(ships[s]))}
                entry[k.s('ArchivedInventoryClass')] = _copy.deepcopy(((ships[s].get(k.s('Inventory')) or {}).get(k.s('Class')))
                                                                      or {k.s('InventoryClass'): 'C'})
                ci = _cc_index(s)
                if ci is not None and ci < len(cc) and k.s('Customisation') in entry:
                    entry[k.s('Customisation')] = _copy.deepcopy(cc[ci])
                if isinstance(legacy, list) and s < len(legacy) and k.s('UsesLegacyColours') in entry:
                    entry[k.s('UsesLegacyColours')] = bool(legacy[s])
                pe.set(P + [k('ArchivedShipOwnership'), j], entry)
                pe.set(P + [k('ShipOwnership'), s], jspan.loads(EMPTY_SHIP))
                if ci is not None and ci < len(cc) and empty_arch is not None and k.s('Customisation') in empty_arch:
                    pe.set(P + [k('CharacterCustomisationData'), ci], _copy.deepcopy(empty_arch[k.s('Customisation')]))
                if isinstance(legacy, list) and s < len(legacy):
                    pe.set(P + [k('ShipUsesLegacyColours'), s], False)
                if p.get(k.s('PrimaryShip')) == s:
                    nxt = next(j2 for j2 in active[active.index(s) + 1:] + active if j2 != s)
                    pe.set(P + [k('PrimaryShip')], nxt)
                    plan.messages.append(msg('warn', 'ar_primary_moves', n=nxt + 1))
                plan.messages.append(msg('info', 'ar_store_what', file=fname, name=name or '—', n=j + 1))
                if cargo:
                    plan.messages.append(msg('info', 'ar_cargo_moved', n=moved, to=int(dest) + 1) if moved else
                                         msg('danger', 'ar_cargo_lost', n=len(cargo)))
                summary = msg('info', 'chg_ar_store', name=name or '—')
            else:
                j = ii('i')
                if not (0 <= j < len(arch)) or not a_used(arch[j]):
                    plan.messages.append(msg('block', 'ar_bad'))
                    return plan
                s = next((i2 for i2, x in enumerate(ships) if not fn(x)), None)
                if s is None:
                    plan.messages.append(msg('block', 'ship_no_free'))
                    return plan
                a = arch[j]
                ship = _copy.deepcopy(a[k.s('Ownership')])
                name = a.get(k.s('ArchivedName')) or ''
                ship[k.s('Name')] = name
                pe.set(P + [k('ShipOwnership'), s], ship)
                ci = _cc_index(s)
                if ci is not None and ci < len(cc) and k.s('Customisation') in a:
                    pe.set(P + [k('CharacterCustomisationData'), ci], _copy.deepcopy(a[k.s('Customisation')]))
                if isinstance(legacy, list) and s < len(legacy) and k.s('UsesLegacyColours') in a:
                    pe.set(P + [k('ShipUsesLegacyColours'), s], bool(a[k.s('UsesLegacyColours')]))
                blank = _copy.deepcopy(empty_arch) if empty_arch is not None else None
                if blank is None:                        # storage full: an empty entry like the game's
                    blank = _copy.deepcopy(a)
                    blank[k.s('Ownership')] = jspan.loads(EMPTY_SHIP)
                    blank[k.s('ArchivedName')] = ''
                    blank[k.s('ArchivedClass')] = {k.s('ShipClass'): 'Freighter'}
                    blank[k.s('ArchivedInventoryClass')] = {k.s('InventoryClass'): 'C'}
                    if k.s('UsesLegacyColours') in blank:
                        blank[k.s('UsesLegacyColours')] = False
                new_arch = [_copy.deepcopy(x) for n2, x in enumerate(arch) if n2 != j] + [blank]
                for n2 in range(j, len(arch)):
                    pe.set(P + [k('ArchivedShipOwnership'), n2], new_arch[n2])
                plan.messages.append(msg('info', 'ar_take_what', file=fname, name=name or '—', n=s + 1))
                summary = msg('info', 'chg_ar_take', name=name or '—')
        fc = FileChange(f.file_index, f, pe.result())
        fc.json = pe.patched_json()
        plan.changes.append(fc)
    plan.summary = summary
    return plan
