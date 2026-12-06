"""Tests against copies of real saves (tests/fixture, not published: they are personal). Never touches the originals.
Tests that need them are skipped when tests/fixture is empty."""
import json
import shutil
from pathlib import Path

import pytest

from olympian.core import hgfile, jspan, meta, safety, ops
from olympian.core.coords import Address, galaxies
from olympian.core.keys import OBF, mapping
from olympian.core.savefile import SaveFolder, SaveFile, verify_pair, files_of_slot, file_names

FIX = Path(__file__).parent / 'fixture'


@pytest.fixture
def folder(tmp_path):
    # tests/fixture holds copies of real saves; they are personal, so they are not published with the repo
    if not (FIX / 'save.hg').is_file():
        pytest.skip('no save fixtures (put copies of a save folder in tests/fixture)')
    d = tmp_path / 'st_test'
    shutil.copytree(FIX, d)
    return SaveFolder(d)


def test_keys_match_mapping():
    m = mapping()
    for name, key in OBF.items():
        assert m.get(key) == name, (name, key, m.get(key))


def test_roundtrip_all_files(folder):
    for fi in folder.file_indices():
        f = folder.file(fi).load()
        assert f.meta.size_decompressed == len(f.raw)
        jspan.loads(f.raw)
        hg, mf = f.build(f.raw)
        assert verify_pair(hg, mf, f.meta_index, f.raw) == []
        assert meta.decrypt(meta.encrypt(bytes(f.meta.raw), f.meta_index), f.meta_index) == bytes(f.meta.raw)


def test_meta_key_is_slot_specific(folder):
    f = folder.file(1).load()
    enc = f.meta.encrypt_for(4)
    with pytest.raises(ValueError):
        meta.Meta.load(enc, 2)
    assert meta.Meta.load(enc, 4).size_decompressed == len(f.raw)


def test_pure_python_lz4_fallback(folder):
    f = folder.file(2).load()
    # literal-only block produced by the fallback must decompress with the real lz4 too
    import lz4.block
    chunk = f.raw[:0x80000]
    lit = bytearray()
    n = len(chunk)
    lit.append(0xF0); rest = n - 15
    while rest >= 255:
        lit.append(255); rest -= 255
    lit.append(rest); lit += chunk
    assert lz4.block.decompress(bytes(lit), uncompressed_size=n) == chunk


def test_glyphs_and_galactic():
    a = Address.from_glyphs('121905417A6B', 0)
    assert (a.planet, a.system, a.y, a.z, a.x) == (1, 0x219, 5, 0x417, -1429)
    assert a.to_glyphs() == '121905417A6B'
    b = Address.from_galactic(a.to_galactic(), 0, planet=1)
    assert (b.x, b.y, b.z, b.system) == (a.x, a.y, a.z, a.system)
    assert Address(0, 0, 0, 0, 0).to_galactic() == '07FF:007F:07FF:0000'
    assert len(galaxies()) == 256 and galaxies()[29]['name'] == 'Sudzerbal'


def test_describe_slot(folder):
    d = ops.describe_slot(folder, 1)
    assert len(d['files']) == 2
    assert d['files'][0]['ships'][0]['name'] == 'Olympian Firefly Class S'


def _semantic(f):
    return jspan.loads(f.raw)


def test_set_primary(folder):
    plan = ops.plan_set_primary(folder, 1, 8)
    assert not plan.blocked
    rep = ops.apply(plan)
    assert all(v['ok'] for v in rep['verified'])
    for fi in (1, 2):
        f = folder.file(fi).load()
        assert f.psd()['aBE'] == 8
    assert Path(rep['backup']).is_dir()


def test_set_primary_empty_slot_blocked(folder):
    plan = ops.plan_set_primary(folder, 1, 10)   # slot 11 is empty in the fixture
    assert plan.blocked


def test_travel_only_expected_changes(folder):
    before = {fi: _semantic(folder.file(fi).load()) for fi in (1, 2)}
    addr = Address(galaxy=29, x=-923, y=7, z=-1491, system=1, planet=0)
    plan = ops.plan_travel(folder, 1, addr, 'ship')
    assert not plan.blocked
    ops.apply(plan)
    for fi in (1, 2):
        after = _semantic(folder.file(fi).load())
        exp = before[fi]
        p = exp['vLc']['6f=']
        for ua in ('yhJ', 'ux@'):
            p[ua]['Iis'] = 29
            ga = p[ua]['oZw']
            ga.update({'dZj': -923, 'IyE': 7, 'uXE': -1491, 'vby': 1, 'jsv': 0})
        sp = exp['vLc']['rnc']
        pos = sp['mEH']
        newpos = [pos[0], pos[1] + ops.SPAWN_LIFT, pos[2], pos[3]]
        sp['jk4'] = 'InShip'
        for key in ('mEH', 'tmM', 'tnP'):
            sp[key] = newpos
        sp['lKr'] = False
        assert after == exp


def test_copy_slot_and_name(folder):
    assert any(m['code'] == 'dest_not_empty' for m in ops.plan_copy_slot(folder, 2, 2, 'x').messages)
    plan = ops.plan_copy_slot(folder, 2, 3, 'Prueba Olympian')       # slot 3 is empty in the fixture
    assert not any(m['code'] == 'dest_not_empty' for m in plan.messages)
    ops.apply(plan)
    src = _semantic(folder.file(2).load())
    src['<h0']['Pk4'] = 'Prueba Olympian'
    src['vLc']['6f='].pop('Pk4', None)
    for fi in (5, 6):
        f = folder.file(fi).load()
        assert f.meta.name == 'Prueba Olympian' and ops.save_name(f) == ('Prueba Olympian', True)
        assert _semantic(f) == src


def test_rename_writes_where_the_game_reads(folder):
    # slot 2 in the fixture carries the stray PlayerStateData.SaveName written by old versions
    assert 'Pk4' in folder.file(3).load().psd()
    ops.apply(ops.plan_rename(folder, 2, 'Uno'))
    ops.apply(ops.plan_rename(folder, 2, 'Dos'))
    for fi in (3, 4):
        f = folder.file(fi).load()
        assert f.meta.name == 'Dos' and f.json['<h0']['Pk4'] == 'Dos'
        assert 'Pk4' not in f.psd()                               # stray copy removed
        assert ops.save_name(f) == ('Dos', True)


def test_name_not_persisted_is_flagged(folder):
    # manifest has a name but the JSON field the game reads is empty -> the game would lose it
    f = folder.file(1).load()
    if f.json['<h0']['Pk4'] == '' and f.meta.name:
        assert ops.save_name(f) == (f.meta.name, False)


def test_same_slot_copy_blocked(folder):
    assert ops.plan_copy_slot(folder, 1, 1, 'x').blocked


def test_restore_point_roundtrip(folder):
    names = ['save.hg', 'mf_save.hg', 'save2.hg', 'mf_save2.hg']
    orig = {n: (folder.path / n).read_bytes() for n in names}
    p = safety.create_point(folder.path, names, 'antes', 1)
    ops.apply(ops.plan_set_primary(folder, 1, 2))
    assert (folder.path / 'save.hg').read_bytes() != orig['save.hg']
    pid = f'{safety.POINTS_DIR}/{p.name}'
    ops.apply(ops.plan_restore(folder, pid))
    for n in names:
        assert (folder.path / n).read_bytes() == orig[n]


def test_point_id_traversal_rejected(folder):
    with pytest.raises(ValueError):
        safety.point_dir(folder.path, '_OlympianRestorePoints/../../etc')


def test_changed_on_disk_guard(folder):
    plan = ops.plan_set_primary(folder, 1, 2)
    import os, time
    p = folder.path / 'save.hg'
    os.utime(p, (time.time() + 5, time.time() + 5))
    with pytest.raises(RuntimeError):
        ops.apply(plan)


# ---------------------------------------------------------------- v0.1.1 ------------------
from olympian.core.session import Session  # noqa: E402


def _psd(folder, fi):
    f = SaveFile(folder.path, fi).load()
    return f, f.psd(), f.keys


def test_reorder_moves_everything_consistently(folder):
    f, p, k = _psd(folder, 1)
    ships = p[k.s('ShipOwnership')]
    n = len(ships)
    filled = [i for i, s in enumerate(ships) if s[k.s('Resource')][k.s('Filename')]]
    empties = [i for i in range(n) if i not in filled]
    order = list(reversed(filled)) + empties
    plan = ops.plan_reorder(folder, 1, order)
    assert not plan.blocked
    ops.apply(plan)
    for fi in (1, 2):
        old_f = SaveFile(folder.path, fi)
        g, q, k2 = _psd(folder, fi)
        old = jspan.loads((folder.path / '_OlympianBackups').glob('*reorder*').__next__().joinpath(
            f'save{"" if fi == 1 else fi}.hg').read_bytes() and hgfile.decompress(
            next((folder.path / '_OlympianBackups').glob('*reorder*')).joinpath(f'save{"" if fi == 1 else fi}.hg').read_bytes()))
        op = old[k2.s('BaseContext')][k2.s('PlayerStateData')]
        o2n = {o: nw for nw, o in enumerate(order)}
        assert q[k2.s('ShipOwnership')] == [op[k2.s('ShipOwnership')][i] for i in order]
        assert q[k2.s('PrimaryShip')] == o2n[op[k2.s('PrimaryShip')]]
        if k2.s('ShipUsesLegacyColours') in op:
            assert q[k2.s('ShipUsesLegacyColours')] == [op[k2.s('ShipUsesLegacyColours')][i] for i in order]
        if k2.s('CorvetteEditAssociatedShipIndex') in op:
            assert q[k2.s('CorvetteEditAssociatedShipIndex')] == o2n.get(op[k2.s('CorvetteEditAssociatedShipIndex')], op[k2.s('CorvetteEditAssociatedShipIndex')])
        bt, pbt = k2.s('BaseType'), k2.s('PersistentBaseTypes')
        olds = [b[k2.s('UserData')] for b in op[k2.s('PersistentPlayerBases')] if b.get(bt, {}).get(pbt) == 'PlayerShipBase']
        news = [b[k2.s('UserData')] for b in q[k2.s('PersistentPlayerBases')] if b.get(bt, {}).get(pbt) == 'PlayerShipBase']
        assert olds and news == [o2n[x] for x in olds]
        # every other top-level PSD key unchanged
        for key in op:
            if key not in (k2.s('ShipOwnership'), k2.s('PrimaryShip'), k2.s('ShipUsesLegacyColours'),
                           k2.s('CorvetteEditAssociatedShipIndex'), k2.s('PersistentPlayerBases')):
                assert q[key] == op[key], key


def test_reorder_rejects_bad_permutation(folder):
    plan = ops.plan_reorder(folder, 1, [0, 0, 1])
    assert plan.blocked


def test_restore_to_other_slot(folder):
    d = safety.create_point(folder.path, ['save3.hg', 'mf_save3.hg', 'save4.hg', 'mf_save4.hg'], 'pre', 2)
    pid = '_OlympianRestorePoints/' + d.name
    plan = ops.plan_restore_to(folder, pid, 4)          # slot 4 is empty
    assert not plan.blocked and not any(m['code'] == 'restore_overwrites' for m in plan.messages)
    ops.apply(plan)
    for src_fi, dst_fi in ((3, 7), (4, 8)):
        a = SaveFile(folder.path, src_fi).load()
        b = SaveFile(folder.path, dst_fi).load()        # decrypts with slot 4's key, or raises
        assert a.raw == b.raw and b.meta.name == a.meta.name
    plan = ops.plan_restore_to(folder, pid, 1)           # occupied -> danger warning
    assert any(m['code'] == 'restore_overwrites' for m in plan.messages)


def test_point_details_from_manifest(folder):
    d = safety.create_point(folder.path, ['save3.hg', 'mf_save3.hg'], 'x', 2)
    info = {'id': '_OlympianRestorePoints/' + d.name}
    det = ops.point_details(folder.path, info)
    assert det['from_slot'] == 2 and det['save_name'] == 'PreLivingShipv2' and det['playtime'] > 0


def test_session_stage_save_discard(folder):
    before = {p.name: p.read_bytes() for p in folder.path.glob('*.hg')}
    s = Session(folder, 1)
    plan = ops.plan_set_primary(folder, 1, 3, files=s.views())
    assert plan.staged and not any(m['code'] == 'game_unknown' for m in plan.messages)
    s.stage(plan)
    plan2 = ops.plan_rename(folder, 1, 'Sesion', files=s.views())
    s.stage(plan2)
    assert s.dirty and len(s.changes) == 2
    assert {p.name: p.read_bytes() for p in folder.path.glob('*.hg')} == before   # nothing written yet
    assert s.describe()['files'][0]['primary_ship'] == 3
    s.reload()                                                                     # discard
    assert not s.dirty
    s.stage(ops.plan_set_primary(folder, 1, 3, files=s.views()))
    s.stage(ops.plan_rename(folder, 1, 'Sesion', files=s.views()))
    rep = s.save()
    assert all(v['ok'] for v in rep['verified']) and not s.dirty
    f, p, k = _psd(folder, 1)
    assert p[k.s('PrimaryShip')] == 3 and f.meta.name == 'Sesion'


def test_session_undo_redo_by_step(folder):
    s = Session(folder, 1)
    raw0 = dict(s.work)
    prim0 = s.describe()['files'][0]['primary_ship']
    s.stage(ops.plan_set_primary(folder, 1, 3, files=s.views()))
    raw1 = dict(s.work)
    s.stage(ops.plan_rename(folder, 1, 'Paso2', files=s.views()))
    assert s.describe()['can_undo'] and not s.describe()['can_redo']
    assert s.undo() and len(s.changes) == 1 and s.work == raw1 and not any(s.names.values())
    assert s.undo() and not s.changes and s.work == raw0 and not s.dirty
    assert s.describe()['files'][0]['primary_ship'] == prim0 and not s.undo()
    assert s.redo() and s.describe()['files'][0]['primary_ship'] == 3
    assert s.redo() and len(s.changes) == 2 and any(s.names.values()) and not s.redo()
    s.undo()
    s.stage(ops.plan_set_primary(folder, 1, 2, files=s.views()))      # a new change drops what was undone
    assert not s.describe()['can_redo'] and len(s.changes) == 2
    rep = s.save()
    assert all(v['ok'] for v in rep['verified'])
    f, p, k = _psd(folder, 1)
    assert p[k.s('PrimaryShip')] == 2


def test_session_save_guard(folder):
    import os, time
    s = Session(folder, 1)
    s.stage(ops.plan_set_primary(folder, 1, 3, files=s.views()))
    t = time.time() + 10
    os.utime(folder.path / 'save.hg', (t, t))
    with pytest.raises(RuntimeError, match='changed_on_disk'):
        s.save()


# ---------------------------------------------------------------- phase 2a: ships ----------
from olympian.core import ships as SH  # noqa: E402

# fixture slot 1: 0 Firefly (sentinel S), 1-2 living, 3-4 corvettes, 5 sentinel C (unnamed),
# 6-7 exotic S, 8-9 sentinels S, 10-11 empty


def _ships(folder, fi=1):
    f = SaveFile(folder.path, fi).load()
    return f.psd()[f.keys.s('ShipOwnership')], f.psd(), f.keys


def _stage_and_save(folder, ship, op, **params):
    s = Session(folder, 1)
    plan = SH.plan_ship(folder, 1, ship, op, params, files=s.views())
    assert not plan.blocked, plan.messages
    s.stage(plan)
    rep = s.save()
    assert all(v['ok'] for v in rep['verified'])
    return plan


def test_ship_actions_respect_protections(folder):
    for ship, op in [(3, 'expand'), (3, 'duplicate'), (3, 'seed'), (3, 'copy_tech'),
                     (1, 'expand'), (1, 'copy_tech'), (10, 'repair'),
                     (0, 'set_class'), (5, 'set_class'), (0, 'set_sc')]:          # class/SC editing removed
        plan = SH.plan_ship(folder, 1, ship, op, {'seed': '0x1', 'cls': 'S', 'from': 0})
        assert plan.blocked, (ship, op)


def test_ship_rename_only_touches_that_name(folder):
    before, _, k = _ships(folder)
    _stage_and_save(folder, 5, 'rename', name='Centinela Uno')
    after, _, _ = _ships(folder)
    assert after[5][k.s('Name')] == 'Centinela Uno'
    assert [s for i, s in enumerate(after) if i != 5] == [s for i, s in enumerate(before) if i != 5]


def _damage(folder, ship=0, fi_slot=1):
    """Make one installed module of a ship damaged in both files of the slot (as a crashed ship has it)."""
    from olympian.core import jsonedit as JE
    s = Session(folder, fi_slot)
    views = s.views()
    k = views[0].keys
    sh = views[0].psd()[k.s('ShipOwnership')][ship]
    j = next(i for i, x in enumerate(sh[k.s('Inventory_TechOnly')][k.s('Slots')])
             if x[k.s('Type')][k.s('InventoryType')] == 'Technology' and isinstance(x.get(k.s('DamageFactor')), float))
    path = [k.s('BaseContext'), k.s('PlayerStateData'), k.s('ShipOwnership'), ship, k.s('Inventory_TechOnly'),
            k.s('Slots'), j, k.s('DamageFactor')]
    for fi in range(len(views)):
        plan = JE.plan_json_edit(folder, fi_slot, {'file': fi, 'path': path, 'value': 0.5}, files=s.views())
        assert not plan.blocked, plan.messages
        s.stage(plan)
    assert all(v['ok'] for v in s.save()['verified'])
    return j


def _dmg(it, k):
    return it[k.s('Type')][k.s('InventoryType')] == 'Technology' and \
        (it.get(k.s('DamageFactor'), 0) > 0 or not it.get(k.s('FullyInstalled'), True))


def test_ship_repair_and_unlock(folder):
    """Repair fixes damaged modules only; enabling cells is a separate action that leaves damage alone."""
    _damage(folder, 0)
    before, _, k = _ships(folder)
    ship = next((i for i, s in enumerate(before) if s[k.s('Resource')][k.s('Filename')]
                 and any(_dmg(x, k) for g in SH.GRIDS for x in s[k.s(g)][k.s('Slots')])), None)
    if ship is None:
        pytest.skip('no damaged technology in the fixture saves')
    plan = SH.plan_ship(folder, 1, ship, 'repair')
    assert not plan.blocked
    ops.apply(plan)
    after, _, _ = _ships(folder)
    for g in SH.GRIDS:
        assert not any(_dmg(x, k) for x in after[ship][k.s(g)][k.s('Slots')])
        assert after[ship][k.s(g)][k.s('ValidSlotIndices')] == before[ship][k.s(g)][k.s('ValidSlotIndices')]
        # only DamageFactor / FullyInstalled may differ
        strip = lambda xs: [{kk: v for kk, v in x.items() if kk not in (k.s('DamageFactor'), k.s('FullyInstalled'))} for x in xs]
        assert strip(after[ship][k.s(g)][k.s('Slots')]) == strip(before[ship][k.s(g)][k.s('Slots')])
    assert [s for i, s in enumerate(after) if i != ship] == [s for i, s in enumerate(before) if i != ship]
    assert SH.plan_ship(folder, 1, ship, 'repair').messages[-1]['code'] == 'ship_repair_nothing'
    # enable cells on the exotic (ship 7): damage untouched, grid complete
    plan = SH.plan_ship(folder, 1, 7, 'unlock')
    assert not plan.blocked
    ops.apply(plan)
    after2, _, _ = _ships(folder)
    a = after2[7][k.s('Inventory')]
    assert len(a[k.s('ValidSlotIndices')]) == a[k.s('Width')] * a[k.s('Height')]
    assert after2[7][k.s('Inventory_TechOnly')][k.s('Slots')] == after[7][k.s('Inventory_TechOnly')][k.s('Slots')]
    # corvettes: closed cells inside their grid open as on any ship (storage augmentations in the game)
    ships0, _, _ = _ships(folder)
    plan = SH.plan_ship(folder, 1, 4, 'unlock')
    assert not plan.blocked
    for g in ('Inventory', 'Inventory_TechOnly'):
        inv = ships0[4][k.s(g)]
        if len(inv[k.s('ValidSlotIndices')]) < inv[k.s('Width')] * inv[k.s('Height')]:
            break
    else:
        assert any(m['code'] == 'ship_unlock_nothing' for m in plan.messages)
        return
    ops.apply(plan)
    after3, _, _ = _ships(folder)
    for g in ('Inventory', 'Inventory_TechOnly'):
        a = after3[4][k.s(g)]
        assert (a[k.s('Width')], a[k.s('Height')]) == (ships0[4][k.s(g)][k.s('Width')], ships0[4][k.s(g)][k.s('Height')])
        assert len(a[k.s('ValidSlotIndices')]) == a[k.s('Width')] * a[k.s('Height')]
        assert a[k.s('Slots')] == ships0[4][k.s(g)][k.s('Slots')]


def test_inventory_repair_one_module(folder):
    from olympian.core import inventories as INV
    _damage(folder, 0)
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    target = None
    for c in INV.containers(files[0], tech=True):
        for x in c['inv'][k.s('Slots')]:
            if _dmg(x, k) and not c.get('blocked'):
                target = c, x
                break
        if target:
            break
    if not target:
        pytest.skip('no damaged technology in the fixture saves')
    c, x = target
    cell = [x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]]
    s = Session(folder, 1)
    plan = INV.plan_inventory(folder, 1, 'repair', {'inv': c['id'], 'cell': cell}, files=s.views())
    assert not plan.blocked, plan.messages
    s.stage(plan)
    rep = s.save()
    assert all(v['ok'] for v in rep['verified'])
    files2 = ops.load_slot(folder, 1)
    c2 = next(cc for cc in INV.containers(files2[0], tech=True) if cc['id'] == c['id'])
    y = next(i for i in c2['inv'][k.s('Slots')] if [i[k.s('Index')][k.s('X')], i[k.s('Index')][k.s('Y')]] == cell)
    assert not _dmg(y, k)
    assert {kk: v for kk, v in y.items() if kk not in (k.s('DamageFactor'), k.s('FullyInstalled'))} == \
           {kk: v for kk, v in x.items() if kk not in (k.s('DamageFactor'), k.s('FullyInstalled'))}
    # a healthy module is refused
    plan = INV.plan_inventory(folder, 1, 'repair', {'inv': c['id'], 'cell': cell}, files=Session(folder, 1).views())
    assert plan.blocked


def test_ship_expand_s_only(folder):
    before, _, k = _ships(folder)
    plan = SH.plan_ship(folder, 1, 5, 'expand')          # class C -> blocked
    assert plan.blocked
    fixed = SH._sc_fixed(before[7], k)
    _stage_and_save(folder, 7, 'expand')                  # exotic S 7x5 -> cargo 10x12; tech 10x6 only with its 4 SC
    after, _, _ = _ships(folder)
    inv = after[7][k.s('Inventory')]
    assert (inv[k.s('Width')], inv[k.s('Height')], len(inv[k.s('ValidSlotIndices')])) == (10, 12, 120)
    cells = [(x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]) for x in inv[k.s('Slots')]]
    assert all(0 <= x < 10 and 0 <= y < 12 for x, y in cells)
    t0, t1 = before[7][k.s('Inventory_TechOnly')], after[7][k.s('Inventory_TechOnly')]
    if fixed:
        assert (t1[k.s('Width')], t1[k.s('Height')], len(t1[k.s('ValidSlotIndices')])) == (10, 6, 60)
        assert t1[k.s('Slots')] == t0[k.s('Slots')] and t1[k.s('SpecialSlots')] == t0[k.s('SpecialSlots')]
    else:
        assert t1 == t0


