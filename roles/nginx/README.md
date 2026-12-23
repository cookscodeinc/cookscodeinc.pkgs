# [nginx](https://nginx.org/) (`nginx`)

HTTP web server and reverse proxy, installed from the distribution's packages. The role writes `nginx.conf` and one
file per site passed in `nginx_sites`, checks the whole configuration with `nginx -t` before nginx loads it, and keeps
nginx running. Which sites a host serves is decided in the inventory, not in the role.

## Features

* **Distribution package** through `cookscodeinc.utils.pkg_manager`.
* **Sites from the inventory:** each entry of `nginx_sites` becomes `<name>.conf` in the OS family's site folder
  (Debian/Ubuntu: `sites-available`, enabled by a link in `sites-enabled`; EL: `conf.d`; Arch: `/etc/nginx/sites`).
  A site the role wrote earlier and that is no longer listed is removed. Every file the role writes starts with
  `# Managed by cookscodeinc.pkgs.nginx`; site files without that line are never replaced or removed.
* **Site types:** static folders with directory listings, reverse proxies (WebSocket upgrade optional), redirects,
  PHP through FastCGI, and locations limited to listed client addresses (everyone else gets 403).
* **Several locations per site** (`locations`), for example a public folder with a few files inside it that only one
  subnet may read.
* **Checked before loading:** `nginx -t` runs on every run; nginx reloads only when the files changed. When nginx
  refuses the configuration, the run stops, a running nginx keeps the one it has, and the role leaves the note
  `/etc/nginx/.cookscodeinc-reload-pending`. The next run that passes reloads nginx and removes the note.

## Supported systems

Debian, Ubuntu, EL 8/9 and Arch Linux. OS-specific names (packages, service, worker user, site folders, module
includes) are in `vars/<os_family>.yml`.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `nginx_state` | str | `present` installs and configures; `absent` removes nginx and keeps every file under `/etc/nginx`; `teardown` also removes the site files the role wrote. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `nginx_debug` | bool | Display the requested state and the site names. | `false` |
| `nginx_top_level_domain` | str | Top-level domain component. | `"com"` |
| `nginx_second_level_domain` | str | Second-level domain component. | `"example"` |
| `nginx_domain_name` | str | Domain appended to a site's `server_name` that has no dot. | `"{{ nginx_second_level_domain }}.{{ nginx_top_level_domain }}"` |
| `nginx_remove_default_site` | bool | Remove the package's own example site (Debian's `sites-enabled/default`). | `true` |
| `nginx_main_config` | dict | Global `nginx.conf` settings: `worker_processes`, `pid`, `error_log`, `events` (`worker_connections`, `multi_accept`) and `http` (`sendfile`, `tcp_nopush`, `ssl_protocols`, `gzip`, `access_log`). | see `defaults/main.yml` |
| `nginx_sites` | list | Sites (below). | `[]` |

### Site keys

| Key | Meaning | Default |
| :--- | :--- | :--- |
| `name` | File name, `a-z 0-9 . _ -`. Required and unique. | |
| `server_name` | `_` (catch-all) or a name with a dot as given; otherwise `<name>.<nginx_domain_name>`. | `_` |
| `listen` | Port. | `80` |
| `root` | Folder served by static locations. | `/var/www/html` |
| `location_path` | Path of the single location. | `/` |
| `autoindex`, `autoindex_exact_size`, `autoindex_localtime` | Directory listings (`on` / `off`). | `on`, `off`, `on` |
| `proxy_pass`, `is_websocket`, `append_port` | Reverse proxy target, WebSocket upgrade, keep the port in `Host`. | |
| `restricted`, `allowed_ips` / `allowed_subnet` | Only the listed clients; everyone else gets 403. | |
| `redirect_target`, `redirect_code` | Redirect. | code `301` |
| `fastcgi_pass` | PHP through FastCGI (socket or address). | `unix:/run/php/php-fpm.sock` |
| `locations` | Several locations instead of the single one; each has `location_path` and the location keys above. | |

## States

- `present`: installs the package, writes `nginx.conf` and the sites, removes sites the role wrote that are no longer
  listed (and the package's example site), checks the configuration and keeps nginx started and enabled.
- `absent`: stops nginx and removes the program with the packages that came with it (on Debian and Ubuntu `nginx`,
  `nginx-core` and `nginx-common`). Every file under `/etc/nginx` stays, so installing again uses them.
- `teardown`: the same, and removes the site files and links the role wrote. Site files without the role's marker,
  `nginx.conf`, the package's own files under `/etc/nginx` and web content (site roots such as `/var/www`) stay. The
  packages are removed, not purged: on Debian and Ubuntu a purge may delete all of `/etc/nginx`, other people's
  site files included.

## Example Playbook

```yaml
- name: Web server
  hosts: web_servers
  become: true
  roles:
    - role: cookscodeinc.pkgs.nginx
      vars:
        nginx_second_level_domain: "example"
        nginx_sites:
          - name: "cockpit"
            server_name: "cockpit"
            proxy_pass: "https://127.0.0.1:9090"
            is_websocket: true
          - name: "files"
            server_name: "_"
            root: "/var/www/html"
            locations:
              - location_path: "/pub/"
                autoindex: "on"
              - location_path: "~ ^/pub/private/"
                restricted: true
                allowed_ips: ["192.0.2.0/24"]
```

## Requirements

- `cookscodeinc.utils` (`pkg_manager`).
- Ansible 2.10 or later.

## Testing

- `tests/test_nginx_role.py` checks the `tasks/preflight` checks run before every state (`01_state`, `02_inputs`) and
  the numbered `tasks/configure` steps (`01_main_config` to `03_check`), renders the sites (static, proxy, restricted
  locations, server names) and checks the OS-family vars and the package steps through `pkg_manager`.
- `tests/test_nginx_role_run.py` runs the role with real Ansible in a scratch folder: `present`, a repeat that changes
  nothing, a site taken off the list, a configuration `nginx -t` refuses, `absent` and `teardown`. The package, the
  service and the nginx program are stand-ins there.
- `tests/test_role_pattern.py` checks the role pattern (OS-family vars, `tasks/state/*`).
- `molecule test -s runtime` installs it on a disposable target.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
