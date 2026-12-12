"""Business and revision contract for 报修公示."""
import time

from domain import districts, readbacks, repair_notices, roads
from domain.seed import samples
from runtime.errors import BusinessError
from tests.support import BusinessCase


STREETS = {
    'carp': {'ref': 'road-carp', 'official': '鲤鱼巷', 'first': 2, 'last': 62, 'parity': 'even'},
    'willow': {'ref': 'road-willow', 'official': '柳堤街', 'first': 2, 'last': 62, 'parity': 'even'},
}
REPAIRS = [
    # six repair households, one slip each
    ('carp', 2, '鲤鱼巷2号路面坑洼要修路', '修路'),
    ('carp', 4, '鲤鱼巷4号路灯不亮要修灯', '修灯'),
    ('carp', 6, '鲤鱼巷6号路灯闪烁要修灯', '修灯'),
    ('willow', 2, '柳堤街2号路面塌陷要修路', '修路'),
    ('willow', 4, '柳堤街4号路面开裂要修路', '修路'),
    ('willow', 6, '柳堤街6号路灯坏了要修灯', '修灯'),
]


class NoticeCase(BusinessCase):
    kind = 'readbacks'

    def setUp(self):
        super().setUp()
        source = samples()
        districts.apply(self.conn, {**source['districts'], 'ref': 'd-west', 'ward': '西埠',
                                    'postcode': '310202'}, 'operator')
        roads.apply(self.conn, {'ref': 'road-willow', 'official': '柳堤街', 'first_no': 2, 'last_no': 62,
                                'parity': 'even', 'districts': 'd-west'}, 'operator')
        self.repairs = []
        for street, house_no, incoming, purpose in REPAIRS:
            ref = f'repair-{street}-{house_no}'
            readbacks.apply(self.conn, {'ref': ref, 'house_no': house_no, 'incoming': incoming,
                                        'purpose': purpose, 'editions': 'release-north',
                                        'roads': STREETS[street]['ref']}, 'operator')
            self.repairs.append(ref)

    def publish(self, **extra):
        body = {'ref': 'notice-1', 'period': 1, 'issued_on': '2026-12-12',
                'slips': self.repairs, **extra}
        return repair_notices.apply(self.conn, body, 'operator')


