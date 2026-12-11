"""Unit tests for fork-specific features: random WP username & bash completion."""
import os
import re
import subprocess
import unittest

from wo.cli.plugins.site_functions import (
    FORBIDDEN_WP_USER_TOKENS,
    generate_random_wp_user,
)


REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
COMPLETION_FILE = os.path.join(
    REPO_ROOT, 'config', 'bash_completion.d', 'wo_auto.rc'
)


def run_completion(words, cword=None):
    """Invoke _wo_complete in a clean bash subshell and return sorted replies."""
    if cword is None:
        cword = len(words) - 1
    quoted_words = ' '.join("'" + w.replace("'", "'\\''") + "'" for w in words)
    script = (
        f"source '{COMPLETION_FILE}'\n"
        f"COMP_WORDS=({quoted_words})\n"
        f"COMP_CWORD={cword}\n"
        "_wo_complete\n"
        "printf '%s\\n' \"${COMPREPLY[@]}\"\n"
    )
    res = subprocess.run(
        ['bash', '-c', script],
        capture_output=True,
        text=True,
        check=True,
    )
    return sorted(line for line in res.stdout.splitlines() if line)


class TestRandomWordPressUsername(unittest.TestCase):

    def test_format_and_randomness(self):
        generated = {generate_random_wp_user('mysite.example.com') for _ in range(50)}
        self.assertEqual(len(generated), 50)
        for user in generated:
            self.assertEqual(len(user), 12)
            self.assertRegex(user, r'^[a-z][a-z0-9]{11}$')

    def test_avoids_forbidden_and_domain_tokens(self):
        for _ in range(100):
            user = generate_random_wp_user('loja-super.example.com')
            for bad in FORBIDDEN_WP_USER_TOKENS:
                self.assertNotIn(bad, user)
            for label in ('loja', 'super', 'example', 'com'):
                self.assertNotIn(label, user)


class TestBashCompletion(unittest.TestCase):

    def test_completion_syntax(self):
        subprocess.run(['bash', '-n', COMPLETION_FILE], check=True)

    def test_site_create_lists_fork_isolation_options(self):
        replies = run_completion(['wo', 'site', 'create', 'demo.test', '--'])
        for opt in (
            '--profile',
            '--max-children',
            '--memory-max',
            '--opcache-mem',
            '--cpu-weight',
            '--php83',
            '--php84',
            '--php85',
            '--wpfc',
            '--hsts',
        ):
            self.assertIn(opt, replies)

    def test_site_create_continues_after_php_and_deduplicates(self):
        replies = run_completion(
            ['wo', 'site', 'create', 'demo.test', '--wp', '--php84', '--']
        )
        self.assertIn('--profile', replies)
        self.assertIn('--memory-max', replies)
        self.assertNotIn('--wp', replies)
        self.assertNotIn('--php84', replies)

    def test_site_create_profile_values_space_and_equals(self):
        self.assertEqual(
            run_completion(['wo', 'site', 'create', 'demo.test', '--profile', '']),
            ['high', 'standard', 'ultra'],
        )
        self.assertEqual(
            run_completion(['wo', 'site', 'create', 'demo.test', '--profile', '=', '']),
            ['high', 'standard', 'ultra'],
        )
        self.assertEqual(
            run_completion(['wo', 'site', 'create', 'demo.test', '--profile=h']),
            ['--profile=high'],
        )

    def test_site_update_lists_fork_options_and_le_values(self):
        replies = run_completion(['wo', 'site', 'update', 'demo.test', '--'])
        for opt in ('--profile', '--max-children', '--memory-max', '--opcache-mem', '--cpu-weight', '--php85'):
            self.assertIn(opt, replies)
        le_vals = run_completion(['wo', 'site', 'update', 'demo.test', '-le', '=', ''])
        for v in ('on', 'subdomain', 'wildcard', 'off', 'clean', 'renew'):
            self.assertIn(v, le_vals)

    def test_info_update_stack_clean_completions(self):
        self.assertEqual(
            run_completion(['wo', 'info', '--']),
            ['--mysql', '--nginx', '--php'],
        )
        upd = run_completion(['wo', 'update', '--'])
        for opt in ('--branch', '--force', '--beta', '--mainline'):
            self.assertIn(opt, upd)
        stack_st = run_completion(['wo', 'stack', 'status', '--'])
        self.assertIn('--php85', stack_st)
        self.assertIn('--proftpd', stack_st)
        self.assertNotIn('-proftpd', stack_st)
        clean_opts = run_completion(['wo', 'clean', '--'])
        self.assertEqual(clean_opts, ['--all', '--fastcgi', '--opcache', '--redis'])


if __name__ == '__main__':
    unittest.main()
