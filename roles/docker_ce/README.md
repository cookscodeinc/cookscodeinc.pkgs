# [Docker-CE](https://docs.docker.com/engine/install/debian/) (`docker_ce`)

Docker Engine is an open source containerization technology for building and containerizing your applications. Docker Engine acts as a client-server application with:

* A server with a long-running daemon process dockerd.
* APIs which specify interfaces that programs can use to talk to and instruct the Docker daemon.
* A command line interface (CLI) client docker.

## Features

* **Complete Lifecycle Management:** Supports both provisioning (`present`) and clean structural removal (`absent`) of the Docker runtime and storage roots.
* **Granular Access Control:** Automatically manages the `docker` system group and safely appends designated non-root users.
* **Modern CLI Tooling:** Includes options to deploy official Docker Compose V2 and Docker Buildx plugins.
* **Defensive Runtime Defaults:** Provisions log rotation caps (`max-size: 50m`, `max-file: 3`), enables `live-restore` for uninterrupted daemon upgrades, and disables the high-latency `userland-proxy`.
* **Deep Dictionary Extensibility:** Provides a `docker_ce_config_custom` dictionary hook to recursively inject custom `daemon.json` settings without requiring template changes.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| **`docker_ce_state`** | Structural installation state (`present` or `absent`). Setting this to `absent` purges packages and storage assets. | `"present"` |
| **`docker_ce_users`** | A declarative list of local system accounts that will be added to the managed `docker` system group. | `[{"name": "{{ ansible_user \| default(ansible_user_id) }}"}]` |
| **`docker_ce_manage_group`** | Toggles whether the role ensures the foundational `docker` system group is actively declared and maintained. | `true` |
| **`docker_ce_download_url`** | The primary upstream URL base path used to fetch docker repository files. | `https://download.docker.com` |
| **`docker_ce_replace_other_docker`** | Debian, Ubuntu and Red Hat: replace another Docker that is installed, such as `docker.io` (see "A machine that already has another Docker"). With `false` the role stops before it changes anything. | `false` |
| **`docker_ce_replace_other_storage`** | Go on where a running engine holds containers, images or volumes that Docker would not show any more (see "Containers that would go out of sight"). With `false` the role stops before it changes anything. | `false` |
| **`docker_ce_install_compose`** | Controls whether the role installs the Docker Compose v2 CLI plugin package. With `false` the package manager can still bring it along as a recommended package of Docker CE. | `true` |
| **`docker_ce_install_buildx`** | Controls whether the role installs the Docker Buildx CLI plugin package, in the same way. | `true` |
| **`docker_ce_manage_config`** | Master switch to determine if the role renders and manages the main `/etc/docker/daemon.json` configuration file. | `true` |
| **`docker_ce_data_root`** | Absolute directory path on the host node where images, containers, and volumes persist. | `"/var/lib/docker"` |
| **`docker_ce_storage_driver`** | Storage execution driver utilized by the kernel to stitch container root filesystems. | `"overlay2"` |
| **`docker_ce_storage_opts`** | Custom parameter flags passed directly to backing file storage layers. | `[]` |
| **`docker_ce_log_driver`** | Target standard stdout/stderr logging driver used to intercept and persist container outputs. | `"json-file"` |
| **`docker_ce_log_opts`** | Key-value options enforcing log rotation caps to block container log disk exhaustion. | `{"max-size": "50m", "max-file": "3"}` |
| **`docker_ce_live_restore`** | Keeps running containers alive and responsive during Docker daemon updates and service restarts. | `true` |
| **`docker_ce_iptables`** | Enables automatic injection of Docker netfilter firewall routing rules into kernel tables. | `true` |
| **`docker_ce_ip_forward`** | Enforces Linux sysctl packet forwarding rules to bridge network traffic cleanly. | `true` |
| **`docker_ce_userland_proxy`** | Toggles user-space proxy routing. Disabling optimizes network latency and throughput. | `false` |
| **`docker_ce_default_address_pools`** | Subnet pools allocated dynamically when creating user-defined bridge networks. | `[]` |
| **`docker_ce_dns_servers`** | Static upstream DNS nameservers provided to newly spawned containers. | `[]` |
| **`docker_ce_dns_search`** | DNS search domains appended to container name resolution queries. | `[]` |
| **`docker_ce_registry_mirrors`** | Upstream registry mirrors queried prior to hitting default public registries. | `[]` |
| **`docker_ce_insecure_registries`** | Custom private registry endpoints exempt from strict TLS verification. | `[]` |
| **`docker_ce_metrics_addr`** | Network host/socket address exposing Prometheus-compatible runtime metrics. | `""` |
| **`docker_ce_experimental`** | Enables experimental daemon features and command sets. | `false` |
| **`docker_ce_config_custom`** | Free-form dictionary merged recursively into the generated `daemon.json` file. | `{}` |
| **`docker_ce_cleanup`** | Installs the daily cleanup timer `cookscodeinc-docker-cleanup` (see "Daily cleanup"); `false` removes it. | `true` |
| **`docker_ce_cleanup_interval`** | How often the cleanup runs (systemd time span). | `"1d"` |
| **`docker_ce_cleanup_build_cache_age`** | Build cache older than this is removed. | `"72h"` |
| **`docker_ce_cleanup_containers`** | Also remove stopped containers older than `docker_ce_cleanup_container_age`. Off by default. | `false` |
| **`docker_ce_cleanup_container_age`** | Age for the stopped-container step. | `"24h"` |
| **`docker_ce_cleanup_docker_cli`** | Docker CLI the cleanup service runs. | `"/usr/bin/docker"` |
| **`docker_ce_cleanup_unit_dir`** | Where the cleanup units are installed. | `"/etc/systemd/system"` |