class RepairNoticeTests(NoticeCase):
    def test_public_notice_counts_households_by_street(self):
        self.publish()
        public = repair_notices.inspect(self.conn, {'period': 1}, 'viewer')
        self.assertEqual(public['status'], 'published')
        self.assertEqual(public['households'], 6)
        self.assertEqual(public['grouping'], 'street')
        self.assertEqual(public['groups'], [
            {'group': '北埠鲤鱼巷', 'households': 3},
            {'group': '西埠柳堤街', 'households': 3},
        ])

    def test_public_notice_counts_households_by_work(self):
        self.publish(grouping='work')
        public = repair_notices.inspect(self.conn, {'period': 1}, 'viewer')
        self.assertEqual(public['groups'], [
            {'group': '修灯', 'households': 3},
            {'group': '修路', 'households': 3},
        ])

    def test_one_group_falls_back_to_region_total(self):
        only = [ref for ref, (_, _, _, purpose) in zip(self.repairs, REPAIRS) if purpose == '修路']
        repair_notices.apply(self.conn, {'ref': 'notice-only', 'period': 2, 'issued_on': '2026-12-12',
                                         'grouping': 'work', 'slips': only}, 'operator')
        public = repair_notices.inspect(self.conn, {'period': 2}, 'viewer')
        self.assertEqual((public['status'], public['households'], public['groups']),
                         ('published', 3, []))

    def test_region_below_three_is_withheld(self):
        repair_notices.apply(self.conn, {'ref': 'notice-small', 'period': 3, 'issued_on': '2026-12-12',
                                         'slips': self.repairs[:2]}, 'operator')
        public = repair_notices.inspect(self.conn, {'period': 3}, 'viewer')
        self.assertEqual((public['status'], public['households'], public['groups']),
                         ('withheld', None, []))

    def test_inquiry_slip_cannot_join_a_notice(self):
        with self.assertRaises(BusinessError) as failure:
            repair_notices.apply(self.conn, {'ref': 'notice-bad', 'period': 4, 'issued_on': '2026-12-12',
                                             'slips': ['slip-32']}, 'operator')
        self.assertEqual(failure.exception.code, 'domain_rejection')

    def test_each_period_publishes_one_notice(self):
        self.publish()
        with self.assertRaises(BusinessError) as failure:
            repair_notices.apply(self.conn, {'ref': 'notice-other', 'period': 1, 'issued_on': '2026-12-12',
                                             'slips': self.repairs}, 'operator')
        self.assertEqual(failure.exception.code, 'period_taken')

    def test_public_reads_never_expose_repair_slips(self):
        self.publish()
        for ref in self.repairs:
            public = readbacks.inspect(self.conn, {'ref': ref}, 'viewer')
            self.assertNotIn('house_no', public)
            self.assertNotIn('incoming', public)
            self.assertNotIn('delivery_form', public)
            self.assertNotIn('purpose', public)
        listing = readbacks.available(self.conn, {}, 'viewer')
        self.assertNotIn('repair-carp-2', [entry['ref'] for entry in listing['entries']])
        history = readbacks.history(self.conn, {'ref': 'repair-carp-2'}, 'viewer')
        self.assertNotIn('house_no', history['revisions'][0])
        # The ordinary inquiry slip is still readable.
        self.assertEqual(readbacks.inspect(self.conn, {'ref': 'slip-32'}, 'viewer')['status'], 'current')

    def test_staff_can_read_repair_slips(self):
        row = readbacks.inspect(self.conn, {'ref': 'repair-carp-2'}, 'operator')
        self.assertEqual(row['delivery_form'], '北埠 鲤鱼巷2号')

    def test_reference_withdrawal_narrows_public_notice(self):
        self.publish()
        roads.withdraw(self.conn, {'ref': 'road-willow', 'expected_revision': 1,
                                   'reason': '勘误：柳堤街门牌号段撤回'}, 'admin')
        public = repair_notices.inspect(self.conn, {'period': 1}, 'viewer')
        self.assertEqual((public['status'], public['households'], public['groups']),
                         ('published', 3, []))
        staff = repair_notices.inspect(self.conn, {'period': 1}, 'operator')
        self.assertEqual(len(staff['members']), 6)
        self.assertEqual({member['group'] for member in staff['members']},
                         {'北埠鲤鱼巷', '西埠柳堤街'})
        self.assertEqual({member['slip'] for member in staff['members']}, set(self.repairs))

    def test_public_read_latency(self):
        self.publish()
        for index in range(194):
            readbacks.apply(self.conn, {'ref': f'inquiry-{index:03d}', 'house_no': 4,
                                        'incoming': f'请问鱼仔巷{4}号怎么走', 'purpose': '问路',
                                        'editions': 'release-north', 'roads': 'road-carp'}, 'operator')
        fast = 0
        for _ in range(40):
            started = time.perf_counter()
            public = repair_notices.inspect(self.conn, {'period': 1}, 'viewer')
            elapsed = (time.perf_counter() - started) * 1000
            self.assertEqual(public['households'], 6)
            fast += elapsed <= 15
        self.assertGreaterEqual(fast, 38)

    def test_interrupted_receipt_does_not_replay_correction(self):
        """The correction committed but its receipt was lost; a retry must not repeat it."""
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from domain import districts as district_module
        from domain import roads as road_module
        from domain.seed import seed
        from runtime import dispatch, storage

        with TemporaryDirectory() as directory:
            path = Path(directory) / 'recovery.sqlite3'
            with storage.transaction(path) as conn:
                seed(conn)
                district_module.apply(conn, {'ref': 'd-west', 'ward': '西埠', 'postcode': '310202',
                                             'boundaries': '北至埠桥'}, 'admin')
                road_module.apply(conn, {'ref': 'road-willow', 'official': '柳堤街', 'first_no': 2,
                                         'last_no': 62, 'parity': 'even', 'districts': 'd-west'}, 'operator')
                slips = []
                for index, (street, house_no, incoming, purpose) in enumerate(REPAIRS):
                    ref = f'repair-{index}'
                    readbacks.apply(conn, {'ref': ref, 'house_no': house_no, 'incoming': incoming,
                                           'purpose': purpose, 'editions': 'release-north',
                                           'roads': STREETS[street]['ref']}, 'operator')
                    slips.append(ref)
                repair_notices.apply(conn, {'ref': 'notice-1', 'period': 1, 'issued_on': '2026-12-12',
                                            'slips': slips}, 'operator')
            body = {'ref': 'road-willow', 'expected_revision': 1, 'reason': '勘误：柳堤街门牌号段撤回'}
            self.assertEqual(dispatch.invoke('withdraw-road-range', body, 'admin', path)['status'], 'withdrawn')
            with self.assertRaises(BusinessError) as failure:
                dispatch.invoke('withdraw-road-range', body, 'admin', path)
            self.assertEqual(failure.exception.code, 'stale_revision')
            public = dispatch.invoke('inspect-repair-notice', {'period': 1}, 'viewer', path)
            self.assertEqual((public['households'], public['groups']), (3, []))
            staff = dispatch.invoke('inspect-repair-notice', {'period': 1}, 'operator', path)
            self.assertEqual(len(staff['members']), 6)
            self.assertEqual(staff['members'][0]['slip'], 'repair-0')

    def test_two_slips_for_one_household_count_once(self):
        readbacks.apply(self.conn, {'ref': 'repair-carp-2-again', 'house_no': 2,
                                    'incoming': '鲤鱼巷2号再次来电', 'purpose': '修路',
                                    'editions': 'release-north', 'roads': 'road-carp'}, 'operator')
        repair_notices.apply(self.conn, {'ref': 'notice-dup', 'period': 9, 'issued_on': '2026-12-12',
                                         'slips': self.repairs + ['repair-carp-2-again']}, 'operator')
        public = repair_notices.inspect(self.conn, {'period': 9}, 'viewer')
        self.assertEqual(public['households'], 6)
        self.assertEqual(public['groups'], [
            {'group': '北埠鲤鱼巷', 'households': 3},
            {'group': '西埠柳堤街', 'households': 3},
        ])


