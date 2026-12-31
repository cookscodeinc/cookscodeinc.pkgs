# vsftpd (Very Secure File Transfer Protocol Daemon)

[vsftpd](https://linux.die.net/man/8/vsftpd) (Very Secure FTP Daemon) is a secure, fast, and stable open-source FTP server for Linux/Unix systems, commonly used as the default for its robust security features. It supports SSL/TLS encryption, IPv6, virtual users, and bandwidth throttling. Installation is typically done via package managers like apt or yum, with configuration managed in /etc/vsftpd.conf.

**Helpful Links:**

1. [debian-12](https://reintech.io/blog/configure-secure-ftp-server-vsftpd-debian-12)

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `vsftpd_state` | str | `present` installs; `absent` stops the service, removes the configuration file and uninstalls; `teardown` also deletes the self-signed certificate the role made and the log. The served files stay. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `vsftpd_port` | str | Service port; retains the existing default value type. | `"21"` |
| `vsftpd_data_port` | str | FTP data port. | `"20"` |
| `vsftpd_anonymous_enable` | str | Existing vsftpd anonymous enable configuration setting. | `"NO"` |
| `vsftpd_local_enable` | str | Existing vsftpd local enable configuration setting. | `"YES"` |
| `vsftpd_write_enable` | str | Existing vsftpd write enable configuration setting. | `"YES"` |
| `vsftpd_local_umask` | str | Local file creation mask. | `"022"` |
| `vsftpd_dirmessage_enable` | str | Existing vsftpd dirmessage enable configuration setting. | `"YES"` |
| `vsftpd_xferlog_enable` | str | Existing vsftpd xferlog enable configuration setting. | `"YES"` |
| `vsftpd_connect_from_port_20` | str | Existing vsftpd connect from port 20 configuration setting. | `"YES"` |
| `vsftpd_xferlog_std_format` | str | Existing vsftpd xferlog std format configuration setting. | `"YES"` |
| `vsftpd_listen` | str | Existing vsftpd listen configuration setting. | `"NO"` |
| `vsftpd_listen_ipv6` | str | Existing vsftpd listen ipv6 configuration setting. | `"YES"` |
| `vsftpd_userlist_enable` | str | Existing vsftpd userlist enable configuration setting. | `"YES"` |
| `vsftpd_tcp_wrappers` | str | Existing vsftpd tcp wrappers configuration setting. | `"YES"` |
| `vsftpd_ssl_enable` | str | Existing vsftpd ssl enable configuration setting. | `"YES"` |
| `vsftpd_ssl_self_signed` | bool | Generate a self-signed TLS certificate. | `true` |
| `vsftpd_ssl_cert_path` | str | TLS certificate path. | `"{{ vsftpd_directory.conf }}/vsftpd.pem"` |
| `vsftpd_ssl_key_path` | str | TLS private key path. | `"{{ vsftpd_directory.conf }}/vsftpd.pem"` |
| `vsftpd_allow_anon_ssl` | str | Existing vsftpd allow anon ssl configuration setting. | `"NO"` |
| `vsftpd_force_local_data_ssl` | str | Existing vsftpd force local data ssl configuration setting. | `"YES"` |
| `vsftpd_force_local_logins_ssl` | str | Existing vsftpd force local logins ssl configuration setting. | `"YES"` |
| `vsftpd_ssl_tlsv1` | str | Existing vsftpd ssl tlsv1 configuration setting. | `"YES"` |
| `vsftpd_ssl_sslv2` | str | Existing vsftpd ssl sslv2 configuration setting. | `"NO"` |
| `vsftpd_ssl_sslv3` | str | Existing vsftpd ssl sslv3 configuration setting. | `"NO"` |
| `vsftpd_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
