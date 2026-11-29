# Mixxx

[Mixxx](https://mixxx.org/download/#download) integrates the tools DJs need to perform creative live mixes with digital music files.

Setup **Mixxx** repository and install

``` shell
$ ansible-playbook cookscodeinc.pkgs.mixxx.yml -K
```

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `mixxx_conf` | dict | Application configuration mapping. | `{"gpg": "0x4716DAB5"}` |
| `mixxx_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `mixxx_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
