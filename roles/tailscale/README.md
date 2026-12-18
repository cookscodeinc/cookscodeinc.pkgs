# Tailscale

[Tailscale](https://tailscale.com/) is a zero-config, mesh VPN service that simplifies secure connectivity between devices, regardless of their physical location or network complexity. It is built on the WireGuard protocol for high-performance, end-to-end encryption.

## Role Variables

| Variable | Default Value | Type | Choices | Description |
| :--- | :--- | :--- | :--- | :--- |
| `tailscale_state` | `present` | String | `present`, `absent`, `teardown` | Controls the target package and engine state. |
| `tailscale_repo_url` | `https://tailscale.com/install.sh` | String | *Valid URL* | Remote endpoint utilized for fetching the official shell installation helper. |
| `tailscale_port` | `41641` | Integer | *Any Valid UDP* | The port used for direct, encrypted peer-to-peer communication. |
| `tailscale_daemon_extra_flags` | `""` | String | *Custom Arguments* | Configurations inserted directly into the system `/etc/default/tailscaled` file. |
| `tailscale_accept_dns` | `false` | Boolean | `true`, `false` | Accepts or rejects split-horizon Tailscale MagicDNS rules. Keeping this `false` prevents broken internal Kerberos SPN lookups. |
| `tailscale_hostname` | `""` | String | *Custom String* | Overrides the hostname listed inside your Tailscale account machines list. |
| `tailscale_advertise_exit_node` | `false` | Boolean | `true`, `false` | When true, enables this machine to act as a public exit proxy gateway. |
| `tailscale_advertise_routes` | `[]` | List | Strings (CIDR Blocks) | Instructs Tailscale to behave as a subnet router for the specified private local networks. |
| `tailscale_auth_key` | `null` | String | *Auth Token* | Pre-auth key, used only when the machine is not on the tailnet yet; passed through a root-only file, never on the command line. |
| `tailscale_login_server` | `""` | String | *URL* | Control server to sign in to. Empty: Tailscale's own. For the company tailnet: the Headscale URL. |
| `tailscale_accept_routes` | `false` | Boolean | `true`, `false` | Use subnet routes other machines advertise. |
| `tailscale_up_timeout` | `60s` | String | *Duration* | How long `tailscale up` waits to come up on the tailnet before failing (it otherwise waits forever when the control server is unreachable). |
| `tailscale_up_extra_flags` | `""` | String | *Custom Arguments* | Additional runtime flags appended directly onto `tailscale up`. |
| `tailscale_no_logs` | `false` | Boolean | `true`, `false` | Starts the daemon with `--no-logs-no-support`: no logs or metrics go to Tailscale. |
| `tailscale_enable_ssh` | `false` | Boolean | `true`, `false` | Runs a production-hardened Tailscale SSH service controlled by your main Tailnet ACL. |

## How a run treats a machine

1. Installs Tailscale and writes `/etc/default/tailscaled` (restarting the daemon first if it changed), then makes
   sure the daemon runs.
2. Reads whether the machine is on the tailnet (entry point `status`): running, and signed in to
   `tailscale_login_server`.
3. **Not on the tailnet:** joins with `tailscale up --login-server=... --auth-key=file:<root-only temp file>` and the
   settings below, removes the key file whatever happens, and checks the daemon reports `Running`. A machine set to
   another control server (Tailscale's own, or an older address) is moved with `--force-reauth`; it leaves that
   tailnet. Without a key it
   only says the machine was not joined.
4. **Already on the tailnet:** no key is needed. Settings (accept DNS and routes, exit node, routes, SSH, hostname)
   are applied with `tailscale set` only when the daemon's current settings differ, so a second run changes nothing.

## Joining the company tailnet (Headscale)

Each machine joins with its own **single-use** key, made only when it needs one (owner decision 2026-12-11):

```yaml
- name: "Is this machine on the tailnet?"
  ansible.builtin.include_role:
    name: "cookscodeinc.pkgs.tailscale"
    tasks_from: "status"
  vars:
    tailscale_login_server: "https://headscale.example.com"

- name: "A one-time join key from Headscale"
  ansible.builtin.include_role:
    name: "cookscodeinc.docker.headscale"
    tasks_from: "client_join_key"
    apply:
      delegate_to: "{{ groups['docker_headscale_servers'] | first }}"
  when: not tailscale_joined | bool

- name: "Install, join and configure"
  ansible.builtin.include_role:
    name: "cookscodeinc.pkgs.tailscale"
  vars:
    tailscale_login_server: "https://headscale.example.com"
    tailscale_auth_key: "{{ headscale_client_join_key | default(omit) }}"
```

Routes and exit nodes a machine advertises still need approval in Headscale before other machines use them.

### Configuration Examples

#### Example 1: Automated Node Join (Exit Node enabled)

```yaml
tailscale_state: present
tailscale_auth_key: "tskey-auth-k123456CNTRL-abcdefg"
tailscale_advertise_exit_node: true
tailscale_accept_routes: true
```

#### Example 2: Subnet Router & Bastion Node

```yaml
tailscale_state: present
tailscale_auth_key: "tskey-auth-k123456CNTRL-abcdefg"
tailscale_hostname: "prod-us-east-gateway"
tailscale_enable_ssh: true
tailscale_advertise_routes:
  - "10.100.0.0/16"
  - "192.168.50.0/24"
```

#### Example 3: Disables MagicDNS handling explicitly so target machines don't lose local domain controller record tracking

```yaml
tailscale_state: present
tailscale_auth_key: "tskey-auth-k123456CNTRL-abcdefg"
tailscale_accept_dns: false
tailscale_no_logs: true
```

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--
Authors Notes:

# Done 2026-12-11: server and client settings are role variables (tailscale_advertise_exit_node,
# tailscale_advertise_routes, tailscale_accept_routes); the notes below are the old sketch.

``` shell
# 2. Server-specific execution rules
- name: Configure Server Specifics (Exit Node & Subnet Routing)
    ansible.builtin.command: >
    tailscale up
    --auth-key={{ tailscale_authkey }}
    --advertise-exit-node
    --advertise-routes=192.168.1.0/24
    --reset
    when: "'servers' in group_names"
    notify: Save tailscale state

# 3. Client-specific execution rules
- name: Configure Client Specifics
    ansible.builtin.command: >
    tailscale up
    --auth-key={{ tailscale_authkey }}
    --accept-routes=true
    --reset
    when: "'clients' in group_names"
```

-->
