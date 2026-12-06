"""Phase 5: the player's settlements (PlayerStateData.SettlementStatesV2) and an advisor.

Agreed limits (with the user): Olympian does NOT edit the settlement's stats and does NOT finish constructions
or upgrades. It only:
  * renames a settlement;
  * removes perks the settlement already has (it never adds any);
  * dismisses the pending decision (the game then brings the next one after its usual wait - resolving it in
    the game is what gives its rewards, the advisor says so).
Production is shown but not collected: the save keeps no accumulated amount (every slot reads 0 in real saves)
- the game works it out from its own timers when the player talks to the overseer, so collecting it here
would be a guess.

The game's own data behind what is shown (tools/build_gamedata.py): the perks table (texts, positive or
negative, which stat each one moves and how much) and GcSettlementGlobals (limits of each stat, the game's
good/bad thresholds, pending-decision texts, building names, the debt texts the game shows).

Which settlements are the player's: their Owner UID/LID is one of the player's own discovery-owner IDs
(CommonStateData.UsedDiscoveryOwnersV2). SettlementStatesV2 also keeps settlements of other players the
player visited; those are never shown or touched.
"""
from __future__ import annotations

import html
import json
import os
import re
import time
from pathlib import Path

from . import gamedata, missions
from .ops import FileChange, Plan, _common_checks, load_slot, manual_only, msg
from .pathedit import PathEdit
from .savefile import SaveFile, SaveFolder, file_names

NAME_MAX = 40
RACES = {'Traders': 'gek', 'Warriors': 'vykeen', 'Explorers': 'korvax', 'Builders': 'autophage'}
# known mission routes that start at a settlement, in the order the game offers them
ROUTE = [('SETTLEMENT_PRE', ''), ('SETTLE_CLAIM', ''), ('SETTLE_TUT', ''), ('SETTLE_MGR', ''),
         ('SENTINELS_1', 'drone_mech'), ('SENTINELS_2', 'drone_mech'), ('SENTINELS_3', 'drone_mech'),
         ('SENTINELS_4', 'drone_mech'), ('SENTINELS_5', 'drone_mech'),
         ('ROBOT_INTRO', 'autophage'), ('SETTLE_BUI_SE', 'autophage')]


IMG_WORDS = {'SLASH': '—', 'UNITSMALL': 'u', 'UNITS': 'u'}     # names of inline images left in game texts


def _clean(t: str) -> str:
    t = re.sub(r'%[A-Z0-9_]+%', '…', t or '')
    t = re.sub(r'\b(' + '|'.join(IMG_WORDS) + r')\b', lambda m: IMG_WORDS[m.group(1)], t)
    return re.sub(r'\s+', ' ', t).strip(' :')


def _named(t: str) -> str:
    """'' for a text that is only placeholders (procedural names the game makes up at run time)."""
    return t if re.sub(r'[…\s]', '', t) else ''


def owner_ids(f: SaveFile) -> set[str]:
    k = f.keys
    out = set()
    for o in ((f.json or {}).get(k.s('CommonStateData')) or {}).get(k.s('UsedDiscoveryOwnersV2')) or []:
        for key in ('UID', 'LID'):
            v = o.get(k.s(key)) if isinstance(o, dict) else None
            if v:
                out.add(str(v))
    return out


UPGRADE_STAGE = {'C': 'Upgrade1', 'B': 'Upgrade2', 'A': 'Upgrade3'}     # next class: C->B, B->A, A->S
NEXT_CLASS = {'C': 'B', 'B': 'A', 'A': 'S'}
PLAN_STEPS = 8


def _mid(rng) -> float:
    return (rng[0] + rng[1]) / 2 if rng else 0


