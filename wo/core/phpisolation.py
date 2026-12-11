"""WordOps Per-Site PHP-FPM Isolation Core Module."""
import grp
import hashlib
import os
import pwd
import re
import shlex
import shutil
import subprocess

from wo.core.logging import Log
from wo.core.services import WOService
from wo.core.template import WOTemplate
from wo.core.variables import WOVar


PROFILES = {
    'standard': {
        'pm': 'dynamic',
        'max_children': 20,
        'start_servers': 4,
        'min_spare_servers': 2,
        'max_spare_servers': 8,
        'opcache_mem': 128,
        'opcache_interned': 16,
        'opcache_max_files': 15000,
        'memory_high': '1536M',
        'memory_max': '2048M',
        'cpu_weight': 100,
        'tasks_max': 128,
        'keepalive': 8,
    },
    'high': {
        'pm': 'dynamic',
        'max_children': 50,
        'start_servers': 10,
        'min_spare_servers': 6,
        'max_spare_servers': 20,
        'opcache_mem': 256,
        'opcache_interned': 32,
        'opcache_max_files': 25000,
        'memory_high': '4096M',
        'memory_max': '5120M',
        'cpu_weight': 300,
        'tasks_max': 256,
        'keepalive': 16,
    },
    'ultra': {
        'pm': 'static',
        'max_children': 80,
        'start_servers': None,
        'min_spare_servers': None,
        'max_spare_servers': None,
        'opcache_mem': 512,
        'opcache_interned': 64,
        'opcache_max_files': 40000,
        'memory_high': '8192M',
        'memory_max': '10240M',
        'cpu_weight': 500,
        'tasks_max': 512,
        'keepalive': 32,
    },
}

ADMIN_SERVICE_NAME = 'wo-php-admin.service'
ADMIN_WEBROOT = '/var/www/22222'
ADMIN_UPSTREAM = 'php_woadmin'
APT_RELOAD_HELPER = '/usr/local/sbin/wo-php-reload-all'
APT_RELOAD_HOOK = '/etc/apt/apt.conf.d/99wo-php-reload'
SSH_DENYGROUPS_CONF = '/etc/ssh/sshd_config.d/99-wo-isolation.conf'
TMPFILES_CONF = '/etc/tmpfiles.d/wo-php.conf'


def generate_site_user(domain):
    """Generate a deterministic, POSIX-safe Linux username <= 18 chars."""
    normalized = domain.strip().lower()
    slug = re.sub(r'[^a-z0-9]', '', normalized)[:8]
    if not slug:
        slug = 'site'
    digest = hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:6]
    return 'wo_{0}_{1}'.format(slug, digest)


def generate_upstream_name(domain):
    """Generate a valid Nginx upstream identifier for a site domain."""
    normalized = domain.strip().lower()
    digest = hashlib.sha256(normalized.encode('utf-8')).hexdigest()[:12]
    return 'php_{0}'.format(digest)


def service_name_for(domain, php_version):
    """Return the systemd template instance unit name for a site."""
    return 'wo-php{0}-fpm@{1}.service'.format(php_version, domain)


def socket_path_for(domain):
    """Return the isolated Unix socket path for a site."""
    return '{0}/{1}/php-fpm.sock'.format(WOVar.wo_php_run_dir, domain)


def dropin_dir_for(domain, php_version):
    """Return the systemd drop-in override directory for a site instance."""
    return '/etc/systemd/system/wo-php{0}-fpm@{1}.service.d'.format(
        php_version, domain
    )


def upstream_conf_path(domain):
    """Return the per-site Nginx upstream config file path."""
    return '{0}/{1}.conf'.format(WOVar.wo_nginx_upstreams_dir, domain)


def parse_memory_to_mb(value):
    """Parse a memory string like '2048M', '4G', or '1536' into integer MB."""
    if value is None:
        return None
    raw = str(value).strip().upper()
    m = re.match(r'^(\d+(?:\.\d+)?)\s*([MG]?)$', raw)
    if not m:
        raise ValueError(
            "Invalid memory size '{0}'. Use formats like 2048M or 4G.".format(value)
        )
    amount = float(m.group(1))
    unit = m.group(2)
    if unit == 'G':
        mb = int(round(amount * 1024))
    else:
        mb = int(round(amount))
    if mb < 256:
        raise ValueError("Memory limit must be at least 256M.")
    return mb


