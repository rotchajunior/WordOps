"""WordOps Service Manager"""
import subprocess

from wo.core.logging import Log


def _is_systemd_unit(service_name):
    return (
        service_name.startswith('wo-')
        or '@' in service_name
        or service_name.endswith('.service')
        or service_name.endswith('.target')
    )


class WOService():
    """Intialization for service"""
    def ___init__():
        pass

    def daemon_reload(self):
        """Reload systemd manager configuration."""
        retcode = subprocess.getstatusoutput('systemctl daemon-reload')
        if retcode[0] != 0:
            Log.debug(self, "{0}".format(retcode[1]))
            return False
        return True

    def enable_service(self, service_name, now=False):
        """Enable a systemd service (optionally starting it immediately)."""
        flag = '--now ' if now else ''
        cmd = 'systemctl enable {0}{1}'.format(flag, service_name)
        retcode = subprocess.getstatusoutput(cmd)
        if retcode[0] != 0:
            Log.debug(self, "{0}".format(retcode[1]))
            return False
        return True

    def disable_service(self, service_name, now=False):
        """Disable a systemd service (optionally stopping it immediately)."""
        flag = '--now ' if now else ''
        cmd = 'systemctl disable {0}{1}'.format(flag, service_name)
        retcode = subprocess.getstatusoutput(cmd)
        if retcode[0] != 0:
            Log.debug(self, "{0}".format(retcode[1]))
            return False
        return True

    def is_active(self, service_name):
        """Return True if systemd unit is currently active."""
        retcode = subprocess.getstatusoutput(
            'systemctl is-active --quiet {0}'.format(service_name)
        )
        return retcode[0] == 0

    def list_isolated_php_services(self, php_version=None):
        """List enabled or active WordOps isolated PHP-FPM site services."""
        pattern = (
            'wo-php{0}-fpm@*.service'.format(php_version)
            if php_version else 'wo-php*-fpm@*.service'
        )
        units = set()
        for cmd in (
            "systemctl list-unit-files '{0}' --no-legend --no-pager --state=enabled".format(pattern),
            "systemctl list-units '{0}' --no-legend --no-pager --all".format(pattern),
        ):
            rc, out = subprocess.getstatusoutput(cmd)
            if rc == 0 and out:
                for line in out.splitlines():
                    parts = line.strip().split()
                    if parts and '@' in parts[0] and not parts[0].endswith('@.service'):
                        units.add(parts[0])
        return sorted(units)

    def start_service(self, service_name):
        """
            start service
            Similar to `service xyz start` or `systemctl start xyz`
        """
        try:
            if service_name in ['nginx']:
                Log.wait(self, "Testing Nginx configuration ")
                # Check Nginx configuration before executing command
                sub = subprocess.Popen('nginx -t', stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, shell=True)
                output = sub.communicate()
                if 'emerg' not in str(output):
                    Log.valide(self, "Testing Nginx configuration ")
                    Log.wait(self, "Starting Nginx")
                    service_cmd = ('service {0} start'.format(service_name))
                    retcode = subprocess.getstatusoutput(service_cmd)
                    if retcode[0] == 0:
                        Log.valide(self, "Starting Nginx              ")
                        return True
                    else:
                        Log.failed(self, "Starting Nginx")
                else:
                    Log.failed(self, "Testing Nginx configuration ")
                    return False
            else:
                if _is_systemd_unit(service_name):
                    service_cmd = ('systemctl start {0}'.format(service_name))
                else:
                    service_cmd = ('service {0} start'.format(service_name))

                Log.info(self, "Start : {0:10}" .format(service_name), end='')
                retcode = subprocess.getstatusoutput(service_cmd)
                if retcode[0] == 0:
                    Log.info(self, "[" + Log.ENDC + Log.OKGREEN +
                             "OK" + Log.ENDC + Log.OKBLUE + "]")
                    return True
                else:
                    Log.debug(self, "{0}".format(retcode[1]))
                    Log.info(self, "[" + Log.FAIL +
                             "Failed" + Log.OKBLUE + "]")
                    return False
        except OSError as e:
            Log.debug(self, "{0}".format(e))
            Log.error(self, "\nFailed to start service   {0}"
                      .format(service_name))

    def stop_service(self, service_name):
        """
            Stop service
            Similar to `service xyz stop` or `systemctl stop xyz`
        """
        try:
            Log.info(self, "Stop  : {0:10}" .format(service_name), end='')
            if _is_systemd_unit(service_name):
                cmd = 'systemctl stop {0}'.format(service_name)
            else:
                cmd = 'service {0} stop'.format(service_name)
            retcode = subprocess.getstatusoutput(cmd)
            if retcode[0] == 0:
                Log.info(self, "[" + Log.ENDC + Log.OKGREEN + "OK" +
                         Log.ENDC + Log.OKBLUE + "]")
                return True
            else:
                Log.debug(self, "{0}".format(retcode[1]))
                Log.info(self, "[" + Log.FAIL + "Failed" + Log.OKBLUE + "]")
                return False
        except OSError as e:
            Log.debug(self, "{0}".format(e))
            Log.error(self, "\nFailed to stop service : {0}"
                      .format(service_name))

    def restart_service(self, service_name):
        """
            Restart service
            Similar to `service xyz restart` or `systemctl restart xyz`
        """
        try:
            if service_name in ['nginx']:
                Log.wait(self, "Testing Nginx configuration ")
                # Check Nginx configuration before executing command
                sub = subprocess.Popen('nginx -t', stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, shell=True)
                output, error_output = sub.communicate()
                if 'emerg' not in str(error_output):
                    Log.valide(self, "Testing Nginx configuration ")
                    Log.wait(self, "Restarting Nginx")
                    service_cmd = ('service {0} restart'.format(service_name))
                    retcode = subprocess.getstatusoutput(service_cmd)
                    if retcode[0] == 0:
                        Log.valide(self, "Restarting Nginx")
                        return True
                else:
                    Log.failed(self, "Testing Nginx configuration ")
                    return False
            else:
                if _is_systemd_unit(service_name):
                    service_cmd = ('systemctl restart {0}'.format(service_name))
                else:
                    service_cmd = ('service {0} restart'.format(service_name))
                Log.wait(self, "Restarting {0:10}".format(
                    service_name))
                retcode = subprocess.getstatusoutput(service_cmd)
                if retcode[0] == 0:
                    Log.valide(self, "Restarting {0:10}".format(
                        service_name))
                    return True
                else:
                    Log.debug(self, "{0}".format(retcode[1]))
                    Log.failed(self, "Restarting {0:10}".format(
                        service_name))
                    return False
        except OSError as e:
            Log.debug(self, "{0} {1}".format(e.errno, e.strerror))
            Log.error(self, "\nFailed to restart service : {0}"
                      .format(service_name))

    def reload_service(self, service_name):
        """
            Reload service
            Similar to `service xyz reload` or `systemctl reload xyz`
        """
        try:
            if service_name in ['nginx']:
                # Check Nginx configuration before executing command
                Log.wait(self, "Testing Nginx configuration ")
                sub = subprocess.Popen('nginx -t', stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, shell=True)
                output, error_output = sub.communicate()
                if 'emerg' not in str(error_output):
                    Log.valide(self, "Testing Nginx configuration ")
                    Log.wait(self, "Reloading Nginx")
                    service_cmd = ('service {0} reload'.format(service_name))
                    retcode = subprocess.getstatusoutput(service_cmd)
                    if retcode[0] == 0:
                        Log.valide(self, "Reloading Nginx")
                        return True
                    else:
                        Log.failed(self, "Testing Nginx configuration ")
                        return False
            else:
                if _is_systemd_unit(service_name):
                    service_cmd = ('systemctl reload {0}'.format(service_name))
                else:
                    service_cmd = ('service {0} reload'.format(service_name))
                Log.wait(self, "Reloading {0:10}".format(
                    service_name))
                retcode = subprocess.getstatusoutput(service_cmd)
                if retcode[0] == 0:
                    Log.valide(self, "Reloading {0:10}".format(
                        service_name))
                    return True
                else:
                    Log.debug(self, "{0}".format(retcode[1]))
                    Log.failed(self, "Reloading {0:10}".format(
                        service_name))
                    return False
        except OSError as e:
            Log.debug(self, "{0}".format(e))
            Log.error(self, "\nFailed to reload service {0}"
                      .format(service_name))

    def get_service_status(self, service_name):

        try:
            if _is_systemd_unit(service_name):
                return WOService.is_active(self, service_name)
            is_exist = subprocess.getstatusoutput('command -v {0}'
                                                  .format(service_name))
            if is_exist[0] == 0 or service_name in ['php7.2-fpm',
                                                    'php7.3-fpm',
                                                    'php7.4-fpm',
                                                    'php8.0-fpm',
                                                    'php8.1-fpm',
                                                    'php8.2-fpm',
                                                    'php8.3-fpm',
                                                    'php8.4-fpm',
                                                    'php8.5-fpm',
                                                    ]:
                retcode = subprocess.getstatusoutput('service {0} status'
                                                     .format(service_name))
                if retcode[0] == 0:
                    return True
                else:
                    Log.debug(self, "{0}".format(retcode[1]))
                    return False
            else:
                return False
        except OSError as e:
            Log.debug(self, "{0}{1}".format(e.errno, e.strerror))
            Log.error(self, "Unable to get services status of {0}"
                      .format(service_name))
            return False