def plan_steps(st: dict) -> dict:
    """The advisor's plan for one settlement, from the game's own building data (what each building adds to the
    stats with each class upgrade, what it costs and how long it takes).
    While there is debt: the upgrades that raise production minus upkeep the most, one after another (an upgraded
    lot offers its next class). Without debt: happiness first, then security (the Sentinels stat).
    Only lots whose building type Olympian has learned enter the plan."""
    sd = gamedata.settlement()
    contrib, costs = sd.get('contrib') or {}, sd.get('costs') or {}
    S = {x['key']: x['v'] for x in st['stats']}
    phase = 'debt' if (S.get('Debt') or 0) > 0 else 'mood'

    def gain(d):
        if phase == 'debt':
            return (_mid(d.get('Production')) - _mid(d.get('Upkeep')), 0)
        return (_mid(d.get('Happiness')), -_mid(d.get('Sentinels')))      # sentinel alert: lower is better

    known = [lot for lot in st['lots'] if lot.get('type') in contrib]
    # next class each known lot can reach in the game: built, not upgrading now, below S
    nxt = {lot['i']: lot['cls'] for lot in known
           if lot['built'] and lot['cls'] in UPGRADE_STAGE and not lot['up'] and not lot['building']}
    types = {lot['i']: lot['type'] for lot in known}
    steps, net = [], (S.get('Production') or 0) - (S.get('Upkeep') or 0)
    for _ in range(PLAN_STEPS):
        best = None
        for i, cls in nxt.items():
            stage = UPGRADE_STAGE.get(cls)
            d = contrib[types[i]].get(stage) or {}
            g = gain(d)
            if g > (0, 0) and (best is None or g > best[0]):
                best = (g, i, cls, stage, d)
        if not best:
            break
        g, i, cls, stage, d = best
        net += _mid(d.get('Production')) - _mid(d.get('Upkeep'))
        cost = costs.get(types[i], {}).get(stage)
        bt = sd.get('build_times', {}).get(types[i]) or sd.get('build_time_default')
        steps.append({'lot': i, 'type': types[i], 'from': cls, 'to': NEXT_CLASS[cls], 'fx': d,
                      'cost': {'id': cost[0], 'n': cost[1]} if cost else None, 'secs': bt, 'net': round(net)})
        if NEXT_CLASS[cls] in UPGRADE_STAGE:
            nxt[i] = NEXT_CLASS[cls]
        else:
            del nxt[i]
    return {'phase': phase, 'steps': steps, 'known': len(known),
            'built': sum(1 for lot in st['lots'] if lot['built']),
            'busy': [lot['i'] for lot in known if lot['up'] or lot['building']]}



def owned(f: SaveFile) -> list[tuple[int, dict]]:
    """(index in SettlementStatesV2, entry) of the player's own settlements."""
    k = f.keys
    ids = owner_ids(f)
    out = []
    for i, s in enumerate(f.psd().get(k.s('SettlementStatesV2')) or []):
        o = s.get(k.s('Owner')) or {}
        if ids and (o.get(k.s('UID')) in ids or (o.get(k.s('LID')) or None) in ids):
            out.append((i, s))
    return out


def _uid(s: dict, k) -> str:
    return f"{s.get(k.s('UniqueId')) or ''}:{s.get(k.s('SeedValue')) or ''}"


def stat_state(i: int, v: int) -> dict:
    """Position of a stat between the game's limits and the game's own good/bad thresholds for it.
    Debt is special: any debt stops the settlement's production (game text UI_SETTLEMENT_PROD_DEBT)."""
    st = gamedata.settlement().get('stats') or {}
    lo, hi = st['min'][i], st['max'][i]
    norm = max(0.0, min(1.0, (v - lo) / (hi - lo))) if hi > lo else 0.0
    q = norm if st['good_high'][i] else 1 - norm
    if st['names'][i] == 'Debt':
        state = 'bad' if v > 0 else 'good'
    else:
        state = 'bad' if q <= st['bad'][i] else 'good' if q >= st['good'][i] else 'mid'
    return {'key': st['names'][i], 'v': v, 'min': lo, 'max': hi, 'norm': round(norm, 4), 'state': state,
            'good_high': st['good_high'][i]}


def perk_info(pid: str, lang: str, tl: str | None = None) -> dict:
    """lang: names (game terms); tl: sentences, in the interface language."""
    tl = tl or lang
    sd = gamedata.settlement()
    base = (pid or '').lstrip('^').split('#')[0]
    p = (sd.get('perks') or {}).get(base)
    if not p:
        return {'id': pid, 'base': base, 'known': False, 'name': base, 'desc': '', 'neg': None, 'kind': 'unknown', 'fx': []}
    kind = 'starter' if p['start'] else 'blessing' if p['bless'] else 'job' if p['job'] else 'proc' if p['proc'] else 'extra'
    fx = []
    for stat, strength in p['fx']:
        rng = ((sd.get('strength') or {}).get(stat) or {}).get(strength) or [None, None]
        fx.append([stat, strength, rng[0], rng[1]])
    return {'id': pid, 'base': base, 'known': True, 'name': _named(_clean(gamedata.text(p['n'], lang))),
            'desc': _named(_clean(gamedata.text(p['d'], tl))), 'neg': p['neg'], 'kind': kind, 'fx': fx,
            'generated': '%' in gamedata.text(p['n'], 'en')}


def _pending(s: dict, k, lang: str, stats: list | None = None, names_lang: str = 'es') -> dict | None:
    jt = (s.get(k.s('PendingJudgementType')) or {}).get(k.s('SettlementJudgementType')) or 'None'
    if jt == 'None':
        return None
    J = gamedata.settlement().get('judgement') or {}
    types = J.get('types') or []
    i = types.index(jt) if jt in types else -1
    pick = lambda f: _clean(gamedata.text(J[f][i], lang)) if i >= 0 and J.get(f) and J[f][i] else ''
    custom = (s.get(k.s('PendingCustomJudgementID')) or '^').lstrip('^')
    # the request itself: a custom one is saved by id; for the others the save keeps only the type, so every
    # request of that type is listed (the game picks one of them when the player opens it)
    JD = gamedata.settlement().get('judgements') or {}
    one = (JD.get('custom') or {}).get(custom) if custom else None
    cases = [one] if one else [x for x in JD.get('generic') or [] if x.get('type') == jt]
    return {'type': jt, 'title': pick('title'), 'sub': pick('sub'), 'text': pick('text'), 'objective': pick('objective'),
            'custom': custom, 'exact': bool(one), 'cases': [_case(c, lang, names_lang, stats or []) for c in cases]}


