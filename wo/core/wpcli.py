"""WordPress utilities for WordOps"""
import os
import shlex

from wo.core.logging import Log
from wo.core.shellexec import WOShellExec
from wo.core.variables import WOVar


class WOWp:
    """WordPress utilities for WordOps"""

    @staticmethod
    def build_cmd(command, site_user=None, webroot=None, php_version=None):
        """Build a WP-CLI command executed as the isolated site user (never root)."""
        env_parts = []
        if webroot:
            tmp_dir = os.path.join(webroot, 'tmp')
            env_parts.append('HOME={0}'.format(shlex.quote(tmp_dir)))
            env_parts.append('WP_CLI_CACHE_DIR={0}'.format(
                shlex.quote(os.path.join(tmp_dir, '.wp-cli', 'cache'))
            ))
        if php_version:
            php_bin = '/usr/bin/php{0}'.format(php_version)
            if os.path.isfile(php_bin):
                env_parts.append('WP_CLI_PHP={0}'.format(shlex.quote(php_bin)))

        env_prefix = (' '.join(env_parts) + ' ') if env_parts else ''
        inner = '{0}{1} {2}'.format(env_prefix, WOVar.wo_wpcli_path, command)
        if site_user:
            return 'runuser -u {0} -- /bin/bash -c {1}'.format(
                shlex.quote(site_user), shlex.quote(inner)
            )
        return '/bin/bash -c {0}'.format(shlex.quote(inner))

    def wpcli(self, command, site_user=None, webroot=None, php_version=None,
              log=True):
        """Run a WP-CLI command via WOShellExec.cmd_exec."""
        cmd = WOWp.build_cmd(
            command, site_user=site_user, webroot=webroot,
            php_version=php_version
        )
        return WOShellExec.cmd_exec(self, cmd, log=log)

    def wpcli_stdout(self, command, site_user=None, webroot=None,
                     php_version=None):
        """Run a WP-CLI command and return stdout."""
        cmd = WOWp.build_cmd(
            command, site_user=site_user, webroot=webroot,
            php_version=php_version
        )
        return WOShellExec.cmd_exec_stdout(self, cmd)
