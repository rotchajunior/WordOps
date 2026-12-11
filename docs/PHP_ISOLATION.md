# Isolamento de PHP-FPM por Site

Este fork do WordOps substitui os pools PHP-FPM compartilhados (`www-data`) por **instâncias master PHP-FPM dedicadas e isoladas por site via `systemd`**, desenhadas para servidores de **8 GB a 64 GB de RAM** executando sites de médio e grande tráfego.

> **Sem modo legado:** todos os sites PHP/WordPress são provisionados exclusivamente no modo isolado. Os serviços padrão do APT (`phpX.Y-fpm.service`) ficam desabilitados.

---

## Matriz de Sistemas Operacionais

| Sistema Operacional | Suporte | Observações |
| :--- | :--- | :--- |
| **Ubuntu 24.04 LTS (Noble)** | **Oficialmente suportado** | systemd 255, cgroups v2 nativo |
| **Debian 12 (Bookworm)** | **Oficialmente suportado** | systemd 252, cgroups v2 nativo |
| Ubuntu 22.04 LTS (Jammy) | Best-effort (*sem suporte oficial*) | Pode funcionar, mas não possui suporte oficial |
| Debian 11 (Bullseye) | Best-effort (*sem suporte oficial*) | Pode funcionar, mas não possui suporte oficial |
| Versões anteriores (Ubuntu 20.04, Debian 10, etc.) | Não suportado | Sem garantias de cgroups v2 / `ProtectProc=invisible` |

---

## Arquitetura de Segurança e Performance

### 1. Usuários Linux e Permissões
* Cada site PHP/WordPress recebe um usuário de sistema próprio `wo_<slug>_<hash>` (`/usr/sbin/nologin`, senha bloqueada, membro do grupo `wo-sites`).
* **Sem acesso SSH/SFTP:** os usuários `wo_*` e `wo-admin` pertencem ao grupo `wo-sites`, bloqueado via `/etc/ssh/sshd_config.d/99-wo-isolation.conf` (`DenyGroups wo-sites`).
* **Nenhum usuário de site pertence ao grupo `www-data`.**
* Estrutura de permissões em `/var/www/<site>`:
  * `/var/www/<site>` — `root:<site_user>` (`0751`): permite travessia controlada sem que o site crie/renomeie diretórios irmãos.
  * `/var/www/<site>/htdocs` — `<site_user>:www-data` (`2750` diretórios com `setgid`, `0640` arquivos): gravável pelo PHP/WP-CLI e somente leitura para o Nginx (`www-data`).
  * `/var/www/<site>/wp-config.php` — `<site_user>:<site_user>` (`0600`): inacessível até para o `www-data`.
  * `/var/www/<site>/tmp` e `sessions` — `<site_user>:<site_user>` (`0700`): temporários e sessões privados por site.
  * `/var/www/<site>/conf/nginx` e `conf/nginx-wo` — `root:www-data` (`0750`/`0640`): o site não pode ler nem adulterar regras Nginx.
  * `/var/www/<site>/conf/php` — `root:<site_user>` (`0750`/`0640`): o PHP-FPM lê `php-fpm.conf` e `php.ini`, mas não pode modificá-los.
  * `/var/www/<site>/logs/php` — `<site_user>:<site_user>` (`0750`): logs isolados do PHP-FPM (`php-fpm-error.log`, `php-fpm-slow.log`, `php-error.log`).
* **Painel `:22222`:** roda em serviço dedicado `wo-php-admin.service` com usuário `wo-admin` (fora do grupo `www-data`), sem acesso aos sites em `/var/www/`.
* **FastCGI Cache:** `/var/run/nginx-cache` é restrito a `0700 www-data:www-data` e o endpoint `/purge/` aceita apenas requisições de `127.0.0.1`/`::1`.

### 2. Sandboxing de Kernel (`systemd`) + Performance (`realpath_cache` e OPcache)
Cada site executa `wo-php<X.Y>-fpm@<site>.service` de forma **100% não-privilegiada** (master e workers rodam como `User=<site_user>`, com `CapabilityBoundingSet=` vazio):

