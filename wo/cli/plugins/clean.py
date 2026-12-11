"""Clean Plugin for WordOps."""

import os

from cement.core.controller import CementBaseController, expose

from wo.cli.plugins.sitedb import getSiteInfo
from wo.core.aptget import WOAptGet
from wo.core.domainvalidate import WODomain
from wo.core.fileutils import WOFileUtils
from wo.core.logging import Log
from wo.core.phpisolation import WOPhpIsolation, service_name_for
from wo.core.services import WOService
from wo.core.shellexec import WOShellExec
from wo.core.variables import WOVar


def wo_clean_hook(app):
    pass


class WOCleanController(CementBaseController):
    class Meta:
        label = 'clean'
        stacked_on = 'base'
        stacked_type = 'nested'
        description = (
            'Clean NGINX FastCGI cache, Opcache, Redis Cache')
        arguments = [
            (['site_name'],
                dict(help='Optional domain name (for --opcache per site)',
                     nargs='?')),
            (['--all'],
                dict(help='Clean all cache', action='store_true')),
            (['--fastcgi'],
                dict(help='Clean FastCGI cache', action='store_true')),
            (['--opcache'],
                dict(help='Clean OpCache (all isolated PHP-FPM instances or a specific site)',
                     action='store_true')),
            (['--redis'],
                dict(help='Clean Redis Cache', action='store_true')),
        ]
        usage = "wo clean [site_name] [options]"

    @expose(hide=True)
    def default(self):
        pargs = self.app.pargs
        if ((not pargs.all) and (not pargs.fastcgi) and
                (not pargs.opcache) and (not pargs.redis)):
            self.clean_fastcgi()
        if pargs.all:
            self.clean_fastcgi()
            self.clean_opcache()
            self.clean_redis()
        if pargs.fastcgi:
            self.clean_fastcgi()
        if pargs.opcache:
            self.clean_opcache()
        if pargs.redis:
            self.clean_redis()

    @expose(hide=True)
    def clean_redis(self):
        """This function clears Redis cache"""
        if (WOAptGet.is_installed(self, "redis-server")):
            Log.info(self, "Cleaning Redis cache")
            WOShellExec.cmd_exec(self, "redis-cli flushall")
        else:
            Log.info(self, "Redis is not installed")

    @expose(hide=True)
    def clean_fastcgi(self):
        if (os.path.isdir("/var/run/nginx-cache") and
           os.path.exists('/usr/sbin/nginx')):
            Log.info(self, "Cleaning NGINX FastCGI cache")
            WOShellExec.cmd_exec(self, "rm -rf /var/run/nginx-cache/*")
            WOService.restart_service(self, 'nginx')
            if os.path.isdir("/var/run/nginx-cache"):
                WOFileUtils.chown(self, "/var/run/nginx-cache",
                                  WOVar.wo_nginx_user, WOVar.wo_nginx_user)
                WOFileUtils.chmod(self, "/var/run/nginx-cache", 0o700)
        else:
            Log.error(self, "Unable to clean FastCGI cache", False)

    @expose(hide=True)
    def clean_opcache(self):
        pargs = self.app.pargs
        site_name = getattr(pargs, 'site_name', None)
        if site_name:
            domain = WODomain.validate(self, site_name.strip())
            info = getSiteInfo(self, domain)
            if not info or not info.php_version or not info.site_user:
                Log.error(
                    self,
                    "Site {0} does not have an isolated PHP-FPM instance".format(domain),
                    False,
                )
                return
            svc = service_name_for(domain, info.php_version)
            if WOService.is_active(self, svc):
                Log.info(self, "Cleaning OPcache for {0} via graceful reload".format(domain))
                WOService.reload_service(self, svc)
            else:
                Log.info(self, "PHP-FPM service {0} is not active".format(svc))
            return

        Log.info(self, "Cleaning OPcache across all isolated PHP-FPM instances")
        reloaded = WOPhpIsolation.reload_all_php_instances(self)
        if not reloaded:
            Log.info(self, "No active isolated PHP-FPM instances found")


def load(app):
    # register the plugin class.. this only happens if the plugin is enabled
    app.handler.register(WOCleanController)
    # register a hook (function) to run after arguments are parsed.
    app.hook.register('post_argument_parsing', wo_clean_hook)
