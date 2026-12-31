# Postfix

Install and configure native Postfix for private SMTP delivery.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| `postfix_state` | Lifecycle state. | `"present"` |
| `postfix_hostname` | Fully qualified mail host name. | `"mail.example.invalid"` |
| `postfix_domain` | Virtual mailbox domain. | `"example.invalid"` |
| `postfix_listen` | SMTP listener scope: loopback-only or explicit private IPv4 address. | `"loopback-only"` |
| `postfix_mailboxes` | Explicit virtual mailbox addresses. | `[]` |
| `postfix_aliases` | Local alias to existing virtual mailbox address mapping. | `{}` |

## Lifecycle and security

Supported platforms: Debian 12, Ubuntu 22.04 and Ubuntu 24.04. Use a dedicated
mail host. Existing unmanaged configuration is rejected rather than overwritten.
Removal retains mail data and queued messages; teardown removes managed configuration
only. Do not run either lifecycle action on an unmanaged installation. Back up the configuration and mail data before teardown or migration.

SMTP accepts only configured virtual mailbox recipients and local aliases.
External transport is disabled; no public MX, DNS, SMTP submission or relay
configuration is performed. Use a loopback application or an explicitly bound
private address with an independent host firewall. SMTP is unauthenticated and
unencrypted in this initial local-delivery profile; do not expose it to untrusted
networks. There is no external mail submission or relay. Deploy Dovecot on the same
host for delivery using the Postfix-private LMTP socket.
