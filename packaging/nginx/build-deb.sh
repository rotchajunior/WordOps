#!/usr/bin/env bash
set -euo pipefail

# Build WordOps custom Nginx .deb packages with --with-compat and dynamic security modules:
#   - wargio/naxsi (ngx_http_naxsi_module.so + naxsi_core.rules)
#   - leev/ngx_http_geoip2_module (ngx_http_geoip2_module.so)
#   - All standard WordOps Nginx modules (brotli, headers-more, cache-purge, vts, srcache, redis, etc.)

NGINX_VERSION="${NGINX_VERSION:-1.30.9}"
NAXSI_REF="${NAXSI_REF:-1.8}"
GEOIP2_REF="${GEOIP2_REF:-3.4}"
CACHE_PURGE_REF="${CACHE_PURGE_REF:-4.0.2}"
VTS_REF="${VTS_REF:-v0.2.7}"
DISTRO_CODENAME="${DISTRO_CODENAME:-noble}"
PKG_ITERATION="${PKG_ITERATION:-1}"
OUT_DIR="${OUT_DIR:-/out}"
REPO_DIR="${REPO_DIR:-/workspace}"

ARCH="$(dpkg --print-architecture)"
PKG_VERSION="${NGINX_VERSION}-${PKG_ITERATION}wo~${DISTRO_CODENAME}"
WORK_DIR="/tmp/nginx-wo-build"
MOD_DIR="${WORK_DIR}/modules"

export DEBIAN_FRONTEND=noninteractive

echo "==> Building nginx-custom & nginx-wo ${PKG_VERSION} (${ARCH} / ${DISTRO_CODENAME})"
echo "    NAXSI=${NAXSI_REF} | GeoIP2=${GEOIP2_REF} | CachePurge=${CACHE_PURGE_REF} | VTS=${VTS_REF}"

apt-get update -qq
apt-get install -y -qq --no-install-recommends \
    build-essential ca-certificates cmake curl dpkg-dev fakeroot git \
    libbrotli-dev libmaxminddb-dev libpcre2-dev libssl-dev zlib1g-dev \
    python3 lsb-release >/dev/null

rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR" "$MOD_DIR" "$OUT_DIR"
cd "$WORK_DIR"

echo "==> Downloading Nginx ${NGINX_VERSION}"
curl -fsSL "https://nginx.org/download/nginx-${NGINX_VERSION}.tar.gz" -o "nginx-${NGINX_VERSION}.tar.gz"
tar -xzf "nginx-${NGINX_VERSION}.tar.gz"

clone_mod() {
    local url="$1"
    local dest="$2"
    local ref="${3:-}"
    local extra="${4:-}"
    if [ -n "$ref" ]; then
        git clone --depth=1 --branch "$ref" $extra "$url" "${MOD_DIR}/${dest}"
    else
        git clone --depth=1 $extra "$url" "${MOD_DIR}/${dest}"
    fi
}

echo "==> Cloning Nginx modules"
clone_mod "https://github.com/wargio/naxsi.git" "naxsi" "$NAXSI_REF" "--recurse-submodules"
clone_mod "https://github.com/leev/ngx_http_geoip2_module.git" "ngx_http_geoip2_module" "$GEOIP2_REF"
clone_mod "https://github.com/nginx-modules/ngx_cache_purge.git" "ngx_cache_purge" "$CACHE_PURGE_REF"
clone_mod "https://github.com/vozlt/nginx-module-vts.git" "nginx-module-vts" "$VTS_REF"
clone_mod "https://github.com/vision5/ngx_devel_kit.git" "ngx_devel_kit"
clone_mod "https://github.com/openresty/set-misc-nginx-module.git" "set-misc-nginx-module"
clone_mod "https://github.com/openresty/headers-more-nginx-module.git" "headers-more-nginx-module"
clone_mod "https://github.com/openresty/echo-nginx-module.git" "echo-nginx-module"
clone_mod "https://github.com/openresty/memc-nginx-module.git" "memc-nginx-module"
clone_mod "https://github.com/openresty/srcache-nginx-module.git" "srcache-nginx-module"
clone_mod "https://github.com/openresty/redis2-nginx-module.git" "redis2-nginx-module"
clone_mod "https://github.com/osokin/ngx_http_redis.git" "ngx_http_redis"
clone_mod "https://github.com/yaoweibin/ngx_http_substitutions_filter_module.git" "ngx_http_substitutions_filter_module"
clone_mod "https://github.com/google/ngx_brotli.git" "ngx_brotli" "" "--recurse-submodules"