def _jtext(d: dict, lang: str) -> str:
    """A game sentence of a judgement in the interface language, without the game's colour tags."""
    col = 'es' if lang.startswith('es') else 'ru' if lang.startswith('ru') else 'en'
    t = html.unescape((d or {}).get(col) or (d or {}).get('en') or '')
    return _clean(re.sub(r'<[^>]*>', '', t))


def _case(c: dict, lang: str, names_lang: str, stats: list) -> dict:
    """One possible request with its options, each option's effects and a suggestion: the option that helps the
    settlement's stats in a bad state most (none when no option is clearly better)."""
    sd = gamedata.settlement()
    state = {x['key']: x['state'] for x in stats}
    opts = []
    for o in c.get('opts') or []:
        fx = [[st, sg, *(((sd.get('strength') or {}).get(st) or {}).get(sg) or [None, None])] for st, sg in o.get('fx') or []]
        # perks come with a chance (the game may give one or none); the game hides some of them in its dialog
        perks = [(perk_info(pid, names_lang, lang), float(ch)) for pid, ch in o.get('perks') or []]
        size = lambda sg: 3 if sg.endswith('Large') else 2 if sg.endswith(('Medium', 'Wide')) else 1
        val = lambda st, sg: (1 if sg.startswith('Positive') else -1) * size(sg) * (2 if state.get(st) == 'bad' else 1)
        score = sum(val(st, sg) for st, sg, *_r in fx) + sum(ch * val(st, sg) for p, ch in perks for st, sg, *_r in p['fx'])
        opts.append({'text': _jtext(o.get('t'), lang), 'fx': fx, 'hidden': bool(o.get('hidden')),
                     'perks': [{'name': p['name'] or p['base'], 'neg': p['neg'], 'fx': p['fx'], 'chance': round(ch * 100)} for p, ch in perks],
                     'reward': o.get('reward'), 'chained': o.get('chained'), 'policy': o.get('policy'), 'score': score})
    ranked = sorted(range(len(opts)), key=lambda n: -opts[n]['score'])
    best = ranked[0] if len(ranked) > 1 and opts[ranked[0]]['score'] > 0 and opts[ranked[0]]['score'] - opts[ranked[1]]['score'] >= 1 else None
    return {'title': _jtext(c.get('title'), lang), 'question': _jtext(c.get('q'), lang), 'text': _named(_jtext(c.get('d'), lang).strip('. …')),
            'options': opts, 'best': best}


def _building(s: dict, k, name: str, lang: str) -> dict | None:
    cls = (s.get(k.s('NextBuildingUpgradeClass')) or {}).get(k.s('BuildingClass')) or 'None'
    if cls == 'None':
        return None
    key = (gamedata.settlement().get('buildings') or {}).get(cls) or ''
    t = gamedata.text(key, lang).replace('%SETTLEMENT%', name).strip() if key else ''
    return {'cls': cls, 'name': re.sub(r'\s+', ' ', t), 'index': s.get(k.s('NextBuildingUpgradeIndex'))}


def perk_label(p: dict) -> str:
    return p['name'] or p['desc'] or p['base']


def advice(st: dict, lang: str) -> list[dict]:
    """What the advisor says for one settlement: facts from the save, measured against the game's own data."""
    out = []
    S = {x['key']: x for x in st['stats']}
    debt, prod, cost = S['Debt']['v'], S['Production']['v'], S['Upkeep']['v']
    if debt > 0:
        out.append({'level': 'warn', 'code': 'adv_debt', 'p': {'debt': debt, 'prod': prod, 'cost': cost,
                    'game': _clean(gamedata.text('UI_SETTLEMENT_PROD_DEBT', lang)),
                    'tip': _clean(gamedata.text('UI_SETTLEMENT_PROD_DEBT_TIP', lang))}})
        out.append({'level': 'info', 'code': 'adv_debt_compare' if prod > cost else 'adv_debt_compare_bad',
                    'p': {'prod': prod, 'cost': cost}})
    # what is pulling each weak stat down: the settlement's own negative perks
    neg = {}
    for p in st['perks']:
        for stat, strength, _lo, _hi in p['fx']:
            if strength.startswith('Negative'):
                neg.setdefault(stat, []).append(perk_label(p))
    for x in st['stats']:
        # MaxPopulation reads 0 in current saves (the population itself is kept apart): not judged
        if x['state'] == 'bad' and x['key'] not in ('Debt', 'MaxPopulation'):
            out.append({'level': 'warn', 'code': 'adv_stat_bad', 'p': {'stat': x['key'], 'v': x['v'], 'max': x['max'],
                        'perks': ', '.join(neg.get(x['key'], [])[:4])}})
    negp = [p for p in st['perks'] if p['neg']]
    if negp:
        out.append({'level': 'info', 'code': 'adv_neg_perks', 'p': {'n': len(negp),
                    'names': ', '.join(perk_label(p) for p in negp[:6])}})
    if st['pending']:
        out.append({'level': 'info', 'code': 'adv_pending', 'p': {'title': st['pending']['title'] or st['pending']['type']}})
    if st['building']:
        out.append({'level': 'info', 'code': 'adv_building', 'p': {'name': st['building']['name'] or st['building']['cls']}})
    mp = gamedata.settlement().get('max_perks')
    if mp and len(st['perks']) >= mp:
        out.append({'level': 'info', 'code': 'adv_perks_full', 'p': {'n': len(st['perks']), 'max': mp}})
    if not out:
        out.append({'level': 'ok', 'code': 'adv_all_good', 'p': {}})
    return out


