"""Phase 6.1 offline controls. No live processes or network access."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from server import observe as obs


def row(i, port, host='*', peer='*:*', state='UNCONN', drops=0):
    return (f'{state} 0 0 {host}:{port} {peer} ino:{i} sk:{i:x} '
            f'skmem:(r0,rb212992,t0,tb212992,f0,w0,o0,bl0,d{drops})')


LISTENER = row(1, 443, '192.0.2.3', '0.0.0.0:*')
RANGE = (32768, 60999)


class Roles(unittest.TestCase):
    def test_shape_and_owner_required_for_forwarding(self):
        data = [LISTENER, row(2, 32768), row(3, 60999, '[::]', '[::]:*'),
                row(4, 40000, '0.0.0.0', '0.0.0.0:*'),
                row(5, 40001, peer='192.0.2.1:53', state='ESTAB'),
                row(6, 40002, '192.0.2.1'), row(7, 32767), row(8, 61000),
                row(9, 40888, peer='[2001:db8::1]:53'), row(10, 45000, state='ESTAB'),
                row(11, 443), row(12, 40003)]
        rows, skipped = obs.udp_rows('\n'.join(data))
        self.assertEqual(skipped, 0)
        owned = {str(i) for i in range(1, 11)}
        mapped, selected = obs.attribute(rows, 443, owned, RANGE)
        self.assertEqual(selected, ('1', '1'))
        self.assertEqual([v[0] for v in mapped.values()], ['listener'] + ['forward']*3 + ['other']*8)
        conservative, _ = obs.attribute(rows, 443, owned, (1, 0))
        self.assertEqual(sum(v[0] == 'forward' for v in conservative.values()), 0)

    def test_ambiguous_missing_connected_listener(self):
        for data in [LISTENER+'\n'+row(2, 443), row(2, 443, state='ESTAB'), row(3, 443)]:
            with self.subTest(data=data), self.assertRaisesRegex(obs.ScopeError, 'ambiguous'):
                obs.attribute(obs.udp_rows(data)[0], 443, {'1', '2'}, RANGE)

    def test_incomplete_and_duplicate_rows_are_unknown(self):
        data = [LISTENER]*3 + ['truncated', row(0, 6000), row(5, 0), row(6, 65536),
                               row(7, 6000).replace('d0)', ')'), row(8, 5000).replace('ino:', '')]
        self.assertEqual(obs.udp_rows('\n'.join(data)), ({}, len(data)))

    def test_discontinuous_counters_not_charged_to_new_role_or_lifetime(self):
        a = ({('1','a'): ('listener',1,1), ('2','b'): ('other',2,3),
              ('3','c'): ('forward',3,900), ('4','d'): ('forward',3,20)}, 1)
        b = ({('1','a'): ('listener',1,8), ('2','b'): ('forward',2,13),
              ('3','c'): ('forward',3,1), ('4','e'): ('forward',3,70)}, 0)
        stats = obs.udp_report(a, b, 'stock_direct_profile', {'ipv4':4,'ipv6':10}, {'ipv4':9,'ipv6':1})
        self.assertTrue(stats['partial'])
        self.assertEqual(stats['rcvbuf_errors'], {'ipv4':5,'ipv6':None})
        self.assertEqual(stats['rcvbuf_comparison'], 'unavailable')
        self.assertEqual([stats[k] for k in ['opened','closed','resets','untracked']], [1,1,2,1])
        self.assertEqual([stats[k]['drops'] for k in ('listener','forward','other')], [7,0,0])
        self.assertEqual(stats['forward']['matched'], 0)

    def test_namespace_gap_cannot_be_assigned_by_subtraction(self):
        sample = ({('1','a'): ('listener',1,3), ('2','b'): ('forward',2,9)}, 0)
        stats = obs.udp_report(sample, sample, 'stock_direct_profile',
                               {'ipv4':0,'ipv6':0}, {'ipv4':4,'ipv6':1})
        self.assertEqual(stats['rcvbuf_comparison'], 'different')
        self.assertEqual([stats[k]['drops'] for k in ('listener','forward','other')], [0,0,0])

    def test_namespace_counters_missing_and_real_zero(self):
        with patch.object(Path, 'read_text', side_effect=[
                'Udp: OutDatagrams RcvbufErrors Other\nUdp: 7 0 456\n',
                'Udp6InErrors 35\nUdp6RcvbufErrors 6\n']):
            self.assertEqual(obs.receive_errors(), {'ipv4':0,'ipv6':6})
        with patch.object(Path, 'read_text', side_effect=['Udp: RcvbufErrors\nUdp: 7 8', OSError()]):
            self.assertEqual(obs.receive_errors(), {'ipv4':None,'ipv6':None})

    def test_namespace_and_process_stat(self):
        with patch.object(Path, 'stat') as stat, patch.object(Path, 'read_bytes',
                return_value=b'123 (x) y) S '+b'0 '*18+b'987 111'):
            stat.return_value.st_ino = 1
            self.assertEqual(obs.process_identity(Path('fake'))[0], b'987')
            stat.side_effect = [type('NS', (), {'st_ino': i}) for i in (1, 2)]
            with self.assertRaisesRegex(obs.ScopeError, 'wrong_network_namespace'):
                obs.process_identity(Path('fake'))

    def test_pins_match_deployment(self):
        pins = re.findall(r'asset=hysteria-linux-\w+; digest=([a-f0-9]{64})', (ROOT/'Dockerfile').read_text())
        self.assertEqual(len(pins), 2)
        self.assertEqual(set(pins), obs.DIRECT_BINARIES)

    @patch.object(obs, 'process_identity', return_value=1)
    def test_unknown_binary_client_or_bad_range_rejected(self, _):
        with patch.object(Path, 'open', return_value=io.BytesIO(b'unknown')):
            with self.assertRaisesRegex(obs.ScopeError, 'unsupported_hysteria_binary'):
                obs.HysteriaObserver(123, 443, True)
        with patch.object(obs, 'DIRECT_BINARIES', {hashlib.sha256(b'valid').hexdigest()}):
            for command, error in [(b'hy\0client\0','not_hysteria_server'),(b'hy\0server\0','invalid_ephemeral_range')]:
                with patch.object(Path, 'read_text', return_value='64000 200'), \
                     patch.object(Path, 'open', side_effect=[io.BytesIO(b'valid'),io.BytesIO(command)]), \
                     self.assertRaisesRegex(obs.ScopeError, error):
                    obs.HysteriaObserver(123, 443, True)

    @patch.object(obs, 'process_identity', return_value=1)
    def test_fd_race_listener_restart_and_pid_reuse(self, identity):
        service = obs.HysteriaObserver(123, 443, False)
        first = {('7','1'), ('8','2')}
        second = {('7','1'), ('9','2')}
        with patch.object(obs, 'socket_fds', side_effect=[first, second]), \
                patch.object(obs, 'read', return_value=LISTENER+'\n'+row(2, 40000)):
            self.assertEqual(service.snapshot(), ({('1','1'): ('listener',212992,0)},1))
        with patch.object(obs, 'socket_fds', return_value=second), \
                patch.object(obs, 'read', return_value=LISTENER.replace('sk:1','sk:a')):
            with self.assertRaisesRegex(obs.ScopeError, 'listener_replaced'):
                service.snapshot()
            identity.side_effect = [1, 2]
            with self.assertRaisesRegex(obs.ScopeError, 'service_changed'):
                service.snapshot()

    def test_cli_no_accidental_disclosure_or_false_zero(self):
        for mode, args in [('port_only', []), ('owned_listener_only', ['--hysteria-pid', '99441'])]:
            out = io.StringIO()
            with patch.object(sys, 'argv', ['observe.py', '--samples', '1', *args]), \
                    patch.object(obs, 'process_identity', return_value=1), \
                    patch.object(obs, 'socket_fds', return_value={('6','1')}), \
                    patch.object(obs, 'read', return_value=LISTENER+'\n'+row(2, 60001)), \
                    patch.object(obs, 'receive_errors', return_value={'ipv4':None,'ipv6':0}), \
                    patch.object(obs.time, 'sleep'), contextlib.redirect_stdout(out):
                self.assertEqual(obs.main(), 0)
            data = json.loads(out.getvalue())['udp']
            self.assertIsNone(data['forward'])
            self.assertEqual(data['attribution'], mode)
            self.assertFalse(data['partial'])
            for text in ('192.0.2.3', '99441', '60001', 'sk:', 'ino:'):
                self.assertNotIn(text, out.getvalue())

    def test_cli_scope_failures_stop_without_raw_errors(self):
        for failure in (PermissionError('secret'), subprocess.TimeoutExpired('secret',4),
                        obs.ScopeError('service_changed')):
            err, out = io.StringIO(), io.StringIO()
            with patch.object(sys, 'argv', ['observe.py', '--hysteria-pid', '12']), \
                    patch.object(obs, 'process_identity', side_effect=failure), \
                    contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
                self.assertEqual(obs.main(), 1)
            self.assertFalse(out.getvalue())
            self.assertIn(json.loads(err.getvalue())['error'], ('service_changed','observation_unavailable'))

    def test_cli_rejects_unscoped_or_invalid_options(self):
        for args in [['--direct-only'], ['--hysteria-pid','0'], ['--samples','0'], ['--port','65536']]:
            with patch.object(sys, 'argv', ['observe.py', *args]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                obs.main()


if __name__ == '__main__':
    unittest.main()
