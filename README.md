<p align="center"><img src="https://raw.githubusercontent.com/rotchajunior/WordOps/main/logo.png" width="400" alt="WordOps" /></p>

<h2 align="center">WordOps — Per-Site Isolated PHP-FPM Fork (v4.0.0-alpha.1)</h2>

<p align="center">
<img src="https://img.shields.io/badge/release-v4.0.0--alpha.1-orange.svg" alt="Alpha Release">
<img src="https://img.shields.io/github/license/rotchajunior/WordOps.svg?cacheSeconds=86400" alt="MIT">
<img src="https://img.shields.io/github/last-commit/rotchajunior/WordOps/main.svg?cacheSeconds=86400" alt="Commits">
</p>

<p align="center">
  <a href="#key-features">Key Features</a> •
  <a href="#requirements">Requirements</a> •
  <a href="#installation">Installation</a> •
  <a href="#usage">Usage</a> •
  <a href="docs/PHP_ISOLATION.md">PHP Isolation Architecture</a> •
  <a href="#update--uninstall">Update &amp; Uninstall</a> •
  <a href="#license">License</a>
</p>

> **Alpha Release Notice (`4.0.0a1`):** This is the first alpha release of this WordOps fork featuring mandatory per-site `systemd` PHP-FPM isolation, kernel mount/proc sandboxing, and `cgroups v2` resource profiles. Always test on staging/lab servers before production migrations.

---

## Key Features