def route(files: list[SaveFile], lang: str, tl: str | None = None) -> list[dict]:
    """Known mission routes that start at a settlement, with the player's progress in each."""
    have = {}
    for m in missions.describe(files[:1], lang)['missions']:
        have.setdefault(m['id'], m)
    out = []
    for mid, reward in ROUTE:
        d = missions.info(mid) or {}
        m = have.get(mid)
        p = m['progress'] if m else None
        if m is None:
            state = 'absent'
        elif p == -1:
            state = 'inactive'
        elif p == missions.MARK:                       # the only reliable 'finished' value
            state = 'end'
        else:
            state = 'stage'
        title = _clean(gamedata.text(d.get('t', ''), lang)) or mid
        out.append({'id': mid, 'title': title, 'sub': _clean(gamedata.text(d.get('s', ''), lang)), 'state': state,
                    'progress': p, 'n': d.get('n'), 'reward': reward,
                    'steps': missions.steps(mid, p, tl or lang) if state == 'stage' else None,
                    'current': bool(m and m['current'])})
    return out


def describe(files: list[SaveFile], lang: str = 'es', text_lang: str | None = None) -> dict:
    """lang: names of items, buildings and perks; text_lang: the game's sentences (advice, judgements),
    which follow the interface language so they never mix with it."""
    tl = text_lang or lang
    f = files[0]
    k = f.keys
    sd = gamedata.settlement()
    if not sd:
        return {'available': False, 'settlements': [], 'route': []}
    hist = {h.get(k.s('SeedValue')): h for h in f.psd().get(k.s('SettlementHistory')) or [] if isinstance(h, dict)}
    out = []
    for i, s in owned(f):
        name = s.get(k.s('Name')) or ''
        stats = [stat_state(n, v) for n, v in enumerate((s.get(k.s('Stats')) or [])[:8])]
        perks = [{**perk_info(pid, lang, tl), 'i': j} for j, pid in enumerate(s.get(k.s('Perks')) or [])]
        prod = []
        for p in s.get(k.s('ProductionState')) or []:
            eid = (p.get(k.s('ElementId')) or '^').lstrip('^')
            if eid:
                prod.append({'id': eid, 'cap': p.get(k.s('ProductionAccumulationCap')), 'amount': p.get(k.s('Amount'))})
        h = hist.get(s.get(k.s('SeedValue'))) or {}
        st = {'uid': _uid(s, k), 'index': i, 'name': name,
              'race': RACES.get((s.get(k.s('Race')) or {}).get(k.s('AlienRace')), 'unknown'),
              'population': s.get(k.s('Population')), 'stats': stats, 'perks': perks,
              'pending': _pending(s, k, tl, stats, lang), 'last_judgement': s.get(k.s('LastJudgementTime')) or 0,
              'production': prod, 'building': _building(s, k, name, tl),
              'claimed': h.get(k.s('PlayerClaimedTime')) or 0, 'judgements_settled': h.get(k.s('JudgementsSettled')),
              'lots': _with_names(lots(s, k, _uid(s, k)), lang)}
        st['advice'] = advice(st, tl)
        st['plan'] = plan_steps(st)
        out.append(st)
    return {'available': True, 'settlements': out, 'route': route(files, lang, tl), 'max_perks': sd.get('max_perks'),
            'owner_found': bool(owner_ids(f)), 'max_population': sd.get('max_population'),
            'types': sorted(set((sd.get('buildings') or {})) | set((sd.get('build_times') or {}))),
            'names': {t: [[n[0], n[2 if lang.startswith('es') else 3 if lang.startswith('ru') else 1] or n[1], n[4]] for n in v]
                      for t, v in (sd.get('names') or {}).items()}}


# ------------------------------------------------------------------------------- actions -------
def _find(f: SaveFile, uid: str) -> int | None:
    k = f.keys
    for i, s in owned(f):
        if _uid(s, k) == uid:
            return i
    return None


