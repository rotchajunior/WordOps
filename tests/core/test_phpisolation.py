"""Unit tests for WordOps per-site PHP-FPM isolation."""
import unittest

from wo.core.phpisolation import (
    PROFILES,
    compute_memory_high,
    dropin_dir_for,
    generate_site_user,
    generate_upstream_name,
    parse_memory_to_mb,
    resolve_profile_config,
    service_name_for,
    socket_path_for,
    upstream_conf_path,
)
from wo.core.wpcli import WOWp


class TestPhpIsolation(unittest.TestCase):

    def test_generate_site_user_format_and_uniqueness(self):
        u1 = generate_site_user('example.com')
        u2 = generate_site_user('example.org')
        u3 = generate_site_user('sub.very-long-domain-name-example.com.br')
        self.assertTrue(u1.startswith('wo_'))
        self.assertLessEqual(len(u1), 18)
        self.assertLessEqual(len(u3), 18)
        self.assertNotEqual(u1, u2)
        self.assertEqual(u1, generate_site_user('EXAMPLE.COM'))

    def test_generate_upstream_name(self):
        up1 = generate_upstream_name('site-a.test')
        up2 = generate_upstream_name('site-b.test')
        self.assertTrue(up1.startswith('php_'))
        self.assertNotEqual(up1, up2)
        self.assertRegex(up1, r'^php_[0-9a-f]{12}$')

    def test_naming_helpers(self):
        self.assertEqual(
            service_name_for('site-a.test', '8.4'),
            'wo-php8.4-fpm@site-a.test.service',
        )
        self.assertEqual(
            socket_path_for('site-a.test'),
            '/run/php-wo/site-a.test/php-fpm.sock',
        )
        self.assertEqual(
            dropin_dir_for('site-a.test', '8.3'),
            '/etc/systemd/system/wo-php8.3-fpm@site-a.test.service.d',
        )
        self.assertEqual(
            upstream_conf_path('site-a.test'),
            '/etc/nginx/upstreams/site-a.test.conf',
        )

    def test_parse_memory_and_high(self):
        self.assertEqual(parse_memory_to_mb('2048M'), 2048)
        self.assertEqual(parse_memory_to_mb('4G'), 4096)
        self.assertEqual(parse_memory_to_mb('1.5G'), 1536)
        self.assertEqual(compute_memory_high('5G'), '4096M')
        with self.assertRaises(ValueError):
            parse_memory_to_mb('128M')
        with self.assertRaises(ValueError):
            parse_memory_to_mb('invalid')

    def test_resolve_profiles(self):
        std = resolve_profile_config('standard')
        self.assertEqual(std['pm'], 'dynamic')
        self.assertEqual(std['max_children'], 20)
        self.assertEqual(std['opcache_mem'], 128)
        self.assertEqual(std['memory_max'], '2048M')
        self.assertTrue(std['is_dynamic'])

        ultra = resolve_profile_config('ultra')
        self.assertEqual(ultra['pm'], 'static')
        self.assertFalse(ultra['is_dynamic'])
        self.assertEqual(ultra['opcache_mem'], 512)
        self.assertEqual(ultra['memory_max'], '10240M')

        custom = resolve_profile_config(
            profile='high', max_children=60, memory_max='6G',
            opcache_mem=384, cpu_weight=450,
        )
        self.assertEqual(custom['max_children'], 60)
        self.assertEqual(custom['memory_max'], '6144M')
        self.assertEqual(custom['memory_high'], '4915M')
        self.assertEqual(custom['opcache_mem'], 384)
        self.assertEqual(custom['cpu_weight'], 450)
        self.assertLessEqual(custom['min_spare_servers'], custom['start_servers'])
        self.assertLessEqual(custom['start_servers'], custom['max_spare_servers'])
        self.assertLessEqual(custom['max_spare_servers'], custom['max_children'])

        with self.assertRaises(ValueError):
            resolve_profile_config('nonexistent')

    def test_wpcli_build_cmd_isolated_no_allow_root(self):
        cmd = WOWp.build_cmd(
            'core download', site_user='wo_sitea_123456',
            webroot='/var/www/site-a.test',
        )
        self.assertIn('runuser -u wo_sitea_123456', cmd)
        self.assertIn('WP_CLI_CACHE_DIR=/var/www/site-a.test/tmp/.wp-cli/cache', cmd)
        self.assertNotIn('--allow-root', cmd)


if __name__ == '__main__':
    unittest.main()