def test_ship_recharge(folder):
    before, _, k = _ships(folder)
    tech = before[0][k.s('Inventory_TechOnly')][k.s('Slots')]
    low = {x[k.s('Id')] for x in tech if 0 < x[k.s('Amount')] < x[k.s('MaxAmount')]}
    assert low == {'^HYPERDRIVE_ROBO', '^SHIPJUMP_ROBO'}     # 76/120 and 126/200 in the fixture
    _stage_and_save(folder, 0, 'recharge')
    after, _, _ = _ships(folder)
    for o, x in zip(tech, after[0][k.s('Inventory_TechOnly')][k.s('Slots')]):
        if x[k.s('Id')] in low:
            assert x[k.s('Amount')] == x[k.s('MaxAmount')]
        else:                                                  # -1 (no charge) and 0 stay exactly as they were
            assert x == o


def test_ship_duplicate_and_delete(folder):
    before, p, k = _ships(folder)
    _stage_and_save(folder, 2, 'duplicate')               # living ship -> first empty slot (11th)
    after, p2, _ = _ships(folder)
    assert after[10] == before[2] and after[:10] == before[:10]
    assert p2[k.s('ShipUsesLegacyColours')][10] == p[k.s('ShipUsesLegacyColours')][2]
    _stage_and_save(folder, 10, 'delete')
    after2, _, _ = _ships(folder)
    assert after2 == before
    assert SH.plan_ship(folder, 1, p[k.s('PrimaryShip')], 'delete').blocked     # primary can't be deleted


def test_ship_seed(folder):
    _stage_and_save(folder, 6, 'seed', seed='0xabc123')
    after, _, k = _ships(folder)
    assert after[6][k.s('Resource')][k.s('Seed')] == [True, '0xABC123']
    assert SH.plan_ship(folder, 1, 6, 'seed', {'seed': 'nope'}).blocked


def test_ship_copy_tech(folder):
    before, _, k = _ships(folder)
    g = k.s('Inventory_TechOnly')
    assert SH.plan_ship(folder, 1, 7, 'copy_tech', {'from': 0}).blocked          # exotic 10x3 too small for 43 modules
    _stage_and_save(folder, 9, 'copy_tech', **{'from': 6})                       # exotic modules -> sentinel S 10x6
    after, _, _ = _ships(folder)
    items = after[9][g][k.s('Slots')]
    src = before[6][g][k.s('Slots')]
    ids = [x[k.s('Id')] for x in items[:len(src)]]
    # standard core technology arrives as the sentinel's own (photon cannon -> sentinel cannon...), same cells
    assert ids == [SH.tech_equivalent(x[k.s('Id')], 'robot') if not SH.tech_ok(x[k.s('Id')], 'robot') else x[k.s('Id')]
                   for x in src]
    assert [x[k.s('Index')] for x in items[:len(src)]] == [x[k.s('Index')] for x in src]
    assert not SH.tech_plan([x[k.s('Id')] for x in items], 'robot')
    assert SH.plan_ship(folder, 1, 9, 'fix_tech').blocked                          # nothing left to correct
    cells = [(x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]) for x in items]
    assert len(cells) == len(set(cells))
    fams = [SH.family(x[k.s('Id')]) for x in items]
    src_fams = {SH.family(i) for i in ids}
    assert all(f in src_fams for f in fams[:len(src)]) and not any(f in src_fams for f in fams[len(src):])




def test_tech_eligibility_like_the_game():
    """User's exotic in slot 15 (27/nov): modules copied from a sentinel brought the sentinel core. It is taken out
    where the exotic already has its own, swapped for its equivalent where not; neutral modules stay."""
    if not GD.load():
        pytest.skip('no game data')
    ids = ['^HYPERDRIVE_ROBO', '^SHIPGUN_ROBO', '^LIFESUP_ROBO', '^SHIPJUMP_ROBO', '^UP_HYP4#02507',
           '^SHIPMINIGUN', '^HDRIVEBOOST4', '^HYPERDRIVE', '^SHIPGUN1']
    assert SH.tech_plan(ids, 'std') == [(0, None), (1, None), (2, None), (3, '^SHIPJUMP1')]
    assert SH.tech_plan(ids, None) == []                                         # corvettes: left alone
    assert SH.tech_equivalent('^UA_HYP3#123', 'std') == '^UP_HYP3#123'
    assert SH.tech_equivalent('^UP_HYP3#123', 'alien') == '^UA_HYP3#123'
    assert SH.tech_equivalent('^SHIPMINIGUN', 'alien') is None
    assert SH.tech_ok('^SHIPMINIGUN', 'robot') and not SH.tech_ok('^SHIPMINIGUN', 'alien')


def test_sc_layout_is_read_only_and_described(folder):
    f = SaveFile(folder.path, 1).load()
    info = SH.summary(f.psd()['@Cs'][0], f.keys)
    assert info['sc_shape']['code'] == 'square' and 'set_sc' not in info['allowed'] and 'set_class' not in info['allowed']


def test_backup_records_session_changes(folder):
    from olympian.core import safety as SF
    _stage_and_save(folder, 5, 'rename', name='Uno')
    s = Session(folder, 1)
    s.stage(SH.plan_ship(folder, 1, 0, 'recharge', {}, files=s.views()))
    s.stage(ops.plan_rename(folder, 1, 'Partida X', files=s.views()))
    s.save()
    autos = [p for p in SF.list_points(folder.path) if p['kind'] == 'auto']
    newest = max(autos, key=lambda p: p['created'])
    assert newest['slot'] == 1 and [c['code'] for c in newest['changes']] == ['chg_ship_recharge', 'chg_rename']
    stats = ops.describe_slot(folder, 1)['files'][0]['ships'][0]['info']['stats']
    assert set(stats) == {'damage', 'shield', 'hyperdrive', 'agile'} and stats['damage'] > 0


def test_changelog_and_revert(folder):
    before = {fi: SaveFile(folder.path, fi).load().raw for fi in (1, 2)}
    _stage_and_save(folder, 5, 'rename', name='A')
    mid = {fi: SaveFile(folder.path, fi).load().raw for fi in (1, 2)}
    _stage_and_save(folder, 5, 'rename', name='B')
    log = ops.slot_changelog(folder.path, 1)
    assert [e['change']['p']['name'] for e in log[:2]] == ['B', '-'] or log[0]['change']['code'] == 'chg_ship_rename'
    oldest = log[-1]                                        # the first save -> back to the original files
    s = Session(folder, 1)
    plan = ops.plan_revert(folder, 1, oldest['point'], s.views())
    codes = [m['code'] for m in plan.messages]
    assert plan.staged and not plan.blocked and codes.count('revert_item') == 2 and 'revert_no_dupes' in codes
    s.stage(plan)
    assert {fi: SaveFile(folder.path, fi).load().raw for fi in (1, 2)} == {fi: SaveFile(folder.path, fi).load().raw for fi in (1, 2)}
    s.save()
    after = {fi: SaveFile(folder.path, fi).load().raw for fi in (1, 2)}
    assert after == before                                  # exactly the original JSON again
    assert ops.plan_revert(folder, 2, oldest['point'], Session(folder, 2).views()).blocked   # other slot


# ---------------------------------------------------------------- phase 2b: game data -------
from olympian.core import gamedata as GD  # noqa: E402


def test_gamedata_names_and_flags():
    assert GD.load() and GD.load()['game']['signature']
    assert GD.name('^HYPERDRIVE_ROBO', 'es') == 'Núcleo Carmesí' and GD.name('^HYPERDRIVE_ROBO', 'en') == 'Crimson Core'
    assert GD.name('^UP_HYP4#02507', 'es') == 'Mejora de clase S de Hiperturbo'
    assert GD.name('^UP_HYP4#02507', 'en') == 'S-Class Hyperdrive Upgrade'
    assert GD.chargeable('^HYPERDRIVE_ROBO') is True and GD.chargeable('^SHIPSCAN_ECON') is False
    assert GD.chargeable('^UP_HYP4#02507') is False and GD.chargeable('^NOT_AN_ITEM') is None
    assert len(GD.names('es')) > 2000


def test_recharge_uses_game_data(folder):
    before, _, k = _ships(folder)
    g = k.s('Inventory_TechOnly')
    tech = before[6][g][k.s('Slots')]                      # exotic OctoPussy: hyperdrive at 0/120
    empty = [x for x in tech if x[k.s('Id')] == '^HYPERDRIVE' and x[k.s('Amount')] == 0]
    assert empty
    _stage_and_save(folder, 6, 'recharge')
    after, _, _ = _ships(folder)
    for o, x in zip(tech, after[6][g][k.s('Slots')]):
        if GD.chargeable(o[k.s('Id')]):
            assert x[k.s('Amount')] == x[k.s('MaxAmount')]
        else:
            assert x == o                                   # non-chargeable (incl. 0 and -1) untouched


def test_recharge_includes_hazard_layers():
    """Cold, heat, toxic, radiation and underwater layers are refilled by hand in the game although the game data
    does not mark them chargeable; other non-chargeable modules with a stored amount stay out."""
    from olympian.core.ships import _rechargeable

    class K:
        s = staticmethod(lambda n: n)

    def it(iid, amount, mx):
        return {'Id': iid, 'Amount': amount, 'MaxAmount': mx, 'Type': {'InventoryType': 'Technology'}}
    for iid in ('^UP_COLD2#51754', '^UP_UNW3#18958', '^UP_HOT1#00001', '^UP_TOX3#00002', '^UP_RAD2#00003'):
        assert _rechargeable(it(iid, 0, 80), K) and _rechargeable(it(iid, 51, 80), K)
        assert not _rechargeable(it(iid, 80, 80), K) and not _rechargeable(it(iid, -1, 80), K)
    for iid in ('^SCOPE', '^UT_SHOT', '^UT_COLD', '^UP_JETX#92500'):
        assert not _rechargeable(it(iid, 50, 100), K)


def test_ship_move_and_swap(folder):
    before, _, k = _ships(folder)
    g = k.s('Inventory_TechOnly')
    slots = before[0][g][k.s('Slots')]
    cell = lambda x: (x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')])
    occupied = {cell(x) for x in slots}
    valid = {(c[k.s('X')], c[k.s('Y')]) for c in before[0][g][k.s('ValidSlotIndices')]}
    free = sorted(valid - occupied)
    a, b = cell(slots[0]), cell(slots[1])
    if free:                                               # move into an empty cell
        _stage_and_save(folder, 0, 'move', grid='tech', **{'from': list(a), 'to': list(free[0])})
        after, _, _ = _ships(folder)
        assert cell(after[0][g][k.s('Slots')][0]) == free[0]
        a = free[0]
    _stage_and_save(folder, 0, 'move', grid='tech', **{'from': list(a), 'to': list(b)})   # swap
    after, _, _ = _ships(folder)
    s2 = after[0][g][k.s('Slots')]
    assert cell(s2[0]) == b and cell(s2[1]) == a
    assert [x[k.s('Id')] for x in s2] == [x[k.s('Id')] for x in slots]          # same modules, same order
    assert SH.plan_ship(folder, 1, 0, 'move', {'grid': 'tech', 'from': [0, 0], 'to': [0, 0]}).blocked
    assert SH.plan_ship(folder, 1, 0, 'move', {'grid': 'tech', 'from': list(b), 'to': [20, 20]}).blocked


# ---------------------------------------------------------------- phase 2c: inventories ----
import collections  # noqa: E402
import copy as _copy  # noqa: E402

from olympian.core import gamedata as GD, inventories as INV  # noqa: E402


def _inv_totals(files):
    k = files[0].keys
    t = collections.Counter()
    for c in INV.containers(files[0]):
        for it in c['inv'][k.s('Slots')]:
            t[(it[k.s('Id')], INV._type(it, k))] += it[k.s('Amount')]
    return t


def _byid(f):
    return {c['id']: c for c in INV.containers(f)}


def _cells(c, k):
    return {INV._xy(it, k): it for it in c['inv'][k.s('Slots')]}


def _first_free(c, k):
    occ = _cells(c, k)
    return next(v for v in sorted(c['valid'], key=lambda v: (v[1], v[0])) if v not in occ)


def _crafted(folder, mutate):
    """Copies of slot 1 with the parsed JSON changed by mutate(psd, k) (for edge cases a real save lacks)."""
    out = []
    for f in ops.load_slot(folder, 1):
        k = f.keys
        j = _copy.deepcopy(f.json)
        mutate(j[k.s('BaseContext')][k.s('PlayerStateData')], k)
        v = _copy.copy(f)
        v.raw = jspan.dumps_value(j)
        v._json, v._keys = None, (None, None)
        out.append(v)
    return out


def test_stack_rule_matches_every_item(folder):
    """MaxAmount = min(cap, size[level][type][group] x StackMultiplier) for every table item of the fixture."""
    checked = 0
    for fi in folder.file_indices():
        f = folder.file(fi).load()
        k = f.keys
        level = INV.level_of(f.psd(), k)
        sizes = GD.stack_sizes(level)
        assert sizes, level
        for c in INV.containers(f):
            for it in c['inv'][k.s('Slots')]:
                t, m = INV._type(it, k), GD.stack_mult(it[k.s('Id')])
                if t in INV.TYPE_ORDER and m > 0:
                    assert it[k.s('MaxAmount')] == min(sizes['cap'][t], sizes[t][c['group']] * m), (c['id'], it)
                    checked += 1
    assert checked > 500


def test_inventory_moves_end_to_end(folder):
    s = Session(folder, 1)
    before = _inv_totals(s.views())
    f0 = s.views()[0]
    k = f0.keys
    C = _byid(f0)
    untouched = {cid: _copy.deepcopy(c['inv']) for cid, c in C.items() if cid not in ('chest2', 'suit', 'chest6')}

    # 1) a product stack bigger than the exosuit limit: only what fits goes, the rest stays
    src = next(it for it in C['chest2']['inv'][k.s('Slots')]
               if INV._type(it, k) == 'Product' and GD.stack_mult(it[k.s('Id')]) > 0
               and it[k.s('Amount')] > 10 * GD.stack_mult(it[k.s('Id')]))
    a, amount, iid = INV._xy(src, k), src[k.s('Amount')], src[k.s('Id')]
    to = _first_free(C['suit'], k)
    p = INV.plan_inventory(folder, 1, 'move', {'src': 'chest2', 'from': list(a), 'dst': 'suit', 'to': list(to)},
                           files=s.views())
    assert not p.blocked and p.messages[-1]['code'] == 'inv_move_part', p.messages
    s.stage(p)
    C = _byid(s.views()[0])
    lim = 10 * GD.stack_mult(iid)
    moved = _cells(C['suit'], k)[to]
    assert moved[k.s('Id')] == iid and moved[k.s('Amount')] == lim and moved[k.s('MaxAmount')] == lim
    assert _cells(C['chest2'], k)[a][k.s('Amount')] == amount - lim

    # 2) drop it back onto its own stack: merges up to the chest limit
    p = INV.plan_inventory(folder, 1, 'move', {'src': 'suit', 'from': list(to), 'dst': 'chest2', 'to': list(a)},
                           files=s.views())
    assert not p.blocked and p.messages[-1]['code'] == 'inv_merge_what', p.messages
    s.stage(p)
    C = _byid(s.views()[0])
    assert _cells(C['chest2'], k)[a][k.s('Amount')] == amount and to not in _cells(C['suit'], k)

    # 3) swap two different items between containers, then move within one container
    x = next(it for it in C['chest2']['inv'][k.s('Slots')] if INV._type(it, k) == 'Substance')
    y = next(it for it in C['chest6']['inv'][k.s('Slots')] if INV._type(it, k) in INV.TYPE_ORDER
             and it[k.s('Id')] != x[k.s('Id')])
    xa, ya = INV._xy(x, k), INV._xy(y, k)
    p = INV.plan_inventory(folder, 1, 'move', {'src': 'chest2', 'from': list(xa), 'dst': 'chest6', 'to': list(ya)},
                           files=s.views())
    assert not p.blocked and p.messages[-1]['code'] == 'inv_swap_what', p.messages
    s.stage(p)
    C = _byid(s.views()[0])
    assert _cells(C['chest6'], k)[ya][k.s('Id')] == x[k.s('Id')] and _cells(C['chest2'], k)[xa][k.s('Id')] == y[k.s('Id')]
    free6 = _first_free(C['chest6'], k)
    s.stage(INV.plan_inventory(folder, 1, 'move', {'src': 'chest6', 'from': list(ya), 'dst': 'chest6', 'to': list(free6)},
                               files=s.views()))

    # the cached parse equals a fresh parse, totals are unchanged, nothing else moved
    for v in s.views():
        assert v.json == jspan.loads(v.raw)
    assert _inv_totals(s.views()) == before
    rep = s.save()
    assert all(v['ok'] for v in rep['verified'])
    files = ops.load_slot(folder, 1)
    assert _inv_totals(files) == before
    C2 = _byid(files[0])
    for cid, inv in untouched.items():
        assert C2[cid]['inv'] == inv, cid
    assert _cells(C2['chest6'], k)[free6][k.s('Id')] == x[k.s('Id')]


def test_inventory_guards(folder):
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    C = _byid(files[0])
    it = C['chest6']['inv'][k.s('Slots')][0]
    a = list(INV._xy(it, k))
    bad = [{'src': 'chest6', 'from': a, 'dst': 'chest6', 'to': a},                      # same cell
           {'src': 'chest6', 'from': [9, 9], 'dst': 'suit', 'to': [0, 0]},               # empty source
           {'src': 'chest6', 'from': a, 'dst': 'suit', 'to': [40, 40]},                  # not a cell
           {'src': 'nope', 'from': a, 'dst': 'suit', 'to': [0, 0]}]
    for p in bad:
        assert INV.plan_inventory(folder, 1, 'move', p, files=files).blocked, p


def test_inventory_edge_cases(folder):
    # technology never leaves its inventory; an item with an unknown limit is not moved to another one
    def mutate(psd, k):
        slots = psd[k.s('Chest6Inventory')][k.s('Slots')]
        slots[0][k.s('Type')][k.s('InventoryType')] = 'Technology'
        slots[1][k.s('Id')] = '^NOT_IN_TABLES'
        slots[1][k.s('Type')][k.s('InventoryType')] = 'Product'
        slots[1][k.s('MaxAmount')], slots[1][k.s('Amount')] = 7, 3
    files = _crafted(folder, mutate)
    k = files[0].keys
    C = _byid(files[0])
    s6 = C['chest6']['inv'][k.s('Slots')]
    to = list(_first_free(C['suit'], k))
    p = INV.plan_inventory(folder, 1, 'move', {'src': 'chest6', 'from': list(INV._xy(s6[0], k)), 'dst': 'suit', 'to': to},
                           files=files)
    assert p.blocked and p.messages[-1]['code'] == 'inv_tech_cross'
    p = INV.plan_inventory(folder, 1, 'move', {'src': 'chest6', 'from': list(INV._xy(s6[1], k)), 'dst': 'suit', 'to': to},
                           files=files)
    assert p.blocked and p.messages[-1]['code'] == 'inv_limit_unknown'
    # ... but inside the same inventory both can move
    free6 = list(_first_free(C['chest6'], k))
    assert not INV.plan_inventory(folder, 1, 'move', {'src': 'chest6', 'from': list(INV._xy(s6[0], k)), 'dst': 'chest6',
                                                      'to': free6}, files=files).blocked


def test_inventory_files_differ_blocked(folder):
    files = ops.load_slot(folder, 1)
    if len(files) < 2:
        pytest.skip('slot with one file')

    def mutate(psd, k):
        psd[k.s('Chest6Inventory')][k.s('Slots')][0][k.s('Amount')] += 1
    other = _crafted(folder, mutate)
    k = files[0].keys
    it = _byid(files[0])['chest6']['inv'][k.s('Slots')][0]
    to = list(_first_free(_byid(files[0])['chest6'], k))
    pair = [files[0], other[1]]
    p = INV.plan_inventory(folder, 1, 'move', {'src': 'chest6', 'from': list(INV._xy(it, k)), 'dst': 'chest6', 'to': to},
                           files=pair)
    if {f.file_index % 2 for f in pair} == {0, 1}:      # autosave + manual save: only the manual save is edited
        assert not p.blocked and len(p.changes) == 1 and p.changes[0].target_index % 2 == 0
        assert any(m['code'] == 'inv_manual_only' for m in p.messages)
    else:
        assert p.blocked and p.messages[-1]['code'] == 'inv_files_differ'


def test_inventory_organize_merges_and_sorts(folder):
    def mutate(psd, k):                    # split one substance into three small stacks spread over the chest
        slots = psd[k.s('Chest6Inventory')][k.s('Slots')]
        base = next(x for x in slots if x[k.s('Type')][k.s('InventoryType')] == 'Substance') if any(
            x[k.s('Type')][k.s('InventoryType')] == 'Substance' for x in slots) else None
        if base is None:
            base = _copy.deepcopy(slots[0])
            base[k.s('Id')], base[k.s('Type')][k.s('InventoryType')] = '^FUEL1', 'Substance'
            base[k.s('MaxAmount')] = 9999
            slots.append(base)
        used = {(x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]) for x in slots}
        valid = [(v[k.s('X')], v[k.s('Y')]) for v in psd[k.s('Chest6Inventory')][k.s('ValidSlotIndices')]]
        free = [v for v in valid if v not in used][:2]
        base[k.s('Amount')] = 100
        for (x, y) in free:
            dup = _copy.deepcopy(base)
            dup[k.s('Index')] = {k.s('X'): x, k.s('Y'): y}
            slots.append(dup)
    files = _crafted(folder, mutate)
    k = files[0].keys
    before = _inv_totals(files)
    n_before = len(_byid(files[0])['chest6']['inv'][k.s('Slots')])
    p = INV.plan_inventory(folder, 1, 'sort', {'inv': 'chest6', 'key': 'rarity', 'dir': 'asc'}, files=files)
    assert not p.blocked, p.messages
    assert p.messages[-1]['code'] == 'inv_sort_what' and p.messages[-1]['p']['merged'] == 2
    new = []
    for f, c in zip(files, p.changes):
        v = _copy.copy(f)
        v.raw, v._json, v._keys = c.new_raw, None, (None, None)
        new.append(v)
    assert _inv_totals(new) == before
    slots = _byid(new[0])['chest6']['inv'][k.s('Slots')]
    assert len(slots) == n_before - 2                          # the two extra stacks were merged
    known = [x for x in sorted(slots, key=lambda x: (INV._xy(x, k)[1], INV._xy(x, k)[0]))
             if INV._type(x, k) in INV.TYPE_ORDER and GD.item(x[k.s('Id')])]
    ranks = [INV.rank(x[k.s('Id')]) for x in known]
    assert ranks == sorted(ranks)                                # common first, rare last
    # sorting again the same way changes nothing
    assert INV.plan_inventory(folder, 1, 'sort', {'inv': 'chest6', 'key': 'rarity', 'dir': 'asc'}, files=new).blocked


def _apply(files, plan):
    out = []
    for f, c in zip(files, plan.changes):
        v = _copy.copy(f)
        v.raw, v._json, v._keys = c.new_raw, None, (None, None)
        out.append(v)
    return out


def test_binary_item_ids_resolve():
    """Compact IDs seen in a real save: '^' + 2 flag bytes + LE one-at-a-time hash + '#seed'."""
    def bid(hexs):
        return '^' + bytes.fromhex(hexs).decode('utf-8', 'surrogateescape') + '#12345'
    plain = GD._oaat(b'UP_HYP3').to_bytes(4, 'little').hex()
    cases = {'8080' + plain: 'UP_HYP3',
             '80894d45e64e': 'UP_PULSE2',      # 2nd flag byte: bytes 0 and 3 had bit 0x20 flipped
             '8088fa5baf43': 'UP_SENGUN',
             '9080587c19ec': 'UP_SMG4',        # 1st flag byte: byte 0 was '#', stored as 'X'
             'a0855758503b': 'UP_S_SHL4'}      # both kinds of flag
    for h, want in cases.items():
        assert GD.is_binary(bid(h)) and GD.resolve(bid(h)) == want, (h, GD.resolve(bid(h)))
        assert GD.item(bid(h)) and GD.name(bid(h), 'es')
    assert GD.resolve(bid('8080deadbeef')) is None
    assert GD.resolve('^FUEL1') == 'FUEL1' and not GD.is_binary('^UP_HYP4#02507')