def plan_settlement(folder: SaveFolder, slot: int, action: str, params: dict | None = None,
                    files: list[SaveFile] | None = None) -> Plan:
    params = params or {}
    plan = Plan('set_' + action, folder.path, staged=files is not None)
    files = files if files is not None else load_slot(folder, slot)
    _common_checks(plan, files, check_game=not plan.staged)
    if action not in ('rename', 'perk_remove', 'skip_decision'):
        raise LookupError(action)
    lang = str(params.get('lang') or 'es')
    uid = str(params.get('uid') or '')
    if action == 'perk_remove':
        def perks(f):
            s = next((x for x in describe([f], lang)['settlements'] if x['uid'] == uid), None)
            return [p['id'] for p in s['perks']] if s else None
        kept = manual_only(plan, files, lambda f: perks(f) != perks(files[0]))
        if kept is not None:
            files = kept
    first = next((s for s in describe(files[:1], lang)['settlements'] if s['uid'] == uid), None)
    if first is None:
        plan.messages.append(msg('block', 'set_not_found'))
        return plan
    label = first['name'] or '—'
    if action == 'rename':
        name = ' '.join(str(params.get('name') or '').split())
        if not name or len(name) > NAME_MAX or any(ord(c) < 32 for c in name):
            plan.messages.append(msg('block', 'set_name_invalid', max=NAME_MAX))
            return plan
        if name == first['name']:
            plan.messages.append(msg('block', 'set_nothing'))
            return plan
    if action == 'perk_remove':
        try:
            pick = sorted({int(x) for x in params.get('perks') or []})
            ids = [str(x) for x in params.get('ids') or []]
        except (TypeError, ValueError):
            pick, ids = [], []
        cur = [p['id'] for p in first['perks']]
        if not pick or any(not 0 <= x < len(cur) for x in pick) or ids != [cur[x] for x in pick]:
            plan.messages.append(msg('block', 'set_perk_pick'))
            return plan
        removed = [first['perks'][x] for x in pick]
    if action == 'skip_decision' and not first['pending']:
        plan.messages.append(msg('block', 'set_no_decision'))
        return plan

    now = int(time.time())
    for f in files:
        k = f.keys
        fname = file_names(f.file_index)[0]
        i = _find(f, uid)
        if i is None:
            plan.messages.append(msg('info', 'set_not_in_file', file=fname))
            continue
        base = k.psd + [k('SettlementStatesV2'), i]
        pe = PathEdit(f)
        if action == 'rename':
            pe.set(base + [k('Name')], name)
        elif action == 'perk_remove':
            cur = pe.get(base + [k('Perks')])
            want = [first['perks'][x]['id'] for x in pick]
            if [cur[x] if x < len(cur) else None for x in pick] != want:
                plan.messages.append(msg('block', 'set_files_differ', file=fname))
                return plan
            pe.set(base + [k('Perks')], [p for n, p in enumerate(cur) if n not in set(pick)])
        else:
            pe.set(base + [k('PendingJudgementType'), k('SettlementJudgementType')], 'None')
            pe.set(base + [k('PendingCustomJudgementID')], '^')
            pe.set(base + [k('LastJudgementTime')], now)
        fc = FileChange(f.file_index, f, pe.result())
        fc.json = pe.patched_json()
        plan.changes.append(fc)
    if not plan.changes:
        plan.messages.append(msg('block', 'set_not_found'))
        return plan
    if action == 'rename':
        plan.messages.append(msg('info', 'set_rename_what', old=label, new=name))
        plan.summary = msg('info', 'chg_set_rename', old=label, new=name)
    elif action == 'perk_remove':
        names = ', '.join(perk_label(p) for p in removed)
        plan.messages.append(msg('warn', 'set_perk_remove_what', n=len(removed), names=names, name=label))
        if any(p['neg'] is False for p in removed):
            plan.messages.append(msg('warn', 'set_perk_remove_positive'))
        plan.messages.append(msg('info', 'set_perk_remove_note'))
        plan.summary = msg('info', 'chg_set_perk_remove', n=len(removed), names=names, name=label)
    else:
        title = first['pending']['title'] or first['pending']['type']
        plan.messages.append(msg('warn', 'set_skip_what', title=title, name=label))
        plan.messages.append(msg('info', 'set_skip_note', lo=round(gamedata.settlement()['judgement']['wait'][0] / 60),
                                 hi=round(gamedata.settlement()['judgement']['wait'][1] / 60)))
        plan.summary = msg('info', 'chg_set_skip', title=title, name=label)
    return plan

# ---------------------------------------------------------------------- the 48 lots -------
# BuildingStates: one value per lot. Format deduced from the game's own saves (NMSE's reading,
# consistent with every save of the user's history); shown only, never written:
#   bits 0-6 all set = the building stands; 0 = lot not granted by the game yet;
#   bits 20/21, 22/23, 24/25 = upgrade to B / A / S started / confirmed; 27/28/29 = its timer ran out;
#   bit 26 = built. Confirmed in game: A->S completed = 0x3FF0007F; empty lots 0x25 / 0x35; new buildings
#   start at 0x27 / 0x37 (bit 1).
LOTS_PATH: Path | None = None              # learned "lot = building type" pairs (settings folder)