echo "==> Building static brotli libraries for ngx_brotli"
mkdir -p "${MOD_DIR}/ngx_brotli/deps/brotli/out"
cd "${MOD_DIR}/ngx_brotli/deps/brotli/out"
cmake -DCMAKE_BUILD_TYPE=Release \
    -DBUILD_SHARED_LIBS=OFF \
    -DCMAKE_C_FLAGS="-Ofast -flto -funroll-loops -ffunction-sections -fdata-sections -fPIC" \
    -DCMAKE_CXX_FLAGS="-Ofast -flto -funroll-loops -ffunction-sections -fdata-sections -fPIC" \
    -DCMAKE_INSTALL_PREFIX=./installed ..
cmake --build . --config Release --target brotlienc -j"$(nproc)"

cd "${WORK_DIR}/nginx-${NGINX_VERSION}"

echo "==> Configuring Nginx ${NGINX_VERSION}"
./configure \
    --with-cc-opt="-g -O2 -fstack-protector-strong -Wformat -Werror=format-security -fPIC -D_FORTIFY_SOURCE=2" \
    --with-ld-opt="-Wl,-z,relro -Wl,-z,now -fPIC" \
    --prefix=/usr/share/nginx \
    --sbin-path=/usr/sbin/nginx \
    --modules-path=/usr/lib/nginx/modules \
    --conf-path=/etc/nginx/nginx.conf \
    --http-log-path=/var/log/nginx/access.log \
    --error-log-path=/var/log/nginx/error.log \
    --lock-path=/var/lock/nginx.lock \
    --pid-path=/run/nginx.pid \
    --http-client-body-temp-path=/var/lib/nginx/body \
    --http-fastcgi-temp-path=/var/lib/nginx/fastcgi \
    --http-proxy-temp-path=/var/lib/nginx/proxy \
    --http-scgi-temp-path=/var/lib/nginx/scgi \
    --http-uwsgi-temp-path=/var/lib/nginx/uwsgi \
    --build="WordOps Nginx-wo (NAXSI ${NAXSI_REF} + GeoIP2 ${GEOIP2_REF})" \
    --with-compat \
    --with-debug \
    --with-pcre-jit \
    --with-file-aio \
    --with-threads \
    --with-http_ssl_module \
    --with-http_v2_module \
    --with-http_v3_module \
    --with-http_stub_status_module \
    --with-http_realip_module \
    --with-http_auth_request_module \
    --with-http_addition_module \
    --with-http_gunzip_module \
    --with-http_gzip_static_module \
    --with-http_mp4_module \
    --with-http_sub_module \
    --with-http_slice_module \
    --with-http_dav_module \
    --with-http_flv_module \
    --with-stream \
    --with-stream_ssl_module \
    --with-stream_realip_module \
    --with-stream_ssl_preread_module \
    --add-module="${MOD_DIR}/ngx_devel_kit" \
    --add-module="${MOD_DIR}/set-misc-nginx-module" \
    --add-module="${MOD_DIR}/headers-more-nginx-module" \
    --add-module="${MOD_DIR}/ngx_cache_purge" \
    --add-module="${MOD_DIR}/echo-nginx-module" \
    --add-module="${MOD_DIR}/ngx_http_substitutions_filter_module" \
    --add-module="${MOD_DIR}/memc-nginx-module" \
    --add-module="${MOD_DIR}/srcache-nginx-module" \
    --add-module="${MOD_DIR}/ngx_http_redis" \
    --add-module="${MOD_DIR}/redis2-nginx-module" \
    --add-module="${MOD_DIR}/nginx-module-vts" \
    --add-module="${MOD_DIR}/ngx_brotli" \
    --add-dynamic-module="${MOD_DIR}/naxsi/naxsi_src" \
    --add-dynamic-module="${MOD_DIR}/ngx_http_geoip2_module"

echo "==> Compiling Nginx + dynamic modules"
make -j"$(nproc)"

