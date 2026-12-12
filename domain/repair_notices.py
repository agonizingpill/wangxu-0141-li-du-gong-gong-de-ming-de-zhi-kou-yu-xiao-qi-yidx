"""报修公示 · 里读 · 公共地名地址口语消歧。

A repair notice freezes one period's repair households into ordered groups. The
public reads only aggregate household counts; a household's door number and the
caller's own wording never leave the staff view.

Two groupings can describe the same period:

``street``  households per street — 街坊 uses this to arrange a guide
``work``    households per work type — 维修队 uses this to arrange a trade

Only one grouping fits on a period record, so a notice fixes its ``grouping`` at
issue; the window's public notice uses ``street`` by default. Members are frozen
at issue time; the public summary is recomputed against live slips, so a later
source withdrawal narrows what the public sees while staff can still read the
members frozen at issue.
"""
from datetime import date
import re

from domain.contract import require_text, require_int
from domain import editions as editions_module
from domain import roads as roads_module
from runtime.errors import BusinessError

GROUPINGS = ('street', 'work')
DEFAULT_GROUPING = 'street'
WORK = re.compile(r'^修(.+)$')
MIN_GROUP = 3


def requested_grouping(body):
    grouping = require_text(body, 'grouping', default=DEFAULT_GROUPING)
    if grouping not in GROUPINGS:
        raise BusinessError('Grouping must be street or work', code='domain_rejection')
    return grouping


def work_key(purpose):
    match = WORK.fullmatch(purpose)
    if match is None:
        raise BusinessError('Repair purpose needs a recognised work type', code='domain_rejection')
    return match.group(1)


def street_key(conn, roads):
    district = conn.execute(
        'SELECT ward FROM districts_current WHERE ref=?', (roads['districts_ref'],)
    ).fetchone()
    if district is None:
        raise BusinessError('Repair slip street is unavailable', code='stale_reference')
    return f"{district['ward']}{roads['official']}"


def label(grouping, key):
    return f'修{key}' if grouping == 'work' else key


def group_key(conn, grouping, row, roads):
    if grouping == 'street':
        return street_key(conn, roads)
    return work_key(row['purpose'])


def household(row):
    """A household's identity for de-duplication: one house, one count."""
    return (row['roads_ref'], row['house_no'])


def frozen(conn, slip_ref, grouping):
    """Freeze one slip's grouping facts at issue time."""
    row = conn.execute(
        'SELECT * FROM readbacks_current WHERE ref=?', (slip_ref,)
    ).fetchone()
    if row is None:
        raise BusinessError('Notice slip does not exist', code='stale_reference')
    if row['withdrawn'] or row['usage'] == 'public':
        raise BusinessError('Notice needs valid repair slips', code='domain_rejection')
    roads = roads_module.read_live(conn, row['roads_ref'])
    if roads is None or roads['revision'] != row['roads_revision']:
        raise BusinessError('Notice needs slips whose street is live', code='stale_reference')
    return {
        'slip_ref': row['ref'],
        'slip_revision': row['revision'],
        'household': f"{row['roads_ref']}/{row['house_no']}",
        'group_key': group_key(conn, grouping, row, roads),
    }


def live_repair(conn, member):
    """The member still counts publicly only while the slip it named is a live repair.

    Validity is judged against the slip revision frozen at issue, so a later edit
    to the same reference cannot silently change what the notice counted.
    """
    row = conn.execute(
        'SELECT * FROM readbacks_revisions WHERE ref=? AND revision=?',
        (member['slip_ref'], member['slip_revision']),
    ).fetchone()
    if row is None or row['withdrawn'] or row['usage'] == 'public':
        return False
    editions = editions_module.read_live(conn, row['editions_ref'])
    if editions is None or editions['revision'] != row['editions_revision']:
        return False
    roads = roads_module.read_live(conn, row['roads_ref'])
    return roads is not None and roads['revision'] == row['roads_revision']