def _load_lots() -> dict:
    try:
        d = json.loads(LOTS_PATH.read_text(encoding='utf-8')) if LOTS_PATH else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def learn(uid: str, idx, cls: str) -> dict:
    """Remember the type of the lot the game offers to upgrade (the save names it). Returns all pairs."""
    lots = _load_lots()
    if LOTS_PATH and uid and isinstance(idx, int) and 0 <= idx < 48 and cls and cls != 'None':
        mine = lots.setdefault(uid, {})
        if mine.get(str(idx)) != cls:
            mine[str(idx)] = cls
            try:
                tmp = LOTS_PATH.with_name(LOTS_PATH.name + '.tmp')
                tmp.write_text(json.dumps(lots, indent=1), encoding='utf-8')
                os.replace(tmp, LOTS_PATH)
            except OSError:
                pass
    return lots


# shortcut: settlement.names and settlement.judgements were added to gamedata.json by a one-off extraction
# (2/dec/2026); build_gamedata.py does not produce them yet, so add them there before the next full rebuild
# ---- which building stands on each lot, and its name, as the game works them out --------------------------
# Neither is stored. The game lays a settlement out from one of its cluster layouts (planetbuildingtable; three
# normal, three for the autophage Builders) and gives every lot a seed from the settlement's seed; the name is
# one of the variants of the building's type picked with that seed. Checked against the player's saves: the
# seed of the lot the game offers equals the one worked out here, and six known names match.
_A, _M, _M64 = 0x5A76F899, 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF


def _step(s):                                    # the game's multiply-with-carry generator
    x = (s[0] * _A + s[1]) & _M64
    return x & _M, x >> 32


def _seeded(seed: int):
    lo, hi = seed & _M, seed >> 32
    return (lo == 0) + lo, (((lo >> 16) | (lo << 16)) & _M) ^ hi ^ lo


def _f32(v: float) -> float:
    import struct
    return struct.unpack('f', struct.pack('f', v))[0]


def _mix(lo1: int, lo2: int) -> int:
    x = (((lo2 << 32) | lo1) ^ (lo2 >> 1)) & _M64
    x = (x * 0x64DD81482CBD31D7) & _M64
    x = ((x ^ (x >> 33)) * 0xE36AA5C613612997) & _M64
    return x ^ (x >> 33)


def cluster(seed: int, layout: list) -> dict:
    """{lot: (building type, building seed)} of a settlement laid out with `layout` ([type, probability, min, max]);
    lot 0 is the hub, with the settlement's own seed; at most 41 lots."""
    s = _step(_step(_step(_seeded(seed))))
    out, slot = {0: ('Settlement_Hub', seed)}, 1
    for cls, prob, mn, mx in layout:
        if _f32(prob) < 1.0:
            s = _step(s)
            if _f32(s[0] * 2.3283064370807974e-10) > _f32(prob):
                continue
        s = _step(s)
        for _ in range(mn + ((s[0] * (mx - mn + 1)) >> 32)):
            if slot > 40:
                break
            s = _step(s)                         # the model variant
            s1 = _step(s)
            s = _step(s1)
            out[slot] = (cls, _mix(s1[0], s[0]))
            slot += 1
    return out


_NAME_FMT = {'Settlement_LandingZone': ('PAD', 'UP_PAD'), 'Settlement_Bar': ('BAR', 'UP_BAR'),
             'Settlement_Tower': ('TOWER', 'UP_TWR'), 'Settlement_Market': ('MARKET', 'UP_MKT'),
             'Settlement_Small': ('SMALL', 'UP_SML'), 'Settlement_SmallIndustrial': ('UNIT', 'UP_UNT'),
             'Settlement_Medium': ('MEDIUM', 'UP_MED'), 'Settlement_Large': ('LARGE', 'UP_LRG'),
             'Settlement_Double': ('DOUBLE', 'UP_DBL'), 'Settlement_Farm': ('FARM', 'UP_FRM'),
             'Settlement_Factory': ('FACT', 'UP_FAC'), 'Settlement_Clump': ('CLUMP', 'CLUMP'),
             'Settlement_Builders_RoboArm': ('RARM', 'RARM')}
_NAME_FIXED = {'Settlement_Hub': 'HUB', 'Settlement_Monument': 'HUB', 'Settlement_Hub_Builders': 'HUB',
               'Settlement_SheriffsOffice': 'SHERIFF', 'Settlement_FishPond': 'FISH_1'}