## A machine that already has another Docker

This role does not replace another Docker engine by itself. On Debian and Ubuntu, when `docker.io`, `docker-compose`,
`docker-compose-v2`, `docker-buildx` or `podman-docker` is installed, it stops before it changes anything and says so.
Every role that brings in `docker_ce` stops there too.

`docker_ce_replace_other_docker: true` allows it. Set it for the one machine and not for all of them, in the inventory:

```yaml
# host_vars/host.example.com.yml
docker_ce_replace_other_docker: true
```

After the exchange it changes nothing any more and can go again. What happens then:

- The order is: set up Docker's repository, let apt read it, then one call of apt that fetches Docker CE, removes the other
  packages (`docker-doc` too) and installs Docker CE. A repository or a download that fails leaves the old Docker in place and
  running. Only an error while the packages themselves are exchanged can leave the machine between the two.
- Running containers stop with the old engine. With the new one those start again whose restart policy says so (`always`,
  `unless-stopped`); the others stay stopped. They stop and start a second time when the role's `daemon.json` differs from
  the one that was there, because the new engine is restarted for it.
- Images, containers and volumes stay in `/var/lib/docker`, the folder of both engines. The new engine shows them only when it
  uses the same folder and the same storage driver, and this role writes both into `daemon.json`: `docker_ce_data_root` and
  `docker_ce_storage_driver` (`overlay2`, which is what Docker before version 29 uses). Where they differ, the role stops:
  see "Containers that would go out of sight".
- `/etc/docker/daemon.json` is written by this role; what was in it goes (`docker_ce_manage_config`).
- The command `docker-compose` (version 1, or the distribution's version 2) goes with its package; Docker CE has
  `docker compose`. Scripts and units that call the old name have to be changed.
- The distribution's `containerd` and `runc` go too, because Docker's `containerd.io` takes the place of both. Where Podman
  uses `runc`, apt can put `crun` in its place. Configuration files that are there already (`/etc/default/docker`,
  `/etc/containerd/config.toml`) stay as they are.
- Docker 29 answers only programs that speak version 1.44 of its interface or newer. A container that uses the engine's
  socket, such as an older reverse proxy or dashboard, may have to be updated, or `docker_ce_config_custom` gets
  `min-api-version: "1.24"`.

`docker-doc` alone stops nothing and stays. A machine without any Docker gets Docker CE as before.

**Not asked on Debian and Ubuntu:** a machine that has the distribution's `containerd` or `runc` for something else, such as
Podman, and none of the packages named above. Docker CE takes the place of both there, also with `false`.

### On Red Hat and its relatives

The same setting decides. With `false` the role stops when one of these is installed:

- another Docker: `docker`, `docker-client`, `docker-client-latest`, `docker-common`, `docker-latest`,
  `docker-latest-logrotate`, `docker-logrotate`, `docker-engine`, `docker-engine-selinux`, `docker-selinux`, `moby-engine` or
  `podman-docker`;
- `containerd` or `runc`, which Podman or another program can be using. Docker's `containerd.io` takes the place of both.

What happens with `true`:

- The repository is `docker_ce_download_url` with Docker's folder for the system (`rhel`, `centos`, `fedora`, `rocky`,
  `alma`, `oracle`). It is written to `/etc/yum.repos.d/docker-ce.repo`, the file Docker's own instructions make; what was in
  that file goes.