def summary(conn, grouping, members):
    """Rebuild the public aggregate from the frozen grouping and live slips.

    Every valid repair household counts once. Groups below three are dropped.
    With fewer than two surviving groups only the region total is published;
    a region below three households is not published at all. Repeats of the same
    house (several slips for one household) count once.
    """
    seen = set()
    valid = []
    for member in sorted(members, key=lambda item: item['slip_ref']):
        if member['household'] in seen or not live_repair(conn, member):
            continue
        seen.add(member['household'])
        valid.append(member)
    total = len(valid)
    if total < MIN_GROUP:
        return {'status': 'withheld', 'households': None, 'groups': []}
    buckets = {}
    for member in valid:
        buckets[member['group_key']] = buckets.get(member['group_key'], 0) + 1
    groups = [
        {'group': label(grouping, key), 'households': count}
        for key, count in buckets.items() if count >= MIN_GROUP
    ]
    if len(groups) < 2:
        return {'status': 'published', 'total_only': True, 'households': total, 'groups': []}
    groups.sort(key=lambda item: item['group'])
    return {'status': 'published', 'total_only': False, 'households': total, 'groups': groups}


def current(conn, reference):
    return conn.execute(
        'SELECT * FROM repair_notices_current WHERE ref=?', (reference,)
    ).fetchone()


def for_period(conn, period):
    return conn.execute(
        'SELECT * FROM repair_notices_current WHERE period=? AND withdrawn=0 '
        'ORDER BY revision DESC LIMIT 1',
        (period,),
    ).fetchone()


def members(conn, reference, revision):
    return conn.execute(
        'SELECT * FROM repair_notice_members WHERE ref=? AND revision=? ORDER BY group_key, slip_ref',
        (reference, revision),
    ).fetchall()


def read_live(conn, reference):
    row = current(conn, reference)
    if row is None or row['withdrawn']:
        return None
    return dict(row)


def apply(conn, body, role):
    reference = require_text(body, 'ref', limit=80)
    expect = require_int(body, 'expected_revision', 0, 1000000000, default=0)
    source = require_text(body, 'source', limit=80, default=role)
    period = require_int(body, 'period', 1, 1000000000)
    issued_on = require_text(body, 'issued_on', limit=10)
    grouping = requested_grouping(body)
    try:
        issued_on = date.fromisoformat(issued_on).isoformat()
    except ValueError:
        raise BusinessError('Repair notice needs a calendar day', code='domain_rejection') from None
    slips = body.get('slips')
    if not isinstance(slips, list) or not 1 <= len(slips) <= 200:
        raise BusinessError('slips expects a list of slip references', 400, code='invalid_field')
    references = []
    for item in slips:
        if not isinstance(item, str):
            raise BusinessError('slips expects a list of slip references', 400, code='invalid_field')
        references.append(require_text({'slip': item}, 'slip', limit=80))
    if len(set(references)) != len(references):
        raise BusinessError('A slip may be listed once per notice', code='domain_rejection')

    old = current(conn, reference)
    observed = old['revision'] if old else 0
    if expect != observed:
        raise BusinessError('Revision changed since last inspection', code='stale_revision')
    if old and old['withdrawn']:
        raise BusinessError('Withdrawn references are closed', code='withdrawn')
    if old and (old['period'] != period or old['grouping'] != grouping):
        raise BusinessError('A period keeps the grouping chosen when it was opened', code='domain_rejection')
    clash = conn.execute(
        'SELECT ref FROM repair_notices_current WHERE period=? AND ref<>? AND withdrawn=0',
        (period, reference),
    ).fetchone()
    if clash is not None:
        raise BusinessError('This period already has a notice', code='period_taken')

    records = [frozen(conn, slip_ref, grouping) for slip_ref in references]
    households = len({record['household'] for record in records})
    save(conn, reference, observed + 1, 0, source, observed or None, {
        'period': period,
        'issued_on': issued_on,
        'grouping': grouping,
        'member_count': len(records),
        'household_count': households,
    }, records)
    return inspect(conn, {'ref': reference}, 'operator')


def save(conn, reference, revision, withdrawn, source, prior, record, records):
    conn.execute(
        'INSERT INTO repair_notices_revisions (ref, revision, withdrawn, source, prior, period, issued_on, '
        'grouping, member_count, household_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (reference, revision, withdrawn, source, prior, *(record[k] for k in (
            'period', 'issued_on', 'grouping', 'member_count', 'household_count',
        ))),
    )
    conn.executemany(
        'INSERT INTO repair_notice_members (ref, revision, slip_ref, slip_revision, household, group_key) '
        'VALUES (?, ?, ?, ?, ?, ?)',
        [(reference, revision, item['slip_ref'], item['slip_revision'], item['household'], item['group_key'])
         for item in records],
    )


