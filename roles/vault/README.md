# Vault

HashiCorp [Vault](https://www.hashicorp.com/en/products/vault) is an identity-based secrets and encryption management system designed to centrally store, access, and protect sensitive data. In a Linux environment, it operates as a single, lightweight binary that functions simultaneously as both the server daemon and the Command Line Interface (CLI) tool.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `vault_state` | str | Role lifecycle state.; choices: present, absent, teardown | `"present"` |
| `vault_debug` | bool | Display non-sensitive role settings. | `false` |
| `vault_pkg_names` | list | Packages from trusted configured OS repositories. | `["vault"]` |

Requires a trusted configured OS repository providing Vault. This role manages only the package; it does not initialize, unseal, start, configure, or delete Vault storage. Package-maintainer scripts may perform their normal service actions.