- One transaction of dnf fetches Docker CE, takes off everything that conflicts with it, also packages that need `runc`, and
  installs it. When it fails, the machine's packages are as they were. What is left of the list above goes after it.
- This part is tested against stand-ins for dnf and rpm, not on a Red Hat machine.

## Containers that would go out of sight

An engine shows only what lies in its own folder and was made with its own storage driver. This role writes both into
`daemon.json`. Before it installs Docker CE, or finishes an installation, it asks an engine that runs for its two values. When
one differs and the engine holds a container, an image or (another folder) a volume, the role stops before it changes
anything. It says how many there are and what the engine uses. The usual case is a Docker 29 that began with an empty folder:
it uses containerd's store, which it calls `overlayfs`, and the role's default is `overlay2`.

| What you want | Set |
| :--- | :--- |
| Keep them | What the message says, for this machine and for good: `docker_ce_storage_driver`, `docker_ce_data_root`, and for `overlayfs` the feature below |
| Keep them, and write `daemon.json` yourself | `docker_ce_manage_config: false` |
| Go on without them | `docker_ce_replace_other_storage: true`, for one run |

- Without them means: Docker does not list them any more and their containers do not run. The data stays on the disk and takes
  its room; an engine that gets the old driver and folder back lists them again.
- Keeping them was tried with `overlay2` and `overlayfs`. For another storage driver the message says that you save what you
  need first.
- containerd's store needs both of these. In a folder that also holds data of `overlay2`, Docker 29 does not start with the
  driver alone ("driver not supported: overlayfs"):

```yaml
docker_ce_storage_driver: "overlayfs"
docker_ce_config_custom:
  features:
    containerd-snapshotter: true
```

- An engine that is stopped or does not answer is not asked and stops nothing. The role does not start it to look.
- A machine whose installation came to its end is not asked either.

## A machine that already has Docker's repository

apt accepts one entry for a repository, not two with different key files. On Debian and Ubuntu, before it installs Docker, the
role looks for other entries of the repository it sets up (`docker_ce_download_url`), in `/etc/apt/sources.list` and in the
`.list` and `.sources` files of `/etc/apt/sources.list.d`:

| Where the other entry is | What the role does |
| :--- | :--- |
| A file with nothing but entries of Docker's repository, such as the `docker.list` of Docker's own instructions | Removes the file, comments and all; the role's own `docker-ce.sources` takes its place. |
| A file that has entries of other repositories too, or `/etc/apt/sources.list` | Stops before it changes anything and names the file and the line. Remove that entry and run the role again. |

- A machine on which both entries are there already, so that apt says "The list of sources could not be read", is repaired
  the same way by the next run.
- The key file of the other entry stays (`/etc/apt/keyrings/docker.asc`, for example): the role did not make it.
- When the repository cannot be used after that, the role stops. The other entry is gone by then, no package was removed, and
  the next run goes on from there.
- Where Docker CE is installed already, the role leaves the entry it came from alone, unless its own is there too.

## An engine that does not run

A Docker that was removed can leave its `docker.socket` behind, open for systemd but without its file, and then no engine
starts ("no sockets found via socket activation"). When the engine is not up after the installation, the role puts the old
socket and the failed starts away and starts it again. Every run ends with a look at the service: one that failed stops the
run with a sentence. On a machine that had Docker CE before, an engine that somebody stopped is left alone.