* **Mount namespace:** `ProtectSystem=strict`, `ProtectHome=true`, `PrivateTmp=true`, `TemporaryFileSystem=/var/www:ro` e `BindPaths=/var/www/%i`. Um site comprometido não enxerga nenhum outro diretório em `/var/www/`.
* **Processos isolados:** `ProtectProc=invisible` e `ProcSubset=pid` impedem enumeração de processos de outros sites em `/proc`.
* **`realpath_cache` ativo:** como o isolamento de filesystem é garantido pelo kernel, o `open_basedir` é removido — reativando o `realpath_cache` do PHP (`4096K`, TTL `600s`) e reduzindo milhares de syscalls `lstat()` por requisição WordPress.
* **OPcache exclusivo por site:** deploy ou `opcache_reset()` em um site nunca afeta os vizinhos.
* **Upstreams Nginx com `keepalive`:** cada site possui `/etc/nginx/upstreams/<site>.conf` apontando para `/run/php-wo/<site>/php-fpm.sock` (diretório `0750 <site_user>:www-data`), preservando `fastcgi_keep_conn`.

### 3. Restrição de E-mail Local (`NoNewPrivileges=true`)
Todas as instâncias isoladas rodam com `NoNewPrivileges=true`. Isso bloqueia propositalmente binários setuid/setgid como `sendmail`/`postdrop`.

> **Recomendação obrigatória em produção:** configure envio de e-mails no WordPress via **SMTP autenticado** ou API transacional (ex: FluentSMTP, WP Mail SMTP, SES, Postmark, Mailgun).

---

## Perfis de Recursos (`--profile`) e cgroups v2

O perfil padrão é definido em `/etc/wo/wo.conf` (`[isolation] profile = standard`).

| Perfil | `pm` | `max_children` | `start / min / max_spare` | OPcache (`mem / interned / files`) | `MemoryHigh / MemoryMax` | `CPUWeight` | `TasksMax` | `keepalive` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`standard`** | `dynamic` | `20` | `4 / 2 / 8` | `128M / 16M / 15000` | `1536M / 2048M` | `100` | `128` | `8` |
| **`high`** | `dynamic` | `50` | `10 / 6 / 20` | `256M / 32M / 25000` | `4096M / 5120M` | `300` | `256` | `16` |
| **`ultra`** | `static` | `80` | — | `512M / 64M / 40000` | `8192M / 10240M` | `500` | `512` | `32` |

### Exemplos de Uso

```bash
# Criar site WordPress com perfil padrão (standard)
wo site create exemplo.com --wp --wpfc --php84

# Criar loja WooCommerce com perfil high
wo site create loja.com --wp --wpredis --php84 --profile=high

# Criar site com perfil ultra e overrides pontuais
wo site create portal.com --wp --wpfc --php84 --profile=ultra --max-children=100 --memory-max=12G

# Alterar apenas perfil/recursos de um site existente (sem afetar outros sites)
wo site update exemplo.com --profile=high --opcache-mem=384 --cpu-weight=400

# Trocar versão PHP com validação prévia e rollback automático
wo site update exemplo.com --php84

# Limpar OPcache de um único site (graceful reload)
wo clean --opcache exemplo.com

# Inspecionar usuário isolado, serviço systemd e limites cgroups do site
wo site info exemplo.com

# Ver status e consumo de memória de todas as instâncias isoladas
wo info --php
wo stack status --php
```

---

## WP-CLI Seguro

O WordOps executa todos os comandos `wp` via `runuser -u <site_user>` (sem `--allow-root`), usando a versão de PHP do próprio site (`WP_CLI_PHP`) e diretório de cache isolado em `/var/www/<site>/tmp/.wp-cli/cache`.

Para executar WP-CLI manualmente como administrador:
```bash
sudo runuser -u <site_user> -- env HOME=/var/www/<site>/tmp wp --path=/var/www/<site>/htdocs plugin list
```

---

## Atualizações de Segurança do PHP (`apt upgrade`)

Como os serviços legados `phpX.Y-fpm.service` ficam desabilitados, o hook `/etc/apt/apt.conf.d/99wo-php-reload` executa `/usr/local/sbin/wo-php-reload-all` automaticamente após pacotes APT serem atualizados, fazendo `systemctl reload` graceful em todas as instâncias `wo-php*-fpm@*.service` e `wo-php-admin.service` ativas.