def name_id(btype: str, bseed: int, upgraded: bool, builders: bool = False) -> str | None:
    """The text id of a building's name: one of the n variants of its type, picked with the building's seed.
    shortcut: "upgraded" names (UP_) taken from class A and S, which fits every known case but was not read in
    the code; confirm with more lots."""
    if btype in _NAME_FIXED:
        fx = _NAME_FIXED[btype]
        return ('UI_SETTLEMENT_BUI_NAME_' if builders and fx in ('HUB', 'SHERIFF') else 'UI_SETTLEMENT_POI_NAME_') + fx
    if btype not in _NAME_FMT:
        return None
    base = 'UI_SETTLEMENT_POI_NAME_' + _NAME_FMT[btype][1 if upgraded else 0]
    ids = {n[0] for v in ((gamedata.settlement() or {}).get('names') or {}).values() for n in v}
    n = 0
    while f'{base}_{n + 1}' in ids:
        n += 1
    return f'{base}_{(((_step(_seeded(bseed))[0]) * n) >> 32) + 1}' if n else None


def _as_int(v) -> int:
    return int(v, 16) if isinstance(v, str) else int(v or 0)


def layout_lots(s: dict, k, taught: dict) -> dict:
    """{lot: (type, building seed)} for the lots every still-possible layout agrees on. The layout is pinned by
    the race, the lot the game offers next (its class and seed are saved) and the lots the player taught."""
    lay = (gamedata.settlement() or {}).get('layouts') or {}
    seed = _as_int(s.get(k.s('SeedValue')))
    if not lay or not seed:
        return {}
    race = ((s.get(k.s('Race')) or {}).get(k.s('AlienRace')) or '') if isinstance(s.get(k.s('Race')), dict) else ''
    want = 'SETTLEMENT_BUI#' if race == 'Builders' else 'SETTLEMENT#'
    nxt, nseed = s.get(k.s('NextBuildingUpgradeIndex')), _as_int(s.get(k.s('NextBuildingUpgradeSeedValue')))
    ncls = (s.get(k.s('NextBuildingUpgradeClass')) or {}).get(k.s('BuildingClass'))
    found = []
    for key, layout in lay.items():
        if not key.startswith(want):
            continue
        c = cluster(seed, layout)
        if isinstance(nxt, int) and nxt >= 0 and nseed and c.get(nxt) != (ncls, nseed):
            continue
        if any(c.get(int(i), (None,))[0] != t for i, t in taught.items()):
            continue
        found.append(c)
    if not found:
        return {}
    return {i: v for i, v in found[0].items() if all(c.get(i) == v for c in found[1:])}


def building_names(btype: str | None) -> list:
    """The game's names for a building type: [[text id, en, es, ru, upgraded 0/1], ...]. The game picks one of
    them in code, so the save does not say which one a lot has: the player tells Olympian."""
    return ((gamedata.settlement() or {}).get('names') or {}).get(btype or '') or []


def teach(uid: str, idx: int, btype: str | None, name: str | None = None) -> bool:
    """The player tells Olympian which building stands on a lot (when the game has not named it yet), so the
    end of its timers can be worked out, and optionally its exact name in the game. btype None forgets it.
    Kept with the settings, never in the save."""
    types = (gamedata.settlement() or {}).get('buildings') or {}
    if not LOTS_PATH or not uid or not isinstance(idx, int) or not 0 <= idx < 48 or (btype is not None and btype not in types):
        return False
    if name and name not in {n[0] for n in building_names(btype)}:
        return False
    lots = _load_lots()
    mine = lots.setdefault(uid, {})
    names = lots.setdefault('_names', {}).setdefault(uid, {})
    if btype is None:
        mine.pop(str(idx), None)
        names.pop(str(idx), None)
    else:
        mine[str(idx)] = btype
        if name:
            names[str(idx)] = name
        else:
            names.pop(str(idx), None)
    try:
        tmp = LOTS_PATH.with_name(LOTS_PATH.name + '.tmp')
        tmp.write_text(json.dumps(lots, indent=1), encoding='utf-8')
        os.replace(tmp, LOTS_PATH)
    except OSError:
        return False
    return True


def lot_state(v: int) -> dict:
    v = v if isinstance(v, int) else 0
    if v == 0 or (v & 0x7F) != 0x7F:
        return {'built': False, 'cls': None, 'up': None, 'ready': False}
    bit = lambda n: bool(v >> n & 1)
    cls = 'S' if bit(25) else 'A' if bit(23) else 'B' if bit(21) else 'C'
    up, ready = None, False
    # bits 27/28/29: the game's timer for the upgrade to B/A/S ran out; the player still has to complete it
    # (seen 15/nov: 0x410007F in progress -> 0xC10007F timer done, start time cleared -> 0xC30007F completed)
    for to, (st, ok, done) in (('B', (20, 21, 27)), ('A', (22, 23, 28)), ('S', (24, 25, 29))):
        if bit(st) and not bit(ok):
            up, ready = to, bit(done)
            break
    return {'built': True, 'cls': cls, 'up': up, 'ready': ready}


def _ends(btype: str | None, start: int) -> int | None:
    """When the game's timer for a stage or class upgrade runs out (unix seconds), if the lot's type is known:
    start + SettlementBuildingTimes[type] (BuildingUpgradeTimeInSeconds when 0). Not counted: the "free upgrade"
    game option (10 s) and the 0.2 speed-up of one early mission, so the real end can only come sooner."""
    if not btype or not start or start <= 0:
        return None
    st = (gamedata.load() or {}).get('settlement') or {}
    if 'build_time_default' not in st:
        return None
    return start + int((st.get('build_times') or {}).get(btype) or st['build_time_default'])