-   **Easy to install** : One step automated installer with migration from EasyEngine v3 support
-   **Fast deployment** : Fast and automated WordPress, Nginx, PHP, MySQL & Redis installation
-   **Custom Nginx build** : Nginx 1.30.4 - TLS v1.3 HTTP/3 QUIC & Brotli support
-   **Up-to-date** : PHP 7.4, 8.0, 8.1, 8.2, 8.3, 8.4 & 8.5 - MariaDB 11.4 LTS & Redis 7.0
-   **Per-site PHP-FPM isolation** : Every PHP/WordPress site runs under its own unprivileged Linux user (`wo_<slug>_<hash>`), dedicated `systemd` master PHP-FPM instance (`wo-phpX.Y-fpm@<site>.service`), isolated OPcache, kernel mount/proc namespaces, and cgroups v2 limits ([details](docs/PHP_ISOLATION.md))
-   **Secured** : Hardened WordPress security with strict Nginx location directives, zero shared `www-data` PHP pools, and non-root WP-CLI execution
-   **Powerful** : Optimized Nginx configurations with multiple cache backends support
-   **SSL** : Domain, Subdomain & Wildcard Let's Encrypt SSL certificates with DNS API support
-   **Modern** : Strong ciphers_suite, modern TLS protocols and HSTS support (Grade A+ on [ssllabs](https://www.ssllabs.com/ssltest/analyze.html?d=demo.wordops.eu&latest))
-   **Monitoring** : Live Nginx vhost traffic with ngx_vts_module and server monitoring with Netdata
-   **User Friendly** : WordOps dashboard with server status/monitoring and tools ([demo](https://demo.wordops.eu))
-   **Release cycle** : WordOps stable releases are published in June and December.

---

## Requirements

### Operating System

#### Officially Supported

-   Ubuntu 24.04 LTS (Noble) — systemd 255 / cgroups v2
-   Debian 12 (Bookworm) — systemd 252 / cgroups v2

#### Best-Effort (Not Officially Supported)

-   Ubuntu 22.04 LTS (Jammy) — may work, no official support
-   Debian 11 (Bullseye) — may work, no official support

> **Note:** Older distributions (Ubuntu 20.04, Debian 10, Raspbian) are not supported because per-site PHP-FPM isolation relies on modern `systemd` kernel sandboxing (`ProtectProc=invisible`, `TemporaryFileSystem` + `BindPaths`) and cgroups v2. There is no legacy shared `www-data` PHP pool mode.

### Hardware Recommendation

-   Designed for servers with **8 GB to 64 GB RAM** hosting medium and high-traffic sites (each site runs a dedicated PHP-FPM master and isolated OPcache). See [docs/PHP_ISOLATION.md](docs/PHP_ISOLATION.md) for resource profiles (`standard`, `high`, `ultra`) and tuning.

## Installation

### Quick Install (Recommended)

Run the installer as `root` (or with `sudo -E`) on any compatible **Ubuntu 24.04 LTS (Noble)** or **Debian 12 (Bookworm)** server (AMD64 or ARM64):

```bash
wget -qO wo https://raw.githubusercontent.com/rotchajunior/WordOps/main/install && sudo -E bash wo
```

Or using `curl`:

```bash
curl -fsSL https://raw.githubusercontent.com/rotchajunior/WordOps/main/install | sudo -E bash
```

### Non-Interactive / Unattended Install

Ideal for automated provisioning, cloud-init, or best-effort systems:

```bash
wget -qO wo https://raw.githubusercontent.com/rotchajunior/WordOps/main/install && sudo -E bash wo --force
```

### Install from a Local Git Clone

```bash
git clone https://github.com/rotchajunior/WordOps.git
cd WordOps
sudo -E bash install
```

### Installer Options

| Flag | Description |
| :--- | :--- |
| `-b, --branch <branch>` | Install from a specific Git branch (default: `main`) |
| `--repo <owner/repo>` | Override GitHub repository (default: `rotchajunior/WordOps`) |
| `--local` | Force installation from the local checkout (`./setup.py`) |
| `--force`, `-s`, `--silent` | Non-interactive install and bypass OS / systemd / cgroups v2 checks |
| `--purge`, `--uninstall` | Back up WordOps metadata and uninstall the `wo` CLI |

> **Installation log:** Detailed installer output is saved to `/var/log/wo/install.log`.

### Post-Install Quickstart

```bash
# Enable bash completion in the current session
bash -l

# Install the core web stack (example with PHP 8.3, 8.4, 8.5, Nginx, MariaDB, Redis, WP-CLI)
sudo wo stack install --nginx --php83 --php84 --php85 --mysql --wpcli --redis

# Create an isolated WordPress site with FastCGI cache, Let's Encrypt SSL, and a random admin username
# (avoid predictable usernames such as admin, administrador, or the site domain)
sudo wo site create example.com --wp --wpfc --php84 --user=x9k4m2p7q8v1 --email=ops@example.com -le

# Create a pure static HTML site (no PHP-FPM service spawned)
sudo wo site create static.example.com --html -le

# Inspect running isolated PHP-FPM services and site resource limits
sudo wo stack status
sudo wo site info example.com
sudo wo info --php
```

For full details on Linux user isolation, kernel sandboxing, resource profiles (`standard`, `high`, `ultra`), and WP-CLI execution, see [docs/PHP_ISOLATION.md](docs/PHP_ISOLATION.md).

## Usage

### Standard WordPress sites

```bash
wo site create example.com --wp                # install wordpress with default isolated PHP release (profile: standard)
wo site create example.com --wp --php84 --profile=high   # high-traffic / WooCommerce profile (50 children, 256M OPcache, 5G MemoryMax)
wo site create example.com --wpfc --profile=ultra        # dedicated/heavy profile (static 80 children, 512M OPcache, 10G MemoryMax)
wo site update example.com --profile=high --max-children=60 --memory-max=6G
wo clean --opcache example.com                 # gracefully flush OPcache for a single site without affecting neighbors
wo site create example.com --wpfc              # install wordpress + nginx fastcgi_cache
wo site create example.com --wpredis           # install wordpress + nginx redis_cache
wo site create example.com --wprocket          # install wordpress with WP-Rocket plugin
wo site create example.com --wpce              # install wordpress with Cache-enabler plugin
wo site create example.com --wpsc              # install wordpress with wp-super-cache plugin
```

### WordPress multisite with subdirectory

```bash
wo site create example.com --wpsubdir            # install wpmu-subdirectory without any page caching
wo site create example.com --wpsubdir --wpsc     # install wpmu-subdirectory with wp-super-cache plugin
wo site create example.com --wpsubdir --wpfc     # install wpmu-subdirectory + nginx fastcgi_cache
wo site create example.com --wpsubdir --wpredis  # install wpmu-subdirectory + nginx redis_cache
wo site create example.com --wpsubdir --wprocket # install wpmu-subdirectory + WP-Rocket plugin
wo site create example.com --wpsubdir --wpce     # install wpmu-subdirectory + Cache-Enabler plugin
```

### WordPress multisite with subdomain

```bash
wo site create example.com --wpsubdomain            # install wpmu-subdomain without any page caching
wo site create example.com --wpsubdomain --wpsc     # install wpmu-subdomain with wp-super-cache plugin
wo site create example.com --wpsubdomain --wpfc     # install wpmu-subdomain + nginx fastcgi_cache
wo site create example.com --wpsubdomain --wpredis  # install wpmu-subdomain + nginx redis_cache
wo site create example.com --wpsubdomain --wprocket # install wpmu-subdomain + WP-Rocket plugin
wo site create example.com --wpsubdomain --wpce     # install wpmu-subdomain + Cache-Enabler plugin
```

### Non-WordPress sites

```bash
wo site create example.com --html     # create example.com for static/html sites
wo site create example.com --php      # create example.com with [Current supported PHP release](https://endoflife.date/php)
wo site create example.com --php81      # create example.com with php 8.1 support
wo site create example.com --php82      # create example.com with php 8.2 support
wo site create example.com --php84      # create example.com with php 8.4 support
wo site create example.com --php85      # create example.com with php 8.5 support
wo site create example.com --mysql    # create example.com with php 8.2 & mysql support
wo site create example.com --mysql --php83   # create example.com with php 8.3 & mysql support
wo site create example.com --proxy=127.0.0.1:3000 #  create example.com with nginx as reverse-proxy
```

### Switch between PHP versions

```bash
wo site update example.com --php74 # switch to PHP 7.4
wo site update example.com --php80 # switch to PHP 8.0
wo site update example.com --php81 # switch to PHP 8.1
wo site update example.com --php82 # switch to PHP 8.2
wo site update example.com --php83 # switch to PHP 8.3
wo site update example.com --php84 # switch to PHP 8.4
wo site update example.com --php85 # switch to PHP 8.5
```

### Sites secured with Let's Encrypt

```bash
wo site create example.com --wp -le #  wordpress & letsencrypt
wo site create sub.example.com --wp -le # wordpress & letsencrypt subdomain
wo site create example.com --wp --letsencrypt --hsts # wordpress & letsencrypt with HSTS
wo site create example.com --wp -le=wildcard --dns=dns_cf # wordpress & wildcard SSL certificate with Cloudflare DNS API
```

## Update & Uninstall

### Update WordOps

```bash
sudo wo update          # Update from https://github.com/rotchajunior/WordOps (branch: main)
sudo wo update --force  # Force reinstall latest commit from main without prompt
```

### Uninstall WordOps CLI

```bash
wget -qO wo https://raw.githubusercontent.com/rotchajunior/WordOps/main/install && sudo bash wo --purge
```

## Support

If you feel there is a bug directly related to WordOps, or if you want to suggest new features for WordOps, feel free to open an issue.
For any other questions about WordOps or if you need support, please use the [Community Forum](https://community.wordops.net/).

## Contributing

If you'd like to contribute, please fork the repository and make changes as you'd like. Pull requests are warmly welcome.
There is no need to be a developer or a system administrator to contribute to WordOps project. You can still contribute by helping us to improve [WordOps documentation](https://github.com/WordOps/docs.wordops.net).
Otherwise, you can still contribute to the project by making a donation on [Ko-Fi](https://ko-fi.com/wordops).

## Sponsors

Thanks to our generous sponsors for supporting the development of WordOps:

| [Liquid Web](https://www.liquidweb.com/)                                                                                                               |
| ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| <a href="https://www.liquidweb.com/" target="_blank"><img src="https://docs.wordops.net/images/liquid-web.png" alt="Liquid Web logo" width="200"/></a> |

## Credits

-   Source : [EasyEngine](https://github.com/easyengine/easyengine)

Apps & Tools shipped with WordOps :

-   [Acme.sh](https://github.com/Neilpang/acme.sh)
-   [WP-CLI](https://github.com/wp-cli/wp-cli)
-   [Netdata](https://github.com/netdata/netdata)
-   [phpMyAdmin](https://www.phpmyadmin.net/)
-   [Composer](https://github.com/composer/composer)
-   [Adminer](https://www.adminer.org/)
-   [phpRedisAdmin](https://github.com/erikdubbelboer/phpRedisAdmin)
-   [opcacheGUI](https://github.com/amnuts/opcache-gui)
-   [eXtplorer](https://github.com/soerennb/extplorer)
-   [Webgrind](https://github.com/jokkedk/webgrind)
-   [MySQLTuner](https://github.com/major/MySQLTuner-perl)
-   [Fail2Ban](https://github.com/fail2ban/fail2ban)
-   [ClamAV](https://github.com/Cisco-Talos/clamav-devel)
-   [cheat.sh](https://github.com/chubin/cheat.sh)
-   [ProFTPd](https://github.com/proftpd/proftpd)
-   [Nginx-ultimate-bad-bot-blocker](https://github.com/mitchellkrogza/nginx-ultimate-bad-bot-blocker/)
-   [Nanorc](https://github.com/scopatz/nanorc)

Third-party debian packages shipped with WordOps :

-   [Nginx-wo by WordOps](https://build.opensuse.org/package/show/home:virtubox:WordOps/nginx)
-   [PHP by Ondřej Surý](https://launchpad.net/~ondrej/+archive/ubuntu/php)
-   [Redis](https://redis.io/docs/getting-started/installation/install-redis-on-linux/)

WordPress Cache Plugins supported by WordOps :

-   [Nginx-helper](https://github.com/rtCamp/nginx-helper)
-   [Cache-Enabler](https://github.com/keycdn/cache-enabler)
-   [Redis-object-cache](https://github.com/tillkruss/redis-cache)
-   [WP-Super-Cache](https://github.com/Automattic/wp-super-cache)
-   [WP-Rocket](https://github.com/wp-media/wp-rocket)

## License

-   [MIT](http://opensource.org/licenses/MIT) © [WordOps](https://wordops.net)
