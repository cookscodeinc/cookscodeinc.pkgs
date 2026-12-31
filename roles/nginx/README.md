# [nginx](https://nginx.org/) (`nginx`)

HTTP web server and reverse proxy, installed from the distribution's packages. The role writes `nginx.conf` and one
file per site passed in `nginx_sites`, checks the whole configuration with `nginx -t` before nginx loads it, and keeps
nginx running. Which sites a host serves is decided in the inventory, not in the role.

## Features

* **Distribution package** through `cookscodeinc.utils.pkg_manager`.
* **Sites from the inventory:** each entry of `nginx_sites` becomes `<name>.conf` in the OS family's site folder
  (Debian/Ubuntu: `sites-available`, enabled by a link in `sites-enabled`; EL: `conf.d`; Arch: `/etc/nginx/sites`).
  A site the role wrote earlier and that is no longer listed is removed.
* **`nginx.conf` is always the role's, and the one it replaces is kept.** When a run writes other content, the file that
  was there stays beside it as `/etc/nginx/nginx.conf.<number>.<date>@<time>~`: the package's own on the first run,
  afterwards an older one of the role or one that somebody changed by hand. nginx does not read these copies, and no
  state of the role removes them; deleting old ones is up to you.
* **Other people's sites stay.** Every file the role writes starts with `# Managed by cookscodeinc.pkgs.nginx`. A site
  file whose first line is another one, and a link that points at another file, is never replaced or removed. When a
  listed site has the name of such a file or link, the run stops before it changes anything and names it.
* **No link is left pointing at nothing.** nginx refuses its whole configuration when a link it includes has no file any
  more. When `present` or `teardown` would remove a site file of the role and somebody made another link to it (in
  `conf.d` or in the site folder nginx reads), the run stops before it changes anything and names the link.
* **Site types:** static folders with directory listings, reverse proxies (WebSocket upgrade optional), redirects and
  PHP through FastCGI, each for everyone or only for listed client addresses (everyone else gets 403; redirects
  cannot be limited).
* **Several locations per site** (`locations`), for example a public folder with a few files inside it that only one
  subnet may read.
* **Checked before loading:** `nginx -t` runs on every run; nginx reloads only when the files changed. When nginx
  refuses the configuration, the run stops and a running nginx keeps the one it has.
* **No forgotten reload:** from its first write until `nginx -t` has passed, a run keeps the note
  `/etc/nginx/.cookscodeinc-reload-pending`. A run that stops in between leaves it there, and the next run that passes
  reloads nginx and removes it.

## Supported systems

Debian, Ubuntu, EL 8/9 and Arch Linux. OS-specific names (packages, service, worker user, site folders, module
includes) are in `vars/<os_family>.yml`.

**EL and Arch Linux are unproven:** their names come from the packages' own descriptions, and the role has never run on
such a machine. On both, the package manager may set a changed `nginx.conf` aside when it removes nginx (`.rpmsave`,
`.pacsave`); the next `present` writes a new one.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `nginx_state` | str | `present` installs and configures; `absent` removes nginx and keeps every file under `/etc/nginx`; `teardown` also removes the site files and links the role made. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `nginx_debug` | bool | Display the requested state and the site names. | `false` |
| `nginx_top_level_domain` | str | Top-level domain component. | `"com"` |
| `nginx_second_level_domain` | str | Second-level domain component. | `"example"` |
| `nginx_domain_name` | str | Domain appended to a site's `server_name` that has no dot. | `"{{ nginx_second_level_domain }}.{{ nginx_top_level_domain }}"` |
| `nginx_remove_default_site` | bool | Disable the package's own example site: remove Debian's link `sites-enabled/default`. The file it points at stays, and so does a plain file of that name. | `true` |
| `nginx_main_config` | dict | Global `nginx.conf` settings: `worker_processes`, `pid`, `error_log`, `events` (`worker_connections`, `multi_accept`) and `http` (`sendfile`, `tcp_nopush`, `ssl_protocols`, `gzip`, `access_log`). | see `defaults/main.yml` |
| `nginx_sites` | list | Sites (below). | `[]` |

### Site keys

