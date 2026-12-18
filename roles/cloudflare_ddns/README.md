# cloudflare_ddns

Keeps DNS-only (grey cloud, `proxied: false`) Cloudflare A records on this network's current public IPv4 address.
A sandboxed systemd timer checks the address with Cloudflare's own trace endpoint and changes a record only when it
differs. Used for `headscale.cookscodehq.com`: Headscale's control protocol does not work through Cloudflare's proxy.

## Security

- The token should have only **Zone > DNS > Edit** and **Zone > Zone > Read** on the one zone (Read lets the updater
  look up the zone by name). Give it from encrypted inventory.
- It is stored root-only (`/etc/cookscodeinc/cloudflare-ddns/api_token`, 0600) and reaches the updater only through
  systemd `LoadCredential`; the updater runs as a throwaway `DynamicUser` with a read-only system, no capabilities and
  only network sockets. It is never written to logs.
- A client-IP filter on the token would break the updater when the home address changes, so the token is limited by
  zone and permission instead.

## Role Variables

| Variable | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| **`cloudflare_ddns_state`** | `string` | `"present"` | `present` installs the timer; `absent` removes it (records stay); `teardown` also removes the token. |
| **`cloudflare_ddns_zone`** | `string` | `""` | The zone, e.g. `cookscodehq.com`. |
| **`cloudflare_ddns_records`** | `list` | `[]` | Full record names inside the zone. |
| **`cloudflare_ddns_api_token`** | `string` | `""` | Zone DNS Edit token (no_log). |
| **`cloudflare_ddns_interval`** | `string` | `"5min"` | How often to check. |
| **`cloudflare_ddns_ttl`** | `int` | `300` | Record TTL in seconds. |

## Check it

```bash
systemctl list-timers cookscodeinc-cloudflare-ddns.timer
journalctl -u cookscodeinc-cloudflare-ddns.service -n 20
```

## Author Information

Jared W. Cook, Cook's Code, Inc.