echo "==> Staging nginx-custom package"
STAGE="${WORK_DIR}/pkg-nginx-custom"
rm -rf "$STAGE"
mkdir -p \
    "${STAGE}/DEBIAN" \
    "${STAGE}/usr/sbin" \
    "${STAGE}/usr/lib/nginx/modules" \
    "${STAGE}/usr/share/nginx/html" \
    "${STAGE}/etc/nginx/conf.d" \
    "${STAGE}/etc/nginx/common" \
    "${STAGE}/etc/nginx/upstreams" \
    "${STAGE}/etc/nginx/sites-available" \
    "${STAGE}/etc/nginx/sites-enabled" \
    "${STAGE}/etc/nginx/modules-available" \
    "${STAGE}/etc/nginx/modules-enabled" \
    "${STAGE}/etc/nginx/naxsi" \
    "${STAGE}/etc/logrotate.d" \
    "${STAGE}/lib/systemd/system" \
    "${STAGE}/var/log/nginx" \
    "${STAGE}/var/lib/nginx/body" \
    "${STAGE}/var/lib/nginx/fastcgi" \
    "${STAGE}/var/lib/nginx/proxy" \
    "${STAGE}/var/lib/nginx/scgi" \
    "${STAGE}/var/lib/nginx/uwsgi"

install -m 0755 objs/nginx "${STAGE}/usr/sbin/nginx"
install -m 0644 objs/ngx_http_naxsi_module.so "${STAGE}/usr/lib/nginx/modules/ngx_http_naxsi_module.so"
install -m 0644 objs/ngx_http_geoip2_module.so "${STAGE}/usr/lib/nginx/modules/ngx_http_geoip2_module.so"

# Module loader configs
cat > "${STAGE}/etc/nginx/modules-available/50-mod-http-naxsi.conf" << 'EOF'
load_module /usr/lib/nginx/modules/ngx_http_naxsi_module.so;
EOF
cat > "${STAGE}/etc/nginx/modules-available/50-mod-http-geoip2.conf" << 'EOF'
load_module /usr/lib/nginx/modules/ngx_http_geoip2_module.so;
EOF
ln -s ../modules-available/50-mod-http-naxsi.conf "${STAGE}/etc/nginx/modules-enabled/50-mod-http-naxsi.conf"
ln -s ../modules-available/50-mod-http-geoip2.conf "${STAGE}/etc/nginx/modules-enabled/50-mod-http-geoip2.conf"

# NAXSI core, blocking, and whitelist rules from wargio/naxsi
cp -a "${MOD_DIR}/naxsi/naxsi_rules/." "${STAGE}/etc/nginx/naxsi/"
chmod -R u=rwX,go=rX "${STAGE}/etc/nginx/naxsi"

# Standard Nginx config files
install -m 0644 conf/mime.types "${STAGE}/etc/nginx/mime.types"
install -m 0644 conf/fastcgi_params "${STAGE}/etc/nginx/fastcgi_params"
install -m 0644 conf/fastcgi.conf "${STAGE}/etc/nginx/fastcgi.conf"
install -m 0644 conf/scgi_params "${STAGE}/etc/nginx/scgi_params"
install -m 0644 conf/uwsgi_params "${STAGE}/etc/nginx/uwsgi_params"
install -m 0644 html/index.html "${STAGE}/usr/share/nginx/html/index.html"
install -m 0644 html/50x.html "${STAGE}/usr/share/nginx/html/50x.html"

cat > "${STAGE}/etc/nginx/proxy_params" << 'EOF'
proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
proxy_set_header X-Forwarded-Proto $scheme;
EOF

