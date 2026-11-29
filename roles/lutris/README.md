
# Lutris

[Ubuntu 22 Lutris](https://linuxconfig.org/install-lutris-on-ubuntu-22-04-jammy-jellyfish-linux)  
[Debian 12 Lutris](https://lutris.net/downloads)  

**Notes:** [Install Lutris Gaming on Debian](https://www.devdungeon.com/content/install-lutris-gaming-debian)  
**Notes:** [Install Lutris on Ubuntu 20.04 Focal Fossa Linux](https://linuxconfig.org/install-lutris-on-ubuntu-20-04-focal-fossa-linux)  

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `lutris_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `lutris_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
