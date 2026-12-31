# certbot

Trusted Let's Encrypt certificates obtained with the **DNS-01 challenge on Cloudflare**. The challenge only needs a
TXT record in the zone, so it works for a server nobody can reach from the internet (an internal proxy on a VPN) and
for a public front that answers on very few paths. Wildcards work too. Renewal runs on the distribution's own
`certbot` timer.

## What it does

`certbot_state: present`

1. Installs `certbot` and `python3-certbot-dns-cloudflare` (Debian, Ubuntu, Fedora; EPEL on RHEL-like systems).
2. Stores the Cloudflare token root-only (`/etc/letsencrypt/cookscodeinc-cloudflare.ini`, 0600) for the plugin.
3. Gets each certificate in `certbot_certificates` (kept until it is due for renewal; a changed domain list is
   expanded into the same certificate name).
4. Installs `certbot_deploy_hook` as a renewal deploy hook and runs it once after a new certificate.
5. Enables the renewal timer.

`absent` stops renewing (timer, token and hook go; the certificates and packages stay, so a server using them keeps
working until they expire). `teardown` also deletes the listed certificates and removes the packages.

## Security

- Give the token only **Zone > DNS > Edit** and **Zone > Zone > Read**, on only the zones you list. Supply it from
  encrypted inventory. It is never logged.
- The private keys stay in `/etc/letsencrypt/live/<name>/` with certbot's own permissions (root only).

## Role Variables

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| **`certbot_state`** | `string` | `"present"` | `present`, `absent` or `teardown` (see above). |
| **`certbot_email`** | `string` | `""` | ACME account contact (expiry warnings). |
| **`certbot_certificates`** | `list` | `[]` | `{name, domains}` per certificate. |
| **`certbot_dns_cloudflare_api_token`** | `string` | `""` | Zone DNS Edit token (no_log). |
| **`certbot_dns_propagation_seconds`** | `int` | `30` | Wait before validation. |
| **`certbot_staging`** | `bool` | `false` | Staging service while trying a setup. |
| **`certbot_key_type`** | `string` | `"ecdsa"` | `ecdsa` or `rsa`. |
| **`certbot_deploy_hook`** | `string` | `""` | Command run after issue or renewal. |

## Example

```yaml
- hosts: web
  become: true
  roles:
    - role: cookscodeinc.pkgs.certbot
      vars:
        certbot_email: "admin@example.com"
        certbot_certificates:
          - name: "internal"
            domains: ["*.internal.example.com"]
        certbot_dns_cloudflare_api_token: "{{ vault_cloudflare_dns_token }}"
        certbot_deploy_hook: "docker exec web nginx -s reload"
```

The web server then reads `/etc/letsencrypt/live/internal/fullchain.pem` and `privkey.pem`.

## Check it

```bash
sudo certbot certificates
systemctl list-timers 'certbot*'
```

## Author Information

Jared W. Cook, Cook's Code, Inc.
