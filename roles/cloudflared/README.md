# Cloudflared

Cloudflared is the official command-line client and daemon for Cloudflare Tunnel, which lets you safely expose local services or private networks to Cloudflare without opening ports on your firewall.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `cloudflared_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `cloudflared_debug` | bool | Display the requested role state without exposing configuration secrets. | `true` |
| `cloudflared_download_url` | str | Base URL for the package repository. | `"https://pkg.cloudflare.com"` |
| `cloudflared_manage_config` | bool | Manage application configuration. | `true` |
| `cloudflared_tunnel_uuid` | str | Cloudflare Tunnel UUID. | `""` |
| `cloudflared_tunnel_name` | str | Cloudflare Tunnel name. | `""` |
| `cloudflared_protocol` | str | Cloudflared transport protocol. | `"auto"` |
| `cloudflared_loglevel` | str | Cloudflared logging level. | `"info"` |
| `cloudflared_logfile` | str | Cloudflared log destination. | `""` |
| `cloudflared_metrics` | str | Cloudflared metrics listener. | `""` |
| `cloudflared_region` | str | Cloudflared edge region. | `""` |
| `cloudflared_grace_period` | str | Cloudflared shutdown grace period. | `"30s"` |
| `cloudflared_origin_request` | dict | Cloudflared origin-request configuration mapping. | `{"connectTimeout": "30s", "noTLSVerify": false}` |
| `cloudflared_ingress` | list | Ordered Cloudflared ingress rules. | `[{"service": "http_status:404"}]` |
| `cloudflared_warp_routing_enabled` | bool | Enable Cloudflared WARP routing. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and package management ecosystem.
