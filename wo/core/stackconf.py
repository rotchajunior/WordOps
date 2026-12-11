import grp
import os

from wo.core.logging import Log
from wo.core.template import WOTemplate
from wo.core.variables import WOVar


class WOConf():
    """wo stack configuration utilities"""
    def __init__():
        pass

    def nginxcommon(self):
        """Ensure shared nginx common & upstreams directories exist."""
        for directory in ('/etc/nginx/common', WOVar.wo_nginx_upstreams_dir):
            if not os.path.exists(directory):
                os.makedirs(directory, exist_ok=True)

    def deploy_site_nginx_php(self, data, upstream_name):
        """Deploy per-site Nginx FastCGI & WordPress configs pointing to isolated upstream."""
        webroot = data['webroot']
        conf_dir = os.path.join(webroot, 'conf', 'nginx-wo')
        os.makedirs(conf_dir, exist_ok=True)

        tpl_data = dict(upstream=upstream_name, release=WOVar.wo_version)

        if data.get('wpfc'):
            php_template = 'wpfc.mustache'
        elif data.get('wpsc'):
            php_template = 'wpsc.mustache'
        elif data.get('wpredis'):
            php_template = 'redis.mustache'
        elif data.get('wprocket'):
            php_template = 'wprocket.mustache'
        elif data.get('wpce'):
            php_template = 'wpce.mustache'
        else:
            php_template = 'php.mustache'

        php_conf_path = os.path.join(conf_dir, 'php.conf')
        Log.debug(self, 'Deploying site Nginx PHP template {0} -> {1}'.format(
            php_template, php_conf_path
        ))
        WOTemplate.deploy(
            self, php_conf_path, php_template, tpl_data, overwrite=True
        )

        wpcommon_path = os.path.join(conf_dir, 'wpcommon.conf')
        if data.get('wp'):
            WOTemplate.deploy(
                self, wpcommon_path, 'wpcommon.mustache',
                tpl_data, overwrite=True
            )
        elif os.path.isfile(wpcommon_path):
            os.remove(wpcommon_path)

        # Enforce root:www-data read-only permissions so the site user cannot tamper
        try:
            gid_nginx = grp.getgrnam(WOVar.wo_nginx_user).gr_gid
            os.chown(conf_dir, 0, gid_nginx)
            os.chmod(conf_dir, 0o750)
            for fname in ('php.conf', 'wpcommon.conf'):
                fpath = os.path.join(conf_dir, fname)
                if os.path.isfile(fpath):
                    os.chown(fpath, 0, gid_nginx)
                    os.chmod(fpath, 0o640)
        except KeyError:
            pass