## A run that broke off

Right before the role touches the first package it writes `/etc/docker/.installation-unfinished`, and it removes the file when
the packages, the users and `daemon.json` are done. A run that ends in between, because a download failed or the connection
was lost, leaves the file, and the next run goes through the installation again: it adds what is missing, starts the engine,
and restarts it only when `daemon.json` changes. On Debian and Ubuntu it first lets dpkg finish the packages it was cut off
in, whichever they are, because apt installs nothing before that. `absent` and `teardown` remove the file.

One moment is not covered: a run that is cut off after `daemon.json` is written and before the engine is restarted for it.
The next run sees the file as it should be and restarts nothing; the engine reads it at its next start.

The package starts the engine before the role has written `daemon.json`, so between the two runs that engine can have
another store than the role sets. When somebody used it, the next run stops: see "Containers that would go out of sight".

Docker CE without that file is left as it is: its `daemon.json` or the lack of one, its plugins, and an engine that
somebody stopped. An installation that an older version of this role did not finish has no such file, and the role cannot tell
it from an engine that was set up by hand. It does not guess, because a new `daemon.json` restarts the engine and, with
another storage driver, hides its images and containers. The sign of such a machine: Docker CE is installed and
`/etc/docker/daemon.json` is missing.

Installed means all packages of Docker CE. A machine that has only `containerd.io` gets the others.

## Daily cleanup

While `docker_ce_state` is `present`, every run keeps the timer `cookscodeinc-docker-cleanup`, also on hosts where
Docker was installed before (the install steps are skipped there; the timer is not). Each run of the service:

| Step | Command | Removes |
| :--- | :--- | :--- |
| 1 (only when `docker_ce_cleanup_containers`) | `docker container prune --force --filter until=<docker_ce_cleanup_container_age>` | Stopped containers older than the age |
| 2 | `docker image prune --force` | Dangling (untagged) images only |
| 3 | `docker builder prune --force --filter until=<docker_ce_cleanup_build_cache_age>` | Build cache older than the age |

Running containers, tagged images and volumes are never touched. Stopped containers are kept by default because one
can hold data someone still wants; turn step 1 on for hosts where stopped containers are always disposable.
`absent` and `teardown` remove the timer.

## Example Playbooks

### 1. Standard Production Deployment

Installs Docker CE, enables Buildx and Compose plugins, adds the deployment user to the `docker` group, and applies standard log-capping defaults.

```yaml
- name: Deploy Docker CE Container Runtime
  hosts: container_hosts
  become: true
  roles:
    - role: cookscodeinc.pkgs.docker_ce
      vars:
        docker_ce_users:
          - name: "deploy"
          - name: "admin"
        docker_ce_dns_servers:
          - "1.1.1.1"
          - "8.8.8.8"
```

### 2. Custom Data Path with Registry Mirror & Metrics

Configures Docker to run its storage root on a dedicated NVMe array, connects to an internal harbor registry, and exposes Prometheus metrics.

```yaml
- name: Deploy Docker CE with Custom Storage and Monitoring
  hosts: compute_nodes
  become: true
  roles:
    - role: cookscodeinc.pkgs.docker_ce
      vars:
        docker_ce_data_root: "/mnt/fast-storage/docker"
        docker_ce_metrics_addr: "127.0.0.1:9323"
        docker_ce_experimental: true
        docker_ce_registry_mirrors:
          - "https://domain.com"
        docker_ce_storage_driver: "overlayfs" # containerd's store; with overlay2 beside it Docker 29 does not start
        docker_ce_config_custom:
          features:
            containerd-snapshotter: true
```

### 3. Decommissioning / Clean Purge

Stops services, cleans up systemd unit files, and completely removes Docker CE packages.

```yaml
- name: Remove Docker Runtime
  hosts: legacy_hosts
  become: true
  roles:
    - role: cookscodeinc.pkgs.docker_ce
      vars:
        docker_ce_state: "absent"
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--
helpful links:
[download](https://download.docker.com/linux/)
-->