def lots(s: dict, k, uid: str) -> list[dict]:
    states = s.get(k.s('BuildingStates')) or []
    stamps = s.get(k.s('LastBuildingUpgradesTimestamps')) or []
    nxt = s.get(k.s('NextBuildingUpgradeIndex'))
    ncls = (s.get(k.s('NextBuildingUpgradeClass')) or {}).get(k.s('BuildingClass')) or 'None'
    all_lots = learn(uid, nxt, ncls)
    known, names = dict(all_lots.get(uid, {})), dict((all_lots.get('_names') or {}).get(uid, {}))
    builders = 'Builders' in json.dumps(s.get(k.s('Race')) or '')
    worked = layout_lots(s, k, known)
    for i, (btype, bseed) in worked.items():          # what the game works out fills what nobody taught
        known.setdefault(str(i), btype)
        if str(i) not in names and known[str(i)] == btype:
            v = states[i] if i < len(states) else 0
            st = lot_state(v)
            if st['built'] or v & 0x02 or (i < len(stamps) and isinstance(stamps[i], int) and stamps[i] > 0):
                nid = name_id(btype, bseed, st['cls'] in ('A', 'S'), builders)
                if nid:
                    names[str(i)] = nid
    out = []
    for i in range(48):
        v = states[i] if i < len(states) else 0
        st = lot_state(v)
        ts = stamps[i] if i < len(stamps) and isinstance(stamps[i], int) else 0
        # empty lots sit at 0x25 / 0x35; bit 1 marks a new building under construction (0x27 / 0x37 when it
        # starts, more low bits per stage: 0x2F, 0x3F). The start time is set while a stage runs; without it the
        # next stage waits for the player
        building = not st['built'] and (ts > 0 or bool(v & 0x02))
        out.append({'ends': _ends(known.get(str(i)), ts) if (st['up'] and not st['ready'] or building) else None,
                    'i': i, **st, 'type': known.get(str(i)),
                    'name_id': names.get(str(i)) if names.get(str(i)) in {n[0] for n in building_names(known.get(str(i)))} else None,
                    'since': ts if (st['up'] or building) and ts > 0 else None,
                    'building': building, 'stage_running': building and ts > 0,
                    'offered': i == nxt and ncls != 'None', 'raw': v})
    return out


def _with_names(out: list[dict], lang: str) -> list[dict]:
    """The game's name of each lot the player named, in the content language (es*, ru, otherwise English)."""
    col = 2 if lang.startswith('es') else 3 if lang.startswith('ru') else 1
    for lot in out:
        n = next((x for x in building_names(lot['type']) if x[0] == lot['name_id']), None)
        lot['name'] = (n[col] or n[1]) if n else None
    return out


def learn_history(dirs: list[Path]) -> int:
    """Learn "lot = type" pairs from older copies of the saves (backups and restore points): each save names
    only the lot the game offers to upgrade at that moment, so the history knows many more lots than the
    open save. Each file is read once (remembered by path, size and date). Returns how many files were read."""
    from . import hgfile
    from .keys import Keys
    if not LOTS_PATH:
        return 0
    lots = _load_lots()
    seen = lots.setdefault('_seen', {})
    read = 0
    for d in dirs:
        if not d or not Path(d).is_dir():
            continue
        for p in sorted(Path(d).glob('*/save*.hg')):
            try:
                st = p.stat()
            except OSError:
                continue
            tag = f'{st.st_size}:{int(st.st_mtime)}'
            if seen.get(str(p)) == tag:
                continue
            seen[str(p)] = tag
            try:
                raw = hgfile.decompress(p.read_bytes()).rstrip(b'\x00')
                k = Keys(obfuscated=b'"BaseContext"' not in raw)
                j = json.loads(raw.decode('utf-8', 'surrogateescape'))
                sts = j[k.s('BaseContext')][k.s('PlayerStateData')].get(k.s('SettlementStatesV2')) or []
            except Exception:  # noqa: BLE001 - an unreadable old copy is skipped, never fatal
                continue
            read += 1
            for s in sts:
                idx = s.get(k.s('NextBuildingUpgradeIndex'))
                cls = (s.get(k.s('NextBuildingUpgradeClass')) or {}).get(k.s('BuildingClass'))
                uid = _uid(s, k)
                if isinstance(idx, int) and 0 <= idx < 48 and cls and cls != 'None' and uid != ':':
                    lots.setdefault(uid, {}).setdefault(str(idx), cls)
    try:
        tmp = LOTS_PATH.with_name(LOTS_PATH.name + '.tmp')
        tmp.write_text(json.dumps(lots, indent=1), encoding='utf-8')
        os.replace(tmp, LOTS_PATH)
    except OSError:
        pass
    return read