cat > "${STAGE}/etc/nginx/nginx.conf" << 'EOF'
user www-data;
worker_processes auto;
pid /run/nginx.pid;
include /etc/nginx/modules-enabled/*.conf;

events {
    worker_connections 1024;
}

http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    sendfile on;
    keepalive_timeout 65;
    include /etc/nginx/conf.d/*.conf;
    include /etc/nginx/sites-enabled/*;
}
EOF

cat > "${STAGE}/lib/systemd/system/nginx.service" << 'EOF'
[Unit]
Description=A high performance web server and a reverse proxy server (WordOps Nginx-wo)
Documentation=man:nginx(8)
After=network-online.target remote-fs.target nss-lookup.target
Wants=network-online.target

[Service]
Type=forking
PIDFile=/run/nginx.pid
ExecStartPre=/usr/sbin/nginx -t -q -g 'daemon on; master_process on;'
ExecStart=/usr/sbin/nginx -g 'daemon on; master_process on;'
ExecReload=/usr/sbin/nginx -g 'daemon on; master_process on;' -s reload
ExecStop=-/sbin/start-stop-daemon --quiet --stop --retry QUIT/5 --pidfile /run/nginx.pid
TimeoutStopSec=5
KillMode=mixed

[Install]
WantedBy=multi-user.target
EOF

cat > "${STAGE}/etc/logrotate.d/nginx" << 'EOF'
/var/log/nginx/*.log {
    daily
    missingok
    rotate 14
    compress
    delaycompress
    notifempty
    create 0640 www-data adm
    sharedscripts
    prerotate
        if [ -d /etc/logrotate.d/httpd-prerotate ]; then \
            run-parts /etc/logrotate.d/httpd-prerotate; \
        fi
    endscript
    postrotate
        invoke-rc.d nginx rotate >/dev/null 2>&1 || [ ! -f /run/nginx.pid ] || kill -USR1 $(cat /run/nginx.pid)
    endscript
}
EOF

# Determine exact libssl runtime package for this distro (libssl3t64 on Ubuntu 24.04 vs libssl3 on Debian 12)
if dpkg -s libssl3t64 >/dev/null 2>&1; then
    SSL_DEP="libssl3t64"
else
    SSL_DEP="libssl3"
fi

cat > "${STAGE}/DEBIAN/conffiles" << 'EOF'
/etc/nginx/nginx.conf
/etc/nginx/mime.types
/etc/nginx/fastcgi_params
/etc/nginx/fastcgi.conf
/etc/nginx/scgi_params
/etc/nginx/uwsgi_params
/etc/nginx/proxy_params
/etc/nginx/modules-available/50-mod-http-naxsi.conf
/etc/nginx/modules-available/50-mod-http-geoip2.conf
/etc/logrotate.d/nginx
EOF

cat > "${STAGE}/DEBIAN/control" << EOF
Package: nginx-custom
Version: ${PKG_VERSION}
Section: httpd
Priority: optional
Architecture: ${ARCH}
Maintainer: WordOps Fork <apt@rotchajunior.github.io>
Depends: libc6, libpcre2-8-0, ${SSL_DEP}, zlib1g, libmaxminddb0
Provides: nginx, httpd
Conflicts: nginx-core, nginx-full, nginx-light, nginx-extras, nginx-ee
Replaces: nginx-core, nginx-full, nginx-light, nginx-extras, nginx-ee, nginx-common
Description: WordOps custom Nginx ${NGINX_VERSION} with dynamic NAXSI & GeoIP2 modules
 Custom Nginx ${NGINX_VERSION} compiled with --with-compat, HTTP/3 QUIC, Brotli,
 FastCGI/Redis caching, VTS, Headers-More, and dynamic security modules:
 wargio/naxsi (${NAXSI_REF}) and ngx_http_geoip2_module (${GEOIP2_REF}).
EOF

cat > "${STAGE}/DEBIAN/postinst" << 'EOF'
#!/bin/sh
set -e
mkdir -p /var/lib/nginx/body /var/lib/nginx/fastcgi /var/lib/nginx/proxy \
         /var/lib/nginx/scgi /var/lib/nginx/uwsgi /var/log/nginx /var/cache/nginx
chown -R www-data:adm /var/lib/nginx /var/log/nginx /var/cache/nginx || true
chmod 0750 /var/log/nginx || true

if [ -d /run/systemd/system ]; then
    systemctl daemon-reload >/dev/null 2>&1 || true
    systemctl enable nginx.service >/dev/null 2>&1 || true
    if systemctl is-active --quiet nginx.service; then
        nginx -t >/dev/null 2>&1 && systemctl reload nginx.service >/dev/null 2>&1 || true
    fi
fi
exit 0
EOF

cat > "${STAGE}/DEBIAN/prerm" << 'EOF'
#!/bin/sh
set -e
if [ "$1" = "remove" ] && [ -d /run/systemd/system ]; then
    systemctl stop nginx.service >/dev/null 2>&1 || true
    systemctl disable nginx.service >/dev/null 2>&1 || true
fi
exit 0
EOF

cat > "${STAGE}/DEBIAN/postrm" << 'EOF'
#!/bin/sh
set -e
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload >/dev/null 2>&1 || true
fi
exit 0
EOF

chmod 0755 "${STAGE}/DEBIAN/postinst" "${STAGE}/DEBIAN/prerm" "${STAGE}/DEBIAN/postrm"

fakeroot dpkg-deb --build "$STAGE" "${OUT_DIR}/nginx-custom_${PKG_VERSION}_${ARCH}.deb"

echo "==> Staging nginx-wo metapackage"
META="${WORK_DIR}/pkg-nginx-wo"
rm -rf "$META"
mkdir -p "${META}/DEBIAN"
cat > "${META}/DEBIAN/control" << EOF
Package: nginx-wo
Version: ${PKG_VERSION}
Section: httpd
Priority: optional
Architecture: ${ARCH}
Maintainer: WordOps Fork <apt@rotchajunior.github.io>
Depends: nginx-custom (= ${PKG_VERSION})
Description: WordOps Nginx metapackage (depends on nginx-custom with NAXSI & GeoIP2)
 Metapackage installing WordOps nginx-custom with dynamic NAXSI WAF and GeoIP2 modules.
EOF

fakeroot dpkg-deb --build "$META" "${OUT_DIR}/nginx-wo_${PKG_VERSION}_${ARCH}.deb"

echo "==> Running CI smoke tests on built .deb packages"
dpkg -i "${OUT_DIR}/nginx-custom_${PKG_VERSION}_${ARCH}.deb" "${OUT_DIR}/nginx-wo_${PKG_VERSION}_${ARCH}.deb" || apt-get install -f -y -qq
nginx -V 2>&1 | grep -q -- "--with-compat"
test -f /usr/lib/nginx/modules/ngx_http_naxsi_module.so
test -f /usr/lib/nginx/modules/ngx_http_geoip2_module.so
test -f /etc/nginx/naxsi/naxsi_core.rules

cat > /tmp/naxsi-smoke.conf << 'EOF'
user www-data;
worker_processes 1;
pid /tmp/nginx-smoke.pid;
include /etc/nginx/modules-enabled/*.conf;
events { worker_connections 128; }
http {
    include /etc/nginx/mime.types;
    include /etc/nginx/naxsi/naxsi_core.rules;
    vhost_traffic_status_zone;
    more_clear_headers Server;
    more_clear_headers X-Powered-By;
    brotli on;
    server {
        listen 127.0.0.1:18089;
        location / {
            SecRulesEnabled;
            LibInjectionSql;
            LibInjectionXss;
            DeniedUrl "/RequestDenied";
            CheckRule "$SQL >= 8" BLOCK;
            CheckRule "$XSS >= 8" BLOCK;
            return 200 "OK\n";
        }
        location /RequestDenied {
            internal;
            return 403;
        }
    }
}
EOF
nginx -t -c /tmp/naxsi-smoke.conf

# Live request smoke test: clean request -> 200, SQLi -> 403, XSS -> 403
nginx -c /tmp/naxsi-smoke.conf
trap 'nginx -c /tmp/naxsi-smoke.conf -s stop 2>/dev/null || true' EXIT
sleep 0.5
CODE_OK=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:18089/")
CODE_SQLI=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:18089/?id=1%27%20UNION%20SELECT%201,2,3--")
CODE_XSS=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:18089/?q=%3Cscript%3Ealert(1)%3C/script%3E")
echo "Smoke test HTTP codes: clean=${CODE_OK} sqli=${CODE_SQLI} xss=${CODE_XSS}"
[ "$CODE_OK" = "200" ]
[ "$CODE_SQLI" = "403" ]
[ "$CODE_XSS" = "403" ]
nginx -c /tmp/naxsi-smoke.conf -s stop
trap - EXIT

if [ -f "${REPO_DIR}/tests/nginx-script-regression.py" ]; then
    echo "==> Running WordOps nginx-script-regression.py"
    python3 "${REPO_DIR}/tests/nginx-script-regression.py"
fi

echo "==> Build & smoke tests succeeded! Output packages:"
ls -lh "${OUT_DIR}"/*.deb
