# Dovecot

Manage private virtual mailboxes and encrypted access.

## Role Variables

| Variable | Description | Default |
| :--- | :--- | :--- |
| `dovecot_state` | Lifecycle state. | `"present"` |
| `dovecot_listen` | IMAPS listener address; loopback or explicit private IPv4 address. | `"127.0.0.1"` |
| `dovecot_tls_cert` | Absolute path to an existing PEM certificate. | `""` |
| `dovecot_tls_key` | Absolute path to an existing private PEM key. | `""` |
| `dovecot_mailboxes` | Mailbox address to SHA512-CRYPT password hash mapping; use Vault. | `{}` |

## Lifecycle and security

Supported platforms: Debian 12, Ubuntu 22.04 and Ubuntu 24.04. Use a dedicated
mail host. Existing unmanaged configuration is rejected rather than overwritten.
Removal retains mail data and queued messages; teardown removes managed configuration
only. Do not run either lifecycle action on an unmanaged installation. Back up the configuration and mail data before teardown or migration.

Dovecot 2.3 uses a dedicated vmail system account and Maildir under /var/vmail.
Supply an existing trusted TLS certificate and private key. Only IMAPS on 993
and the local Postfix LMTP socket are enabled. Set the same mailbox addresses
in both roles; supply password hashes from Vault, not plaintext. Generate
SHA512-CRYPT hashes using doveadm pw -s SHA512-CRYPT. Mailbox removal from the
map disables access without deleting its stored messages.

## Runtime verification

The collection includes a guarded disposable-host integration playbook at
`tests/molecule/local-mail-integration.yml`. Run it only against an explicitly
authorized disposable SSH inventory with `molecule_disposable` and
`molecule_mail_fixture` set to true, the runtime guard's verification
expectations supplied, and the collection installed. It verifies SMTP recipient
and relay rejection, alias delivery, TLS certificate validation and authenticated
IMAP retrieval. Never use the fixture credentials on a production host.
