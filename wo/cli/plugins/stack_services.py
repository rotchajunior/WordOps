import os

from cement.core.controller import CementBaseController, expose
from wo.core.logging import Log
from wo.core.phpisolation import ADMIN_SERVICE_NAME
from wo.core.services import WOService
from wo.core.variables import WOVar
from wo.core.fileutils import WOFileUtils


class WOStackStatusController(CementBaseController):
    class Meta:
        label = 'stack_services'
        stacked_on = 'stack'
        stacked_type = 'embedded'
        description = 'Check the stack status'

    def _collect_php_services(self, pargs):
        """Collect isolated WordOps PHP-FPM systemd units matching CLI flags."""
        php_services = []
        seen = set()

        def add_unit(unit):
            if unit not in seen:
                seen.add(unit)
                php_services.append(unit)

        if pargs.php:
            if os.path.exists('/etc/systemd/system/{0}'.format(ADMIN_SERVICE_NAME)):
                add_unit(ADMIN_SERVICE_NAME)
            for unit in WOService.list_isolated_php_services(self):
                add_unit(unit)
            if not php_services:
                Log.info(self, "No isolated PHP-FPM instances found")

        for parg_version, version in WOVar.wo_php_versions.items():
            if getattr(pargs, parg_version, False):
                unit_tpl = '/etc/systemd/system/wo-php{0}-fpm@.service'.format(version)
                if os.path.exists(unit_tpl):
                    ver_units = WOService.list_isolated_php_services(
                        self, php_version=version
                    )
                    if ver_units:
                        for unit in ver_units:
                            add_unit(unit)
                    else:
                        Log.info(
                            self,
                            "No isolated PHP {0} site instances active".format(version)
                        )
                else:
                    Log.info(self, "PHP{0}-FPM is not installed".format(version))

        return php_services

    def _collect_services(self, pargs, default_flags):
        """Collect stack services according to CLI flags."""
        services = []
        wo_system = "/lib/systemd/system/"
        if all(value is None or value is False for value in vars(pargs).values()):
            for flag in default_flags:
                setattr(pargs, flag, True)

        if pargs.nginx:
            if os.path.exists(wo_system + 'nginx.service'):
                services.append('nginx')
            else:
                Log.info(self, "Nginx is not installed")

        services.extend(self._collect_php_services(pargs))

        if pargs.mysql:
            if WOVar.wo_mysql_host in ("localhost", "127.0.0.1"):
                if os.path.exists('/lib/systemd/system/mariadb.service'):
                    services.append('mariadb')
                else:
                    Log.info(self, "MySQL is not installed")
            else:
                Log.warn(self, "Remote MySQL found, "
                         "Unable to check MySQL service status")

        if pargs.redis:
            if os.path.exists(wo_system + 'redis-server.service'):
                services.append('redis-server')
            else:
                Log.info(self, "Redis server is not installed")

        if pargs.fail2ban:
            if os.path.exists(wo_system + 'fail2ban.service'):
                services.append('fail2ban')
            else:
                Log.info(self, "fail2ban is not installed")

        if pargs.proftpd:
            if os.path.exists('/etc/init.d/proftpd'):
                services.append('proftpd')
            else:
                Log.info(self, "ProFTPd is not installed")

        if pargs.netdata:
            if os.path.exists(wo_system + 'netdata.service'):
                services.append('netdata')
            else:
                Log.info(self, "Netdata is not installed")

        return services

    @expose(help="Start stack services")
    def start(self):
        """Start services"""
        services = self._collect_services(
            self.app.pargs,
            ['nginx', 'php', 'mysql', 'fail2ban', 'netdata', 'ufw'],
        )
        for service in services:
            Log.debug(self, "Starting service: {0}".format(service))
            WOService.start_service(self, service)

    @expose(help="Stop stack services")
    def stop(self):
        """Stop services"""
        services = self._collect_services(
            self.app.pargs,
            ['nginx', 'php', 'mysql'],
        )
        for service in services:
            Log.debug(self, "Stopping service: {0}".format(service))
            WOService.stop_service(self, service)

    @expose(help="Restart stack services")
    def restart(self):
        """Restart services"""
        services = self._collect_services(
            self.app.pargs,
            ['nginx', 'php', 'mysql', 'netdata'],
        )
        for service in services:
            Log.debug(self, "Restarting service: {0}".format(service))
            WOService.restart_service(self, service)

    @expose(help="Get stack status")
    def status(self):
        """Status of services"""
        pargs = self.app.pargs
        services = self._collect_services(
            pargs,
            ['nginx', 'php', 'mysql', 'fail2ban', 'netdata', 'ufw'],
        )

        if pargs.ufw:
            if os.path.exists('/usr/sbin/ufw'):
                if WOFileUtils.grepcheck(
                        self, '/etc/ufw/ufw.conf', 'ENABLED=yes'):
                    Log.info(self, "UFW Firewall is enabled")
                else:
                    Log.info(self, "UFW Firewall is disabled")
            else:
                Log.info(self, "UFW is not installed")

        for service in services:
            state = "Running" if WOService.get_service_status(self, service) else "Stopped"
            Log.info(self, "{0:40}:  {1}".format(service, state))

    @expose(help="Reload stack services")
    def reload(self):
        """Reload service"""
        services = self._collect_services(
            self.app.pargs,
            ['nginx', 'php', 'mysql', 'fail2ban'],
        )
        for service in services:
            target = 'mysql' if service == 'mariadb' else service
            Log.debug(self, "Reloading service: {0}".format(target))
            WOService.reload_service(self, target)
