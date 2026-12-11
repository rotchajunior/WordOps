"""WOInfo Plugin for WordOps"""

import os

from cement.core.controller import CementBaseController, expose
from pynginxconfig import NginxConfig

from wo.core.aptget import WOAptGet
from wo.core.logging import Log
from wo.core.mysql import WOMysql
from wo.core.phpisolation import ADMIN_SERVICE_NAME, WOPhpIsolation
from wo.core.services import WOService
from wo.core.variables import WOVar


def wo_info_hook(app):
    pass


class WOInfoController(CementBaseController):
    class Meta:
        label = 'info'
        stacked_on = 'base'
        stacked_type = 'nested'
        description = ('Display configuration information related to Nginx,'
                       ' isolated PHP-FPM instances and MySQL')
        arguments = [
            (['--mysql'],
                dict(help='Get MySQL configuration information',
                     action='store_true')),
            (['--php'],
                dict(help='Get isolated PHP-FPM configuration information',
                     action='store_true')),
            (['--nginx'],
                dict(help='Get Nginx configuration information',
                     action='store_true')),
        ]
        usage = "wo info [options]"
        for php_version, php_number in WOVar.wo_php_versions.items():
            arguments.append(([f'--{php_version}'],
                              dict(help=f'Get PHP {php_number} configuration information',
                                   action='store_true')))

    @expose(hide=True)
    def info_nginx(self):
        """Display Nginx information"""
        version = os.popen("/usr/sbin/nginx -v 2>&1 | "
                           "awk -F '/' '{print $2}' | "
                           "awk -F ' ' '{print $1}' | tr '\n' ' '").read()
        allow = os.popen("grep ^allow /etc/nginx/common/acl.conf | "
                         "cut -d' ' -f2 | cut -d';' -f1 | tr '\n' ' '").read()
        nc = NginxConfig()
        nc.loadf('/etc/nginx/nginx.conf')
        user = nc.get('user')[1]
        worker_processes = nc.get('worker_processes')[1]
        worker_connections = nc.get([('events',), 'worker_connections'])[1]
        keepalive_timeout = nc.get([('http',), 'keepalive_timeout'])[1]
        fastcgi_read_timeout = nc.get([('http',),
                                       'fastcgi_read_timeout'])[1]
        client_max_body_size = nc.get([('http',),
                                       'client_max_body_size'])[1]
        data = dict(version=version, allow=allow, user=user,
                    worker_processes=worker_processes,
                    keepalive_timeout=keepalive_timeout,
                    worker_connections=worker_connections,
                    fastcgi_read_timeout=fastcgi_read_timeout,
                    client_max_body_size=client_max_body_size)
        self.app.render((data), 'info_nginx.mustache')

    def _print_php_version_info(self, version):
        """Display installed PHP version and its isolated systemd site instances."""
        if not WOAptGet.is_installed(self, f'php{version}-fpm'):
            Log.info(self, f"PHP {version} is not installed")
            return
        full_ver = os.popen(
            f"/usr/bin/php{version} -v 2>/dev/null | head -n1 | cut -d' ' -f2 | cut -d'+' -f1 | tr -d '\n'"
        ).read()
        Log.info(self, f"\nPHP {version} ({full_ver}) — Isolated systemd mode:")
        units = WOService.list_isolated_php_services(self, php_version=version)
        if not units:
            Log.info(self, "  (no site instances)")
            return
        for unit in units:
            metrics = WOPhpIsolation.get_service_metrics(self, unit)
            state = metrics.get('ActiveState', 'unknown')
            mem_cur = metrics.get('MemoryCurrent', '')
            mem_max = metrics.get('MemoryMax', '')
            cur_mb = f"{int(mem_cur) // (1024 * 1024)}M" if mem_cur.isdigit() else '-'
            max_mb = f"{int(mem_max) // (1024 * 1024)}M" if mem_max.isdigit() else '-'
            cpu_w = metrics.get('CPUWeight', '-')
            Log.info(
                self,
                f"  {unit:44} state={state:8} mem={cur_mb}/{max_mb} cpu_weight={cpu_w}"
            )

    @expose(hide=True)
    def info_php(self):
        """Display isolated PHP-FPM information"""
        pargs = self.app.pargs
        specific = [
            ver for key, ver in WOVar.wo_php_versions.items()
            if getattr(pargs, key, False)
        ]
        versions = specific or [
            ver for ver in WOVar.wo_php_versions.values()
            if WOAptGet.is_installed(self, f'php{ver}-fpm')
        ]
        if not versions:
            Log.info(self, "No PHP versions are installed")
            return
        for version in versions:
            self._print_php_version_info(version)
        if not specific and os.path.exists(f'/etc/systemd/system/{ADMIN_SERVICE_NAME}'):
            metrics = WOPhpIsolation.get_service_metrics(self, ADMIN_SERVICE_NAME)
            state = metrics.get('ActiveState', 'unknown')
            Log.info(self, f"\nAdmin Backend: {ADMIN_SERVICE_NAME} state={state}")

    @expose(hide=True)
    def info_mysql(self):
        """Display MySQL information"""
        if os.path.exists('/usr/bin/mariadb'):
            mariadb_exec = "/usr/bin/mariadb"
        else:
            mariadb_exec = "/usr/bin/mysql"
        version = os.popen(f"{mariadb_exec} -V |"
                           "awk '{print($5)}' | "
                           "cut -d ',' "
                           "-f1 | tr -d '\n'").read()
        host = "localhost"
        port = os.popen(f"{mariadb_exec} -e \"show variables\" | "
                        "/bin/grep ^port | awk "
                        "'{print($2)}' | tr -d '\n'").read()
        wait_timeout = os.popen(f"{mariadb_exec} -e \"show variables\" | grep "
                                "^wait_timeout | awk '{print($2)}' | "
                                "tr -d '\n'").read()
        interactive_timeout = os.popen(f"{mariadb_exec} -e "
                                       "\"show variables\" | grep "
                                       "^interactive_timeout | awk "
                                       "'{print($2)}' | tr -d '\n'").read()
        max_used_connections = os.popen(f"{mariadb_exec} -e "
                                        "\"show global status\" | "
                                        "grep Max_used_connections | awk "
                                        "'{print($2)}' | tr -d '\n'").read()
        datadir = os.popen(f"{mariadb_exec} -e \"show variables\" | "
                           "/bin/grep datadir | awk"
                           " '{print($2)}' | tr -d '\n'").read()
        socket = os.popen(f"{mariadb_exec} -e \"show variables\" | "
                          "/bin/grep \"^socket\" | "
                          "awk '{print($2)}' | tr -d '\n'").read()
        data = dict(version=version, host=host, port=port,
                    wait_timeout=wait_timeout,
                    interactive_timeout=interactive_timeout,
                    max_used_connections=max_used_connections,
                    datadir=datadir, socket=socket)
        self.app.render((data), 'info_mysql.mustache')

    @expose(hide=True)
    def default(self):
        """default function for info"""
        pargs = self.app.pargs
        any_php_flag = any(
            getattr(pargs, key, False) for key in WOVar.wo_php_versions
        )
        if not pargs.nginx and not pargs.php and not pargs.mysql and not any_php_flag:
            pargs.nginx = True
            pargs.mysql = True
            pargs.php = True

        if pargs.nginx:
            if ((not WOAptGet.is_installed(self, 'nginx-custom')) and
                    (not os.path.exists('/usr/bin/nginx'))):
                Log.info(self, "Nginx is not installed")
            else:
                self.info_nginx()

        if pargs.php or any_php_flag:
            self.info_php()

        if pargs.mysql:
            if WOMysql.mariadb_ping(self):
                self.info_mysql()
            else:
                Log.info(self, "MySQL is not installed")


def load(app):
    # register the plugin class.. this only happens if the plugin is enabled
    app.handler.register(WOInfoController)
    # register a hook (function) to run after arguments are parsed.
    app.hook.register('post_argument_parsing', wo_info_hook)