def test_inventory_sort_by_value_both_ways(folder):
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    for d in ('asc', 'desc'):
        p = INV.plan_inventory(folder, 1, 'sort', {'inv': 'chest2', 'key': 'value', 'dir': d}, files=files)
        if p.blocked:
            assert p.messages[-1]['code'] == 'inv_nothing'
            continue
        new = _apply(files, p)
        assert _inv_totals(new) == _inv_totals(files)
        slots = sorted(_byid(new[0])['chest2']['inv'][k.s('Slots')], key=lambda x: (INV._xy(x, k)[1], INV._xy(x, k)[0]))
        vals = [INV.value(x[k.s('Id')]) for x in slots if GD.item(x[k.s('Id')]) and INV._type(x, k) in INV.TYPE_ORDER]
        assert vals == sorted(vals, reverse=(d == 'desc'))


def test_inventory_gather_group(folder):
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    before = _inv_totals(files)
    srcs = INV.gather_sources(_byid(files[0]), 'chest6', 'storage')
    groups = collections.Counter(INV.item_group(x[k.s('Id')], INV._type(x, k))
                                 for cid in srcs for x in _byid(files[0])[cid]['inv'][k.s('Slots')])
    grp = next(g for g, _n in groups.most_common() if g)
    p = INV.plan_inventory(folder, 1, 'gather', {'inv': 'chest6', 'group': grp, 'from': 'storage'}, files=files)
    assert not p.blocked, p.messages
    new = _apply(files, p)
    assert _inv_totals(new) == before                                   # nothing created or lost
    C = _byid(new[0])
    left = sum(1 for cid in srcs for x in C[cid]['inv'][k.s('Slots')]
               if INV.item_group(x[k.s('Id')], INV._type(x, k)) == grp)
    warned = any(m['code'] in ('inv_gather_left', 'inv_gather_unknown') for m in p.messages)
    assert left == 0 or warned
    cells = [INV._xy(x, k) for x in C['chest6']['inv'][k.s('Slots')]]
    assert len(cells) == len(set(cells)) and set(cells) <= C['chest6']['valid'] | {INV._xy(x, k) for x in
                                                                                  _byid(files[0])['chest6']['inv'][k.s('Slots')]}
    # exosuit and ships are only touched when asked
    for cid, c in C.items():
        if c['kind'] in ('suit', 'ship'):
            assert c['inv'] == _byid(files[0])[cid]['inv']
    # exosuit and ships cannot gather; bad group / scope rejected
    assert INV.plan_inventory(folder, 1, 'gather', {'inv': 'suit', 'group': grp}, files=files).blocked
    assert all(INV.plan_inventory(folder, 1, 'gather', {'inv': cid, 'group': grp}, files=files).blocked
               for cid, c in _byid(files[0]).items() if c['kind'] == 'ship')
    assert INV.plan_inventory(folder, 1, 'gather', {'inv': 'chest6', 'group': 'nope'}, files=files).blocked


def test_inventory_rename_container(folder):
    s = Session(folder, 1)
    raw0 = {f.file_index: f.raw for f in s.views()}
    p = INV.plan_inventory(folder, 1, 'rename', {'inv': 'chest6', 'name': '  Gases   y más '}, files=s.views())
    assert not p.blocked and p.messages[-1]['p']['new'] == 'Gases y más'
    s.stage(p)
    for v in s.views():
        assert v.json == jspan.loads(v.raw)
    assert all(v['ok'] for v in s.save()['verified'])
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    for f in files:
        assert f.psd()[k.s('Chest6Inventory')][k.s('Name')] == 'Gases y más'
        old = jspan.loads(raw0[f.file_index])
        new = f.json
        old[k.s('BaseContext')][k.s('PlayerStateData')][k.s('Chest6Inventory')][k.s('Name')] = 'Gases y más'
        assert old == new                                          # nothing else changed
    # empty name -> the game's default; same name / not a container -> refused
    p = INV.plan_inventory(folder, 1, 'rename', {'inv': 'chest6', 'name': ''}, files=files)
    assert not p.blocked and p.messages[-1]['code'] == 'inv_rename_default'
    assert INV.plan_inventory(folder, 1, 'rename', {'inv': 'chest6', 'name': 'Gases y más'}, files=files).blocked
    assert INV.plan_inventory(folder, 1, 'rename', {'inv': 'suit', 'name': 'x'}, files=files).blocked
    assert INV.plan_inventory(folder, 1, 'rename', {'inv': 'chest6', 'name': 'a\x07b'}, files=files).blocked


def test_inventory_gather_selected_items_into_corvette(folder):
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    C = _byid(files[0])
    if 'corvette' not in C:
        pytest.skip('no corvette storage in the fixture')
    srcs = INV.gather_sources(C, 'corvette', 'all')
    found = {}
    for cid in srcs:
        for x in C[cid]['inv'][k.s('Slots')]:
            g = INV.item_group(x[k.s('Id')], INV._type(x, k))
            if g and not INV.corvette_refuses({'kind': 'corvette'}, x[k.s('Id')]):     # it only takes parts
                found.setdefault(g, set()).add(GD.resolve(x[k.s('Id')]))
    if not found:
        pytest.skip('no corvette parts outside the corvette storage in the fixture')
    grp, rids = max(found.items(), key=lambda kv: len(kv[1]))
    pick = sorted(rids, key=INV.value, reverse=True)[:2]          # "only the most valuable ones"
    p = INV.plan_inventory(folder, 1, 'gather', {'inv': 'corvette', 'group': grp, 'from': 'all', 'ids': pick}, files=files)
    assert not p.blocked, p.messages
    new = _apply(files, p)
    assert _inv_totals(new) == _inv_totals(files)
    N = _byid(new[0])
    # nothing outside the picked items moved
    for cid in srcs:
        for x in C[cid]['inv'][k.s('Slots')]:
            if GD.resolve(x[k.s('Id')]) not in pick:
                assert x in N[cid]['inv'][k.s('Slots')], (cid, x[k.s('Id')])
    arrived = {GD.resolve(x[k.s('Id')]) for x in N['corvette']['inv'][k.s('Slots')]} - \
              {GD.resolve(x[k.s('Id')]) for x in C['corvette']['inv'][k.s('Slots')]}
    assert arrived <= set(pick)
    # "any item" needs an explicit pick; an empty pick is refused
    assert INV.plan_inventory(folder, 1, 'gather', {'inv': 'corvette', 'group': 'any'}, files=files).blocked
    assert INV.plan_inventory(folder, 1, 'gather', {'inv': 'corvette', 'group': grp, 'ids': []}, files=files).blocked
    assert not INV.plan_inventory(folder, 1, 'gather', {'inv': 'corvette', 'group': 'any', 'ids': pick, 'from': 'all'},
                                  files=files).blocked


def _stackable(c, k, pred):
    return next(x for x in c['inv'][k.s('Slots')] if INV._type(x, k) in INV.TYPE_ORDER and pred(x))


