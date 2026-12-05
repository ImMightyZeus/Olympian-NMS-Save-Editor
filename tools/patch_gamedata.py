"""Adds to an existing gamedata.json what newer versions of build_gamedata.py produce, from tables already
converted to MXML (useful when the full build is not needed). Usage:
    python tools/patch_gamedata.py <gamedata.json> <journey.MXML> <leveledstatstable.MXML>
                                   <proceduralproducttable.MXML> <language MXML folder>
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import build_gamedata as B  # noqa: E402


def main(gd_path, journey_xml, leveled_xml, proc_xml, lang_dir):
    gd = json.loads(Path(gd_path).read_text(encoding='utf-8'))
    jr = B.journey(Path(journey_xml), Path(leveled_xml))
    pp = B.procproducts(Path(proc_xml))
    keys = B.journey_keys(jr) | set(B.SQUADRON_TEXTS)
    pref = B.proc_prefixes(pp)
    numbered = re.compile(r'(.+)_(\d+)$')
    for lang, (suffix, column) in B.LANGS.items():
        tx = gd['texts'].setdefault(lang, {})
        for f in sorted(Path(lang_dir).glob(f'*_{suffix}.MXML')):
            for e in B.table_entries(f):
                key = (B.val(e, 'Id') or '')
                m = numbered.fullmatch(key)
                if key in keys or key in pref or (m and m.group(1) in pref):
                    t = B.TAG.sub('', B.val(e, column) or '').strip()
                    if t:
                        tx[key] = t
    gd['journey'] = jr
    gd['procproducts'] = pp
    Path(gd_path).write_text(json.dumps(gd, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print('journey', len(jr['categories']), 'procproducts', len(pp), 'texts', {k: len(v) for k, v in gd['texts'].items()})


if __name__ == '__main__':
    main(*sys.argv[1:])