| Key | Meaning | Default |
| :--- | :--- | :--- |
| `name` | File name, `a-z 0-9 . _ -`. Required and unique. | |
| `server_name` | `_` (catch-all) or a name with a dot as given; otherwise `<name>.<nginx_domain_name>`. | `_` |
| `listen` | Port. | `80` |
| `root` | Folder the site's files and PHP programs are in. Not used by a site that is one proxy or one redirect. | `/var/www/html` |
| `location_path` | Path of the single location, or of an entry of `locations` (required there). Not used by a site with `fastcgi_pass`. | `/` |
| `autoindex`, `autoindex_exact_size`, `autoindex_localtime` | Directory listings (`on` / `off`). | `on`, `off`, `on` |
| `proxy_pass`, `is_websocket`, `append_port` | Reverse proxy target, WebSocket upgrade, keep the port in `Host`. | |
| `restricted`, `allowed_ips` (list) and / or `allowed_subnet` | Only the listed clients; everyone else gets 403 (below). | |
| `redirect_target`, `redirect_code` | Redirect. | code `301` |
| `fastcgi_pass` | PHP through FastCGI, a socket (`unix:/run/php/php-fpm.sock`) or an address. On a site: files ending in `.php` run, all others are served as files. In an entry of `locations`: everything under its `location_path` goes to PHP, so give a pattern such as `~ \.php$`. | |
| `locations` | Several locations instead of the single one. Each has `location_path` and may have every key of this table except `name`, `server_name`, `listen`, `root` and `locations`. | |

A site without `locations`, and each entry of `locations`, has at most one of `proxy_pass`, `redirect_target` and
`fastcgi_pass`; without any of them it serves files.

### Client limits

- **On a site**, `restricted` covers everything the site answers: files, PHP, the proxy and every entry of `locations`.
  An entry with its own `restricted` uses its own clients instead of the site's; no entry can open itself again.
- **In an entry of `locations`**, it covers what nginx answers from that entry. nginx prefers a pattern (`~ ...`) to a
  plain path, takes the first pattern that fits, and looks at no pattern under a `^~ ...` path. So in a site with
  patterns, write the limited entries as patterns too and list them before the open ones:

```yaml
nginx_sites:
  - name: "app"
    server_name: "app"
    root: "/srv/app"
    locations:
      - location_path: "/"
        autoindex: "off"
      - location_path: "~ ^/admin/.*\\.php$"
        fastcgi_pass: "unix:/run/php/php-fpm.sock"
        restricted: true
        allowed_ips: ["192.0.2.0/24"]
      - location_path: "~ ^/admin/"
        restricted: true
        allowed_ips: ["192.0.2.0/24"]
      - location_path: "~ \\.php$"
        fastcgi_pass: "unix:/run/php/php-fpm.sock"
```

The role refuses these before it changes anything, with the site's name, instead of writing a site that is more open
than its settings:

- a key that is not in the table above, such as `restrict` or `allowed_ip`, or one that an entry of `locations`
  cannot have;
- `restricted` without clients, and clients without `restricted`;
- `redirect_target` in a site or location that is restricted: nginx answers a redirect before it looks at the client's
  address, so everyone would get it;
- `proxy_pass`, `redirect_target` or `fastcgi_pass` on a site that has `locations`, or two of them in one place;
- a limited plain path in a site with patterns, and a limited pattern listed after an open one or beside an open
  `^~` path.

## States

- `present`: installs the package, writes `nginx.conf` and the sites, removes sites the role wrote that are no longer
  listed (and the link to the package's example site), checks the configuration and keeps nginx started and enabled.
- `absent`: stops nginx and removes the program with the packages that came with it: `nginx`, `nginx-core` and
  `nginx-common` on Debian and Ubuntu, `nginx` and `nginx-core` on EL, `nginx` on Arch Linux. It does so whoever
  installed them. On Debian and Ubuntu every nginx needs `nginx-common`, so another one such as `nginx-extras` goes
  too. Every file under `/etc/nginx` stays, so installing again uses them.
- `teardown`: the same, and removes the site files the role wrote and the links that point at them. Everything else
  stays: other site files and links, `nginx.conf` and its copies, the package's own files under `/etc/nginx` and web
  content (site roots such as `/var/www`). The packages are removed, not purged: on Debian and Ubuntu a purge may
  delete all of `/etc/nginx`, other people's site files included.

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

- `tests/test_nginx_role.py` checks the `tasks/preflight` checks run before every state (`01_state` to
  `03_site_files`) and the numbered `tasks/configure` steps (`01_main_config` to `03_check`), renders the sites (static,
  proxy, restricted locations, server names) and checks the OS-family vars, the package steps through `pkg_manager` and
  that the table of site keys above, `defaults/main.yml` and the template have the keys of `vars/main.yml`.
- `tests/test_nginx_role_run.py` runs the role with real Ansible in a scratch folder: `present`, a repeat that changes
  nothing, a site taken off the list, client limits written or refused, unknown keys, somebody else's files and links,
  the copy of a replaced `nginx.conf`, a configuration `nginx -t` refuses, a run that is killed half-way, `absent` and
  `teardown`. The package, the service (which answers only to root), the nginx program and `sudo` are stand-ins there.
- `tests/test_role_pattern.py` checks the role pattern (OS-family vars, `tasks/state/*`).
- `molecule test -s runtime` installs it on a disposable target.

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