def test_inventory_item_actions(folder):
    s = Session(folder, 1)
    k = s.views()[0].keys
    C = _byid(s.views()[0])
    cid = next(c for c in ('chest2', 'chest6', 'chest9', 'freighter')
               if len(C[c]['valid']) - len(C[c]['inv'][k.s('Slots')]) >= 2)
    it = _stackable(C[cid], k, lambda x: 2 <= x[k.s('Amount')] < x[k.s('MaxAmount')])
    cell, iid, a, mx = list(INV._xy(it, k)), it[k.s('Id')], it[k.s('Amount')], it[k.s('MaxAmount')]
    key = (iid, INV._type(it, k))

    def total():
        return _inv_totals(s.views())[key]
    t0 = total()
    # split keeps the total
    p = INV.plan_inventory(folder, 1, 'split', {'inv': cid, 'cell': cell, 'n': 1}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    assert total() == t0 and _cells(_byid(s.views()[0])[cid], k)[tuple(cell)][k.s('Amount')] == a - 1
    # fill adds exactly up to the max
    p = INV.plan_inventory(folder, 1, 'fill', {'inv': cid, 'cell': cell}, files=s.views())
    assert not p.blocked and p.summary['code'] == 'chg_inv_fill', p.messages
    s.stage(p)
    assert total() == t0 + (mx - (a - 1)) and _cells(_byid(s.views()[0])[cid], k)[tuple(cell)][k.s('Amount')] == mx
    # duplicate adds one more full stack
    p = INV.plan_inventory(folder, 1, 'dup', {'inv': cid, 'cell': cell}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    t_dup = total()
    assert t_dup == t0 + (mx - (a - 1)) + mx
    # delete removes that stack
    p = INV.plan_inventory(folder, 1, 'delete', {'inv': cid, 'cell': cell}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    assert total() == t_dup - mx and tuple(cell) not in _cells(_byid(s.views()[0])[cid], k)
    for v in s.views():
        assert v.json == jspan.loads(v.raw)
    assert all(v['ok'] for v in s.save()['verified'])
    assert _inv_totals(ops.load_slot(folder, 1))[key] == t_dup - mx
    # guards
    files = ops.load_slot(folder, 1)
    C = _byid(files[0])
    full = _stackable(C[cid], k, lambda x: x[k.s('Amount')] == x[k.s('MaxAmount')])
    assert INV.plan_inventory(folder, 1, 'fill', {'inv': cid, 'cell': list(INV._xy(full, k))}, files=files).blocked
    one = _stackable(C[cid], k, lambda x: x[k.s('Amount')] >= 2)
    for n in (0, one[k.s('Amount')], 'x'):
        assert INV.plan_inventory(folder, 1, 'split', {'inv': cid, 'cell': list(INV._xy(one, k)), 'n': n}, files=files).blocked
    assert INV.plan_inventory(folder, 1, 'delete', {'inv': cid, 'cell': [40, 40]}, files=files).blocked


def test_inventory_move_selected(folder):
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    C = _byid(files[0])
    src = 'chest9'
    picks = [list(INV._xy(x, k)) for x in C[src]['inv'][k.s('Slots')] if INV._type(x, k) in INV.TYPE_ORDER][:5]
    p = INV.plan_inventory(folder, 1, 'move_many', {'src': src, 'cells': picks, 'dst': 'freighter'}, files=files)
    assert not p.blocked, p.messages
    new = _apply(files, p)
    assert _inv_totals(new) == _inv_totals(files)
    N = _byid(new[0])
    left = [x for x in N[src]['inv'][k.s('Slots')] if list(INV._xy(x, k)) in picks]
    warned = any(m['code'] == 'inv_gather_left' for m in p.messages)
    assert not left or warned
    untouched = [x for x in C[src]['inv'][k.s('Slots')] if list(INV._xy(x, k)) not in picks]
    assert all(x in N[src]['inv'][k.s('Slots')] for x in untouched)
    for bad in ({'src': src, 'cells': picks, 'dst': src}, {'src': src, 'cells': [], 'dst': 'suit'},
                {'src': src, 'cells': picks + [picks[0]], 'dst': 'suit'}):
        assert INV.plan_inventory(folder, 1, 'move_many', bad, files=files).blocked


def test_inventory_add_items_and_rules(folder):
    s = Session(folder, 1)
    k = s.views()[0].keys
    C = {c['id']: c for c in INV.containers(s.views()[0], tech=True)}

    def free(cid):
        occ = {INV._xy(x, k) for x in C[cid]['inv'][k.s('Slots')]}
        return next((list(v) for v in sorted(C[cid]['valid'], key=lambda v: (v[1], v[0])) if v not in occ), None)
    cid = next(c for c in C if C[c]['kind'] == 'chest' and free(c))
    cell = free(cid)
    before = _inv_totals(s.views()).get(('^FUEL1', 'Substance'), 0)
    p = INV.plan_inventory(folder, 1, 'add', {'inv': cid, 'cell': cell, 'id': 'FUEL1', 'n': 321}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    new = _cells({c['id']: c for c in INV.containers(s.views()[0])}[cid], k)[tuple(cell)]
    assert new[k.s('Id')] == '^FUEL1' and new[k.s('Amount')] == 321 and new[k.s('MaxAmount')] == 9999
    assert INV._type(new, k) == 'Substance'
    assert _inv_totals(s.views())[('^FUEL1', 'Substance')] == before + 321
    # storage never takes technology; amounts outside 1..max refused; taken cell refused
    assert INV.plan_inventory(folder, 1, 'add', {'inv': cid, 'cell': free(cid), 'id': 'HYPERDRIVE'}, files=s.views()).blocked
    assert INV.plan_inventory(folder, 1, 'add', {'inv': cid, 'cell': free(cid), 'id': 'FUEL1', 'n': 10 ** 6},
                              files=s.views()).blocked
    assert INV.plan_inventory(folder, 1, 'add', {'inv': cid, 'cell': cell, 'id': 'FUEL1', 'n': 1}, files=s.views()).blocked
    # ship technology grids follow the ship's kind
    kinds = {c: C[c].get('ship_type') for c in C if C[c]['kind'] == 'shiptech' and free(c)}
    living = next((c for c, t in kinds.items() if t == 'living'), None)
    regular = next((c for c, t in kinds.items() if t not in ('living', 'corvette')), None)
    corvette = next((c for c, t in kinds.items() if t == 'corvette'), None)
    if living:
        assert INV.accepts(C[living], 'UP_HYP3') and INV.accepts(C[living], 'HYPERDRIVE')
        assert INV.accepts(C[living], 'UA_HYP3') is None
        assert all(r[1] in ('tech', 'proc') for r in INV.addable(s.views(), living)['items'])
    if regular:
        assert INV.accepts(C[regular], 'UA_HYP3') and INV.accepts(C[regular], 'FUEL1')
        items = {r[0] for r in INV.addable(s.views(), regular)['items']}
        here = {GD.resolve(x[k.s('Id')]) for x in C[regular]['inv'][k.s('Slots')]}
        assert not (items & {h for h in here if (GD.item(h) or {}).get('k') == 'tech'})   # no second copy offered
        techs = sorted(r for r in items if (GD.item(r) or {}).get('k') == 'tech')
        rid = next((r for r in techs if GD.item(r).get('charge')), techs[0])
        p = INV.plan_inventory(folder, 1, 'add', {'inv': regular, 'cell': free(regular), 'id': rid}, files=s.views())
        assert not p.blocked, p.messages
        s.stage(p)
        t = next(x for x in s.views()[0].psd()[k.s('ShipOwnership')][C[regular]['ship']][k.s('Inventory_TechOnly')][k.s('Slots')]
                 if x[k.s('Id')] == '^' + rid)
        assert INV._type(t, k) == 'Technology'
        if GD.item(rid).get('charge'):
            assert t[k.s('Amount')] == t[k.s('MaxAmount')] == GD.item(rid)['charge_amount']
        else:
            assert (t[k.s('Amount')], t[k.s('MaxAmount')]) == (-1, 100)
        p = INV.plan_inventory(folder, 1, 'add', {'inv': regular, 'cell': free(regular), 'id': rid}, files=s.views())
        assert p.blocked                                                    # only one of each technology
    if corvette:
        assert INV.addable(s.views(), corvette)['items'] == []
    for v in s.views():
        assert v.json == jspan.loads(v.raw)
    assert all(v['ok'] for v in s.save()['verified'])
    assert _inv_totals(ops.load_slot(folder, 1))[('^FUEL1', 'Substance')] == before + 321


# ---------------------------------------------------------------- phase 3: JSON viewer ----
from olympian.core import jsonview as JV  # noqa: E402


def test_json_viewer_nodes_search_export(folder):
    f = ops.load_slot(folder, 1)[0]
    k = f.keys
    j = f.json
    root = JV.node(j, [])
    assert {c['name'] for c in root['children']} >= {'Version', 'BaseContext', 'CommonStateData'}
    psd = [k.s('BaseContext'), k.s('PlayerStateData')]
    n = JV.node(j, psd)
    assert n['rpath'] == 'BaseContext.PlayerStateData' and n['total'] == len(f.psd())
    assert len(n['children']) == min(JV.PAGE, n['total'])
    names = {c['name'] for c in n['children']}
    assert {'UniverseAddress', 'ShipOwnership'} <= names and not any(c['name'] == ';l5' for c in n['children'])
    # pages
    if n['total'] > 10:
        p2 = JV.node(j, psd, offset=10)
        assert p2['children'][0]['k'] == list(f.psd())[10]
    # notes and computed dependencies
    prim = f.psd()[k.s('PrimaryShip')]
    codes = [x['code'] for x in JV.node(j, psd + [k.s('ShipOwnership'), prim])['notes']]
    assert 'jv_ref_primary' in codes and 'jv_ship' in codes
    assert any(x['code'] == 'jv_points_ship' for x in JV.node(j, psd + [k.s('PrimaryShip')])['notes'])
    assert any(x['code'] == 'jv_address' for x in JV.node(j, psd + [k.s('UniverseAddress')])['notes'])
    # item names next to IDs; binary bytes shown as \xNN
    slot = next(x for x in f.psd()[k.s('Chest1Inventory')][k.s('Slots')])
    leaf = JV.node(j, psd + [k.s('Chest1Inventory'), k.s('Slots'), 0, k.s('Id')])
    assert leaf['value'] == JV.show_str(slot[k.s('Id')]) and '\udc80' not in leaf['value']
    if GD.resolve(slot[k.s('Id')]):
        assert leaf['hint'] == GD.name(slot[k.s('Id')], 'es')
    # bad paths are refused
    for bad in (['nope'], psd + [k.s('ShipOwnership'), 9999], [0]):
        with pytest.raises(KeyError):
            JV.node(j, bad)
    # search finds readable key names and values
    r = JV.search(j, 'PrimaryShip')
    assert any(x['path'] == psd + [k.s('PrimaryShip')] for x in r['results'])
    assert JV.search(j, 'x')['results'] == []
    # export: original keys is a valid fragment equal to the save's data; readable uses names
    frag = json.loads(JV.export(j, psd + [k.s('Chest1Inventory')], False))
    assert frag == f.psd()[k.s('Chest1Inventory')]
    legible = json.loads(JV.export(j, psd + [k.s('Chest1Inventory')], True))
    assert 'Slots' in legible and 'ValidSlotIndices' in legible


# ---------------------------------------------------------------- phase 4: missions ----
from olympian.core import missions as MI  # noqa: E402


def _mlist(f):
    k = f.keys
    return [((e[k.s('Mission')] or '').lstrip('^'), e[k.s('Progress')]) for e in f.psd()[k.s('MissionProgress')]]


def test_missions_describe(folder):
    files = ops.load_slot(folder, 1)
    d = MI.describe(files)
    assert len(d['missions']) == len(files[0].psd()[files[0].keys.s('MissionProgress')])
    assert sum(m['current'] for m in d['missions']) >= 1
    known = [m for m in d['missions'] if m['known']]
    assert len(known) > 0.9 * len(d['missions'])                 # the game's tables know almost all of them
    assert any(m['title'] for m in known)
    for m in d['missions']:
        assert m['state'] == ('inactive' if m['progress'] == -1 else 'mark' if m['progress'] == MI.MARK else 'stage')
        if m['state'] == 'stage' and m['n'] is not None:
            assert 0 <= m['progress'] <= m['n']                 # Progress is a position in the stage tree


def test_missions_reset_chain_delete_stage(folder):
    s = Session(folder, 1)
    E = MI.describe(s.views())['missions']
    # a series with later steps that are not all reset yet
    start = next(m for m in E if MI.series_after(E, m['i']) and m['progress'] != -1 and not m['dup'])
    chain = [E[j]['id'] for j in MI.series_after(E, start['i'])]
    before = [_mlist(f) for f in s.views()]
    p = MI.plan_missions(folder, 1, 'reset', {'sel': [[start['id'], 1]], 'chain': True}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    for f, old in zip(s.views(), before):
        new = _mlist(f)
        assert len(new) == len(old)
        for (mid, pr), (mid0, pr0) in zip(new, old):
            assert mid == mid0
            assert pr == (-1 if mid in [start['id']] + chain else pr0)
    # deleting the active mission is refused; another one is removed from every file that has it
    cur = MI.describe(s.views())['current']
    assert MI.plan_missions(folder, 1, 'delete', {'sel': [[cur, 1]]}, files=s.views()).blocked
    victim = next(m for m in MI.describe(s.views())['missions'] if not m['current'] and not m['dup'] and not m['crit'])
    counts = [sum(1 for x in _mlist(f) if x[0] == victim['id']) for f in s.views()]
    p = MI.plan_missions(folder, 1, 'delete', {'sel': [[victim['id'], 1]]}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    for f, c in zip(s.views(), counts):
        assert sum(1 for x in _mlist(f) if x[0] == victim['id']) == max(0, c - 1)
    # stage: range checked, value written
    m = next(m for m in MI.describe(s.views())['missions'] if m['state'] == 'stage' and m['n'] and m['n'] > 2 and not m['dup'])
    assert MI.plan_missions(folder, 1, 'stage', {'sel': [[m['id'], 1]], 'to': m['n'] + 1}, files=s.views()).blocked
    to = 1 if m['progress'] != 1 else 2
    p = MI.plan_missions(folder, 1, 'stage', {'sel': [[m['id'], 1]], 'to': to}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    assert next(pr for mid, pr in _mlist(s.views()[0]) if mid == m['id']) == to
    for v in s.views():
        assert v.json == jspan.loads(v.raw)
    assert all(v['ok'] for v in s.save()['verified'])
    again = ops.load_slot(folder, 1)
    assert next(pr for mid, pr in _mlist(again[0]) if mid == m['id']) == to
    # bad selections
    for bad in ({'sel': []}, {'sel': [['NOPE', 1]]}, {'sel': [['x']]}):
        assert MI.plan_missions(folder, 1, 'reset', bad, files=again).blocked


def test_missions_reset_active_switches_to_neutral(folder):
    s = Session(folder, 1)
    k = s.views()[0].keys
    curs = {f.file_index: (f.psd()[k.s('CurrentMissionID')] or '').lstrip('^') for f in s.views()}
    cur = curs[s.views()[0].file_index]
    d = MI.describe(s.views())['missions']
    if not any(m['id'] == cur for m in d):
        pytest.skip('active mission not in the list')
    p = MI.plan_missions(folder, 1, 'reset', {'sel': [[cur, 1]]}, files=s.views())
    assert not p.blocked, p.messages
    assert any(m['code'] == 'mis_switched' for m in p.messages)
    assert p.summary['code'] == 'chg_mis_reset_switch'
    s.stage(p)
    for f in s.views():
        psd = f.psd()
        if curs[f.file_index] != cur:
            assert (psd[k.s('CurrentMissionID')] or '').lstrip('^') == curs[f.file_index]   # untouched there
            continue
        new = (psd[k.s('CurrentMissionID')] or '').lstrip('^')
        assert new and new != cur and (psd[k.s('PreviousMissionID')] or '').lstrip('^') == cur
        assert isinstance(psd[k.s('CurrentMissionSeed')], int)
        e = next(e for e in psd[k.s('MissionProgress')] if e[k.s('Mission')].lstrip('^') == new)
        assert e[k.s('Progress')] not in (-1, MI.MARK)                                    # a running mission
        assert all(x[k.s('Progress')] == -1 for x in psd[k.s('MissionProgress')] if x[k.s('Mission')].lstrip('^') == cur)
        assert f.json == jspan.loads(f.raw)
    assert all(v['ok'] for v in s.save()['verified'])


def test_missions_steps_from_game_texts(folder):
    E = MI.describe(ops.load_slot(folder, 1))['missions']
    running = [m for m in E if m['state'] == 'stage' and m['n'] and m['progress'] < m['n'] and MI.info(m['id']).get('h')]
    assert running
    for m in running[:40]:
        st = MI.steps(m['id'], m['progress'])
        assert st['now'] or st['next']
        for o in (st['now'], st['next']):
            if o:
                assert o['main'] and '%' not in o['main'] and '\n' not in o['main']
    m = next(m for m in E if m['state'] == 'inactive' and (MI.info(m['id']) or {}).get('h'))
    st = MI.steps(m['id'], -1)
    assert st['now'] is None and st['next']['main']
    assert MI.steps('SETTLE_TUT', MI.MARK) == {'now': None, 'next': None}
    assert MI.steps('NOPE', 3) == {'now': None, 'next': None}


# ------------------------------------------------------------------ phase 5: settlements ------------------
from olympian.core import jsonedit as JE, settlements as ST  # noqa: E402
from olympian.core.pathedit import PathEdit  # noqa: E402


def _outside_same(old: bytes, new: bytes, spans_old):
    """Bytes outside the given old spans are identical (in order)."""
    pos = 0
    rest = new
    for s0, e0 in sorted(spans_old):
        assert rest.startswith(old[pos:s0])
        rest = rest[len(old[pos:s0]):]
        pos = e0
    assert rest.endswith(old[pos:])


def test_settlement_game_data():
    sd = GD.settlement()
    assert len(sd['perks']) >= 80 and sd['max_perks'] == 18
    assert sd['stats']['names'][5] == 'Debt' and sd['stats']['good_high'][:3] == [True, True, True]
    assert sd['strength']['Production']['PositiveWide'][0] < sd['strength']['Production']['PositiveWide'][1]
    assert GD.text(sd['perks']['STARTING_NEG33']['n'], 'en')
    assert GD.text('UI_SETTLEMENT_PROD_DEBT_TIP', 'es') and GD.text('VEHICLE_MECH_TITLE_L', 'en') == 'Minotaur'


def test_settlements_describe_only_own(folder):
    files = ops.load_slot(folder, 1)
    d = ST.describe(files, 'es')
    assert d['available'] and d['owner_found']
    k = files[0].keys
    every = files[0].psd()[k.s('SettlementStatesV2')]
    assert 0 < len(d['settlements']) < len(every)                  # visited settlements are left out
    ids = ST.owner_ids(files[0])
    for s in d['settlements']:
        o = every[s['index']][k.s('Owner')]
        assert o[k.s('UID')] in ids or o[k.s('LID')] in ids
        assert [x['key'] for x in s['stats']] == GD.settlement()['stats']['names']
        assert all(p['known'] for p in s['perks'])
        assert s['advice'] and all(a['code'].startswith('adv_') for a in s['advice'])
        for p in s['perks']:
            assert '%' not in p['name'] + p['desc']
    assert [r['id'] for r in d['route']][:2] == ['SETTLEMENT_PRE', 'SETTLE_CLAIM']


def test_settlement_actions_staged_and_saved(folder):
    s = Session(folder, 1)
    d = ST.describe(s.views(), 'es')['settlements']
    a = next(x for x in d if x['pending']) if any(x['pending'] for x in d) else None
    b = d[0]
    k = s.views()[0].keys
    before = {f.file_index: f.raw for f in s.views()}
    # rename
    p = ST.plan_settlement(folder, 1, 'rename', {'uid': b['uid'], 'name': '  Nueva   Olimpia '}, files=s.views())
    assert not p.blocked and p.summary['code'] == 'chg_set_rename'
    s.stage(p)
    for f in s.views():
        i = ST._find(f, b['uid'])
        if i is None:
            continue
        assert f.psd()[k.s('SettlementStatesV2')][i][k.s('Name')] == 'Nueva Olimpia'
        assert f.json == jspan.loads(f.raw)
        sp = jspan.index_for(before[f.file_index]).get(k.psd + [k('SettlementStatesV2'), i, k('Name')])
        _outside_same(before[f.file_index], f.raw, [sp])
    # remove two perks (ids must match)
    b = next(x for x in ST.describe(s.views(), 'es')['settlements'] if x['uid'] == b['uid'])
    pick = [1, 2]
    bad = ST.plan_settlement(folder, 1, 'perk_remove', {'uid': b['uid'], 'perks': pick, 'ids': ['^NOPE', '^NOPE2']}, files=s.views())
    assert bad.blocked
    p = ST.plan_settlement(folder, 1, 'perk_remove', {'uid': b['uid'], 'perks': pick, 'ids': [b['perks'][i]['id'] for i in pick]},
                           files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    after = next(x for x in ST.describe(s.views(), 'es')['settlements'] if x['uid'] == b['uid'])
    assert [x['id'] for x in after['perks']] == [x['id'] for x in b['perks'] if x['i'] not in pick]
    assert [x['v'] for x in after['stats']] == [x['v'] for x in b['stats']]          # stats are never touched
    # dismiss the pending decision
    if a:
        p = ST.plan_settlement(folder, 1, 'skip_decision', {'uid': a['uid']}, files=s.views())
        assert not p.blocked
        s.stage(p)
        a2 = next(x for x in ST.describe(s.views(), 'es')['settlements'] if x['uid'] == a['uid'])
        assert a2['pending'] is None and a2['last_judgement'] > a['last_judgement']
        assert ST.plan_settlement(folder, 1, 'skip_decision', {'uid': a['uid']}, files=s.views()).blocked
    # invalid names / unknown settlement
    assert ST.plan_settlement(folder, 1, 'rename', {'uid': b['uid'], 'name': 'x' * 41}, files=s.views()).blocked
    assert ST.plan_settlement(folder, 1, 'rename', {'uid': 'nope', 'name': 'x'}, files=s.views()).blocked
    with pytest.raises(LookupError):
        ST.plan_settlement(folder, 1, 'set_stats', {'uid': b['uid']}, files=s.views())
    rep = s.save()
    assert all(v['ok'] for v in rep['verified'])
    again = ST.describe(ops.load_slot(folder, 1), 'es')['settlements']
    assert any(x['name'] == 'Nueva Olimpia' for x in again)


def test_pathedit_verifies_and_rejects_overlap(folder):
    f = ops.load_slot(folder, 1)[0]
    k = f.keys
    pe = PathEdit(f)
    pe.set(k.psd + [k('SettlementStatesV2'), 0, k('Name')], 'Á"\\ test')
    new = pe.result()
    assert jspan.loads(new) == pe.patched_json()
    pe2 = PathEdit(f)
    pe2.set(k.psd + [k('SettlementStatesV2'), 0], {})
    pe2.set(k.psd + [k('SettlementStatesV2'), 0, k('Name')], 'x')
    with pytest.raises(RuntimeError):
        pe2.result()


# ---------------------------------------------- phase 5: exocraft cargo and technology grids --------------
def _free(c):
    used = {(i[0], i[1]) for i in c['items']}
    return next(list(v) for v in c['valid'] if tuple(v) not in used)


def test_inventory_vehicles_and_tech_grids(folder):
    s = Session(folder, 1)
    d = INV.describe(s.views(), 'en')
    by = {c['id']: c for c in d['containers']}
    assert 'suittech' in by and 'freightertech' in by and not any(c['kind'] == 'shiptech' for c in d['containers'])
    veh = [c for c in d['containers'] if c['kind'] == 'vehicle']
    assert veh and all(c['vname'] for c in veh) and 'vehicle4' not in by
    mts = [c for c in d['containers'] if c['kind'] == 'mttech']
    assert sum(c['active'] for c in mts) == 1
    k = s.views()[0].keys
    # rules: suit grid takes exosuit tech, not ship tech; cargo takes no tech
    assert INV.accepts(by['suittech'] | {'kind': 'suittech'}, 'HYPERDRIVE') == 'inv_add_wrong_grid'
    assert INV.accepts({'kind': 'mttech'}, 'UP_LASER1') is None
    assert INV.accepts({'kind': 'vehicle'}, 'LAUNCHFUEL') is None and INV.accepts({'kind': 'vehicle'}, 'HYPERDRIVE') == 'inv_add_not_cargo'
    assert not any(x[0].startswith('T_') and x[0] in INV._templates() for x in INV.addable(s.views(), 'suittech')['items'])
    # uninstall: core technology refused, other technology removed in both multi-tool copies
    core = next(i for i in by['suittech']['items'] if (GD.item(i[2]) or {}).get('core'))
    assert INV.plan_inventory(folder, 1, 'delete', {'inv': 'suittech', 'cell': core[:2]}, files=s.views()).blocked
    act = next(c for c in mts if c['active'])
    it = act['items'][0]
    p = INV.plan_inventory(folder, 1, 'delete', {'inv': act['id'], 'cell': it[:2]}, files=s.views())
    assert not p.blocked and p.summary['code'] == 'chg_inv_uninstall'
    s.stage(p)
    for f in s.views():
        psd = f.psd()
        store = psd[k.s('Multitools')][act['mt']][k.s('Store')]
        assert store == psd[k.s('WeaponInventory')] and len(store[k.s('Slots')]) == len(act['items']) - 1
        assert f.json == jspan.loads(f.raw)
    # install in the freighter grid and move exocraft cargo into a chest
    d = INV.describe(s.views(), 'en')
    by = {c['id']: c for c in d['containers']}
    rid = next(r for r, kind, mx in INV.addable(s.views(), 'freightertech')['items'] if kind == 'tech')
    p = INV.plan_inventory(folder, 1, 'add', {'inv': 'freightertech', 'cell': _free(by['freightertech']), 'id': rid}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    v = next((c for c in d['containers'] if c['kind'] == 'vehicle' and c['items']), None)
    if v:
        chest = next(c for c in d['containers'] if c['kind'] == 'chest' and len(c['items']) < len(c['valid']))
        p = INV.plan_inventory(folder, 1, 'move', {'src': v['id'], 'from': v['items'][0][:2], 'dst': chest['id'],
                                                  'to': _free(chest)}, files=s.views())
        assert not p.blocked, p.messages
        s.stage(p)
    assert all(x['ok'] for x in s.save()['verified'])


def test_proc_modules_use_template_icon():
    assert GD._proc_icons()['CV_INV1'] == GD.item('T_CR_INV')['icon']
    assert all(GD.icon(i) for i, v in GD.load()['items'].items() if v['k'] == 'proc')


# --------------------------------------------------------- phase 5: JSON viewer expert mode ---------------
def test_json_expert_edit(folder):
    s = Session(folder, 1)
    f = s.views()[0]
    k = f.keys
    base = [k.s('BaseContext'), k.s('PlayerStateData')]
    path_name = base + [k.s('SettlementStatesV2'), 0, k.s('Name')]
    # type checks
    assert JE.plan_json_edit(folder, 1, {'file': 0, 'path': path_name, 'value': 5}, files=s.views()).blocked
    assert JE.plan_json_edit(folder, 1, {'file': 0, 'path': base, 'value': 'x'}, files=s.views()).blocked
    assert JE.plan_json_edit(folder, 1, {'file': 0, 'path': base + ['nope'], 'value': 'x'}, files=s.views()).blocked
    assert JE.plan_json_edit(folder, 1, {'file': 0, 'path': path_name, 'value': 'a\nb'}, files=s.views()).blocked
    old = jsonview_resolve(f.json, path_name)
    assert JE.plan_json_edit(folder, 1, {'file': 0, 'path': path_name, 'value': old}, files=s.views()).blocked
    # a text, an int, a float and a bool
    pos = base + [k.s('SettlementStatesV2'), 0, k.s('Population')]
    flt = next(p for p in _scalar_paths(f.json, float))
    bl = next(p for p in _scalar_paths(f.json, bool))
    for path, value in ((path_name, 'Editada'), (pos, 7), (flt, 1.5), (bl, not jsonview_resolve(f.json, bl))):
        p = JE.plan_json_edit(folder, 1, {'file': 0, 'path': path, 'value': value}, files=s.views())
        assert not p.blocked, (path, p.messages)
        assert len(p.changes) == 1 and p.summary['code'] == 'chg_json_edit'
        s.stage(p)
        v = s.views()[0]
        assert jsonview_resolve(v.json, path) == value and type(jsonview_resolve(v.json, path)) is type(value)
        assert v.json == jspan.loads(v.raw)
    assert JE.plan_json_edit(folder, 1, {'file': 0, 'path': pos, 'value': 2.5}, files=s.views()).blocked   # int stays int
    other = s.views()[1]
    assert jsonview_resolve(other.json, path_name) != 'Editada'                                         # one file only
    assert all(x['ok'] for x in s.save()['verified'])


def jsonview_resolve(j, path):
    from olympian.core import jsonview
    return jsonview.resolve(j, path)


def _scalar_paths(j, typ, path=None):
    path = path or []
    if isinstance(j, dict):
        for kk, v in j.items():
            yield from _scalar_paths(v, typ, path + [kk])
    elif isinstance(j, list):
        for i, v in enumerate(j[:3]):
            yield from _scalar_paths(v, typ, path + [i])
    elif type(j) is typ:
        yield path


# ------------------------------------------------- v0.8.0: folders of the "Zeus" versions are migrated -----
def test_legacy_folders_migrate(folder):
    p = folder.path
    old = p / '_ZeusRespaldos' / '2026-11-01_10-00-00_save'
    old.mkdir(parents=True)
    (old / 'save.hg').write_bytes((p / 'save.hg').read_bytes())
    (old / 'zeus_info.json').write_text(json.dumps({'kind': 'auto', 'slot': 1, 'created': 1, 'changes': []}), encoding='utf-8')
    (p / '_ZeusRespaldos' / 'historial.json').write_text(json.dumps(
        [{'slot': 1, 'time': 1, 'changes': [], 'backup': str(old)}]), encoding='utf-8')
    pt = p / '_ZeusPuntos' / '2026-11-01_09-00-00__mine'
    pt.mkdir(parents=True)
    (pt / 'zeus_info.json').write_text(json.dumps({'kind': 'point', 'label': 'mine', 'slot': 1, 'created': 0}), encoding='utf-8')
    # a newer folder already exists: entries are merged, nothing overwritten
    new = p / safety.BACKUP_DIR
    new.mkdir()
    (new / safety.HISTORY_FILE).write_text(json.dumps([{'slot': 1, 'time': 2, 'changes': []}]), encoding='utf-8')
    done = safety.migrate_legacy(p)
    assert done and not (p / '_ZeusRespaldos').exists() and not (p / '_ZeusPuntos').exists()
    ids = {x['id'] for x in safety.list_points(p)}
    assert f'{safety.BACKUP_DIR}/{old.name}' in ids and f'{safety.POINTS_DIR}/{pt.name}' in ids
    hist = safety.read_history(p)
    assert [h['time'] for h in hist] == [1, 2] and safety.BACKUP_DIR in hist[0]['backup']
    assert safety.migrate_legacy(p) == []                       # nothing left to do
    # old info files still work for revert / annotate
    safety.annotate(p / safety.BACKUP_DIR / old.name, slot=1)
    assert safety.point_dir(p, f'{safety.BACKUP_DIR}/{old.name}')


# ------------------------------------------------- game data check tool (tools/gamedata_check.py) -----------
def _check_tool():
    import importlib.util
    spec = importlib.util.spec_from_file_location('gamedata_check', Path(__file__).resolve().parent.parent / 'tools' / 'gamedata_check.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_gamedata_check_versions_and_assets():
    gc = _check_tool()
    order = ['v7.04.1-pre3', 'v7.10.0-pre1', 'v7.14.0-pre1', 'v7.14.0', '7.15']
    assert sorted(order, key=gc.vkey) == order
    assert gc.vkey('12.3.0') < gc.vkey('13.0.0') and gc.vkey('1.1.3') == gc.vkey('v1.1.3')
    win = gc.WINDOWS
    assert gc.mbinc_asset(set()) is None
    assert gc.mbinc_asset({8}) == ('MBINCompiler.exe' if win else 'MBINCompiler-linux')
    assert gc.mbinc_asset({8, 10}) == ('MBINCompiler-dotnet10.exe' if win else 'MBINCompiler-linux-dotnet10')
    assert set(gc.MSG) and all(len(v) == 2 and all(v) for v in gc.MSG.values())


def test_gamedata_check_icon_set_matches_shipped_zip():
    import zipfile
    from olympian.core import gamedata
    gc = _check_tool()
    d = gamedata.load()
    try:
        shipped = set(zipfile.ZipFile(gamedata.ICONS).namelist())
    except OSError:
        pytest.skip('no icons.zip')
    ship_types = {'textures/ui/frontend/icons/shiptypes/' + n[len('shiptype~'):-5] + '.dds'
                  for n in shipped if n.startswith('shiptype~')}
    ranks = {'textures/ui/frontend/icons/rank/' + n[len('frontend~icons~rank~'):-5] + '.dds'
             for n in shipped if n.startswith('frontend~icons~rank~')}
    names = ship_types | ranks | {'textures/ui/frontend/icons/shiptypes/sub/type.x.dds', 'textures/ui/frontend/icons/other.dds'}
    assert set(gc.icon_jobs(d, names)) == shipped
    assert gc.data_difference(d, d) is None
    changed = dict(d, items={k: v for k, v in list(d['items'].items())[:-1]})
    assert 'items' in gc.data_difference(changed, d)


def test_inventory_gather_into_freighter_and_exocraft(folder):
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    C = _byid(files[0])
    targets = [cid for cid, c in C.items() if c['kind'] in ('freighter', 'vehicle')]
    assert targets
    done = 0
    for cid in targets:
        srcs = INV.gather_sources(C, cid, 'all')
        groups = collections.Counter(INV.item_group(x[k.s('Id')], INV._type(x, k))
                                     for s in srcs for x in C[s]['inv'][k.s('Slots')])
        grp = next((g for g, _n in groups.most_common() if g), None)
        if not grp:
            continue
        p = INV.plan_inventory(folder, 1, 'gather', {'inv': cid, 'group': grp, 'from': 'all'}, files=files)
        if p.blocked:                    # full or nothing to bring is a valid answer, never an error
            assert {m['code'] for m in p.messages} & {'inv_gather_full', 'inv_gather_none'}, p.messages
            continue
        new = _apply(files, p)
        assert _inv_totals(new) == _inv_totals(files)
        N = _byid(new[0])
        cells = [INV._xy(x, k) for x in N[cid]['inv'][k.s('Slots')]]
        assert len(cells) == len(set(cells))
        assert set(cells) <= C[cid]['valid'] | {INV._xy(x, k) for x in C[cid]['inv'][k.s('Slots')]}
        for other, c in N.items():                     # tech grids are never touched
            if c['kind'] in INV.TECH_KINDS:
                assert c['inv'] == C[other]['inv']
        done += 1
    assert done


def test_ship_grid_marks_damaged_tech():
    from olympian.core import ships as SH
    sf = SaveFolder(FIX)
    seen = 0
    for idx in sf.file_indices():
        f = sf.file(idx).load()
        k = f.keys
        for s in f.psd()[k.s('ShipOwnership')]:
            if not s[k.s('Resource')][k.s('Filename')]:
                continue
            sm = SH.summary(s, k)
            flagged = sum(1 for it in sm['tech_items'] if it[7]) + sum(1 for it in sm['cargo_items'] if it[8])
            assert flagged == sm['Inventory']['damaged'] + sm['Inventory_TechOnly']['damaged']
            seen += flagged
    if not seen:
        pytest.skip('no damaged technology in the fixture saves')


def test_ship_tech_uninstall_rules(folder):
    from olympian.core import inventories as INV
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    checked = set()
    for c in INV.containers(files[0], tech=True):
        if c['kind'] != 'shiptech' or not c['inv'][k.s('Slots')]:
            continue
        kind = INV._ship_kind(c)
        if kind in checked:
            continue
        for it in c['inv'][k.s('Slots')]:
            if (gamedata_item(it, k) or {}).get('core'):
                continue
            cell = list(INV._xy(it, k))
            p = INV.plan_inventory(folder, 1, 'delete', {'inv': c['id'], 'cell': cell}, files=files)
            codes = {m['code'] for m in p.messages}
            if kind is None:
                assert p.blocked and 'inv_delete_corvette' in codes
            else:
                assert not p.blocked, p.messages
                assert 'inv_uninstall_what' in codes
            checked.add(kind)
            break
    assert checked


def gamedata_item(it, k):
    from olympian.core import gamedata
    return gamedata.item(it[k.s('Id')])


# --------------------------------------------------------------- v0.9.0: protection, backups, summary ---------
def test_totp_rfc6238_vectors_and_lock(tmp_path):
    from olympian.core import lock as LK
    sec = b'12345678901234567890'
    for t, full in [(59, '94287082'), (1111111109, '07081804'), (1111111111, '14050471'),
                    (1234567890, '89005924'), (2000000000, '69279037')]:
        assert LK.totp(sec, t) == full[-6:]
    L = LK.Lock(tmp_path / 'lock.json')
    r = L.begin('4821')
    secret = LK._unb32(r['key'].replace(' ', ''))
    rec = L.confirm(LK.totp(secret))
    raw = (tmp_path / 'lock.json').read_text()
    # the PIN never stored as a value (random hex elsewhere in the file may contain the digits by chance)
    assert '"4821"' not in raw and ': 4821' not in raw and secret.hex() not in raw and r['key'].replace(' ', '') not in raw
    L2 = LK.Lock(tmp_path / 'lock.json')
    with pytest.raises(ValueError):
        L2.unlock('0000', LK.totp(secret))
    assert L2.unlock('4821', LK.totp(secret))
    L3 = LK.Lock(tmp_path / 'lock.json')
    assert L3.recover(rec[0]) and L3.recovery_left() == len(rec) - 1
    with pytest.raises(ValueError):
        L3.recover(rec[0])


def test_backup_purge_keeps_newest_and_points(folder, tmp_path):
    names = [n for n in ('save.hg', 'mf_save.hg') if (folder.path / n).is_file()]
    made = []
    for i in range(14):
        d = safety.backup(folder.path, names, f'test{i:02d}')
        made.append(d.name)
    pt = safety.create_point(folder.path, names, 'mine', 1)
    plan = safety.purge_plan(folder.path)
    autos = safety._autos(folder.path)
    assert len(plan['local']['remove']) == len(autos) - safety.KEEP_BACKUPS
    done = safety.purge(folder.path)
    left = [d.name for d in safety._autos(folder.path)]
    assert len(left) == safety.KEEP_BACKUPS and left == sorted(left) and made[-1] in left
    assert pt.is_dir()                                    # a restore point made by hand is never purged
    assert done['local']['removed'] == len(plan['local']['remove'])
    u = safety.usage(folder.path)['local']
    assert u['n_backups'] >= safety.KEEP_BACKUPS and u['backups'] > 0


def test_extra_backup_location(folder, tmp_path):
    extra = tmp_path / 'usb'
    extra.mkdir()
    with pytest.raises(ValueError):
        safety.check_extra(str(folder.path / '_x'), folder.path)
    (folder.path / 'inside').mkdir()
    with pytest.raises(ValueError):
        safety.check_extra(str(folder.path / 'inside'), folder.path)
    safety.EXTRA = safety.check_extra(str(extra), folder.path)
    try:
        d = safety.backup(folder.path, ['save.hg'], 'mirror_test')
        copy = safety.extra_root(folder.path) / safety.BACKUP_DIR / d.name / 'save.hg'
        assert copy.read_bytes() == (d / 'save.hg').read_bytes()
        import shutil as _sh
        _sh.rmtree(d)                                     # gone locally: still listed and restorable from the extra copy
        pts = [p for p in safety.list_points(folder.path) if p['id'].endswith(d.name)]
        assert pts and pts[0]['extra'] and safety.point_dir(folder.path, pts[0]['id']).is_dir()
    finally:
        safety.EXTRA = None


def test_delete_slot_backs_up_first(folder):
    names = [n for fi in files_of_slot(1) for n in file_names(fi) if (folder.path / n).is_file()]
    data = {n: (folder.path / n).read_bytes() for n in names}
    plan = ops.plan_delete_slot(folder, 1)
    assert not plan.blocked and set(plan.delete_files) == set(names)
    assert 'accountdata.hg' not in plan.delete_files
    rep = ops.apply(plan)
    assert not any((folder.path / n).exists() for n in names)
    assert all((Path(rep['backup']) / n).read_bytes() == b for n, b in data.items())
    assert ops.plan_delete_slot(folder, 1).blocked          # nothing left to delete


def test_overview_reads_currencies_and_fleet(folder):
    from olympian.core import overview as OV
    o = OV.describe(ops.load_slot(folder, 1))
    assert isinstance(o['units'], int) and 0 <= o['units'] <= 0xFFFFFFFF
    assert isinstance(o['nanites'], int) and isinstance(o['quicksilver'], int)
    assert {r['id'] for r in o['reputation'] if r['standing']} <= set(OV.REPUTATION)
    assert o['primary_ship'] is None or o['primary_ship']['type'] != 'corvette' or o['corvettes']
    assert all(c['type'] == 'corvette' for c in o['corvettes'])


def test_lot_states():
    from olympian.core import settlements as ST2
    assert ST2.lot_state(0) == {'built': False, 'cls': None, 'up': None, 'ready': False}
    assert ST2.lot_state(0x35)['built'] is False
    assert ST2.lot_state(0x400007F) == {'built': True, 'cls': 'C', 'up': None, 'ready': False}
    assert ST2.lot_state(0x410007F) == {'built': True, 'cls': 'C', 'up': 'B', 'ready': False}
    assert ST2.lot_state(0xC10007F) == {'built': True, 'cls': 'C', 'up': 'B', 'ready': True}
    assert ST2.lot_state(0xC30007F) == {'built': True, 'cls': 'B', 'up': None, 'ready': False}
    assert ST2.lot_state(0xC70007F) == {'built': True, 'cls': 'B', 'up': 'A', 'ready': False}
    assert ST2.lot_state(0x3DF0007F) == {'built': True, 'cls': 'A', 'up': 'S', 'ready': True}
    assert ST2.lot_state(0x1DF0007F) == {'built': True, 'cls': 'A', 'up': 'S', 'ready': False}
    assert ST2.lot_state(0x3FF0007F) == {'built': True, 'cls': 'S', 'up': None, 'ready': False}


def test_lots_learn_pairs(folder, tmp_path):
    from olympian.core import settlements as ST2
    ST2.LOTS_PATH = tmp_path / 'lots.json'
    try:
        d = ST2.describe(ops.load_slot(folder, 1), 'es', 'es')
        for s in d['settlements']:
            assert len(s['lots']) == 48
        learned = json.loads(ST2.LOTS_PATH.read_text())
        offered = [(s['uid'], x['i'], x['type']) for s in d['settlements'] for x in s['lots'] if x['offered']]
        assert offered and all(learned[u][str(i)] == t for u, i, t in offered)
    finally:
        ST2.LOTS_PATH = None


def test_teach_lot_with_game_name(folder, tmp_path):
    """The player picks the building and its exact name in the game; the name shows in the content language."""
    from olympian.core import settlements as ST2
    ST2.LOTS_PATH = tmp_path / 'lots.json'
    try:
        files = ops.load_slot(folder, 1)
        uid = ST2.describe(files, 'es', 'es')['settlements'][0]['uid']
        assert not ST2.teach(uid, 40, 'Settlement_Factory', 'UI_SETTLEMENT_POI_NAME_BAR_4')      # name of another type
        assert ST2.teach(uid, 40, 'Settlement_Factory', 'UI_SETTLEMENT_POI_NAME_FACT_1')
        lot = lambda lang: ST2.describe(files, lang, 'es')['settlements'][0]['lots'][40]
        assert lot('en')['type'] == 'Settlement_Factory' and lot('en')['name'] == 'Ore Extraction Unit'
        assert lot('es')['name'] == 'Unidad de extracción de minerales'
        assert ST2.teach(uid, 40, 'Settlement_Factory')                    # type only: the name goes
        assert lot('en')['name'] is None
        assert ST2.teach(uid, 40, None) and lot('en')['type'] != 'Settlement_Factory'   # back to what the game works out
    finally:
        ST2.LOTS_PATH = None


def test_pending_decision_shows_requests_and_options(folder):
    """The pending decision lists the request(s) with their options and each option's effects from the game."""
    from olympian.core import settlements as ST2
    d = ST2.describe(ops.load_slot(folder, 1), 'en', 'es')
    pend = [s['pending'] for s in d['settlements'] if s['pending']]
    assert pend and all(p['cases'] for p in pend)
    for p in pend:
        for c in p['cases']:
            assert c['title'] and len(c['options']) >= 2 and all(o['text'] for o in c['options'])
            assert c['best'] is None or 0 <= c['best'] < len(c['options'])
            assert '%' not in c['question'] and '<' not in c['question']


def test_game_sentences_follow_interface_language(folder):
    from olympian.core import settlements as ST2
    files = ops.load_slot(folder, 1)
    en = ST2.describe(files, 'en', 'es')
    es = ST2.describe(files, 'es', 'es')
    a = [x for s in en['settlements'] for x in s['advice'] if x.get('p', {}).get('game')]
    b = [x for s in es['settlements'] for x in s['advice'] if x.get('p', {}).get('game')]
    assert [x['p']['game'] for x in a] == [x['p']['game'] for x in b]      # sentences: interface language


def test_lots_learned_from_backup_history(folder, tmp_path):
    """Pairs named by older copies (backups, restore points) are learned too, each file read once."""
    from olympian.core import settlements as ST2
    ST2.LOTS_PATH = tmp_path / 'lots.json'
    try:
        names = [n for n in ('save.hg', 'mf_save.hg', 'save2.hg', 'mf_save2.hg') if (folder.path / n).is_file()]
        safety.backup(folder.path, names, 'history_test')
        n = ST2.learn_history([folder.path / safety.BACKUP_DIR, folder.path / safety.POINTS_DIR])
        assert n >= 1
        learned = json.loads(ST2.LOTS_PATH.read_text())
        d = ST2.describe(ops.load_slot(folder, 1), 'es', 'es')
        offered = [(s['uid'], x['i'], x['type']) for s in d['settlements'] for x in s['lots'] if x['offered']]
        assert offered and all(learned[u][str(i)] == t for u, i, t in offered)
        assert ST2.learn_history([folder.path / safety.BACKUP_DIR]) == 0          # already read
    finally:
        ST2.LOTS_PATH = None


def test_copy_over_needs_protection(folder, tmp_path, monkeypatch):
    """Copying over an occupied slot or deleting one: blocked unless protection is on or 'I live alone' is set."""
    monkeypatch.setenv('APPDATA', str(tmp_path))
    from olympian import server as SRV
    app = SRV.App.__new__(SRV.App)
    SRV.App.__init__(app)
    app.settings['folder'] = str(folder.path)
    src = next(fi for fi in files_of_slot(1) if folder.file(fi).exists())
    over = app.plan({'action': 'copy_slot', 'params': {'src_file': src, 'dest_slot': 2}})
    if over is None:
        pytest.skip('plan entry point not found')
    assert any(m['code'] == 'needs_protection' for m in over['messages'])
    empty = app.plan({'action': 'copy_slot', 'params': {'src_file': src, 'dest_slot': 9}})
    assert not any(m['code'] == 'needs_protection' for m in empty['messages'])
    app.settings['allow_unprotected'] = True
    over2 = app.plan({'action': 'copy_slot', 'params': {'src_file': src, 'dest_slot': 2}})
    assert not any(m['code'] == 'needs_protection' for m in over2['messages']) and not over2['needs_code']


def test_ship_transfer_copies_ship_with_loot(folder):
    """A ship goes into a free ship slot of another save byte for byte; with move it leaves the source."""
    src_files = ops.load_slot(folder, 1)
    src = max(src_files, key=lambda f: f.mtime_hg)
    k = src.keys
    ships_src = src.psd()[k.s('ShipOwnership')]
    ship = next(i for i, s in enumerate(ships_src) if s[k.s('Resource')][k.s('Filename')]
                and SH.ship_type(s[k.s('Resource')][k.s('Filename')]) != 'corvette'
                and i != src.psd()[k.s('PrimaryShip')])
    before2 = [f.psd()[k.s('ShipOwnership')] for f in ops.load_slot(folder, 2)]
    plan = SH.plan_ship_transfer(folder, 1, ship, [2])
    if plan.blocked and any(m['code'] == 'ship_transfer_full' for m in plan.messages):
        pytest.skip('no free ship slot in the second fixture save')
    assert not plan.blocked, plan.messages
    rep = ops.apply(plan)
    assert all(v['ok'] for v in rep['verified'])
    for f, before in zip(ops.load_slot(folder, 2), before2):
        after = f.psd()[k.s('ShipOwnership')]
        new = [i for i, (a, b) in enumerate(zip(after, before)) if a != b]
        assert len(new) == 1 and after[new[0]] == ships_src[ship]          # loot included, nothing else touched
    # move: copy again and remove from the source
    plan = SH.plan_ship_transfer(folder, 1, ship, [2], move=True)
    if not plan.blocked:
        ops.apply(plan)
        s1 = max(ops.load_slot(folder, 1), key=lambda f: f.mtime_hg).psd()[k.s('ShipOwnership')]
        assert not s1[ship][k.s('Resource')][k.s('Filename')]
    corv = next((i for i, s in enumerate(ships_src) if SH.ship_type(s[k.s('Resource')][k.s('Filename')] or '') == 'corvette'), None)
    if corv is not None:
        assert SH.plan_ship_transfer(folder, 1, corv, [2]).blocked


def test_seed_history(tmp_path):
    from olympian.core import seedlog
    seedlog.PATH = tmp_path / 'seeds.json'
    try:
        ch = {'kind': 'ship', 'index': 3, 'model': 'MODELS/X.SCENE.MBIN', 'name': 'A', 'old': '0x1', 'new': '0x2'}
        seedlog.record('st_1', 1, ch)
        seedlog.record('st_1', 1, {**ch, 'old': '0x2', 'new': '0x3'})
        seedlog.record('st_1', 1, {**ch, 'old': '0x3', 'new': '0x1'})            # back to the original: no duplicate
        h = seedlog.history('st_1', 1, [{'index': 3, 'model_path': 'MODELS/X.SCENE.MBIN'}])
        assert [x['seed'] for x in h[3]] == ['0x1', '0x2', '0x3'] and h[3][0]['original']
        assert seedlog.history('st_1', 1, [{'index': 3, 'model_path': 'MODELS/Y.SCENE.MBIN'}]) == {}
    finally:
        seedlog.PATH = None


def test_race_and_ui_icons(folder):
    from olympian.core import overview as OV
    o = OV.describe(ops.load_slot(folder, 1))
    assert o['race'] is None or o['race']['raw'].endswith('_BASE')
    assert all(GD.ui_icon(n) for n in GD.UI_ICONS)


def test_ship_autosave_differs_edits_manual_only(folder):
    from olympian.core import ships as SHP
    files = ops.load_slot(folder, 1)
    if len(files) < 2:
        pytest.skip('slot with one file')

    def mutate(psd, k):
        psd[k.s('ShipOwnership')][0][k.s('Name')] = 'autosave name'
    other = _crafted(folder, mutate)
    pair = [files[0], other[1]]
    p = SHP.plan_ship(folder, 1, 0, 'rename', {'name': 'Nueva'}, files=pair)
    if {f.file_index % 2 for f in pair} == {0, 1}:
        assert not p.blocked and len(p.changes) == 1 and p.changes[0].target_index % 2 == 0
        assert any(m['code'] == 'save_manual_only' for m in p.messages)
    else:
        assert p.blocked


def test_ship_broken_cells_repaired_like_the_game(folder):
    """Salvaged ships: ^SHIPSLOT_DMG placeholders + BlockedByBrokenTech specials. Repair removes both, keeps TechBonus."""
    from olympian.core import ships as SHP

    def mutate(psd, k):
        inv = psd[k.s('ShipOwnership')][0][k.s('Inventory')]
        x, y = inv[k.s('ValidSlotIndices')][-1][k.s('X')], inv[k.s('ValidSlotIndices')][-1][k.s('Y')]
        inv[k.s('Slots')] = [s for s in inv[k.s('Slots')] if (s[k.s('Index')][k.s('X')], s[k.s('Index')][k.s('Y')]) != (x, y)]
        inv[k.s('Slots')].append({k.s('Type'): {k.s('InventoryType'): 'Product'}, k.s('Id'): '^SHIPSLOT_DMG2',
                                  k.s('Amount'): 1, k.s('MaxAmount'): 1, k.s('DamageFactor'): 0.0,
                                  k.s('FullyInstalled'): True, k.s('Index'): {k.s('X'): x, k.s('Y'): y}})
        inv[k.s('SpecialSlots')] = list(inv[k.s('SpecialSlots')]) + [
            {k.s('Type'): {k.s('InventorySpecialSlotType'): 'BlockedByBrokenTech'}, k.s('Index'): {k.s('X'): x, k.s('Y'): y}}]
    files = _crafted(folder, mutate)
    k = files[0].keys
    before = SHP.summary(files[0].psd()[k.s('ShipOwnership')][0], k)
    assert before['Inventory']['broken'] == 1 and before['Inventory']['super'] == 0
    n_sc = before['Inventory_TechOnly']['super']
    p = SHP.plan_ship(folder, 1, 0, 'repair', {}, files=files)
    assert not p.blocked and p.changes
    for c in p.changes:
        s = json.loads(c.new_raw.rstrip(b'\0').decode('utf-8', 'surrogateescape'))
        after = SHP.summary(s[k.s('BaseContext')][k.s('PlayerStateData')][k.s('ShipOwnership')][0], k)
        assert after['Inventory']['broken'] == 0 and after['Inventory']['used'] == before['Inventory']['used'] - 1
        assert after['Inventory_TechOnly']['super'] == n_sc
        assert c.json[k.s('BaseContext')][k.s('PlayerStateData')][k.s('ShipOwnership')][0] == \
            s[k.s('BaseContext')][k.s('PlayerStateData')][k.s('ShipOwnership')][0]


# ---- real technology values (checked against what the game shows, 22/nov) ----

def test_procedural_rolls_match_the_game():
    from olympian.core import techstats as T
    r = dict(T.roll('UP_LASER3#67673'))      # in game: Heat Dispersion +29 %, Overheat Downtime -14 %, Mining Speed +15 %
    assert set(r) == {'Weapon_Laser_HeatTime', 'Weapon_Laser_ReloadTime', 'Weapon_Laser_Mining_Speed'}
    assert abs(r['Weapon_Laser_HeatTime'] - 1.2847341) < 1e-6
    assert abs(r['Weapon_Laser_ReloadTime'] - 0.8645059) < 1e-6
    r = dict(T.roll('UP_SCAN4#99511'))       # in game: Flora +6,657 %, Mineral +6,741 %, Scan Radius +37 %
    assert int(r['Weapon_Scan_Discovery_Flora'] * 100) == 6657 and int(r['Weapon_Scan_Discovery_Mineral'] * 100) == 6741
    assert T.high_grade('UP_HYPX#14409') is True                       # in game: 293 ly
    assert round(dict(T.roll('UP_HYPX#14409'))['Ship_Hyperdrive_JumpDistance']) == 293
    assert T.high_grade('UP_HYP4#02507') is None
    assert round(dict(T.roll('UP_HYP4#02507'))['Ship_Hyperdrive_JumpDistance']) == 250


KILLER_DRONE = {(0, 0): 'SHIPSCAN_ECON', (2, 0): 'HYPERDRIVE_ROBO', (3, 0): 'UP_HYP4#14094', (4, 0): 'SHIPSHIELD_ROBO',
                (5, 0): 'UP_S_SHL4#03140', (7, 0): 'UT_SHIPMINI', (8, 0): 'SHIPMINIGUN', (9, 0): 'UP_SMINIX#32732',
                (0, 1): 'SHIPGUN_ROBO', (1, 1): 'UP_SGUN4#56230', (2, 1): 'UP_HYP4#10353', (3, 1): 'UP_HYPX#14409',
                (4, 1): 'UP_S_SHL4#83251', (5, 1): 'UP_S_SHLX#43713', (6, 1): 'UT_SHIPSHIELD', (8, 1): 'UP_SMINI4#10896',
                (9, 1): 'UP_SMINI3#31862', (0, 2): 'UP_SGUN2#07068', (1, 2): 'UT_SHIPGUN', (2, 2): 'UP_SGUN1#83768'}
KILLER_SC = {(8, 0), (9, 0), (8, 1), (9, 1)}
KILLER_CLASS = {'^SHIP_DAMAGE': 79.61051940917969, '^SHIP_SHIELD': 31.445865631103516,
                '^SHIP_HYPERDRIVE': 9.44363021850586, '^SHIP_AGILE': 48.04023361206055}


def test_ship_screen_values_match_the_game():
    from olympian.core import techstats as T
    g = T.Grid(KILLER_DRONE, KILLER_SC)
    d = T.ship_display(g, KILLER_CLASS)
    assert abs(d['hyperdrive'] - 1647.0) < 0.05          # in game: Hyperdrive Range 1647.0
    assert abs(d['shield'] - 311.2) < 0.05               # in game: Shield Strength 311.2
    # supercharged minigun upgrade, tooltip without adjacency: Fire Rate +42 %, Heat Dispersion +41 %, Damage +8 %
    assert abs(g.piece((9, 0), 'Ship_Weapons_Guns_Rate', adjacency=False) - 1.4166236) < 1e-5
    assert int(g.piece((9, 0), 'Ship_Weapons_Guns_Damage', adjacency=False) / 205 * 100) == 8


def test_autosort_improves_priority_and_only_moves():
    from olympian.core import techstats as T, autosort as AS
    valid = {(x, y) for x in range(10) for y in range(6)}
    g = T.Grid(KILLER_DRONE, KILLER_SC)
    r = AS.plan(g, valid, ['hyperdrive'], KILLER_CLASS)
    assert r['after']['hyperdrive'] > r['before']['hyperdrive'] + 100
    assert sorted(r['cells'].values()) == sorted(KILLER_DRONE.values())          # nothing created or removed
    srcs, dsts = [tuple(m[0]) for m in r['moves']], [tuple(m[1]) for m in r['moves']]
    assert len(set(srcs)) == len(srcs) and len(set(dsts)) == len(dsts)


def test_autosort_compacts_a_row_into_a_block():
    """A row of four shields with the fifth under its end is a local best for one swap at a time; moving two
    pieces together reaches the 2x2 block plus one (5 links instead of 4)."""
    from olympian.core import techstats as T, autosort as AS
    cells = {(0, 0): 'SHIPSHIELD', (1, 0): 'UP_S_SHL4#03140', (2, 0): 'UP_S_SHL4#83251',
             (3, 0): 'UP_S_SHLX#43713', (3, 1): 'UT_SHIPSHIELD'}
    valid = {(0, 0), (1, 0), (2, 0), (3, 0), (0, 1), (1, 1), (3, 1)}     # (2, 1) is not a cell of the grid
    r = AS.plan(T.Grid(cells), valid, [])
    new = {tuple(map(int, k.split(','))) for k in r['cells']}
    links = sum((x + 1, y) in new for x, y in new) + sum((x, y + 1) in new for x, y in new)
    assert links == 5, sorted(new)
    assert r['after']['score:Ship_Armour_Shield'] > r['before']['score:Ship_Armour_Shield']
    assert sorted(r['cells'].values()) == sorted(cells.values())


def test_autosort_split_of_supercharged_cells():
    """With two priorities the user shares out the supercharged cells (25-75 %); fewer than 3 cells: automatic."""
    from olympian.core import techstats as T, autosort as AS
    assert AS.split_choices(2) == [] and AS.split_choices(3) == [1, 2] and AS.split_choices(4) == [1, 2, 3]
    assert AS.split_choices(5) == [2, 3]
    valid = {(x, y) for x in range(10) for y in range(6)}
    g = T.Grid(KILLER_DRONE, KILLER_SC)
    groups = {'hyperdrive': ('Ship_Hyperdrive',), 'shield': ('Ship_Armour_Shield',)}
    for split in (1, 2, 3):
        r = AS.plan(g, valid, ['hyperdrive', 'shield'], KILLER_CLASS, split=split)
        new = T.Grid({tuple(map(int, k.split(','))): v for k, v in r['cells'].items()}, KILLER_SC)
        on = [new._info[xy][0] for xy in KILLER_SC if xy in new._info]
        got = [sum(b in groups[p] for b in on) for p in ('hyperdrive', 'shield')]
        assert got == r['split'], (split, got, r['split'])
        assert r['split'][0] == min(split, sum(1 for i in new._info.values() if i[0] == 'Ship_Hyperdrive'))
        assert sorted(r['cells'].values()) == sorted(KILLER_DRONE.values())
    r = AS.plan(g, valid, ['hyperdrive', 'shield'], KILLER_CLASS, split=7)     # not a valid choice: automatic
    assert r['split'] is None
    # other grids pick technology families ("fam:<base>"): same split
    r = AS.plan(g, valid, ['fam:Ship_Hyperdrive', 'fam:Ship_Armour_Shield'], KILLER_CLASS, split=1)
    assert r['split'] == [1, 3] and r['priorities'] == ['fam:Ship_Hyperdrive', 'fam:Ship_Armour_Shield']


def test_inventory_arrange_moves_tech_pieces(folder):
    from olympian.core import inventories as INV
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    c = next((c for c in INV.containers(files[0], tech=True) if c['kind'] == 'shiptech'
              and len(c['inv'][k.s('Slots')]) >= 2 and not c.get('blocked')), None)
    if not c:
        pytest.skip('no ship technology grid in the fixture')
    slots = c['inv'][k.s('Slots')]
    a, b = [(x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]) for x in slots[:2]]
    ida, idb = slots[0][k.s('Id')], slots[1][k.s('Id')]
    s = Session(folder, 1)
    plan = INV.plan_inventory(folder, 1, 'arrange', {'inv': c['id'], 'moves': [[list(a), list(b)], [list(b), list(a)]]},
                              files=s.views())
    assert not plan.blocked, plan.messages
    s.stage(plan)
    rep = s.save()
    assert all(v['ok'] for v in rep['verified'])
    c2 = next(cc for cc in INV.containers(ops.load_slot(folder, 1)[0], tech=True) if cc['id'] == c['id'])
    pos = {x[k.s('Id')]: (x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]) for x in c2['inv'][k.s('Slots')]}
    assert pos[ida] == b and pos[idb] == a
    # a target outside the grid or on a piece that stays is refused
    plan = INV.plan_inventory(folder, 1, 'arrange', {'inv': c['id'], 'moves': [[list(a), [99, 99]]]},
                              files=Session(folder, 1).views())
    assert plan.blocked


def test_tooltip_values_match_the_game():
    from olympian.core import techstats as T
    g = T.Grid({**KILLER_DRONE, (6, 2): 'UP_LASER3#67673', (7, 2): 'UP_SCAN4#99511'}, KILLER_SC)
    tip = lambda xy: {s: v for s, _k, v in T.tooltip(g, xy)}
    # values seen in the game's tooltips (supercharge included, adjacency not)
    assert tip((9, 0)) == {'Ship_Weapons_Guns_Damage': '+8', 'Ship_Weapons_Guns_Rate': '+42', 'Ship_Weapons_Guns_HeatTime': '+41'}
    assert tip((1, 1)) == {'Ship_Weapons_Guns_Rate': '+3', 'Ship_Weapons_Guns_HeatTime': '+3', 'Ship_Weapons_Guns_Damage': '+6'}
    assert tip((3, 1)) == {'Ship_Hyperdrive_JumpDistance': '293'}            # 293 ly; the fixed jumps-per-cell is not listed
    assert tip((6, 2)) == {'Weapon_Laser_HeatTime': '+29', 'Weapon_Laser_ReloadTime': '-14', 'Weapon_Laser_Mining_Speed': '+15'}
    assert tip((7, 2))['Weapon_Scan_Discovery_Flora'] == '+6,657' and tip((7, 2))['Weapon_Scan_Radius'] == '+37'


def test_lot_states_confirmed_in_game():
    from olympian.core import settlements as S
    assert S.lot_state(0x3FF0007F) == {'built': True, 'cls': 'S', 'up': None, 'ready': False}    # A->S completed
    assert S.lot_state(0x1DF0007F)['up'] == 'S' and not S.lot_state(0x1DF0007F)['ready']        # A->S running
    assert S.lot_state(0xC10007F) == {'built': True, 'cls': 'C', 'up': 'B', 'ready': True}
    k = type('K', (), {'s': staticmethod(lambda x: x)})()
    s = {'BuildingStates': [0x27, 0x37, 0x3F, 0x400007F, 0, 0x25, 0x35],
         'LastBuildingUpgradesTimestamps': [1763255746, 0, 0, 0, 0, 0, 0]}
    S.LOTS_PATH = None
    L = S.lots(s, k, '')
    assert L[0]['building'] and L[0]['stage_running'] and L[0]['since'] == 1763255746
    assert L[1]['building'] and not L[1]['stage_running']                 # stage done, next one waits for the player
    assert L[2]['building'] and not L[3]['building'] and L[3]['built'] and not L[4]['building']
    assert not L[5]['building'] and not L[6]['building']                   # empty lots (seen in the user's saves)


def test_translations_have_the_same_keys_and_placeholders():
    import json, re
    from pathlib import Path
    d = Path(__file__).resolve().parent.parent / 'olympian' / 'web' / 'i18n'
    langs = {p.stem: json.loads(p.read_text(encoding='utf-8')) for p in d.glob('*.json')}
    assert {'es', 'en', 'ru'} <= set(langs)
    ph = lambda s: sorted(re.findall(r'\{[a-z_0-9]+\}', s))
    for name, t in langs.items():
        assert set(t) == set(langs['en']), name
        assert all(ph(t[k]) == ph(langs['en'][k]) for k in t), name


def test_russian_game_texts():
    from olympian.core import gamedata
    assert 'ru' in gamedata.LANGS and gamedata.text('SHIPGUN1_NAME_L', 'ru') == 'Фотонная пушка'


def test_stat_labels_and_other_tech_grids():
    from olympian.core import gamedata, inventories
    assert gamedata.stat_labels('en')['Ship_Weapons_Guns_HeatTime'] == 'Heat Dispersion'
    assert gamedata.stat_labels('en')['Ship_PulseDrive_MiniJumpFuelSpending'] == 'Pulse Drive Fuel Efficiency'  # id cut at 31
    assert set(gamedata.stat_labels('ru')) == set(gamedata.stat_labels('es')) == set(gamedata.stat_labels('en'))
    # a multi-tool grid (values seen in the game on the user's Judgement DiamondSC)
    items = [[0, 0, '^UP_LASER3#67673', 1, 1, 'Technology', None, None, False],
             [1, 0, '^UP_SCAN4#99511', 1, 1, 'Technology', None, None, False]]
    v = inventories._tech_values(items, set())
    assert {s: t for s, _k, t in v['0,0']} == {'Weapon_Laser_HeatTime': '+29', 'Weapon_Laser_ReloadTime': '-14', 'Weapon_Laser_Mining_Speed': '+15'}
    assert dict((s, t) for s, _k, t in v['1,0'])['Weapon_Scan_Discovery_Flora'] == '+6,657'


def test_imported_space_steam(folder, tmp_path):
    import zipfile
    from olympian.core import imported as I
    base = tmp_path / 'appdata'
    base.mkdir()
    z = tmp_path / 'friend.zip'                    # what a friend would send: a zip of their save folder
    with zipfile.ZipFile(z, 'w') as zf:
        for p in folder.path.iterdir():
            if p.is_file():
                zf.write(p, f'st_123/{p.name}')
    sc = I.scan(str(z))
    assert sc['kind'] == 'steam' and 1 in [s['slot'] for s in sc['slots']]
    i = I.do_import(base, str(z), 1, 'Ana', readonly=True)
    d = I.folder_of(base, i['id'])
    src = {n: f.raw for n, f in enumerate(ops.load_slot(folder, 1), 1)}
    got = {f.file_index: f.raw for f in ops.load_slot(SaveFolder(d), 1)}
    assert sorted(got.values()) == sorted(src.values())            # same content, now as slot 1 of its own space
    s = Session(SaveFolder(d), 1, imported=True, readonly=True)
    with pytest.raises(PermissionError):
        s.stage(ops.plan_rename(SaveFolder(d), 1, 'x', files=s.views()))
    I.set_readonly(base, i['id'], False)
    s = Session(SaveFolder(d), 1, imported=True)
    s.stage(ops.plan_rename(SaveFolder(d), 1, 'Arreglada', files=s.views()))
    assert all(v['ok'] for v in s.save()['verified'])
    out = tmp_path / 'out'
    out.mkdir()
    with pytest.raises(PermissionError):
        I.export_steam(base, i['id'], str(folder.path), 4, str(folder.path))
    e = I.export_steam(base, i['id'], str(out), 4, str(folder.path), 'en')
    ex = ops.load_slot(SaveFolder(Path(e['folder'])), 4)
    assert {f.file_index for f in ex} == {7, 8} and all(f.meta.name == 'Arreglada' for f in ex)
    assert (Path(e['folder']) / 'README.txt').is_file()
    assert [x['id'] for x in I.listing(base)] == [i['id']]
    I.remove(base, i['id'])
    assert not I.listing(base)


def test_xbox_meta_becomes_a_steam_manifest():
    import struct
    from olympian.core import imported as I
    xm = bytearray(360)
    struct.pack_into('<III', xm, 0, 4234, 1, 0x0AD2FE)
    struct.pack_into('<I', xm, 0x10, 5572378)
    xm[0x14:0x18] = b'Ana\0'
    m = I.steam_meta_from_xbox(bytes(xm), 3)
    assert len(m.raw) == 432 and m.size_decompressed == 5572378 and m.name == 'Ana'
    assert bytes(m.raw[0x44:0x44 + 0x10]) == bytes(xm[:0x10])
    from olympian.core.meta import Meta
    assert Meta.load(m.encrypt_for(3), 3).name == 'Ana'


def test_lot_timer_end():
    # stage / upgrade end = start + SettlementBuildingTimes[type] (nano farm 5600 s, seen in game as 1:33:18 left)
    assert ST._ends('Settlement_Farm', 1_000_000) == 1_005_600
    assert ST._ends('Settlement_SheriffsOffice', 10) == 100
    assert ST._ends('Settlement_Hub', 10) == 10 + 46800          # 0 in the table -> BuildingUpgradeTimeInSeconds
    assert ST._ends(None, 10) is None and ST._ends('Settlement_Farm', 0) is None


def test_bonus_totals():
    from olympian.core import techstats as T
    if not T.rules():
        pytest.skip('no game data')
    # hyperdrive alone: nothing added; with one fixed upgrade next to it: its jump distance plus adjacency
    alone = T.bonus_totals(T.Grid({(0, 0): 'HYPERDRIVE'}))
    assert alone == []
    g = T.Grid({(0, 0): 'HYPERDRIVE', (1, 0): 'UP_HYP1#12345'})
    fams = {f: rows for f, rows, _b in T.bonus_totals(g)}
    assert 'Ship_Hyperdrive' in fams
    row = dict((s, (k, v)) for s, k, v in fams['Ship_Hyperdrive'])
    assert row['Ship_Hyperdrive_JumpDistance'][0] == 'ly'
    up = g.piece((1, 0), 'Ship_Hyperdrive_JumpDistance')
    base_gain = g.piece((0, 0), 'Ship_Hyperdrive_JumpDistance') - g.piece((0, 0), 'Ship_Hyperdrive_JumpDistance', False)
    assert int(row['Ship_Hyperdrive_JumpDistance'][1].replace(',', '')) == round(float(up + base_gain))
    assert [b for f, _r, b in T.bonus_totals(g)] == ['HYPERDRIVE']


def _fake_wgs(root: Path, files):
    """A Game Pass wgs folder with Slot1Auto / Slot1Manual made from Steam files (as the game lays it out)."""
    import uuid
    from olympian.core import xboxwrite as X
    from olympian.core.imported import STEAM_HEADER, XBOX_META
    root.mkdir(parents=True)
    ix = X.Index(14, 'HelloGames.NoMansSky_bs190hzg1sesy!NoMansSky', X.filetime(), 3, str(uuid.uuid4()), 0x10000000)
    for f, kind in zip(files, ('Auto', 'Manual')):
        d = uuid.uuid4()
        (root / d.hex.upper()).mkdir()
        g = {k: uuid.uuid4().bytes_le for k in X.DATA_NAMES}
        data = hgfile.compress(f.raw)
        meta = bytes(f.meta.raw[STEAM_HEADER:STEAM_HEADER + XBOX_META])
        (root / d.hex.upper() / X.blob_name(g['data'])).write_bytes(data)
        (root / d.hex.upper() / X.blob_name(g['meta'])).write_bytes(meta)
        (root / d.hex.upper() / 'container.1').write_bytes(X.write_container(g))
        ix.entries.append(X.Entry(f'Slot1{kind}', '', '"0x8DF0000000000001"', 1, 1, d.bytes_le, X.filetime(), 0,
                                  len(data) + len(meta)))
    (root / 'containers.index').write_bytes(X.write_index(ix))


def test_imported_xbox_write_back(folder, tmp_path):
    from olympian.core import imported as I, xboxwrite as X
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    wgs = tmp_path / 'wgs' / '0009000000000ABC_0123456789ABCDEF0123456789ABCDEF'
    _fake_wgs(wgs, files)
    raw0 = (wgs / 'containers.index').read_bytes()
    assert X.write_index(X.read_index(wgs / 'containers.index')) == raw0          # index round trip
    base = tmp_path / 'appdata'
    base.mkdir()
    i = I.do_import(base, str(tmp_path / 'wgs'), 1, 'Amigo', readonly=False)
    assert i['kind'] == 'xbox' and set(i['xbox']['state']) == {'Slot1Auto', 'Slot1Manual'}
    d = I.folder_of(base, i['id'])
    s = Session(SaveFolder(d), 1, imported=True)
    s.stage(ops.plan_rename(SaveFolder(d), 1, 'Devuelta', files=s.views()))
    assert all(v['ok'] for v in s.save()['verified'])
    pre = I.xbox_preview(base, i['id'], False)
    assert pre['problems'] == [] and [w['container'] for w in pre['writes']] == ['Slot1Auto', 'Slot1Manual']
    assert I.xbox_preview(base, i['id'], True)['problems'] == ['game_running']
    with pytest.raises(PermissionError):
        I.export_xbox(base, i['id'], True)
    r = I.export_xbox(base, i['id'], False)
    assert r['written'] == ['Slot1Auto', 'Slot1Manual'] and Path(r['backup'], 'containers.index').read_bytes() == raw0
    # what the game will read: the edited save, one container per folder, as the game leaves it
    src = I.Source(str(tmp_path / 'wgs'))
    back = {fi: (raw, meta) for fi, raw, meta in src.raws(1)}
    src.close()
    mine = {f.file_index: f.raw for f in ops.load_slot(SaveFolder(d), 1)}
    assert back[1][0] == mine[1] and back[2][0] == mine[2] and back[2][1].name == 'Devuelta'
    ix = X.read_index(wgs / 'containers.index')
    assert [e.num for e in ix.entries] == [2, 2] and all(e.etag == '"0x8DF0000000000001"' for e in ix.entries)
    for e in ix.entries:
        assert sorted(p.name for p in (wgs / e.folder).iterdir())[-1] == 'container.2'
        assert len(list((wgs / e.folder).iterdir())) == 3
    # a second write-back is fine; after the game saves over the slot, it is refused
    assert I.xbox_preview(base, i['id'], False)['problems'] == []
    c = X.read_container(wgs / ix.entries[1].folder / 'container.2')
    X.replace_container(wgs, 'Slot1Manual', (wgs / ix.entries[1].folder / X.blob_name(c['data'])).read_bytes(),
                        (wgs / ix.entries[1].folder / X.blob_name(c['meta'])).read_bytes())
    assert I.xbox_preview(base, i['id'], False)['problems'] == ['xbox_changed']
    # imported from a .zip: nowhere to write back
    import zipfile
    z = tmp_path / 'gp.zip'
    with zipfile.ZipFile(z, 'w') as zf:
        for p in (tmp_path / 'wgs').rglob('*'):
            if p.is_file():
                zf.write(p, str(p.relative_to(tmp_path)))
    j = I.do_import(base, str(z), 1, 'Zip', readonly=False)
    assert 'xbox' not in j and I.xbox_preview(base, j['id'], False)['problems'] == ['xbox_reimport']


def test_linux_and_mac_save_folders(tmp_path, monkeypatch):
    import sys as _sys
    from olympian.core import savefile as SF, safety as SA
    monkeypatch.delenv('APPDATA', raising=False)
    monkeypatch.delenv('OLYMPIAN_SAVE_DIR', raising=False)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))
    nms = tmp_path / '.local/share/Steam/steamapps/compatdata/275850/pfx/drive_c/users/steamuser/AppData/Roaming/HelloGames/NMS'
    (nms / 'st_7656').mkdir(parents=True)
    monkeypatch.setattr(_sys, 'platform', 'linux')
    assert SF.default_roots() == [nms / 'st_7656']
    assert SA.game_running() in (True, False)                 # /proc is readable here
    mac = tmp_path / 'Library/Application Support/HelloGames/NMS'
    (mac / 'st_1').mkdir(parents=True)
    monkeypatch.setattr(_sys, 'platform', 'darwin')
    assert SF.default_roots() == [mac / 'st_1']


def test_visited_galaxies_and_journey(folder):
    from olympian.core import overview as OV
    f = ops.load_slot(folder, 1)[-1]
    g = ops.visited_galaxies(f)
    cur = f.psd()[f.keys.s('UniverseAddress')][f.keys.s('RealityIndex')]
    assert cur in g and g == sorted(set(g)) and all(0 <= x <= 255 for x in g)
    assert ops.describe_slot(folder, 1)['files'][0]['visited_galaxies']
    j = OV.journey(f.psd(), f.keys, 'es')
    if not (GD.load() or {}).get('journey'):
        pytest.skip('no journey data')
    assert len(j) >= 3 and all(c['name'] and c['medals'] for c in j)
    for c in j:
        for m in c['medals']:
            assert 0 <= m['level'] <= m['max'] and m['title'] and m['level_name']
            assert m['next'] is None or m['value'] < m['next']


def test_ship_cargo_sort_puts_shield_chargers_first(folder):
    def mutate(psd, k):                    # some sodium in the last free cell of the first ship's cargo
        ship = psd[k.s('ShipOwnership')][0]
        inv = ship[k.s('Inventory')]
        slots = inv[k.s('Slots')]
        used = {(x[k.s('Index')][k.s('X')], x[k.s('Index')][k.s('Y')]) for x in slots}
        free = [(v[k.s('X')], v[k.s('Y')]) for v in inv[k.s('ValidSlotIndices')]
                if (v[k.s('X')], v[k.s('Y')]) not in used]
        base = _copy.deepcopy(next(x for x in slots if x[k.s('Type')][k.s('InventoryType')] == 'Substance'))
        base[k.s('Id')], base[k.s('Amount')], base[k.s('MaxAmount')] = '^CATALYST1', 50, 9999
        base[k.s('Index')] = {k.s('X'): free[-1][0], k.s('Y'): free[-1][1]}
        slots.append(base)
    files = _crafted(folder, mutate)
    k = files[0].keys
    ie = INV.InvEdit(files[0])
    assert {'CATALYST1', 'CATALYST2'} <= INV.shield_chargers(ie, ie.cont['ship0'])
    assert INV.shield_chargers(ie, ie.cont['chest6']) == set()
    for d in ('asc', 'desc'):
        p = INV.plan_inventory(folder, 1, 'sort', {'inv': 'ship0', 'key': 'name', 'dir': d}, files=files)
        assert not p.blocked, p.messages
        new = _apply(files, p)
        assert _inv_totals(new) == _inv_totals(files)
        slots = sorted(_byid(new[0])['ship0']['inv'][k.s('Slots')], key=lambda x: (INV._xy(x, k)[1], INV._xy(x, k)[0]))
        loose = [x for x in slots if INV._type(x, k) in INV.TYPE_ORDER]
        assert loose[0][k.s('Id')].lstrip('^') in ('CATALYST1', 'CATALYST2', 'SHIPCHARGE')


def test_inventory_gather_one_item_everywhere(folder):
    """Right click -> "move all here": every stack with that exact ID, from every other inventory (exosuit and
    ships included), into the clicked inventory, with nothing created or lost."""
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    C0 = _byid(files[0])
    seen = collections.Counter()
    where = collections.defaultdict(set)
    for cid, c in C0.items():
        for x in c['inv'][k.s('Slots')]:
            if INV._type(x, k) in INV.TYPE_ORDER:
                seen[x[k.s('Id')]] += 1
                where[x[k.s('Id')]].add(cid)
    iid = next((i for i, _n in seen.most_common() if len(where[i]) > 1), None)
    if iid is None:
        pytest.skip('no item in two inventories')
    dst = sorted(where[iid])[0]
    cell = next(INV._xy(x, k) for x in C0[dst]['inv'][k.s('Slots')] if x[k.s('Id')] == iid)
    before = _inv_totals(files)
    p = INV.plan_inventory(folder, 1, 'gather_id', {'inv': dst, 'cell': list(cell)}, files=files)
    assert not p.blocked, p.messages
    assert p.summary['code'] == 'chg_inv_gather_item'
    new = _apply(files, p)
    assert _inv_totals(new) == before
    C = _byid(new[0])
    others = sum(1 for cid in where[iid] if cid != dst for x in C[cid]['inv'][k.s('Slots')] if x[k.s('Id')] == iid)
    assert others == 0 or any(m['code'] in ('inv_gather_left', 'inv_gather_unknown') for m in p.messages)
    for cid, c in C.items():                      # nothing else moves
        if cid not in where[iid]:
            assert c['inv'] == C0[cid]['inv']
    # empty cell or bad cell: rejected
    free = _first_free(C0[dst], k)
    assert INV.plan_inventory(folder, 1, 'gather_id', {'inv': dst, 'cell': list(free)}, files=files).blocked
    assert INV.plan_inventory(folder, 1, 'gather_id', {'inv': dst, 'cell': 'x'}, files=files).blocked


def test_delete_corvette_removes_its_base_like_the_game(folder):
    """As the game does when you dispose of a corvette (user's slot 6, 23/nov): its ShipOwnership entry is
    emptied, its PlayerShipBase leaves PersistentPlayerBases, the other bases keep their order and the
    corvette editor's index is left as it was."""
    ships, p, k = _ships(folder)
    pt = k.s('PersistentBaseTypes')
    linked = [j for j, b in enumerate(p[k.s('PersistentPlayerBases')])
              if b[k.s('BaseType')][pt] == 'PlayerShipBase' and b.get(k.s('UserData')) == 3]
    if not linked:
        pytest.skip('corvette 3 has no base in the fixture')
    bases_before = p[k.s('PersistentPlayerBases')]
    edit_idx = p.get(k.s('CorvetteEditAssociatedShipIndex'))
    plan = _stage_and_save(folder, 3, 'delete')
    codes = [m['code'] for m in plan.messages]
    assert 'ship_corvette_delete_what' in codes and 'ship_corvette_delete_parts' in codes
    after, p2, _ = _ships(folder)
    assert after[3][k.s('Resource')][k.s('Filename')] == '' and after[3][k.s('Name')] == ''
    assert p2[k.s('PersistentPlayerBases')] == [b for j, b in enumerate(bases_before) if j != linked[0]]
    assert p2.get(k.s('CorvetteEditAssociatedShipIndex')) == edit_idx
    for i in range(len(ships)):
        if i != 3:
            assert after[i] == ships[i]


def test_inventory_delete_selected_in_several_inventories(folder):
    """«Borrar seleccionados»: the cells picked in two inventories go in one change; nothing else moves."""
    s = Session(folder, 1)
    files = s.views()
    k = files[0].keys
    C = _byid(files[0])
    picks = {}
    for cid in ('suit', 'freighter'):
        cells = sorted(_cells(C[cid], k))[:2]
        if len(cells) < 2:
            pytest.skip(f'{cid} has fewer than 2 items in the fixture')
        picks[cid] = [list(c) for c in cells]
    before = _inv_totals(files)
    gone = collections.Counter()
    for cid, cells in picks.items():
        for c in cells:
            it = _cells(C[cid], k)[tuple(c)]
            gone[(it[k.s('Id')], INV._type(it, k))] += it[k.s('Amount')]
    p = INV.plan_inventory(folder, 1, 'delete_many', {'sel': picks}, files=files)
    assert not p.blocked, p.messages
    assert p.summary['code'] == 'chg_inv_delete_many' and p.summary['p']['count'] == 4
    s.stage(p)
    after = _byid(s.views()[0])
    for cid, cells in picks.items():
        assert not any(tuple(c) in _cells(after[cid], k) for c in cells)
        assert len(_cells(after[cid], k)) == len(_cells(C[cid], k)) - 2
    assert all(v['ok'] for v in s.save()['verified'])
    assert _inv_totals(ops.load_slot(folder, 1)) == before - gone
    assert INV.plan_inventory(folder, 1, 'delete_many', {'sel': {'suit': [[40, 40]]}}).blocked
    assert INV.plan_inventory(folder, 1, 'delete_many', {'sel': {'nope': [[0, 0]]}}).blocked


def test_freighter_section_reads_the_fleet(folder):
    """Carguero (v0.11.0, read only): freighter, frigates with the game's trait names, expeditions, squadron,
    ship storage and specialists, all from the save without changing it."""
    from olympian.core import freighter as FR
    files = ops.load_slot(folder, 1)
    raw = [f.raw for f in files]
    d = FR.describe(files, 'en')
    assert [f.raw for f in files] == raw
    psd = files[0].psd()
    k = files[0].keys
    if not psd.get(k.s('CurrentFreighter'), {}).get(k.s('Filename')):
        assert d['freighter'] is None
        return
    f = d['freighter']
    assert f['kind'] in ('standard', 'capital', 'pirate') and f['inv']['cargo']['w'] > 0
    rev = {v: a for a, v in mapping().items()}
    assert len(d['archive']) == len(psd.get(rev['ArchivedShipOwnership'] if k.obfuscated else 'ArchivedShipOwnership') or [])
    for g in d['frigates']:
        assert set(g['stats']) == set(FR.FRIGATE_STATS)
        if GD.load() and (GD.load().get('fleet') or {}).get('traits'):
            assert all(t['name'] and t['name'] != t['id'] for t in g['traits'] if t['id'] in GD.load()['fleet']['traits'])
    for e in d['expeditions']:
        assert all(0 <= i < len(d['frigates']) for i in e['frigates'])
    assert [s['role'] for s in d['staff']] == [r for r, _ in FR.STAFF if r in {s['role'] for s in d['staff']}]


def test_freighter_rename_and_cells(folder):
    """Carguero: renombrar, habilitar celdas y ampliar al máximo, staged and verified like every change."""
    from olympian.core import freighter as FR
    s = Session(folder, 1)
    k = s.views()[0].keys
    p = FR.plan_freighter(folder, 1, 'rename', {'name': 'Olympian Test Hauler'}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    assert all(v.psd()[k.s('PlayerFreighterName')] == 'Olympian Test Hauler' for v in s.views())
    assert FR.plan_freighter(folder, 1, 'rename', {'name': 'Olympian Test Hauler'}, files=s.views()).blocked
    assert FR.plan_freighter(folder, 1, 'rename', {'name': 'x' * 60}, files=s.views()).blocked
    inv = s.views()[0].psd()[k.s('FreighterInventory')]
    cls = inv[k.s('Class')][k.s('InventoryClass')]
    p = FR.plan_freighter(folder, 1, 'expand', {}, files=s.views())
    if cls != 'S':
        assert p.blocked
    elif not p.blocked:
        s.stage(p)
        for v in s.views():
            for g, (W, H) in FR.F_MAX.items():
                i = v.psd()[k.s(g)]
                assert (i[k.s('Width')], i[k.s('Height')]) == (W, H) and len(i[k.s('ValidSlotIndices')]) == W * H
        assert FR.plan_freighter(folder, 1, 'unlock', {}, files=s.views()).blocked     # nothing left to open
    before = [(it[k.s('Id')], it[k.s('Amount')], it[k.s('Index')]) for it in inv[k.s('Slots')]]
    after = s.views()[0].psd()[k.s('FreighterInventory')][k.s('Slots')]
    assert [(it[k.s('Id')], it[k.s('Amount')], it[k.s('Index')]) for it in after] == before     # contents untouched
    assert all(v['ok'] for v in s.save()['verified'])


def test_freighter_unlock_and_expand_from_a_smaller_grid(folder):
    """A freighter with fewer cells (as bought in the game): 🔓 opens the cells of its grid, ⤢ grows it to 10×12 and
    10×6 like buying every storage augmentation; items keep their cells."""
    from olympian.core import freighter as FR
    from olympian.core.ops import FileChange, Plan
    from olympian.core.pathedit import PathEdit
    s = Session(folder, 1)
    k = s.views()[0].keys
    shrink = Plan('test_shrink', folder.path, staged=True)
    for v in s.views():
        pe = PathEdit(v)
        inv = v.psd()[k.s('FreighterInventory')]
        used = {(c[k.s('Index')][k.s('X')], c[k.s('Index')][k.s('Y')]) for c in inv[k.s('Slots')]}
        if max((y for _x, y in used), default=0) > 9:
            pytest.skip('fixture freighter uses the last rows')
        pe.set(k.psd + [k('FreighterInventory'), k('Height')], 10)
        pe.set(k.psd + [k('FreighterInventory'), k('ValidSlotIndices')],
               [{k.s('X'): x, k.s('Y'): y} for y in range(10) for x in range(10) if (x, y) in used or y < 8])
        fc = FileChange(v.file_index, v, pe.result())
        fc.json = pe.patched_json()
        shrink.changes.append(fc)
    s.stage(shrink)
    p = FR.plan_freighter(folder, 1, 'unlock', {}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    inv = s.views()[0].psd()[k.s('FreighterInventory')]
    assert (inv[k.s('Width')], inv[k.s('Height')], len(inv[k.s('ValidSlotIndices')])) == (10, 10, 100)
    p = FR.plan_freighter(folder, 1, 'expand', {}, files=s.views())
    assert not p.blocked, p.messages
    assert p.summary['p']['opened'] == 20
    s.stage(p)
    inv = s.views()[0].psd()[k.s('FreighterInventory')]
    assert (inv[k.s('Width')], inv[k.s('Height')], len(inv[k.s('ValidSlotIndices')])) == (10, 12, 120)
    assert inv[k.s('ValidSlotIndices')] == [{k.s('X'): x, k.s('Y'): y} for y in range(12) for x in range(10)]
    # the fixture's freighter was already 10×12: growing it back gives the original bytes, nothing else moved
    assert all(s.work[f.file_index] == f.raw for f in s.orig)


def test_xbox_native_open_edit_save_and_refresh(folder, tmp_path, monkeypatch):
    """Xbox / Game Pass native (v0.11.0): the player's Game Pass slots are found, opened through a working copy,
    saved back into the wgs folder (whole-folder backup, read back), and refreshed when the game saves again."""
    from olympian.core import imported as I, freighter as FR
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    wgs = tmp_path / 'wgs'
    acc = wgs / '0009000000000ABC_0123456789ABCDEF0123456789ABCDEF'
    _fake_wgs(acc, files)
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(wgs))
    base = tmp_path / 'appdata'
    base.mkdir()
    roots = I.native_roots()
    assert [r['account'] for r in roots] == ['0009000000000ABC']
    assert [d['slot'] for d in I.native_slots(roots[0]['root'])['slots']] == [1]
    with pytest.raises(LookupError):
        I.native_open(base, str(tmp_path), 1)                       # only folders the app found itself
    i = I.native_open(base, roots[0]['root'], 1)
    assert i['native'] and I.listing(base) == []                    # own saves are not "imported"
    assert I.native_open(base, roots[0]['root'], 1)['id'] == i['id']   # nothing changed: same working copy
    d = I.folder_of(base, i['id'])
    s = Session(SaveFolder(d), 1, imported=True)
    p = FR.plan_freighter(SaveFolder(d), 1, 'rename', {'name': 'Olympian Xbox'}, files=s.views())
    assert not p.blocked, p.messages
    s.stage(p)
    assert all(v['ok'] for v in s.save()['verified'])
    rep = I.export_xbox(base, i['id'], False)
    assert sorted(rep['written']) == ['Slot1Auto', 'Slot1Manual'] and Path(rep['backup']).is_dir()
    src = I.Source(str(wgs))
    try:
        for _fi, raw, _m in src.raws(1):
            assert b'Olympian Xbox' in raw
    finally:
        src.close()
    assert I.native_open(base, roots[0]['root'], 1)['id'] == i['id']   # the copy still matches Game Pass
    # the game saves again: the copy is refreshed and the previous one kept
    from olympian.core import xboxwrite as X
    ix = X.read_index(acc / 'containers.index')
    e = next(x for x in ix.entries if x.name == 'Slot1Manual')
    data, meta = I._xbox_files(acc)[1]['Manual']
    X.replace_container(acc, 'Slot1Manual', data, meta)
    with pytest.raises(PermissionError):
        I.export_xbox(base, i['id'], False)                         # never over a newer game save
    i2 = I.native_open(base, roots[0]['root'], 1)
    assert i2['id'] == i['id'] and i2.get('refreshed') and any((d / '_before_refresh').iterdir())
    assert not I.xbox_preview(base, i['id'], False)['problems']


def test_procgen_matches_what_the_game_showed():
    """Seeded products and the squadron pilot sheet, checked against the game on 29/nov/2026 (user's captures):
    two treasures (name, rarity, age, value) and a Vy'keen pilot of rank S."""
    from olympian.core import procgen as P
    if not (GD.load() or {}).get('procproducts'):
        pytest.skip('game data without procedural products')
    a = P.product('^PROC_LOOT#01839', 'en')
    assert (a['name'], a['rarity'], a['age'], a['value']) == ('Trunk of Electrified Gems', 'common', 333, 204974)
    assert a['desc'].startswith('Approximately 333 years old.')
    b = P.product('^PROC_LOOT#57191', 'en')
    assert (b['name'], b['rarity'], b['age'], b['value']) == ('Starry Potions', 'rare', 2985, 2039901)
    assert P.product('^PROC_LOOT', 'en') is None and P.product('^NOT_A_PROC#12', 'en') is None
    s = P.pilot_sheet('0x1A462B5CA7388D66', 3, 'en')
    assert [(x['text'], x['grade']['text']) for x in s['skills']] == [('Intelligence', 'Excellent'), ('Reaction Speed', 'Outstanding')]
    assert (s['virtue']['text'], s['virtue']['grade']['text']) == ('Teamwork', 'Outstanding')
    assert (s['quirk']['text'], s['quirk']['grade']['text']) == ('Disease Resistance', 'Outstanding')
    assert s['kills'] == 241 and s['ship_note'] == 'History of piracy'


def test_freighter_squadron_and_storage(folder):
    """Escuadrón (trasladar, copiar, despedir) y almacén de naves (guardar con o sin la carga, sacar), each staged
    and verified; storing follows the game: first free place, cargo lost or moved, primary moves on."""
    from olympian.core import freighter as FR
    files = ops.load_slot(folder, 1)
    k = files[0].keys
    if not k.obfuscated:
        pytest.skip('old save format')

    def after(pl):
        assert not pl.blocked, pl.messages
        return FR.plain(pl.changes[0].json)['BaseContext']['PlayerStateData']
    psd = FR.plain(files[0].json)['BaseContext']['PlayerStateData']
    pilots = psd.get('SquadronPilots') or []
    full = [i for i, p in enumerate(pilots) if (p.get('NPCResource') or {}).get('Filename')]
    if len(full) >= 2:
        a, b = full[0], full[1]
        d = after(FR.plan_fleet(folder, 1, 'sq_swap', {'i': a, 'to': b}, files=ops.load_slot(folder, 1)))
        assert d['SquadronPilots'][a] == pilots[b] and d['SquadronPilots'][b] == pilots[a]
        d = after(FR.plan_fleet(folder, 1, 'sq_copy', {'i': a, 'to': b}, files=ops.load_slot(folder, 1)))
        assert d['SquadronPilots'][b] == pilots[a]
        d = after(FR.plan_fleet(folder, 1, 'sq_dismiss', {'i': a}, files=ops.load_slot(folder, 1)))
        assert d['SquadronPilots'][a]['NPCResource']['Filename'] == '' and d['SquadronPilots'][b] == pilots[b]
    assert FR.plan_fleet(folder, 1, 'sq_swap', {'i': 0, 'to': 0}, files=ops.load_slot(folder, 1)).blocked
    ships = psd['ShipOwnership']
    fn = lambda s: (s.get('Resource') or {}).get('Filename') or ''
    cand = [i for i, s in enumerate(ships) if fn(s) and ops.ship_type(fn(s)) != 'corvette'
            and not any(b.get('BaseType', {}).get('PersistentBaseTypes') == 'PlayerShipBase' and b.get('UserData') == i
                        for b in psd.get('PersistentPlayerBases') or [])]
    arch = psd.get('ArchivedShipOwnership') or []
    free = [j for j, x in enumerate(arch) if not fn(x.get('Ownership'))]
    if len(cand) < 2 or not free:
        return
    s = cand[0]
    d = after(FR.plan_fleet(folder, 1, 'ar_store', {'ship': s}, files=ops.load_slot(folder, 1)))
    e = d['ArchivedShipOwnership'][free[0]]
    assert e['ArchivedName'] == ships[s]['Name'] and e['Ownership']['Inventory']['Slots'] == []
    assert e['Ownership']['Inventory_TechOnly'] == ships[s]['Inventory_TechOnly'] and fn(d['ShipOwnership'][s]) == ''
    if psd.get('PrimaryShip') == s:
        assert d['PrimaryShip'] != s and fn(d['ShipOwnership'][d['PrimaryShip']])
    used = [j for j, x in enumerate(arch) if fn(x.get('Ownership'))]
    if used:
        j = used[0]
        d = after(FR.plan_fleet(folder, 1, 'ar_take', {'i': j}, files=ops.load_slot(folder, 1)))
        slot = next(i for i, x in enumerate(ships) if not fn(x))
        assert fn(d['ShipOwnership'][slot]) == fn(arch[j]['Ownership']) and d['ShipOwnership'][slot]['Name'] == arch[j]['ArchivedName']
        assert len(d['ArchivedShipOwnership']) == len(arch) and not fn(d['ArchivedShipOwnership'][-1]['Ownership'])
        assert d['ArchivedShipOwnership'][j:-1] == arch[j + 1:]


def test_freighter_refiners_and_extractor_are_read_without_changes(folder):
    from olympian.core import freighter as FR
    files = ops.load_slot(folder, 1)
    raw = [f.raw for f in files]
    d = FR.describe(files, 'en')
    assert [f.raw for f in files] == raw
    for r in d['refiners']:
        assert r['state'] in ('idle', 'working', 'done')
        assert (r['state'] == 'working') == bool(r['input'])
    if d['extractor']:
        assert all(not x['id'].startswith('MAINT_') for x in d['extractor']['items'])


def test_inventory_grid_tools_and_shape_moves(folder):
    """Reparar todo / recargar en cuadrículas de tecnología, y mover varios conservando la forma."""
    from olympian.core import inventories as I
    files = ops.load_slot(folder, 1)
    d = I.describe(files, 'en')
    for c in d['containers']:
        if c['kind'] in ('suittech', 'freightertech') and not c.get('blocked'):
            p = I.plan_inventory(folder, 1, 'recharge', {'inv': c['id']}, files=ops.load_slot(folder, 1))
            assert p.blocked or p.changes                             # verified totals inside the plan
    box = next((c for c in d['containers'] if c['kind'] in ('freighter', 'suit') and len(c['items']) >= 2), None)
    if not box:
        return
    valid = {tuple(v) for v in box['valid']}
    taken = {(it[0], it[1]) for it in box['items']}
    a, b = sorted(taken, key=lambda c: (c[1], c[0]))[:2]
    cells = [list(a), list(b)]
    for to in sorted(valid, key=lambda c: (c[1], c[0])):
        dx, dy = to[0] - a[0], to[1] - a[1]
        tgt = [(a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy)]
        ok = all(t in valid and (t not in taken or t in (a, b)) for t in tgt) and (dx or dy)
        p = I.plan_inventory(folder, 1, 'move_shape', {'src': box['id'], 'dst': box['id'], 'cells': cells,
                                                         'anchor': list(a), 'to': list(to)}, files=ops.load_slot(folder, 1))
        assert p.blocked != bool(ok), (to, p.messages)
        if ok:
            from olympian.core import freighter as FR
            inv = FR.plain(p.changes[0].json)['BaseContext']['PlayerStateData'][
                'FreighterInventory' if box['kind'] == 'freighter' else 'Inventory']
            at = {(x['Index']['X'], x['Index']['Y']) for x in inv['Slots']}
            assert set(tgt) <= at and len(at) == len(taken)
            break


def test_overview_lists_every_faction_with_its_title(folder):
    from olympian.core import overview
    if not (GD.load() or {}).get('journey', {}).get('categories'):
        pytest.skip('no journey data')
    o = overview.describe(ops.load_slot(folder, 1), 'en')
    ids = [r['id'] for r in o['reputation']]
    for want in ('PB_BOSS_WINS', 'BUI_STANDING', 'PIRATE_STAND', 'TRA_STANDING'):
        assert want in ids
    assert all(r['title'] and r['icon'] for r in o['reputation'])
    for c in o['journey']:
        for m in c['medals']:
            assert 0 <= m['level'] <= m['max'] and m['icon']


def _wgs_two_slots(wgs: Path, files) -> Path:
    """A Game Pass account folder with slots 1 and 2 (slot 2 differs by one leading space) made from Steam files."""
    import struct
    import uuid
    from olympian.core import xboxwrite as X
    from olympian.core.imported import STEAM_HEADER, XBOX_META
    acc = wgs / '0009000000000ABC_0123456789ABCDEF0123456789ABCDEF'
    acc.mkdir(parents=True)
    ix = X.Index(14, 'HelloGames.NoMansSky_bs190hzg1sesy!NoMansSky', X.filetime(), 3, str(uuid.uuid4()), 0x10000000)
    for slot, mark in ((1, b''), (2, b' ')):
        for f, kind in zip(files, ('Auto', 'Manual')):
            dd = uuid.uuid4()
            (acc / dd.hex.upper()).mkdir()
            g = {kk: uuid.uuid4().bytes_le for kk in X.DATA_NAMES}
            data = hgfile.compress(mark + f.raw)
            meta = bytearray(f.meta.raw[STEAM_HEADER:STEAM_HEADER + XBOX_META])
            struct.pack_into('<I', meta, 0x10, len(mark + f.raw))      # a readable save: size matches the data
            (acc / dd.hex.upper() / X.blob_name(g['data'])).write_bytes(data)
            (acc / dd.hex.upper() / X.blob_name(g['meta'])).write_bytes(meta)
            (acc / dd.hex.upper() / 'container.1').write_bytes(X.write_container(g))
            ix.entries.append(X.Entry(f'Slot{slot}{kind}', '', '"0x8DF0000000000001"', 1, 1, dd.bytes_le, X.filetime(), 0,
                                      len(data) + len(meta)))
    (acc / 'containers.index').write_bytes(X.write_index(ix))
    return acc


def test_xbox_slot_copy_and_restore(folder, tmp_path, monkeypatch):
    """Inicio, Xbox: copiar un slot sobre otro y restaurarlo desde un respaldo (backup first, read back)."""
    from olympian.core import imported as I
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    wgs = tmp_path / 'wgs'
    acc = _wgs_two_slots(wgs, files)
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(wgs))
    base = tmp_path / 'appdata'
    base.mkdir()
    root = I.native_roots()[0]['root']
    before = I._xbox_files(acc)
    assert before[1] != before[2]
    with pytest.raises(PermissionError):
        I.xbox_slot_op(base, root, 'copy', {'src': 1, 'dst': 2}, True)          # never with the game open
    r = I.xbox_slot_op(base, root, 'copy', {'src': 1, 'dst': 2}, False)
    assert sorted(r['written']) == ['Slot2Auto', 'Slot2Manual']
    now = I._xbox_files(acc)
    assert now[2] == before[1] and now[1] == before[1]
    bk = I.xbox_backups(base, root)
    assert any(b['id'] == r['backup'] and 2 in b['slots'] for b in bk)
    I.xbox_slot_op(base, root, 'restore', {'backup': r['backup'], 'slot': 2}, False)
    assert I._xbox_files(acc)[2] == before[2] and I._xbox_files(acc)[1] == before[1]
    with pytest.raises(LookupError):
        I.xbox_slot_op(base, root, 'copy', {'src': 1, 'dst': 3}, False)         # the game never created slot 3


def test_freighter_screen_stats_match_the_game():
    """Freighter screen values against seven in-game screenshots (4 Dec 2026): pieces moved in and out of
    supercharged cells and groups. No save needed: the inventories are built here."""
    from olympian.core import freighter

    def inv(cells, sc=(), base=None, valid=0):
        return {'Slots': [{'Type': {'InventoryType': 'Technology'}, 'Id': '^' + i, 'Index': {'X': x, 'Y': y}}
                          for (x, y), i in cells.items()],
                'SpecialSlots': [{'Type': {'InventorySpecialSlotType': 'TechBonus'}, 'Index': {'X': x, 'Y': y}} for x, y in sc],
                'BaseStatValues': [{'BaseStatID': k, 'Value': v} for k, v in (base or {}).items()],
                'ValidSlotIndices': [{}] * valid}
    fixed = {(3, 1): 'F_HYPERDRIVE', (4, 0): 'F_HACCESS3', (4, 1): 'F_HDRIVEBOOST3', (4, 2): 'F_HDRIVEBOOST2',
             (4, 3): 'F_HACCESS4', (5, 1): 'F_HACCESS2', (5, 3): 'F_HACCESS1', (8, 2): 'F_TELEPORT', (9, 2): 'F_SCANNER'}
    FUE, SPE, EXP, HD1 = 'UP_FRFUE4#89761', 'UP_FRSPE4#78622', 'UP_FREXP4#61906', 'F_HDRIVEBOOST1'
    base = {'^FREI_HYPERDRIVE': 64.22895812988281, '^FREI_FLEET': 48.83294677734375}
    cases = [  # (fuel, speed, explore, hyperdrive C) positions -> (range, warp, fleet) shown in the game
        (((2, 1), (2, 2), (3, 2), (5, 2)), (3154.2, 0.7, 31.1)),
        (((1, 1), (2, 2), (3, 2), (5, 2)), (3154.2, 0.7, 31.1)),
        (((1, 1), (1, 2), (3, 2), (5, 2)), (3154.2, 0.7, 29.4)),
        (((2, 1), (3, 3), (3, 2), (5, 2)), (3154.2, 0.7, 29.4)),
        (((2, 1), (2, 4), (3, 2), (5, 2)), (3154.2, 0.7, 28.9)),
        (((1, 4), (2, 2), (3, 2), (5, 2)), (3154.2, 0.7, 31.1)),
        (((2, 1), (2, 2), (3, 2), (6, 2)), (3055.7, 0.7, 31.1)),
    ]
    for (fu, sp, ex, hd), (rng, warp, fleet) in cases:
        tech = inv({**fixed, fu: FUE, sp: SPE, ex: EXP, hd: HD1}, [(2, 1), (3, 1), (2, 2), (3, 2)], base)
        psd = {'FreighterInventory_TechOnly': tech, 'FreighterInventory': inv({}, valid=120)}
        assert freighter.stats(psd) == {'hyperdrive': rng, 'warp': warp, 'storage': 120, 'fleet': fleet}, (fu, sp, ex, hd)


def test_corvette_storage_takes_only_parts(folder):
    """El archivero de corbetas solo acepta piezas (construcción / personalización): mover, arrastrar y añadir."""
    from olympian.core import inventories as I, gamedata
    files = ops.load_slot(folder, 1)
    d = I.describe(files, 'en')
    cv = next((c for c in d['containers'] if c['kind'] == 'corvette'), None)
    if not cv:
        pytest.skip('no corvette storage in the fixture')
    free = next(tuple(v) for v in cv['valid'] if tuple(v) not in {(it[0], it[1]) for it in cv['items']})
    src = next(c for c in d['containers'] if c['kind'] in ('freighter', 'chest', 'suit') and any(
        it[5] in ('Substance', 'Product') and (gamedata.item(gamedata.resolve(it[2]) or '') or {}).get('cat') not in I.CORVETTE_CATS
        for it in c['items']))
    it = next(it for it in src['items'] if it[5] in ('Substance', 'Product')
              and (gamedata.item(gamedata.resolve(it[2]) or '') or {}).get('cat') not in I.CORVETTE_CATS)
    for action, params in (('move', {'src': src['id'], 'dst': cv['id'], 'from': [it[0], it[1]], 'to': list(free)}),
                           ('move_many', {'src': src['id'], 'dst': cv['id'], 'cells': [[it[0], it[1]]]}),
                           ('move_shape', {'src': src['id'], 'dst': cv['id'], 'cells': [[it[0], it[1]]],
                                           'anchor': [it[0], it[1]], 'to': list(free)})):
        p = I.plan_inventory(folder, 1, action, params, files=ops.load_slot(folder, 1))
        assert p.blocked and any(m['code'] == 'inv_corvette_only' for m in p.messages), (action, p.messages)
    assert I.accepts({'kind': 'corvette'}, 'FUEL1') == 'inv_corvette_only'
    assert I.accepts({'kind': 'corvette'}, 'B_WNG_A') is None
    assert I.accepts({'kind': 'chest'}, 'FUEL1') is None


def test_xbox_slot_delete_and_restore(folder, tmp_path, monkeypatch):
    """Xbox: eliminar un slot (como libNOM.io: carpetas fuera, entradas marcadas como borradas) y devolverlo."""
    from olympian.core import imported as I, xboxwrite as X
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    wgs = tmp_path / 'wgs'
    acc = _wgs_two_slots(wgs, files)
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(wgs))
    base = tmp_path / 'appdata'
    base.mkdir()
    root = I.native_roots()[0]['root']
    before = I._xbox_files(acc)
    gone = [e.folder for e in X.read_index(acc / 'containers.index').entries if e.name.startswith('Slot2')]
    with pytest.raises(PermissionError):
        I.xbox_slot_op(base, root, 'delete', {'slot': 2}, True)                 # never with the game open
    r = I.xbox_slot_op(base, root, 'delete', {'slot': 2}, False)
    assert sorted(r['deleted']) == ['Slot2Auto', 'Slot2Manual']
    ix = X.read_index(acc / 'containers.index')
    assert {e.name: e.state for e in ix.entries} == {'Slot1Auto': 1, 'Slot1Manual': 1, 'Slot2Auto': 3, 'Slot2Manual': 3}
    assert ix.flag == X.INDEX_MODIFIED and not any((acc / g).exists() for g in gone)
    assert I._xbox_files(acc) == {1: before[1]} and I.xbox_deleted(root) == [2]
    assert [d['slot'] for d in I.native_slots(root)['slots']] == [1]
    with pytest.raises(LookupError):
        I.xbox_slot_op(base, root, 'delete', {'slot': 2}, False)                # nothing left to delete
    with pytest.raises(LookupError):
        I.xbox_slot_op(base, root, 'copy', {'src': 1, 'dst': 2}, False)         # a deleted slot is not written over
    I.xbox_backup(base, root)                                                     # a backup skips deleted entries
    I.xbox_slot_op(base, root, 'restore', {'backup': r['backup'], 'slot': 2}, False)
    assert I._xbox_files(acc) == before and I.xbox_deleted(root) == []
    assert {e.name: e.state for e in X.read_index(acc / 'containers.index').entries}['Slot2Manual'] == X.CREATED


def test_game_running_sees_game_pass(monkeypatch):
    """The Game Pass build runs as NMS.exe too (the Xbox exe studied for Planet Coords is NMS.exe), so the
    tasklist image-name check that needs no administrator rights covers both builds."""
    import subprocess as sp
    import sys as _sys
    from olympian.core import safety as SA
    out = {'text': ''}
    monkeypatch.setattr(_sys, 'platform', 'win32')
    monkeypatch.setattr(sp, 'run', lambda *a, **kw: sp.CompletedProcess(a, 0, out['text'], ''))
    out['text'] = 'NMS.exe                      18244 Console                    1  6,512,340 K\r\n'
    assert SA.game_running() is True
    out['text'] = 'INFO: No tasks are running which match the specified criteria.\r\n'
    assert SA.game_running() is False


def test_export_to_free_steam_slot(folder, tmp_path):
    """Una partida importada a un slot de Steam libre: automático y manual, manifiesto de cada archivo; nunca encima."""
    from olympian.core import imported as I
    base = tmp_path / 'appdata'
    base.mkdir()
    src_dir = tmp_path / 'other'
    shutil.copytree(folder.path, src_dir)
    i = I.do_import(base, str(src_dir), 1, 'Otra', readonly=True)
    d = SaveFolder(I.folder_of(base, i['id']))
    srcs = [d.file(n).load() for n in (1, 2) if d.file(n).exists()]
    taken = ops.plan_to_steam(folder, srcs, 1, 'Otra')
    assert taken.blocked and any(m['code'] == 'to_steam_not_free' for m in taken.messages)
    free = next(n for n in range(1, 16) if not any(folder.file(fi).exists() for fi in files_of_slot(n)))
    plan = ops.plan_to_steam(folder, srcs, free, 'Otra')
    assert not plan.blocked and plan.dest_slot == free
    rep = ops.apply(plan)
    assert all(v['ok'] for v in rep['verified']) and len(rep['written']) == 4
    got = {f.file_index: f for f in ops.load_slot(folder, free)}
    auto, manual = files_of_slot(free)
    by = {f.file_index: f for f in srcs}
    assert got[auto].raw == by.get(1, by.get(2)).raw and got[manual].raw == by.get(2, by.get(1)).raw
    assert got[manual].meta.name == by.get(2, by.get(1)).meta.name
    again = ops.plan_to_steam(folder, srcs, free, 'Otra')                      # now it is taken
    assert again.blocked


def test_squadron_import_pilot(folder):
    """Escuadrón: un piloto de otra partida, copiado tal como el juego lo guardó, en el lugar elegido."""
    import copy
    from olympian.core import freighter
    files = ops.load_slot(folder, 1)
    src = ops.load_slot(folder, 2 if folder.file(3).exists() else 1)[0]
    k = src.keys
    pilots = src.psd().get(k.s('SquadronPilots')) or []
    full = [j for j, p in enumerate(pilots) if (p.get(k.s('NPCResource')) or {}).get(k.s('Filename'))]
    if not full:
        pytest.skip('no pilots in the fixture')
    pilot = copy.deepcopy(pilots[full[0]])
    tk = files[0].keys
    unlocked = files[0].psd().get(tk.s('SquadronUnlockedPilotSlots')) or []
    to = next((j for j in range(len(unlocked)) if unlocked[j]), 0)
    params = {'to': to, 'pilot': pilot, 'pilot_obfuscated': k.obfuscated}
    plan = freighter.plan_fleet(folder, 1, 'sq_import', params, files=files)
    assert not plan.blocked, plan.messages
    for c in plan.changes:
        got = jspan.loads(c.new_raw)[tk.s('BaseContext')][tk.s('PlayerStateData')][tk.s('SquadronPilots')][to]
        assert jspan.dumps_value(got) == jspan.dumps_value(pilot)
    for bad, code in (({**params, 'pilot_obfuscated': not k.obfuscated}, 'sq_import_format'),
                      ({**params, 'pilot': {}}, 'sq_empty'), ({**params, 'to': 99}, 'sq_bad')):
        p = freighter.plan_fleet(folder, 1, 'sq_import', bad, files=files)
        assert p.blocked and any(m['code'] == code for m in p.messages), code


def test_hazard_and_translator_adjacency_follow_the_base_stat():
    """BaseStat from the game's technology table: the hazard templates (T_COLDPROT, T_HOTPROT, T_TOX, T_RAD, T_UNW)
    and PROTECT are Suit_Protection, the translators Suit_AutoTranslator; frames and adjacency go by it."""
    from olympian.core import techstats as T
    if not T.rules():
        pytest.skip('no game data')
    for i in ('UP_COLD1#1', 'UP_HOT2#1', 'UP_TOX3#1', 'UP_RAD1#1', 'UP_UNW3#1', 'UP_HAZX#1', 'PROTECT', 'UT_RAD'):
        assert GD.adj_group(i) == 'Suit_Protection' == T.item_stats(i)[0], i
    assert GD.adj_group('UT_TRANSLATE1') == GD.adj_group('STORY_TRANSLATE') == 'Suit_AutoTranslator'
    assert GD.adj_group('UP_SNSUIT#1') == 'Suit_Armour_Shield' and GD.adj_group('HDRIVEBOOST1') is None
    rad = lambda g, xy: g.piece(xy, 'Suit_Protection_Radiation')
    alone = rad(T.Grid({(0, 0): 'UP_RAD1#11'}), (0, 0))
    # two radiation upgrades: same kind (+6 %); next to PROTECT: child of it (+5 %); an aeration membrane
    # (Suit_Underwater) shares the BaseStat but not the parent stat: no bonus
    assert rad(T.Grid({(0, 0): 'UP_RAD1#11', (1, 0): 'UP_RAD2#7'}), (0, 0)) == pytest.approx(alone * 1.06, rel=1e-6)
    assert rad(T.Grid({(0, 0): 'UP_RAD1#11', (1, 0): 'PROTECT'}), (0, 0)) == pytest.approx(alone * 1.05, rel=1e-6)
    assert rad(T.Grid({(0, 0): 'UP_RAD1#11', (1, 0): 'UP_UNW1#3'}), (0, 0)) == pytest.approx(alone, rel=1e-6)


def test_inventory_view_gives_adjacency_family_of_installed_tech(folder):
    from olympian.core import inventories as I
    d = I.describe(ops.load_slot(folder, 1), 'en')
    by = {c['id']: c for c in d['containers']}
    suit = by['suittech']['items']
    assert all(len(it) == 11 for it in suit)
    assert all(it[10] == bool(GD.chargeable(it[2])) for it in suit)
    assert all(it[9] == (None if it[8] else GD.adj_group(it[2])) for it in suit)
    assert any(it[9] == 'Suit_Protection' for it in suit)
    assert all(it[9] is None for it in by['suit']['items'])            # stored, not installed: no frame


def test_steam_slot_into_a_free_xbox_slot(folder, tmp_path, monkeypatch):
    """Steam -> Xbox: a Steam slot goes into a slot the game never created (new containers, state 5 "created",
    random folders) or into a deleted one; never over a live slot; read back the same as on Steam."""
    from olympian.core import imported as I, xboxwrite as X
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    wgs = tmp_path / 'wgs'
    acc = _wgs_two_slots(wgs, files)
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(wgs))
    base = tmp_path / 'appdata'
    base.mkdir()
    root = I.native_roots()[0]['root']
    steam = {'steam_folder': str(folder.path)}
    with pytest.raises(PermissionError):
        I.xbox_slot_op(base, root, 'from_steam', {**steam, 'src': 1, 'dst': 2}, False)   # slot 2 has a save
    with pytest.raises(PermissionError):
        I.xbox_slot_op(base, root, 'from_steam', {**steam, 'src': 1, 'dst': 3}, True)    # never with the game open
    r = I.xbox_slot_op(base, root, 'from_steam', {**steam, 'src': 1, 'dst': 3}, False)
    assert sorted(r['written']) == ['Slot3Auto', 'Slot3Manual'] and r['backup']
    ix = X.read_index(acc / 'containers.index')
    new = [e for e in ix.entries if e.name.startswith('Slot3')]
    assert {e.state for e in new} == {X.CREATED} and all(e.num == 1 and e.etag == '' and e.size for e in new)
    assert ix.flag == X.INDEX_MODIFIED
    got = I.xbox_slot_files(root, 3)
    assert {f.raw for f in got} == {ops.without_bases(f.raw)[0] for f in files}     # without the bases                         # what Steam has, both halves
    assert {f.meta.name for f in got} == {f.meta.name for f in files}
    # a deleted slot is free too: it comes back in new folders
    I.xbox_slot_op(base, root, 'delete', {'slot': 2}, False)
    I.xbox_slot_op(base, root, 'from_steam', {**steam, 'src': 1, 'dst': 2}, False)
    assert {e.name: e.state for e in X.read_index(acc / 'containers.index').entries}['Slot2Auto'] == X.CREATED
    assert {f.raw for f in I.xbox_slot_files(root, 2)} == {ops.without_bases(f.raw)[0] for f in files}


def test_steam_save_shared_for_xbox_on_another_pc(folder, tmp_path, monkeypatch):
    """Steam -> folder -> (other PC) import -> free Xbox slot: the whole trip, with no Xbox account needed on the
    Steam PC; the folder never goes inside the save folder."""
    from olympian.core import imported as I, xboxwrite as X
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    out = tmp_path / 'out'
    out.mkdir()
    with pytest.raises(PermissionError):
        I.share_for_xbox(str(folder.path), 1, str(folder.path), 'es')
    r = I.share_for_xbox(str(folder.path), 1, str(out), 'es')
    shared = Path(r['folder'])
    assert (shared / 'LEEME.txt').is_file() and sorted(r['files']) == ['mf_save.hg', 'mf_save2.hg', 'save.hg', 'save2.hg']
    assert {f.raw for f in ops.load_slot(SaveFolder(shared), 1)} == {f.raw for f in files}
    # the other PC: import that folder, then write it into a free Xbox slot
    wgs = tmp_path / 'wgs'
    acc = _wgs_two_slots(wgs, files)
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(wgs))
    base = tmp_path / 'appdata'
    base.mkdir()
    rid = I.do_import(base, str(shared), 1, 'amigo', readonly=False)['id']
    root = I.native_roots()[0]['root']
    I.xbox_slot_op(base, root, 'from_steam', {'steam_folder': str(I.folder_of(base, rid)), 'src': 1, 'dst': 4}, False)
    assert {f.raw for f in I.xbox_slot_files(root, 4)} == {ops.without_bases(f.raw)[0] for f in files}
    assert {e.state for e in X.read_index(acc / 'containers.index').entries if e.name.startswith('Slot4')} == {X.CREATED}


def test_save_for_another_account_keeps_only_freighter_and_corvettes(folder):
    """Bases and the owner's settlements go; the freighter base and the corvettes (PlayerShipBase) stay byte for byte."""
    files = ops.load_slot(folder, 1)
    f = files[0]
    k = f.keys
    raw, nb, ns = ops.without_bases(f.raw)
    psd = jspan.loads(raw)[k.s('BaseContext')][k.s('PlayerStateData')]
    types = [str(b[k.s('BaseType')][k.s('PersistentBaseTypes')]) for b in psd[k.s('PersistentPlayerBases')]]
    before = [str(b[k.s('BaseType')][k.s('PersistentBaseTypes')]) for b in f.psd()[k.s('PersistentPlayerBases')]]
    assert set(types) <= set(ops.KEEP_BASES) and nb == len(before) - len(types)
    assert types.count('FreighterBase') == before.count('FreighterBase')
    assert len(psd[k.s('SettlementStatesV2')]) == len(f.psd()[k.s('SettlementStatesV2')]) - ns
    assert ops.without_bases(raw)[1:] == (0, 0)                      # nothing left to remove


def test_install_lists_follow_what_each_grid_can_hold():
    """Ships: only what that kind of ship holds (the same rule as copying modules and Fix technology); exosuit,
    freighter and multi-tool grids: their own category and never core technology."""
    from olympian.core import inventories as I
    ok = lambda kind, t, rid: I.accepts({'kind': kind, 'ship_type': t}, rid) is None
    assert ok('shiptech', 'exotic', 'HYPERDRIVE') and not ok('shiptech', 'exotic', 'HYPERDRIVE_ROBO')
    assert ok('shiptech', 'interceptor', 'HYPERDRIVE_ROBO') and not ok('shiptech', 'interceptor', 'HYPERDRIVE')
    assert ok('shiptech', 'living', 'WARP_ALIEN') and not ok('shiptech', 'living', 'UP_HYP3')
    assert ok('shiptech', 'interceptor', 'UP_HYP3') and not ok('shiptech', 'corvette', 'UP_HYP3')
    for rid in ('LASER', 'SENT_LASER', 'ATLAS_LASER', 'WEAPSENT_DMG1'):
        assert I.accepts({'kind': 'mttech'}, rid) == 'inv_add_core'
    assert ok('mttech', None, 'BOLT') and ok('suittech', None, 'UT_TRANSLATE1') and ok('freightertech', None, 'F_HDRIVEBOOST1')
    assert I.accepts({'kind': 'suittech'}, 'JET1') == 'inv_add_core'
    assert I.accepts({'kind': 'shiptech', 'ship_type': 'exotic'}, 'SHIPSLOT_DMG3') == 'inv_add_broken'   # damaged-slot parts


def test_copy_multitool_technology_keeps_each_core(folder):
    """Multi-tool -> multi-tool: everything but core technology goes; the target keeps its own core."""
    from olympian.core import inventories as I, gamedata as GD
    files = ops.load_slot(folder, 1)
    mts = [c for c in I.describe(files, 'en')['containers'] if c['kind'] == 'mttech' and not c.get('blocked')]
    core = lambda i: bool((GD.item(GD.resolve(i) or '') or {}).get('core'))
    src = next((c for c in mts if any(it[5] == 'Technology' and not core(it[2]) for it in c['items'])), None)
    dst = next((c for c in mts if src and c['id'] != src['id']), None)
    if not (src and dst):
        pytest.skip('needs two multi-tools, one with non-core technology')
    p = I.plan_inventory(folder, 1, 'mt_copy', {'src': src['id'], 'dst': dst['id']}, files=files)
    if p.blocked:
        assert any(m['code'] == 'inv_mtcopy_full' for m in p.messages)
        return
    new = []
    for f, c in zip(files, p.changes):
        v = _copy.copy(f)
        v.raw, v._json, v._keys = c.new_raw, None, (None, None)
        new.append(v)
    after = {c['id']: c for c in I.describe(new, 'en')['containers']}[dst['id']]
    ids = lambda c, pred: sorted(it[2] for it in c['items'] if it[5] == 'Technology' and pred(it[2]))
    assert ids(after, core) == ids(dst, core)                                  # the target's core stays
    assert set(ids(src, lambda i: not core(i))) <= set(ids(after, lambda i: True))   # the rest arrives


def test_settlement_lots_and_names_as_the_game_works_them_out():
    """The game stores neither the building of each lot nor its name: both come from the settlement's seed and
    its cluster layout. Checked against a real settlement: the seed the game saved for the lot it offers, and
    the names seen in game (Ore Extraction Unit, Dance Lounge, Fishing Pond, Water Tower)."""
    from olympian.core import settlements as S
    lay = S.gamedata.settlement()['layouts']['SETTLEMENT#1']
    c = S.cluster(0xB87EB315EAB52CA9, lay)
    assert c[8] == ('Settlement_Tower', 0xDC1DE591325A9A08)                 # NextBuildingUpgradeSeedValue
    names = {n[0]: n[1] for v in S.gamedata.settlement()['names'].values() for n in v}
    got = {i: names.get(S.name_id(*c[i], False)) for i in (29, 14, 10, 8)}
    assert got == {29: 'Ore Extraction Unit', 14: 'Dance Lounge', 10: 'Fishing Pond', 8: 'Water Tower'}


def test_ship_moves_between_own_xbox_slots(folder, tmp_path, monkeypatch):
    """Game Pass: a ship copied or moved into another slot of the same Xbox account goes through that slot's working
    copy and back into the wgs folder (backup first, read back)."""
    from olympian.core import imported as I, ships as SH
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    acc = _wgs_two_slots(tmp_path / 'wgs', files)
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(tmp_path / 'wgs'))
    base = tmp_path / 'appdata'
    base.mkdir()
    root = I.native_roots()[0]['root']
    src, dst = I.native_open(base, root, 1), I.native_open(base, root, 2)
    sf = SaveFolder(I.folder_of(base, src['id']))
    k = files[0].keys
    owned = files[0].psd()[k.s('ShipOwnership')]
    ship = next(i for i, s in enumerate(owned) if i != files[0].psd()[k.s('PrimaryShip')] and s[k.s('Resource')][k.s('Filename')]
                and SH.ship_type(s[k.s('Resource')][k.s('Filename')]) != 'corvette' and not SH._cc_used(files[0].psd(), k, i))
    free_before = sum(not s[k.s('Resource')][k.s('Filename')] for s in owned)
    p = SH.plan_ship_transfer(sf, 1, ship, [2], move=True, dests={2: SaveFolder(I.folder_of(base, dst['id']))}, src_label=1)
    assert not p.blocked, p.messages
    rep = ops.apply(p)
    assert all(v['ok'] for v in rep['verified'])
    for r in (dst['id'], src['id']):
        I.export_xbox(base, r, False)
    got = {}
    s = I.Source(str(tmp_path / 'wgs'))
    try:
        for slot in (1, 2):
            for fi, raw, _m in s.raws(slot):
                if fi % 2 == 0:                                   # the manual save
                    j = jspan.loads(raw)
                    got[slot] = sum(not x[k.s('Resource')][k.s('Filename')]
                                    for x in j[k.s('BaseContext')][k.s('PlayerStateData')][k.s('ShipOwnership')])
    finally:
        s.close()
    assert got == {1: free_before + 1, 2: free_before - 1}, got
    assert acc.is_dir()


def test_xbox_save_shared_for_steam_on_another_pc(folder, tmp_path, monkeypatch):
    """Game Pass -> folder -> (other PC) import -> free Steam slot: no Steam folder needed on the Game Pass PC;
    the folder never goes inside the wgs folder; the other account gets the save without the owner's bases."""
    from olympian.core import imported as I
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    _wgs_two_slots(tmp_path / 'wgs', files)
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(tmp_path / 'wgs'))
    base = tmp_path / 'appdata'
    base.mkdir()
    root = I.native_roots()[0]['root']
    with pytest.raises(PermissionError):
        I.share_for_steam(base, root, 1, root, 'en')
    out = tmp_path / 'out'
    out.mkdir()
    r = I.share_for_steam(base, root, 1, str(out), 'en')
    shared = Path(r['folder'])
    assert (shared / 'README.txt').is_file() and sorted(r['files']) == ['mf_save.hg', 'mf_save2.hg', 'save.hg', 'save2.hg']
    assert {f.raw for f in ops.load_slot(SaveFolder(shared), 1)} == {f.raw for f in files}
    # the other PC: import that folder, then write it into a free Steam slot
    steam = tmp_path / 'st'
    shutil.copytree(folder.path, steam)
    (tmp_path / 'other').mkdir()
    rid = I.do_import(tmp_path / 'other', str(shared), 1, 'amigo', readonly=False)['id']
    d = SaveFolder(I.folder_of(tmp_path / 'other', rid))
    used = set(SaveFolder(steam).slots())
    dst = next(n for n in range(1, 16) if n not in used)
    p = ops.plan_to_steam(SaveFolder(steam), [d.file(n).load() for n in (1, 2)], dst, 'amigo', strip=True)
    assert not p.blocked, p.messages
    ops.apply(p)
    assert {f.raw for f in ops.load_slot(SaveFolder(steam), dst)} == {ops.without_bases(f.raw)[0] for f in files}


def test_folder_picker_reports_a_missing_window(monkeypatch):
    """The "choose folder" window: a cancelled window gives None; a system without one says so (no crash)."""
    import subprocess
    from olympian.core import picker
    monkeypatch.setattr(picker.os, 'name', 'posix')
    monkeypatch.setattr(picker.sys, 'platform', 'linux')
    monkeypatch.setattr(picker.shutil, 'which', lambda n: None)
    with pytest.raises(OSError):
        picker.pick('folder')
    monkeypatch.setattr(picker.shutil, 'which', lambda n: '/usr/bin/zenity' if n == 'zenity' else None)
    seen = []
    def run(cmd, **kw):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0 if 'zip' in ' '.join(cmd) else 1, b'/home/x/amigo.zip\n' if 'zip' in ' '.join(cmd) else b'', b'')
    monkeypatch.setattr(picker.subprocess, 'run', run)
    assert picker.pick('folder') is None
    assert picker.pick('zip') == '/home/x/amigo.zip' and '--directory' not in seen[-1]


