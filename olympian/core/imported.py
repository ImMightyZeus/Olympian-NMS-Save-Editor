"""A separate space for other players' saves: import (Steam or Xbox/Game Pass), view or edit, export back.

Each imported save lives in its own folder under %APPDATA%/OlympianNMS/imported/<id>/, always in Steam form as
slot 1 (save.hg = autosave, save2.hg = manual save) plus import.json. It never touches the player's own saves.

Xbox (Game Pass, folder "wgs"): containers.index lists containers (Slot<N>Auto / Slot<N>Manual); each one has a
"data" blob (the same LZ4 .hg format as Steam) and a 360-byte "meta" that is the Steam manifest from offset
0x44 on, unencrypted. Writing back to Xbox (export_xbox) does what the game does on a save (xboxwrite.py,
tested in game on 23/nov): only into the wgs folder the save was imported from, only if that slot has not
changed since the import, with the game closed and a full copy of the folder first.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import struct
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

from . import hgfile, ops
from .meta import MAGIC, Meta
from .savefile import SaveFile, SaveFolder, file_names, files_of_slot

STEAM_HEADER = 0x44
XBOX_META = 360
MAX_IMPORT = 400 * 1024 * 1024
_ID = re.compile(r'^imp_\d{8}_\d{6}(_\d+)?$')
_XSLOT = re.compile(r'^Slot(\d+)(Auto|Manual)$')


def root(base: Path) -> Path:
    p = base / 'imported'
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---- reading the source ------------------------------------------------------------------------

def _rd_index(p: Path) -> list[dict]:
    d = p.read_bytes()
    o = 0

    def i32():
        nonlocal o
        v = struct.unpack_from('<i', d, o)[0]
        o += 4
        return v

    def i64():
        nonlocal o
        v = struct.unpack_from('<q', d, o)[0]
        o += 8
        return v

    def ws():
        nonlocal o
        n = i32()
        s = d[o:o + 2 * n].decode('utf-16le')
        o += 2 * n
        return s
    i32()
    n = i64()
    ws(); i64(); i32(); ws(); i64()
    out = []
    for _ in range(n):
        e = {'name': ws(), 'name2': ws(), 'etag': ws(), 'num': d[o]}
        o += 1
        e['state'] = i32()
        e['dir'] = uuid.UUID(bytes_le=d[o:o + 16]).hex.upper()
        o += 16
        e['time'], _z, e['size'] = i64(), i64(), i64()
        out.append(e)
    return out


def _rd_container(p: Path) -> dict[str, str]:
    d = p.read_bytes()
    _ver, n = struct.unpack_from('<ii', d, 0)
    out = {}
    for i in range(n):
        q = 8 + 160 * i
        out[d[q:q + 128].decode('utf-16le').rstrip('\0')] = uuid.UUID(bytes_le=d[q + 128:q + 144]).hex.upper()
    return out


def _xbox_root(p: Path) -> Path | None:
    for c in [p, *p.glob('*'), *p.glob('*/*'), *p.glob('*/*/*')]:
        if c.is_dir() and (c / 'containers.index').is_file():
            return c
    return None


def _xbox_files(r: Path) -> dict[int, dict[str, tuple[bytes, bytes]]]:
    """{slot: {'Auto'|'Manual': (data, meta)}} of an Xbox wgs container folder."""
    out: dict[int, dict] = {}
    for e in _rd_index(r / 'containers.index'):
        m = _XSLOT.match(e['name'])
        if not m or e['state'] == 3:                   # 3: deleted (its folder is gone; see xboxwrite.DELETED)
            continue
        d = r / e['dir']
        files = _rd_container(d / f"container.{e['num']}")
        if 'data' not in files or 'meta' not in files:
            continue
        data, meta = (d / files['data']).read_bytes(), (d / files['meta']).read_bytes()
        out.setdefault(int(m.group(1)), {})[m.group(2)] = (data, meta)
    return out


def steam_meta_from_xbox(meta: bytes, meta_index: int) -> Meta:
    """Steam manifest (decrypted) for an Xbox save: the fixed Steam header, then the Xbox meta as is."""
    if len(meta) < XBOX_META:
        raise ValueError('xbox_meta')
    head = bytearray(STEAM_HEADER)
    struct.pack_into('<II', head, 0, MAGIC, 0x7D4)
    raw = head + bytearray(meta[:XBOX_META]) + bytearray(4)
    m = Meta(raw, meta_index)
    m.update_sizes(struct.unpack_from('<I', meta, 0x10)[0], 0, 0)
    return m


class Source:
    """What the user pointed at: a Steam save folder (or a .zip of one) or an Xbox wgs folder."""

    def __init__(self, path: str):
        p = Path(str(path).strip().strip('"'))
        if not p.exists():
            raise FileNotFoundError('import_missing')
        self._tmp = None
        if p.is_file() and p.suffix.lower() == '.zip':
            self._tmp = Path(tempfile.mkdtemp(prefix='olympian_imp_'))
            with zipfile.ZipFile(p) as z:
                total = 0
                for i in z.infolist():
                    name = Path(i.filename)
                    if i.is_dir() or name.is_absolute() or '..' in name.parts:
                        continue
                    total += i.file_size
                    if total > MAX_IMPORT:
                        raise ValueError('import_too_big')
                    dst = self._tmp / name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    dst.write_bytes(z.read(i))
            p = self._tmp
        if not p.is_dir():
            raise ValueError('import_kind')
        self.path = p
        self.xbox = _xbox_root(p)
        self.steam = None
        if not self.xbox:
            for c in [p, *p.glob('*'), *p.glob('*/*')]:
                if c.is_dir() and SaveFolder(c).file_indices():
                    self.steam = SaveFolder(c)
                    break
        if not (self.xbox or self.steam):
            raise ValueError('import_kind')
        self._x = _xbox_files(self.xbox) if self.xbox else None

    @property
    def kind(self) -> str:
        return 'xbox' if self.xbox else 'steam'

    def close(self):
        if self._tmp:
            shutil.rmtree(self._tmp, ignore_errors=True)

    def slots(self) -> list[int]:
        return sorted(self._x) if self.xbox else sorted(self.steam.slots())

    def raws(self, slot: int) -> list[tuple[int, bytes, Meta]]:
        """[(workspace file index 1|2, raw json, decrypted manifest)] of one slot."""
        out = []
        if self.xbox:
            for fi, kind in ((1, 'Auto'), (2, 'Manual')):
                if kind in self._x.get(slot, {}):
                    data, meta = self._x[slot][kind]
                    raw = hgfile.decompress(data) if hgfile.is_hg(data) else data
                    out.append((fi, raw, steam_meta_from_xbox(meta, fi + 1)))
        else:
            for n, fi in enumerate(files_of_slot(slot), 1):
                f = self.steam.file(fi)
                if f.exists():
                    f.load()
                    out.append((n, f.raw, f.meta))
        if not out:
            raise LookupError('import_slot')
        return out


# ---- the imported space ------------------------------------------------------------------------

def _write_pair(folder: Path, fi: int, raw: bytes, meta: Meta, name: str | None = None):
    m = Meta(bytearray(meta.raw), fi + 1)
    comp = hgfile.compress(raw)
    m.update_sizes(len(raw), len(comp), int(time.time()))
    if name is not None:
        m.set_name(name)
    hg_name, mf_name = file_names(fi)
    from .savefile import verify_pair
    mf = m.encrypt_for(fi + 1)
    problems = verify_pair(comp, mf, fi + 1, raw)
    if problems:
        raise ValueError('import_verify')
    (folder / hg_name).write_bytes(comp)
    (folder / mf_name).write_bytes(mf)


def scan(path: str) -> dict:
    s = Source(path)
    try:
        out = []
        for slot in s.slots():
            raws = s.raws(slot)
            tmp = Path(tempfile.mkdtemp(prefix='olympian_scan_'))
            try:
                for fi, raw, meta in raws:
                    _write_pair(tmp, fi, raw, meta)
                d = ops.describe_slot(SaveFolder(tmp), 1)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            d['slot'] = slot
            out.append(d)
        return {'kind': s.kind, 'slots': out}
    finally:
        s.close()


def do_import(base: Path, path: str, slot: int, label: str, readonly: bool) -> dict:
    s = Source(path)
    try:
        raws = s.raws(int(slot))
        stamp = time.strftime('%Y%m%d_%H%M%S')
        rid, n = f'imp_{stamp}', 1
        while (root(base) / rid).exists():
            n += 1
            rid = f'imp_{stamp}_{n}'
        d = root(base) / rid
        d.mkdir()
        try:
            for fi, raw, meta in raws:
                _write_pair(d, fi, raw, meta)
        except Exception:
            shutil.rmtree(d, ignore_errors=True)
            raise
        info = {'id': rid, 'label': (label or '').strip()[:60], 'kind': s.kind, 'slot': int(slot),
                'source': str(path), 'imported': int(time.time()), 'readonly': bool(readonly)}
        if s.xbox and not s._tmp:                       # a folder (not a .zip): it can be written back
            info['xbox'] = {'root': str(s.xbox), 'state': _xbox_state(s.xbox, int(slot))}
        (d / 'import.json').write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
        return info
    finally:
        s.close()


def _xbox_state(r: Path, slot: int) -> dict:
    """{container: [num, time, size]} of one slot, to notice if the game saved over it after the import."""
    from . import xboxwrite as X
    names = (f'Slot{slot}Auto', f'Slot{slot}Manual')
    return {e.name: [e.num, e.time, e.size] for e in X.read_index(Path(r) / 'containers.index').entries
            if e.name in names}


def folder_of(base: Path, rid: str) -> Path:
    if not _ID.match(rid or ''):
        raise LookupError('import_unknown')
    d = root(base) / rid
    if not (d / 'import.json').is_file():
        raise LookupError('import_unknown')
    return d


def info(base: Path, rid: str) -> dict:
    return json.loads((folder_of(base, rid) / 'import.json').read_text(encoding='utf-8'))


def listing(base: Path) -> list[dict]:
    """Other players' saves only: the player's own Xbox slots (native) are listed from Start, not here."""
    out = []
    for d in sorted(root(base).glob('imp_*'), reverse=True):
        try:
            i = info(base, d.name)
            if i.get('native'):
                continue
            i['summary'] = ops.describe_slot(SaveFolder(d), 1)
        except Exception as e:  # noqa: BLE001
            i = {'id': d.name, 'error': str(e)}
        out.append(i)
    return out


def set_readonly(base: Path, rid: str, readonly: bool) -> dict:
    p = folder_of(base, rid) / 'import.json'
    i = json.loads(p.read_text(encoding='utf-8'))
    i['readonly'] = bool(readonly)
    p.write_text(json.dumps(i, ensure_ascii=False, indent=1), encoding='utf-8')
    return i


def remove(base: Path, rid: str):
    shutil.rmtree(folder_of(base, rid))


INSTALL = {
    'es': ("Partida devuelta por Olympian NMS Save Editor ({label}).\n\n"
           "Cómo instalarla (PC, Steam):\n"
           "1. Cierra No Man's Sky.\n"
           "2. Abre la carpeta de tus partidas: %APPDATA%\\HelloGames\\NMS\\st_<tu número>\n"
           "3. Haz una copia de esa carpeta por seguridad.\n"
           "4. Copia ahí los 4 archivos de esta carpeta ({files}). Reemplazan el slot {slot}.\n"
           "5. Abre el juego en esta misma computadora. Si usas Steam Cloud, deja que suba la versión nueva.\n\n"
           "La partida sigue siendo tuya: nadie más la hizo propia."),
    'en': ("Save returned by Olympian NMS Save Editor ({label}).\n\n"
           "How to install it (PC, Steam):\n"
           "1. Close No Man's Sky.\n"
           "2. Open your save folder: %APPDATA%\\HelloGames\\NMS\\st_<your number>\n"
           "3. Make a copy of that folder to be safe.\n"
           "4. Copy the 4 files of this folder there ({files}). They replace slot {slot}.\n"
           "5. Start the game on this same computer. If you use Steam Cloud, let it upload the new version.\n\n"
           "The save is still yours: nobody made it their own."),
    'ru': ("Сохранение, возвращённое Olympian NMS Save Editor ({label}).\n\n"
           "Как установить (ПК, Steam):\n"
           "1. Закройте No Man's Sky.\n"
           "2. Откройте папку сохранений: %APPDATA%\\HelloGames\\NMS\\st_<ваш номер>\n"
           "3. Сделайте копию этой папки на всякий случай.\n"
           "4. Скопируйте туда 4 файла из этой папки ({files}). Они заменят слот {slot}.\n"
           "5. Запустите игру на этом же компьютере. Если используете Steam Cloud, дайте ему загрузить новую версию.\n\n"
           "Сохранение по-прежнему ваше: никто не присвоил его."),
}


def export_steam(base: Path, rid: str, dest: str, slot: int, own_folder: str | None, lang: str = 'es') -> dict:
    """Write the imported save as Steam files for `slot` into a new subfolder of `dest` (never the user's own
    save folder), with install instructions for its owner."""
    src = folder_of(base, rid)
    i = info(base, rid)
    if not 1 <= int(slot) <= 15:
        raise ValueError('slot_invalid')
    d = Path(str(dest).strip().strip('"'))
    if not d.is_dir():
        raise FileNotFoundError('export_dest')
    if own_folder:
        own, dd = Path(own_folder).resolve(), d.resolve()
        if dd == own or own in dd.parents:              # PermissionError is an OSError: check outside any try
            raise PermissionError('export_own_folder')
    safe = re.sub(r'[^\w\- ]+', '', i.get('label') or '').strip().replace(' ', '_')[:40] or 'save'
    out = d / f'Olympian_export_{safe}_{time.strftime("%Y%m%d_%H%M%S")}'
    out.mkdir()
    names = []
    for n, fi in enumerate(files_of_slot(int(slot)), 1):
        f = SaveFile(src, n)
        if not f.exists():
            continue
        f.load()
        _write_pair(out, fi, f.raw, f.meta)
        names += list(file_names(fi))
    lang = lang if lang in INSTALL else 'en'
    (out / ('LEEME.txt' if lang == 'es' else 'README.txt')).write_text(
        INSTALL[lang].format(label=i.get('label') or rid, files=', '.join(names), slot=slot), encoding='utf-8')
    return {'folder': str(out), 'files': names}


SHARE = {
    'es': ("Partida de No Man's Sky preparada por Olympian NMS Save Editor para llevarla a Xbox / Game Pass ({label}).\n\n"
           "En la PC donde está el juego de Xbox / Game Pass:\n"
           "1. Cierra No Man's Sky.\n"
           "2. Abre Olympian, ve a Inicio → Partidas de otros jugadores → Importar, y elige esta carpeta.\n"
           "3. En la tarjeta de la partida importada pulsa «A Xbox…» y elige un slot libre.\n"
           "4. Abre el juego, carga la partida y comprueba que sigue ahí después de que la nube sincronice."),
    'en': ("No Man's Sky save prepared by Olympian NMS Save Editor to take it to Xbox / Game Pass ({label}).\n\n"
           "On the PC with the Xbox / Game Pass game:\n"
           "1. Close No Man's Sky.\n"
           "2. Open Olympian, go to Start → Other players' saves → Import, and choose this folder.\n"
           "3. On the card of the imported save press \"To Xbox…\" and choose a free slot.\n"
           "4. Start the game, load the save and check it is still there after the cloud syncs."),
    'ru': ("Сохранение No Man's Sky, подготовленное Olympian NMS Save Editor для переноса в Xbox / Game Pass ({label}).\n\n"
           "На ПК с игрой Xbox / Game Pass:\n"
           "1. Закрой No Man's Sky.\n"
           "2. Открой Olympian: Начало → Сохранения других игроков → Импорт, и выбери эту папку.\n"
           "3. На карточке импортированного сохранения нажми «В Xbox…» и выбери свободный слот.\n"
           "4. Запусти игру, загрузи сохранение и проверь, что оно на месте после синхронизации с облаком."),
}


SHARE_STEAM = {
    'es': ("Partida de No Man's Sky de Xbox / Game Pass preparada por Olympian NMS Save Editor para llevarla a Steam ({label}).\n\n"
           "En la PC con el juego de Steam:\n"
           "1. Cierra No Man's Sky.\n"
           "2. Abre Olympian, ve a Inicio → Partidas de otros jugadores → Importar, y elige esta carpeta.\n"
           "3. En la tarjeta de la partida importada pulsa «A Steam…» y elige un slot libre.\n"
           "4. Abre el juego y carga la partida."),
    'en': ("No Man's Sky save from Xbox / Game Pass prepared by Olympian NMS Save Editor to take it to Steam ({label}).\n\n"
           "On the PC with the Steam game:\n"
           "1. Close No Man's Sky.\n"
           "2. Open Olympian, go to Start → Other players' saves → Import, and choose this folder.\n"
           "3. On the card of the imported save press \"To Steam…\" and choose a free slot.\n"
           "4. Start the game and load the save."),
    'ru': ("Сохранение No Man's Sky из Xbox / Game Pass, подготовленное Olympian NMS Save Editor для переноса в Steam ({label}).\n\n"
           "На ПК с игрой Steam:\n"
           "1. Закрой No Man's Sky.\n"
           "2. Открой Olympian: Начало → Сохранения других игроков → Импорт, и выбери эту папку.\n"
           "3. На карточке импортированного сохранения нажми «В Steam…» и выбери свободный слот.\n"
           "4. Запусти игру и загрузи сохранение."),
}


def share_for_steam(base: Path, rootdir: str, slot: int, dest: str, lang: str = 'es') -> dict:
    """One of the player's own Xbox slots (its working copy, refreshed from the wgs folder) written as Steam
    slot 1 into a new subfolder of `dest`, with the steps to take it into Steam on another PC."""
    i = native_open(base, rootdir, int(slot))
    return _share(folder_of(base, i['id']), 1, dest, Path(rootdir), lang, SHARE_STEAM, 'Olympian_to_Steam_')


def share_for_xbox(own_folder: str, slot: int, dest: str, lang: str = 'es') -> dict:
    """One of the player's own Steam slots, as saved on disk, written as slot 1 into a new subfolder of `dest`
    (never the save folder itself), with the steps to take it into Xbox / Game Pass on another PC."""
    return _share(Path(own_folder), slot, dest, Path(own_folder), lang, SHARE, 'Olympian_to_Xbox_')


def _share(src_folder: Path, slot: int, dest: str, keep_out: Path, lang: str, texts: dict, prefix: str) -> dict:
    if not 1 <= int(slot) <= 15:
        raise ValueError('slot_invalid')
    d = Path(str(dest).strip().strip('"'))
    if not d.is_dir():
        raise FileNotFoundError('export_dest')
    own = keep_out.resolve()                             # never inside a folder the game reads
    if d.resolve() == own or own in d.resolve().parents:
        raise PermissionError('export_own_folder')
    files = []
    for n, fi in enumerate(files_of_slot(int(slot)), 1):
        f = SaveFile(src_folder, fi)
        if f.exists():
            f.load()
            files.append((n, f))
    if not files:
        raise LookupError('source_missing')
    label = files[-1][1].meta.name or f'Slot {slot}'
    safe = re.sub(r'[^\w\- ]+', '', label).strip().replace(' ', '_')[:40] or 'save'
    out = d / f'{prefix}{safe}_{time.strftime("%Y%m%d_%H%M%S")}'
    out.mkdir()
    names = []
    for n, f in files:
        _write_pair(out, n, f.raw, f.meta)
        names += list(file_names(n))
    lang = lang if lang in texts else 'en'
    (out / ('LEEME.txt' if lang == 'es' else 'README.txt')).write_text(texts[lang].format(label=label), encoding='utf-8')
    return {'folder': str(out), 'files': names}


# ---- writing back to Xbox / Game Pass ---------------------------------------------------------------

def _xbox_checks(base: Path, rid: str) -> tuple[dict, Path, list[str]]:
    i = info(base, rid)
    problems = []
    x = i.get('xbox') or {}
    r = Path(x.get('root') or '')
    if i.get('kind') != 'xbox':
        problems.append('xbox_not_xbox')
    elif not x:
        problems.append('xbox_reimport')                 # imported from a .zip or before this feature
    elif not (r / 'containers.index').is_file():
        problems.append('xbox_missing')
    elif _xbox_state(r, int(i['slot'])) != x.get('state'):
        problems.append('xbox_changed')                  # the game saved over that slot after the import
    return i, r, problems


def _xbox_pairs(src: Path, slot: int, src_slot: int = 1):
    """[(container name for Xbox slot `slot`, raw json, 360-byte Xbox meta)] from Steam-format slot `src_slot` of a
    folder (the workspace keeps it as slot 1: auto, manual)."""
    out = []
    for n, kind in ((2 * src_slot - 1, 'Auto'), (2 * src_slot, 'Manual')):
        f = SaveFile(src, n)
        if not f.exists():
            continue
        f.load()
        out.append((f'Slot{slot}{kind}', f.raw, bytes(f.meta.raw[STEAM_HEADER:STEAM_HEADER + XBOX_META])))
    return out


def xbox_preview(base: Path, rid: str, game_running) -> dict:
    i, r, problems = _xbox_checks(base, rid)
    if game_running is True:
        problems.append('game_running')
    writes = []
    if not problems:
        from . import xboxwrite as X
        names = {e.name for e in X.read_index(r / 'containers.index').entries}
        for name, raw, _m in _xbox_pairs(folder_of(base, rid), int(i['slot'])):
            if name not in names:
                problems.append('xbox_no_container')
            writes.append({'container': name, 'bytes': len(raw)})
    return {'root': str(r), 'slot': i.get('slot'), 'writes': writes, 'problems': problems,
            'game_unknown': game_running is None}


def export_xbox(base: Path, rid: str, game_running) -> dict:
    """Write the workspace back into the wgs folder it came from, as the game saves a container."""
    from . import xboxwrite as X
    pre = xbox_preview(base, rid, game_running)
    if pre['problems']:
        raise PermissionError(pre['problems'][0])
    i = info(base, rid)
    r, slot = Path(pre['root']), int(i['slot'])
    src = folder_of(base, rid)
    pairs = _xbox_pairs(src, slot)
    backup = src / '_xbox_backups' / time.strftime('%Y%m%d_%H%M%S')
    shutil.copytree(r, backup)                           # the whole wgs folder, before touching it
    written = []
    for name, raw, meta in pairs:
        data, m2 = X.pack_save(raw, meta)
        X.replace_container(r, name, data, m2)
        written.append(name)
    got = _xbox_files(r).get(slot, {})                   # read back what the game will read
    for name, raw, _meta in pairs:
        kind = 'Auto' if name.endswith('Auto') else 'Manual'
        data, meta = got.get(kind, (b'', b''))
        back = hgfile.decompress(data) if hgfile.is_hg(data) else data
        if back != raw or struct.unpack_from('<I', meta, 0x10)[0] != len(raw):
            raise ValueError('xbox_verify')
    i['xbox']['state'] = _xbox_state(r, slot)
    (src / 'import.json').write_text(json.dumps(i, ensure_ascii=False, indent=1), encoding='utf-8')
    return {'root': str(r), 'written': written, 'backup': str(backup)}


# ---- Xbox / Game Pass, native (v0.11.0) ----------------------------------------------------------------------
# The player's own Game Pass saves are opened directly from Start. Under the hood each slot is kept as a working
# copy in Steam format (the same as an imported save), and every Save writes it straight back into the wgs folder
# with export_xbox (backup of the whole folder first, refused if the game saved that slot meanwhile, read back).

PACKAGE_GLOB = 'HelloGames.NoMansSky_*'


def native_roots() -> list[dict]:
    """The wgs folders of No Man's Sky on this PC: one per Xbox account that has played it."""
    env = os.environ.get('OLYMPIAN_XBOX_ROOTS')                   # tests (and manual checks) point here
    bases = [Path(p) for p in env.split(os.pathsep)] if env else []
    if not env and os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        for pkg in (Path(os.environ['LOCALAPPDATA']) / 'Packages').glob(PACKAGE_GLOB):
            bases.append(pkg / 'SystemAppData' / 'wgs')
    out = []
    for b in bases:
        for d in sorted(b.glob('*')) if b.is_dir() else []:
            if (d / 'containers.index').is_file():
                out.append({'root': str(d), 'account': d.name.split('_')[0]})
    return out