class RepairNoticeLineageTests(NoticeCase):
    def test_district_withdrawal_narrows_public_notice(self):
        self.publish()
        districts.withdraw(self.conn, {'ref': 'd-west', 'expected_revision': 1, 'reason': '区划勘误'}, 'admin')
        public = repair_notices.inspect(self.conn, {'period': 1}, 'viewer')
        self.assertEqual((public['households'], public['groups']), (3, []))

    def test_edition_withdrawal_narrows_public_notice(self):
        self.publish()
        from domain import editions
        editions.withdraw(self.conn, {'ref': 'release-north', 'expected_revision': 1, 'reason': '词典勘误'}, 'admin')
        public = repair_notices.inspect(self.conn, {'period': 1}, 'viewer')
        # Every repair slip rides the edition, so nothing remains valid to publish.
        self.assertEqual((public['status'], public['households'], public['groups']), ('withheld', None, []))

    def test_withdrawn_notice_is_unavailable_publicly(self):
        self.publish()
        repair_notices.withdraw(self.conn, {'ref': 'notice-1', 'expected_revision': 1, 'reason': '重发'}, 'admin')
        public = repair_notices.inspect(self.conn, {'ref': 'notice-1'}, 'viewer')
        self.assertEqual(public['status'], 'unavailable')
        self.assertEqual(repair_notices.available(self.conn, {}, 'viewer')['entries'], [])

    def test_grouping_is_fixed_for_a_period(self):
        self.publish()
        with self.assertRaises(BusinessError) as failure:
            repair_notices.apply(self.conn, {'ref': 'notice-1', 'expected_revision': 1,
                                             'period': 1, 'issued_on': '2026-12-12', 'grouping': 'work',
                                             'slips': self.repairs}, 'operator')
        self.assertEqual(failure.exception.code, 'domain_rejection')

    def test_staff_history_keeps_issue_time_groups(self):
        self.publish()
        roads.withdraw(self.conn, {'ref': 'road-willow', 'expected_revision': 1, 'reason': '勘误'}, 'admin')
        history = repair_notices.history(self.conn, {'ref': 'notice-1'}, 'operator')
        groups = {member['slip']: member['group'] for member in history['revisions'][0]['members']}
        self.assertEqual(groups['repair-willow-2'], '西埠柳堤街')
        self.assertEqual(groups['repair-carp-2'], '北埠鲤鱼巷')

    def test_public_listing_matches_the_single_notice(self):
        self.publish()
        entries = repair_notices.available(self.conn, {}, 'viewer')['entries']
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['households'], 6)
        self.assertEqual(len(entries[0]['groups']), 2)
        staff = repair_notices.available(self.conn, {}, 'operator')['entries']
        self.assertEqual(staff[0]['grouping'], 'street')
        self.assertNotIn('groups', staff[0])