def compute_memory_high(memory_max):
    """Compute MemoryHigh as ~80% of MemoryMax in MB."""
    max_mb = parse_memory_to_mb(memory_max)
    high_mb = max(256, int(round(max_mb * 0.8)))
    return '{0}M'.format(high_mb)


def resolve_profile_config(profile='standard', max_children=None,
                           memory_max=None, opcache_mem=None,
                           cpu_weight=None):
    """Resolve a resource profile with optional CLI overrides."""
    profile_key = (profile or 'standard').strip().lower()
    if profile_key not in PROFILES:
        raise ValueError(
            "Invalid isolation profile '{0}'. Valid choices: {1}".format(
                profile_key, ', '.join(sorted(PROFILES.keys()))
            )
        )
    cfg = dict(PROFILES[profile_key])
    cfg['profile'] = profile_key

    if max_children is not None:
        mc = int(max_children)
        if mc < 2 or mc > 1000:
            raise ValueError("max_children must be between 2 and 1000.")
        cfg['max_children'] = mc
        if cfg['pm'] == 'dynamic':
            min_spare = max(1, min(mc - 1, max(2, mc // 10)))
            max_spare = max(min_spare + 1, min(mc, max(4, (mc * 4) // 10)))
            start = max(min_spare, min(max_spare, (min_spare + max_spare) // 2))
            cfg['min_spare_servers'] = min_spare
            cfg['max_spare_servers'] = max_spare
            cfg['start_servers'] = start

    if memory_max is not None:
        max_mb = parse_memory_to_mb(memory_max)
        cfg['memory_max'] = '{0}M'.format(max_mb)
        cfg['memory_high'] = compute_memory_high(cfg['memory_max'])

    if opcache_mem is not None:
        om = int(opcache_mem)
        if om < 32 or om > 4096:
            raise ValueError("opcache_mem must be between 32 and 4096 MB.")
        cfg['opcache_mem'] = om

    if cpu_weight is not None:
        cw = int(cpu_weight)
        if cw < 1 or cw > 10000:
            raise ValueError("cpu_weight must be between 1 and 10000.")
        cfg['cpu_weight'] = cw

    cfg['is_dynamic'] = (cfg['pm'] == 'dynamic')
    return cfg


def _chown_path(path, user, group):
    uid = pwd.getpwnam(user).pw_uid
    gid = grp.getgrnam(group).gr_gid
    if not os.path.islink(path):
        os.chown(path, uid, gid)


def _mkdir_mode(path, user, group, mode):
    os.makedirs(path, exist_ok=True)
    _chown_path(path, user, group)
    os.chmod(path, mode)


class WOPhpIsolation:
    """Manages per-site isolated PHP-FPM instances, users, and permissions."""

    @staticmethod
    def ensure_runtime_base(self):
        """Ensure /run/php-wo and systemd tmpfiles.d rule exist."""
        os.makedirs('/etc/tmpfiles.d', exist_ok=True)
        with open(TMPFILES_CONF, 'w', encoding='utf-8') as f:
            f.write('d {0} 0751 root {1} -\n'.format(
                WOVar.wo_php_run_dir, WOVar.wo_nginx_user
            ))
        os.chmod(TMPFILES_CONF, 0o644)
        _mkdir_mode(WOVar.wo_php_run_dir, 'root', WOVar.wo_nginx_user, 0o751)

    @staticmethod
    def ensure_sites_group(self):
        """Ensure the marker system group wo-sites exists."""
        try:
            grp.getgrnam(WOVar.wo_sites_group)
        except KeyError:
            rc, out = subprocess.getstatusoutput(
                'groupadd --system {0}'.format(WOVar.wo_sites_group)
            )
            if rc != 0:
                Log.debug(self, out)
                raise RuntimeError(
                    'Failed to create system group {0}: {1}'.format(
                        WOVar.wo_sites_group, out
                    )
                )

    @staticmethod
    def ensure_ssh_denygroups(self):
        """Deny SSH login for all wo-sites members via sshd_config.d."""
        WOPhpIsolation.ensure_sites_group(self)
        sshd_dir = '/etc/ssh/sshd_config.d'
        if not os.path.isdir(sshd_dir):
            return False
        content = (
            '# Managed by WordOps PHP isolation\n'
            'DenyGroups {0}\n'
        ).format(WOVar.wo_sites_group)
        needs_write = True
        if os.path.isfile(SSH_DENYGROUPS_CONF):
            with open(SSH_DENYGROUPS_CONF, 'r', encoding='utf-8') as f:
                if f.read() == content:
                    needs_write = False
        if not needs_write:
            return True
        with open(SSH_DENYGROUPS_CONF, 'w', encoding='utf-8') as f:
            f.write(content)
        os.chmod(SSH_DENYGROUPS_CONF, 0o644)
        rc, out = subprocess.getstatusoutput('sshd -t')
        if rc != 0:
            Log.debug(self, 'sshd -t failed after writing DenyGroups: ' + out)
            os.remove(SSH_DENYGROUPS_CONF)
            return False
        for svc in ('ssh', 'sshd'):
            if WOService.is_active(self, svc):
                subprocess.getstatusoutput('systemctl reload {0}'.format(svc))
                break
        return True

    @staticmethod
    def ensure_apt_reload_hook(self):
        """Install APT post-invoke hook that reloads isolated PHP-FPM units only when their PHP packages change."""
        os.makedirs('/usr/local/sbin', exist_ok=True)
        helper_script = (
            '#!/bin/sh\n'
            '# Reload WordOps isolated PHP-FPM instances only when their PHP packages changed\n'
            'set -eu\n'
            'FORCE=0\n'
            'if [ "${1:-}" = "--force" ]; then\n'
            '    FORCE=1\n'
            'fi\n'
            'if ! command -v systemctl >/dev/null 2>&1; then\n'
            '    exit 0\n'
            'fi\n'
            'STATE_DIR="/run/php-wo/.apt-state"\n'
            'mkdir -p "$STATE_DIR" 2>/dev/null || exit 0\n'
            'for tpl in /etc/systemd/system/wo-php*-fpm@.service; do\n'
            '    [ -f "$tpl" ] || continue\n'
            '    ver=$(basename "$tpl" | sed -E "s/^wo-php([0-9]+\\.[0-9]+)-fpm@\\.service$/\\1/")\n'
            '    [ -n "$ver" ] || continue\n'
            '    stamp="$STATE_DIR/php-${ver}.sha256"\n'
            '    cur=$(dpkg-query -W -f=\'${Package}=${Version}\\n\' "php${ver}-*" 2>/dev/null | sort | sha256sum | awk \'{print $1}\')\n'
            '    prev=$(cat "$stamp" 2>/dev/null || true)\n'
            '    if [ "$FORCE" -eq 0 ] && [ "$cur" = "$prev" ]; then\n'
            '        continue\n'
            '    fi\n'
            '    printf "%s\\n" "$cur" > "$stamp"\n'
            '    if [ "$FORCE" -eq 0 ] && [ -z "$prev" ]; then\n'
            '        continue\n'
            '    fi\n'
            '    for unit in $(systemctl list-units "wo-php${ver}-fpm@*.service" '
            '--state=active --no-legend --no-pager | awk \'{print $1}\'); do\n'
            '        systemctl reload "$unit" >/dev/null 2>&1 || true\n'
            '    done\n'
            '    if [ -f /etc/systemd/system/wo-php-admin.service ] && '
            'grep -q "php-fpm${ver}" /etc/systemd/system/wo-php-admin.service; then\n'
            '        systemctl reload wo-php-admin.service >/dev/null 2>&1 || true\n'
            '    fi\n'
            'done\n'
            'exit 0\n'
        )
        with open(APT_RELOAD_HELPER, 'w', encoding='utf-8') as f:
            f.write(helper_script)
        os.chmod(APT_RELOAD_HELPER, 0o755)

        if os.path.isdir('/etc/apt/apt.conf.d'):
            hook_content = (
                'DPkg::Post-Invoke { "if [ -x /usr/local/sbin/wo-php-reload-all ]; '
                'then /usr/local/sbin/wo-php-reload-all; fi"; };\n'
            )
            with open(APT_RELOAD_HOOK, 'w', encoding='utf-8') as f:
                f.write(hook_content)
            os.chmod(APT_RELOAD_HOOK, 0o644)

    @staticmethod
    def install_php_unit_template(self, php_version):
        """Install wo-php<X.Y>-fpm@.service template and disable legacy service."""
        WOPhpIsolation.ensure_runtime_base(self)
        WOPhpIsolation.ensure_sites_group(self)
        WOPhpIsolation.ensure_ssh_denygroups(self)
        WOPhpIsolation.ensure_apt_reload_hook(self)

        unit_path = '/etc/systemd/system/wo-php{0}-fpm@.service'.format(
            php_version
        )
        data = dict(php_version=php_version)
        WOTemplate.deploy(
            self, unit_path, 'wo-php-fpm-unit.mustache', data, overwrite=True
        )
        os.chmod(unit_path, 0o644)

        # Disable and stop default legacy APT php-fpm service (no legacy mode)
        legacy_svc = 'php{0}-fpm.service'.format(php_version)
        WOService.disable_service(self, legacy_svc, now=True)

        # Remove legacy global pool configs if present
        for legacy_pool in ('www.conf', 'www-two.conf', 'debug.conf'):
            p = '/etc/php/{0}/fpm/pool.d/{1}'.format(php_version, legacy_pool)
            if os.path.isfile(p):
                os.remove(p)

        WOService.daemon_reload(self)

    @staticmethod
    def create_site_user(self, site_user, home_dir):
        """Create a locked, nologin system user in wo-sites group."""
        WOPhpIsolation.ensure_sites_group(self)
        try:
            pwd.getpwnam(site_user)
            return True
        except KeyError:
            pass

        cmd = (
            'useradd --system --user-group --groups {group} '
            '--no-create-home --home-dir {home} '
            '--shell /usr/sbin/nologin {user}'
        ).format(
            group=WOVar.wo_sites_group,
            home=home_dir,
            user=site_user,
        )
        rc, out = subprocess.getstatusoutput(cmd)
        if rc != 0:
            Log.debug(self, out)
            raise RuntimeError(
                'Unable to create isolated user {0}: {1}'.format(site_user, out)
            )
        subprocess.getstatusoutput('passwd -l {0}'.format(site_user))
        return True

    @staticmethod
    def delete_site_user(self, site_user):
        """Safely terminate processes and delete an isolated wo_* user."""
        if not site_user or not site_user.startswith('wo_'):
            Log.debug(self, 'Refusing to delete non-isolated user: {0}'.format(site_user))
            return False
        try:
            pwd.getpwnam(site_user)
        except KeyError:
            return True

        subprocess.getstatusoutput('pkill -TERM -u {0}'.format(site_user))
        subprocess.getstatusoutput('pkill -KILL -u {0}'.format(site_user))
        rc, out = subprocess.getstatusoutput('userdel {0}'.format(site_user))
        if rc != 0:
            Log.debug(self, 'userdel failed for {0}: {1}'.format(site_user, out))
            return False
        try:
            grp.getgrnam(site_user)
            subprocess.getstatusoutput('groupdel {0}'.format(site_user))
        except KeyError:
            pass
        return True

    @staticmethod
    def setup_site_directories(self, webroot, site_user):
        """Create site directory hierarchy with strict ownership and modes."""
        _mkdir_mode(webroot, 'root', site_user, 0o751)
        _mkdir_mode(os.path.join(webroot, 'htdocs'), site_user, WOVar.wo_nginx_user, 0o2750)
        _mkdir_mode(os.path.join(webroot, 'tmp'), site_user, site_user, 0o700)
        _mkdir_mode(os.path.join(webroot, 'sessions'), site_user, site_user, 0o700)
        _mkdir_mode(os.path.join(webroot, 'conf'), 'root', 'root', 0o751)
        _mkdir_mode(os.path.join(webroot, 'conf', 'nginx'), 'root', WOVar.wo_nginx_user, 0o750)
        _mkdir_mode(os.path.join(webroot, 'conf', 'nginx-wo'), 'root', WOVar.wo_nginx_user, 0o750)
        _mkdir_mode(os.path.join(webroot, 'conf', 'php'), 'root', site_user, 0o750)
        _mkdir_mode(os.path.join(webroot, 'logs'), 'root', site_user, 0o750)
        _mkdir_mode(os.path.join(webroot, 'logs', 'php'), site_user, site_user, 0o750)

    @staticmethod
    def apply_site_permissions(self, webroot, site_user):
        """Enforce isolation permissions across the full site directory tree."""
        WOPhpIsolation.setup_site_directories(self, webroot, site_user)

        # Protect wp-config.php / wo-config.php in webroot parent
        for cfg_name in ('wp-config.php', 'wo-config.php'):
            cfg_path = os.path.join(webroot, cfg_name)
            if os.path.isfile(cfg_path) and not os.path.islink(cfg_path):
                _chown_path(cfg_path, site_user, site_user)
                os.chmod(cfg_path, 0o600)

        # htdocs: <site_user>:www-data, dirs 2750, files 0640 (never follow symlinks)
        htdocs = os.path.join(webroot, 'htdocs')
        uid_site = pwd.getpwnam(site_user).pw_uid
        gid_nginx = grp.getgrnam(WOVar.wo_nginx_user).gr_gid
        gid_site = grp.getgrnam(site_user).gr_gid
        uid_root = 0

        for root, dirs, files in os.walk(htdocs):
            for d in dirs:
                dpath = os.path.join(root, d)
                if not os.path.islink(dpath):
                    os.chown(dpath, uid_site, gid_nginx)
                    os.chmod(dpath, 0o2750)
            for f in files:
                fpath = os.path.join(root, f)
                if not os.path.islink(fpath):
                    os.chown(fpath, uid_site, gid_nginx)
                    os.chmod(fpath, 0o640)

        # conf/nginx and conf/nginx-wo: strictly root:www-data
        for sub in ('nginx', 'nginx-wo'):
            conf_nginx = os.path.join(webroot, 'conf', sub)
            if not os.path.isdir(conf_nginx):
                continue
            for root, dirs, files in os.walk(conf_nginx):
                for d in dirs:
                    dpath = os.path.join(root, d)
                    if not os.path.islink(dpath):
                        os.chown(dpath, uid_root, gid_nginx)
                        os.chmod(dpath, 0o750)
                for f in files:
                    fpath = os.path.join(root, f)
                    if not os.path.islink(fpath):
                        os.chown(fpath, uid_root, gid_nginx)
                        os.chmod(fpath, 0o640)

        # conf/php: strictly root:<site_user> (site user can read, never write)
        conf_php = os.path.join(webroot, 'conf', 'php')
        for root, dirs, files in os.walk(conf_php):
            for d in dirs:
                dpath = os.path.join(root, d)
                if not os.path.islink(dpath):
                    os.chown(dpath, uid_root, gid_site)
                    os.chmod(dpath, 0o750)
            for f in files:
                fpath = os.path.join(root, f)
                if not os.path.islink(fpath):
                    os.chown(fpath, uid_root, gid_site)
                    os.chmod(fpath, 0o640)

        # tmp, sessions, logs/php: strictly private to site_user
        for priv_dir, fmode in (
            (os.path.join(webroot, 'tmp'), 0o600),
            (os.path.join(webroot, 'sessions'), 0o600),
            (os.path.join(webroot, 'logs', 'php'), 0o640),
        ):
            for root, dirs, files in os.walk(priv_dir):
                for d in dirs:
                    dpath = os.path.join(root, d)
                    if not os.path.islink(dpath):
                        os.chown(dpath, uid_site, gid_site)
                        os.chmod(dpath, 0o700 if fmode == 0o600 else 0o750)
                for f in files:
                    fpath = os.path.join(root, f)
                    if not os.path.islink(fpath):
                        os.chown(fpath, uid_site, gid_site)
                        os.chmod(fpath, fmode)

    @staticmethod
    def validate_fpm_config(self, php_version, fpm_conf, php_ini, site_user):
        """Validate a per-site PHP-FPM configuration as the isolated site_user."""
        cmd = (
            'runuser -u {user} -- /usr/sbin/php-fpm{ver} -t '
            '--fpm-config {conf} -c {ini}'
        ).format(
            user=shlex.quote(site_user),
            ver=php_version,
            conf=shlex.quote(fpm_conf),
            ini=shlex.quote(php_ini),
        )
        rc, out = subprocess.getstatusoutput(cmd)
        if rc != 0:
            Log.debug(self, 'PHP-FPM config test failed: ' + out)
            return False
        return True

    @staticmethod
    def render_site_php_configs(self, domain, webroot, php_version, site_user,
                                cfg):
        """Render php-fpm.conf, php.ini, systemd drop-in, and Nginx upstream."""
        conf_php = os.path.join(webroot, 'conf', 'php')
        fpm_conf = os.path.join(conf_php, 'php-fpm.conf')
        php_ini = os.path.join(conf_php, 'php.ini')

        pool_name = site_user
        fpm_data = dict(
            site_name=domain,
            webroot=webroot,
            pool_name=pool_name,
            pm=cfg['pm'],
            is_dynamic=cfg['is_dynamic'],
            max_children=cfg['max_children'],
            start_servers=cfg['start_servers'],
            min_spare_servers=cfg['min_spare_servers'],
            max_spare_servers=cfg['max_spare_servers'],
        )
        WOTemplate.deploy(
            self, fpm_conf, 'wo-site-php-fpm.mustache', fpm_data, overwrite=True
        )

        ini_data = dict(
            site_name=domain,
            webroot=webroot,
            profile=cfg['profile'],
            timezone=WOVar.wo_timezone,
            opcache_mem=cfg['opcache_mem'],
            opcache_interned=cfg['opcache_interned'],
            opcache_max_files=cfg['opcache_max_files'],
        )
        WOTemplate.deploy(
            self, php_ini, 'wo-site-php-ini.mustache', ini_data, overwrite=True
        )

        _chown_path(fpm_conf, 'root', site_user)
        os.chmod(fpm_conf, 0o640)
        _chown_path(php_ini, 'root', site_user)
        os.chmod(php_ini, 0o640)

        # Systemd drop-in override
        dropin_dir = dropin_dir_for(domain, php_version)
        os.makedirs(dropin_dir, exist_ok=True)
        override_path = os.path.join(dropin_dir, 'override.conf')
        override_data = dict(
            site_name=domain,
            site_user=site_user,
            memory_high=cfg['memory_high'],
            memory_max=cfg['memory_max'],
            cpu_weight=cfg['cpu_weight'],
            tasks_max=cfg['tasks_max'],
        )
        WOTemplate.deploy(
            self, override_path, 'wo-php-fpm-override.mustache',
            override_data, overwrite=True
        )
        os.chmod(override_path, 0o644)

        # Per-site Nginx upstream with keepalive
        os.makedirs(WOVar.wo_nginx_upstreams_dir, exist_ok=True)
        up_name = generate_upstream_name(domain)
        up_path = upstream_conf_path(domain)
        up_data = dict(
            site_name=domain,
            upstream_name=up_name,
            keepalive=cfg['keepalive'],
        )
        WOTemplate.deploy(
            self, up_path, 'wo-site-upstream.mustache', up_data, overwrite=True
        )
        os.chmod(up_path, 0o644)

        return fpm_conf, php_ini, up_name

    @staticmethod
    def provision_site_php(self, domain, webroot, php_version, site_user=None,
                           profile='standard', max_children=None,
                           memory_max=None, opcache_mem=None, cpu_weight=None,
                           start=True):
        """Provision isolated user, configs, systemd unit, and upstream for a site."""
        if not site_user:
            site_user = generate_site_user(domain)

        cfg = resolve_profile_config(
            profile=profile,
            max_children=max_children,
            memory_max=memory_max,
            opcache_mem=opcache_mem,
            cpu_weight=cpu_weight,
        )

        unit_template = '/etc/systemd/system/wo-php{0}-fpm@.service'.format(
            php_version
        )
        if not os.path.isfile(unit_template):
            WOPhpIsolation.install_php_unit_template(self, php_version)
        else:
            WOPhpIsolation.ensure_runtime_base(self)

        WOPhpIsolation.create_site_user(self, site_user, webroot)
        WOPhpIsolation.setup_site_directories(self, webroot, site_user)
        fpm_conf, php_ini, up_name = WOPhpIsolation.render_site_php_configs(
            self, domain, webroot, php_version, site_user, cfg
        )

        if not WOPhpIsolation.validate_fpm_config(
            self, php_version, fpm_conf, php_ini, site_user
        ):
            raise RuntimeError(
                'PHP-FPM configuration validation failed for {0}'.format(domain)
            )

        WOService.daemon_reload(self)
        svc = service_name_for(domain, php_version)
        if start:
            if WOService.is_active(self, svc):
                if not WOService.restart_service(self, svc):
                    raise RuntimeError(
                        'Failed to restart isolated PHP service {0}'.format(svc)
                    )
            else:
                if not WOService.enable_service(self, svc, now=True):
                    raise RuntimeError(
                        'Failed to enable/start isolated PHP service {0}'.format(svc)
                    )

        return dict(
            site_user=site_user,
            upstream_name=up_name,
            service_name=svc,
            socket_path=socket_path_for(domain),
            config=cfg,
        )

    @staticmethod
    def switch_site_php_version(self, domain, webroot, old_php_version,
                                new_php_version, site_user, profile='standard',
                                max_children=None, memory_max=None,
                                opcache_mem=None, cpu_weight=None):
        """Validate and atomically switch a site from old_php_version to new_php_version."""
        cfg = resolve_profile_config(
            profile=profile,
            max_children=max_children,
            memory_max=memory_max,
            opcache_mem=opcache_mem,
            cpu_weight=cpu_weight,
        )
        unit_template = '/etc/systemd/system/wo-php{0}-fpm@.service'.format(
            new_php_version
        )
        if not os.path.isfile(unit_template):
            WOPhpIsolation.install_php_unit_template(self, new_php_version)

        WOPhpIsolation.setup_site_directories(self, webroot, site_user)
        fpm_conf, php_ini, up_name = WOPhpIsolation.render_site_php_configs(
            self, domain, webroot, new_php_version, site_user, cfg
        )

        if not WOPhpIsolation.validate_fpm_config(
            self, new_php_version, fpm_conf, php_ini, site_user
        ):
            raise RuntimeError(
                'PHP {0} config validation failed for {1}'.format(
                    new_php_version, domain
                )
            )

        WOService.daemon_reload(self)
        old_svc = (
            service_name_for(domain, old_php_version)
            if old_php_version else None
        )
        new_svc = service_name_for(domain, new_php_version)

        if old_svc and old_svc != new_svc:
            WOService.disable_service(self, old_svc, now=True)

        if not WOService.enable_service(self, new_svc, now=True):
            # Roll back to previous version if new version failed to boot
            if old_svc and old_svc != new_svc:
                WOService.enable_service(self, old_svc, now=True)
            raise RuntimeError(
                'Failed to start {0}; rolled back to {1}'.format(
                    new_svc, old_svc
                )
            )

        if old_php_version and old_php_version != new_php_version:
            old_dropin = dropin_dir_for(domain, old_php_version)
            if os.path.isdir(old_dropin):
                shutil.rmtree(old_dropin, ignore_errors=True)
            WOService.daemon_reload(self)

        return dict(
            site_user=site_user,
            upstream_name=up_name,
            service_name=new_svc,
            socket_path=socket_path_for(domain),
            config=cfg,
        )

    @staticmethod
    def remove_site_php(self, domain, php_version=None, site_user=None,
                        delete_user=True):
        """Stop/disable isolated PHP-FPM units, remove drop-ins, upstream, and user."""
        versions_to_check = set(WOVar.wo_php_versions.values())
        if php_version:
            versions_to_check.add(php_version)

        for ver in versions_to_check:
            svc = service_name_for(domain, ver)
            dropin = dropin_dir_for(domain, ver)
            if os.path.isdir(dropin) or WOService.is_active(self, svc):
                WOService.disable_service(self, svc, now=True)
            if os.path.isdir(dropin):
                shutil.rmtree(dropin, ignore_errors=True)

        up_path = upstream_conf_path(domain)
        if os.path.isfile(up_path):
            os.remove(up_path)

        run_dir = '{0}/{1}'.format(WOVar.wo_php_run_dir, domain)
        if os.path.isdir(run_dir):
            shutil.rmtree(run_dir, ignore_errors=True)

        WOService.daemon_reload(self)

        if delete_user and site_user:
            WOPhpIsolation.delete_site_user(self, site_user)

    @staticmethod
    def setup_admin_php(self, php_version):
        """Configure isolated wo-admin PHP-FPM service for the :22222 backend."""
        admin_user = WOVar.wo_admin_user
        WOPhpIsolation.ensure_runtime_base(self)
        WOPhpIsolation.ensure_sites_group(self)
        WOPhpIsolation.ensure_ssh_denygroups(self)

        # Create wo-admin user (no login, in wo-sites so SSH is denied)
        try:
            pwd.getpwnam(admin_user)
        except KeyError:
            cmd = (
                'useradd --system --user-group --groups {group} '
                '--no-create-home --home-dir {home} '
                '--shell /usr/sbin/nologin {user}'
            ).format(
                group=WOVar.wo_sites_group,
                home=ADMIN_WEBROOT,
                user=admin_user,
            )
            rc, out = subprocess.getstatusoutput(cmd)
            if rc != 0:
                raise RuntimeError(
                    'Unable to create {0} user: {1}'.format(admin_user, out)
                )
            subprocess.getstatusoutput('passwd -l {0}'.format(admin_user))

        WOPhpIsolation.setup_site_directories(self, ADMIN_WEBROOT, admin_user)
        conf_php = os.path.join(ADMIN_WEBROOT, 'conf', 'php')
        fpm_conf = os.path.join(conf_php, 'php-fpm.conf')
        php_ini = os.path.join(conf_php, 'php.ini')

        fpm_data = dict(
            site_name='wo-admin',
            webroot=ADMIN_WEBROOT,
            pool_name='wo-admin',
            pm='ondemand',
            is_dynamic=False,
            max_children=10,
            start_servers=None,
            min_spare_servers=None,
            max_spare_servers=None,
        )
        WOTemplate.deploy(
            self, fpm_conf, 'wo-site-php-fpm.mustache', fpm_data, overwrite=True
        )

        ini_data = dict(
            site_name='wo-admin',
            webroot=ADMIN_WEBROOT,
            profile='admin',
            timezone=WOVar.wo_timezone,
            opcache_mem=64,
            opcache_interned=8,
            opcache_max_files=5000,
        )
        WOTemplate.deploy(
            self, php_ini, 'wo-site-php-ini.mustache', ini_data, overwrite=True
        )
        _chown_path(fpm_conf, 'root', admin_user)
        os.chmod(fpm_conf, 0o640)
        _chown_path(php_ini, 'root', admin_user)
        os.chmod(php_ini, 0o640)

        unit_path = '/etc/systemd/system/{0}'.format(ADMIN_SERVICE_NAME)
        WOTemplate.deploy(
            self, unit_path, 'wo-php-admin-unit.mustache',
            dict(php_version=php_version, admin_user=admin_user),
            overwrite=True,
        )
        os.chmod(unit_path, 0o644)

        if not WOPhpIsolation.validate_fpm_config(
            self, php_version, fpm_conf, php_ini, admin_user
        ):
            raise RuntimeError('PHP-FPM validation failed for wo-php-admin')

        WOPhpIsolation.apply_site_permissions(self, ADMIN_WEBROOT, admin_user)
        WOService.daemon_reload(self)
        if WOService.is_active(self, ADMIN_SERVICE_NAME):
            WOService.restart_service(self, ADMIN_SERVICE_NAME)
        else:
            WOService.enable_service(self, ADMIN_SERVICE_NAME, now=True)

    @staticmethod
    def get_service_metrics(self, service_name):
        """Query live systemd/cgroups metrics for an isolated PHP-FPM service."""
        props = (
            'ActiveState,SubState,MainPID,MemoryCurrent,'
            'MemoryHigh,MemoryMax,CPUWeight,TasksCurrent,TasksMax'
        )
        rc, out = subprocess.getstatusoutput(
            'systemctl show {0} -p {1}'.format(service_name, props)
        )
        result = {}
        if rc == 0 and out:
            for line in out.splitlines():
                if '=' in line:
                    k, v = line.split('=', 1)
                    result[k.strip()] = v.strip()
        return result

    @staticmethod
    def reload_all_php_instances(self, php_version=None):
        """Gracefully reload active isolated PHP-FPM units (clears OPcache)."""
        units = WOService.list_isolated_php_services(self, php_version=php_version)
        reloaded = []
        for unit in units:
            if WOService.is_active(self, unit):
                if WOService.reload_service(self, unit):
                    reloaded.append(unit)
        if not php_version and WOService.is_active(self, ADMIN_SERVICE_NAME):
            if WOService.reload_service(self, ADMIN_SERVICE_NAME):
                reloaded.append(ADMIN_SERVICE_NAME)
        return reloaded