def native_slots(rootdir: str) -> dict:
    if not any(r['root'] == str(rootdir) for r in native_roots()):
        raise LookupError('xbox_root_unknown')
    return scan(str(rootdir))


def _native_find(base: Path, rootdir: str, slot: int) -> str | None:
    for d in sorted(root(base).glob('imp_*')):
        try:
            i = json.loads((d / 'import.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if i.get('native') and (i.get('xbox') or {}).get('root') == str(rootdir) and i.get('slot') == int(slot):
            return d.name
    return None


def native_open(base: Path, rootdir: str, slot: int) -> dict:
    """The working copy of one Xbox slot, refreshed from the wgs folder when the game saved since."""
    if not any(r['root'] == str(rootdir) for r in native_roots()):
        raise LookupError('xbox_root_unknown')
    rid = _native_find(base, rootdir, slot)
    if rid:
        i = info(base, rid)
        if _xbox_state(Path(rootdir), int(slot)) == i['xbox'].get('state'):
            return i                                         # the copy is what the game has
        d = folder_of(base, rid)
        keep = d / '_before_refresh' / time.strftime('%Y%m%d_%H%M%S')    # never lose the previous copy
        keep.mkdir(parents=True)
        for p in d.glob('*.hg'):
            shutil.copy2(p, keep / p.name)
        s = Source(rootdir)
        try:
            for fi, raw, meta in s.raws(int(slot)):
                _write_pair(d, fi, raw, meta)
        finally:
            s.close()
        i['xbox']['state'] = _xbox_state(Path(rootdir), int(slot))
        i['refreshed'] = int(time.time())
        (d / 'import.json').write_text(json.dumps(i, ensure_ascii=False, indent=1), encoding='utf-8')
        return i
    i = do_import(base, str(rootdir), int(slot), f'Xbox · Slot {int(slot)}', readonly=False)
    i['native'] = True
    i['account'] = Path(rootdir).name.split('_')[0]
    (folder_of(base, i['id']) / 'import.json').write_text(json.dumps(i, ensure_ascii=False, indent=1), encoding='utf-8')
    return i


# ---- Xbox / Game Pass slots from Start (v0.11.0): backup, restore a slot, copy a slot ---------------------------
# Every write is preceded by a clean copy of the whole wgs folder of that account, refused while the game is
# open, and read back afterwards. Only containers the game already created are written (a slot the game never
# used has no container yet; the game creates it, Olympian does not), plus deleted ones restored from a backup.

def _xbox_backup_dir(base: Path, rootdir: str) -> Path:
    acct = Path(rootdir).name.split('_')[0] or 'account'
    p = root(base) / '_xbox_backups' / re.sub(r'[^A-Za-z0-9]', '', acct)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _known_root(rootdir: str) -> Path:
    if not any(r['root'] == str(rootdir) for r in native_roots()):
        raise LookupError('xbox_root_unknown')
    return Path(rootdir)


def xbox_backup(base: Path, rootdir: str, note: str = '') -> dict:
    from . import xboxwrite as X
    r = _known_root(rootdir)
    dst = _xbox_backup_dir(base, rootdir) / time.strftime('%Y%m%d_%H%M%S')
    n = 1
    while dst.exists():
        dst = dst.with_name(dst.name.split('~')[0] + f'~{n}')
        n += 1
    X.clean_copy(r, dst)
    (dst / 'olympian.json').write_text(json.dumps({'note': note, 'time': time.time(),
                                                    'slots': sorted(_xbox_files(dst))}), encoding='utf-8')
    return {'id': dst.name, 'path': str(dst)}


def xbox_backups(base: Path, rootdir: str) -> list[dict]:
    _known_root(rootdir)
    out = []
    for d in sorted(_xbox_backup_dir(base, rootdir).iterdir(), reverse=True):
        if not (d / 'containers.index').is_file():
            continue
        try:
            meta = json.loads((d / 'olympian.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            meta = {}
        try:
            slots = sorted(_xbox_files(d))
        except Exception:                      # an unreadable backup is listed, not used
            slots = []
        out.append({'id': d.name, 'time': meta.get('time') or d.stat().st_mtime, 'note': meta.get('note') or '',
                    'slots': slots})
    return out


def _write_slot(r: Path, slot: int, pairs: dict) -> list[str]:
    """pairs: {'Auto'|'Manual': (data, meta)} written into Slot<slot><kind>; verified by reading back."""
    from . import xboxwrite as X
    names = {e.name for e in X.read_index(r / 'containers.index').entries if e.state != X.DELETED}
    todo = {kind: v for kind, v in pairs.items() if f'Slot{slot}{kind}' in names}
    if not todo:
        raise LookupError('xbox_no_container')
    for kind, (data, meta) in todo.items():
        X.replace_container(r, f'Slot{slot}{kind}', data, meta)
    got = _xbox_files(r).get(slot, {})
    for kind, (data, meta) in todo.items():
        if got.get(kind) != (data, meta):
            raise ValueError('xbox_verify')
    return [f'Slot{slot}{kind}' for kind in todo]


def xbox_slot_files(rootdir: str, slot: int) -> list[SaveFile]:
    """One of the player's own Xbox slots, read straight from the wgs folder (manual save first). Read only."""
    s = Source(str(_known_root(rootdir)))
    try:
        files = [SaveFile(s.xbox, fi, raw=raw, meta=meta) for fi, raw, meta in s.raws(int(slot))]
    finally:
        s.close()
    return sorted(files, key=lambda f: f.file_index % 2)


def xbox_deleted(rootdir: str) -> list[int]:
    """Slots whose containers were all deleted (by Olympian or the game): they can still be restored from a backup."""
    from . import xboxwrite as X
    st: dict[int, set] = {}
    for e in X.read_index(Path(rootdir) / 'containers.index').entries:
        m = _XSLOT.match(e.name)
        if m:
            st.setdefault(int(m.group(1)), set()).add(e.state == X.DELETED)
    return sorted(n for n, v in st.items() if v == {True})


def xbox_owner(rootdir: str, skip: int = 0) -> dict | None:
    """The owner of an Xbox account, read from one of its own slots (None when it has none or none can be read)."""
    try:
        src = Source(str(_known_root(rootdir)))
    except Exception:
        return None
    try:
        for slot in sorted(_xbox_files(_known_root(rootdir))):
            if slot == skip:
                continue
            for _fi, raw, _m in src.raws(slot):
                o = ops.owner_of(raw)
                if o:
                    return o
    except Exception:                                   # unreadable slot: no owner known, the caller says so
        return None
    finally:
        src.close()
    return None


def xbox_slot_op(base: Path, rootdir: str, op: str, params: dict, game_running) -> dict:
    """op 'restore' {backup, slot}: that slot as it was in a backup; op 'copy' {src, dst}: one slot over another;
    op 'delete' {slot}: both containers of a slot go (a backup of the whole folder first)."""
    from . import xboxwrite as X
    r = _known_root(rootdir)
    if game_running is True:
        raise PermissionError('game_running')
    if op == 'delete':
        slot = int(params.get('slot'))
        if not _xbox_files(r).get(slot):
            raise LookupError('xbox_slot_empty')
        live = [e.name for e in X.read_index(r / 'containers.index').entries
                if e.state != X.DELETED and e.name in (f'Slot{slot}Auto', f'Slot{slot}Manual')]
        before = xbox_backup(base, rootdir, note=f'delete {slot}')
        for name in live:
            X.delete_container(r, name)
        if _xbox_files(r).get(slot):
            raise ValueError('xbox_verify')
        return {'written': live, 'deleted': live, 'backup': before['id']}
    if op == 'restore':
        src_dir = _xbox_backup_dir(base, rootdir) / str(params.get('backup') or '')
        if not re.fullmatch(r'\d{8}_\d{6}(~\d+)?', src_dir.name) or not (src_dir / 'containers.index').is_file():
            raise LookupError('xbox_backup_missing')
        slot = int(params.get('slot'))
        pairs = _xbox_files(src_dir).get(slot)
        dst_slot = slot
    elif op == 'copy':
        slot, dst_slot = int(params.get('src')), int(params.get('dst'))
        if slot == dst_slot:
            raise ValueError('xbox_same_slot')
        pairs = _xbox_files(r).get(slot)
    elif op == 'from_steam':                             # one of the player's own Steam slots into a FREE Xbox slot
        slot, dst_slot = int(params.get('src')), int(params.get('dst'))
        if not 1 <= dst_slot <= 15:
            raise ValueError('slot_invalid')
        if _xbox_files(r).get(dst_slot):
            raise PermissionError('xbox_slot_not_free')
        steam = Path(str(params.get('steam_folder') or ''))
        pairs, removed = {}, {}
        removed['owner'] = new = xbox_owner(rootdir, skip=dst_slot)    # the Xbox account's own name and IDs
        for name, raw, meta in _xbox_pairs(steam, dst_slot, slot):
            raw, removed['bases'], removed['settlements'] = ops.without_bases(raw)
            raw, _n = ops.to_owner(raw, new) if new else (raw, 0)
            pairs[name[len(f'Slot{dst_slot}'):]] = X.pack_save(raw, meta)
    else:
        raise LookupError(op)
    if not pairs:
        raise LookupError('xbox_slot_empty')
    before = xbox_backup(base, rootdir, note=f'{op} {slot}->{dst_slot}')
    if op == 'from_steam':                               # live containers of an empty slot are reused, deleted ones
        live = {e.name: e.state for e in X.read_index(r / 'containers.index').entries}   # revived, missing ones created
        for kind in pairs:
            name = f'Slot{dst_slot}{kind}'
            if name not in live:
                X.create_container(r, name)
            elif live[name] == X.DELETED:
                X.revive_container(r, name)
    if op == 'restore':                                  # a deleted slot comes back in new folders
        for e in X.read_index(r / 'containers.index').entries:
            if e.state == X.DELETED and e.name in {f'Slot{dst_slot}{kind}' for kind in pairs}:
                X.revive_container(r, e.name)
    written = _write_slot(r, dst_slot, pairs)
    return {'written': written, 'backup': before['id'], **({'removed': removed} if op == 'from_steam' else {})}