def test_autosort_offers_only_technology_worth_supercharging():
    """Cloaking device, gravitino coil, survey device, analysis visor...: a supercharged cell does nothing for
    them, so they are not offered as priorities; scanner, mining beam and weapons are."""
    from olympian.core import autosort as A, techstats as T
    g = T.Grid({(0, 0): 'SCAN1', (1, 0): 'LASER', (2, 0): 'STEALTH', (3, 0): 'GRAVITYGUN', (4, 0): 'UT_SURVEY',
                (5, 0): 'SCANBINOC1', (6, 0): 'BOLT', (7, 0): 'TERRAINEDITOR'})
    assert set(A.worth_supercharging(g)) == {'Weapon_Scan', 'Weapon_Laser', 'Weapon_Projectile'}
    assert set(A.families(g)) >= {'Weapon_Stealth', 'Weapon_Gravity'}          # still placed by the auto-sort


XBOX_OWNER = {'UID': '2535400000000001', 'LID': '2535400000000001', 'USN': 'AmigoXbox', 'PTK': 'XB'}


def test_save_moved_to_another_account_takes_the_new_owner(folder, tmp_path, monkeypatch):
    """Option 2 (user, 6 Dec): what the save keeps (freighter, corvettes) becomes the receiving account's, which also
    goes first in the save's identities; the old owner stays on the discoveries. Read from the receiver's own saves;
    a receiver without saves leaves it as it was (and the preview says so)."""
    from olympian.core import imported as I
    files = ops.load_slot(folder, 1)
    if len(files) != 2:
        pytest.skip('needs both files of slot 1')
    raw, _nb, _ns = ops.without_bases(files[0].raw)
    old = ops.owner_of(raw)
    new, n = ops.to_owner(raw, XBOX_OWNER)
    assert ops.owner_of(new) == XBOX_OWNER and n >= 1
    assert new.count(old['UID'].encode()) < raw.count(old['UID'].encode())       # only the kept bases changed hands
    assert ops.to_owner(new, XBOX_OWNER) == (new, 0) and ops.to_owner(raw, old) == (raw, 0)
    # Steam -> an Xbox account whose own slot belongs to someone else: the new slot is theirs
    other = [ops.to_owner(f.raw, XBOX_OWNER)[0] for f in files]
    acc = _wgs_two_slots(tmp_path / 'wgs', [type('F', (), {'raw': r, 'meta': f.meta, 'file_index': f.file_index})() for r, f in zip(other, files)])
    monkeypatch.setenv('OLYMPIAN_XBOX_ROOTS', str(tmp_path / 'wgs'))
    base = tmp_path / 'appdata'
    base.mkdir()
    root = I.native_roots()[0]['root']
    assert I.xbox_owner(root) == XBOX_OWNER
    r = I.xbox_slot_op(base, root, 'from_steam', {'steam_folder': str(folder.path), 'src': 1, 'dst': 3}, False)
    assert {ops.owner_of(f.raw)['UID'] for f in I.xbox_slot_files(root, 3)} == {XBOX_OWNER['UID']} and r['removed']['owner']
    assert acc.is_dir()
    # into a Steam folder with no save of its own: nothing to take the owner from
    empty = tmp_path / 'st_empty'
    empty.mkdir()
    p = ops.plan_to_steam(SaveFolder(empty), files, 2, 'x', strip=True)
    assert any(m['code'] == 'owner_unknown' for m in p.messages)