def resolve(conn, body):
    if 'period' in body:
        period = require_int(body, 'period', 1, 1000000000)
        row = for_period(conn, period)
        if row is None:
            raise BusinessError('Period has no repair notice', 404, code='not_found')
        return row
    reference = require_text(body, 'ref', limit=80)
    row = current(conn, reference)
    if row is None:
        raise BusinessError('Reference does not exist', 404, code='not_found')
    return row


def public_view(row, aggregate):
    return {
        'ref': row['ref'],
        'revision': row['revision'],
        'period': row['period'],
        'issued_on': row['issued_on'],
        'grouping': row['grouping'],
        'status': aggregate['status'],
        'households': aggregate['households'],
        'groups': aggregate['groups'],
    }


def inspect(conn, body, role):
    row = resolve(conn, body)
    active = read_live(conn, row['ref'])
    if role == 'viewer':
        if active is None:
            return {'ref': row['ref'], 'revision': row['revision'], 'period': row['period'],
                    'status': 'unavailable'}
        return public_view(row, summary(conn, row['grouping'], members(conn, row['ref'], row['revision'])))
    frozen_rows = members(conn, row['ref'], row['revision'])
    return {
        **dict(row),
        'status': 'current' if active is not None else 'unavailable',
        'members': [
            {'slip': item['slip_ref'], 'slip_revision': item['slip_revision'],
             'group': label(row['grouping'], item['group_key']), 'live': live_repair(conn, item)}
            for item in frozen_rows
        ],
        'public': summary(conn, row['grouping'], frozen_rows),
    }


def history(conn, body, role):
    reference = require_text(body, 'ref', limit=80)
    prior_to = require_int(body, 'before_revision', 1, 1000000001, default=1000000001)
    maximum = require_int(body, 'limit', 1, 100, default=25)
    rows = conn.execute(
        'SELECT * FROM repair_notices_revisions WHERE ref=? AND revision<? ORDER BY revision DESC LIMIT ?',
        (reference, prior_to, maximum),
    ).fetchall()
    if not rows and current(conn, reference) is None:
        raise BusinessError('Reference does not exist', 404, code='not_found')
    revisions = []
    for row in rows:
        entry = dict(row)
        entry['members'] = [
            {'slip': item['slip_ref'], 'slip_revision': item['slip_revision'],
             'group': label(row['grouping'], item['group_key'])}
            for item in members(conn, row['ref'], row['revision'])
        ]
        revisions.append(entry)
    return {'ref': reference, 'revisions': revisions}


def withdraw(conn, body, role):
    reference = require_text(body, 'ref', limit=80)
    expect = require_int(body, 'expected_revision', 1, 1000000000)
    reason = require_text(body, 'reason', limit=80)
    old = current(conn, reference)
    if old is None:
        raise BusinessError('Reference does not exist', 404, code='not_found')
    if old['revision'] != expect:
        raise BusinessError('Revision changed since last inspection', code='stale_revision')
    if old['withdrawn']:
        return {'ref': reference, 'revision': expect, 'status': 'withdrawn'}
    conn.execute(
        'INSERT INTO repair_notices_revisions (ref, revision, withdrawn, source, prior, period, issued_on, '
        'grouping, member_count, household_count) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)',
        (reference, expect + 1, reason, expect, old['period'], old['issued_on'],
         old['grouping'], old['member_count'], old['household_count']),
    )
    return {'ref': reference, 'revision': expect + 1, 'status': 'withdrawn'}


def available(conn, body, role):
    cursor = require_text(body, 'after', limit=80, default='', allow_empty=True)
    maximum = require_int(body, 'limit', 1, 100, default=25)
    candidates = conn.execute(
        'SELECT ref FROM repair_notices_current WHERE ref>? AND withdrawn=0 ORDER BY ref',
        (cursor,),
    )
    entries = []
    for candidate in candidates:
        row = read_live(conn, candidate['ref'])
        if row is None:
            continue
        if role == 'viewer':
            aggregate = summary(conn, row['grouping'], members(conn, row['ref'], row['revision']))
            entries.append(public_view(row, aggregate))
        else:
            entries.append(dict(row))
        if len(entries) >= maximum:
            break
    return {'entries': entries, 'after': entries[-1]['ref'] if len(entries) == maximum else None}
