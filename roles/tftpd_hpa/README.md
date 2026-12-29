# tftpd-hpa

[tftpd-hpa](https://manpages.debian.org/testing/tftpd-hpa/tftpd.8.en.html) is the most popular, enhanced open-source Trivial File Transfer Protocol (TFTP) server for Linux, primarily used for PXE network booting, firmware upgrades, and moving router/switch configurations. It is lightweight, handles high-load transfers efficiently, and supports both downloading and uploading

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `tftpd_hpa_state` | str | `present` installs and configures; `absent` uninstalls; `teardown` also deletes the configuration file. The served files stay. Both leave the dependencies (`tftpd_hpa_dep_pkg_names`) installed. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `tftpd_hpa_port` | str | Service port; retains the existing default value type. | `"69"` |
| `tftpd_hpa_options` | str | Service command-line options. | `"--secure -c"` |
| `tftpd_hpa_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
