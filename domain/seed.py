"""Install stable fixtures and replay the actual command handlers."""
import json
from pathlib import Path

from domain import districts, roads, aliases, editions, readbacks, repair_notices
from domain import civic_address
from runtime.errors import BusinessError

DATA = Path(__file__).resolve().parents[1] / "fixtures" / "desk.json"
MODULES = {
    'districts': districts,
    'roads': roads,
    'aliases': aliases,
    'editions': editions,
    'readbacks': readbacks,
}


def samples():
    return json.loads(DATA.read_text(encoding="utf-8"))


def seed(conn):
    source = samples()
    for key, module in MODULES.items():
        record = source[key]
        if module.current(conn, record["ref"]) is None:
            if module is editions:
                civic_address.commit_edition(conn, record, "admin")
            else:
                module.apply(conn, record, "operator")
    return {"examples": len(source), "desk": 'slip-32'}


def demo(conn):
    source = samples()
    target = source['readbacks']["ref"]
    online = civic_address.interpret(conn, {'utterance':'鱼仔巷三十二号','as_of':'2026-12-10'}, 'viewer')
    clean = readbacks.inspect(conn, {"ref": target}, "viewer")
    changed = {**source['aliases'], **{'reviewed': False}, "ref": "correction-example"}
    dirty = aliases.apply(conn, changed, "operator")
    reference = source['districts']["ref"]
    stop = districts.withdraw(conn, {"ref": reference, "expected_revision": 1, "reason": "source change"}, "admin")
    now = readbacks.inspect(conn, {"ref": target}, "viewer")
    return {"online": online, "result": clean, "dirty": dirty, "source_revision": stop, "current_view": now}


def repair_demo(conn):
    """Publish one repair notice, read it publicly, then narrow it with a correction."""
    districts.apply(conn, {'ref': 'd-west', 'ward': '西埠', 'postcode': '310202',
                           'boundaries': '北至埠桥，南至虹路'}, 'admin')
    roads.apply(conn, {'ref': 'road-willow', 'official': '柳堤街', 'first_no': 2, 'last_no': 62,
                       'parity': 'even', 'districts': 'd-west'}, 'operator')
    households = [
        ('road-carp', 2, '修路'), ('road-carp', 4, '修灯'), ('road-carp', 6, '修灯'),
        ('road-willow', 2, '修路'), ('road-willow', 4, '修路'), ('road-willow', 6, '修灯'),
    ]
    slips = []
    for street, house_no, purpose in households:
        reference = f'repair-{street}-{house_no}'
        readbacks.apply(conn, {'ref': reference, 'house_no': house_no,
                               'incoming': f'{house_no}号来电{purpose}', 'purpose': purpose,
                               'editions': 'release-north', 'roads': street}, 'operator')
        slips.append(reference)
    notice = repair_notices.apply(conn, {'ref': 'notice-2026-12-12', 'period': 1,
                                         'issued_on': '2026-12-12', 'slips': slips}, 'operator')
    public = repair_notices.inspect(conn, {'period': 1}, 'viewer')
    roads.withdraw(conn, {'ref': 'road-willow', 'expected_revision': 1,
                          'reason': '勘误：柳堤街门牌号段撤回'}, 'admin')
    narrowed = repair_notices.inspect(conn, {'period': 1}, 'viewer')
    staff = repair_notices.inspect(conn, {'period': 1}, 'operator')
    return {'published': public, 'narrowed': narrowed, 'staff_members': staff['members'],
            'grouping': notice['grouping']}
