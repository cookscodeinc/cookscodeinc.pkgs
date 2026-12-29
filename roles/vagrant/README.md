# Vagrant

[Vagrant](https://developer.hashicorp.com/vagrant) is an open-source tool by HashiCorp for building, configuring, and managing reproducible virtualized development environments. By using a single Vagrantfile to define machine configurations (CPU, RAM, OS), it streamlines development with consistent, portable workflows across Windows, macOS, and Linux.  

## Default Server

``` shell
$ ansible-playbook cookscodeinc.pkgs.vagrant.yml -K
```

## Default Workstation

``` shell
$ ansible-playbook cookscodeinc.pkgs.vagrant.yml -K -e "env=default-workstation"
```

## Where the package comes from

| System | Source |
| :--- | :--- |
| Debian, Ubuntu | HashiCorp's apt repository, added by the role |
| Enterprise Linux 8 and 9 | HashiCorp's rpm repository, added with `cookscodeinc.utils.repo_add` |

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `vagrant_state` | str | `present`, `absent` or `teardown` (see Lifecycle). | `"present"` |
| `vagrant_top_level_domain` | str | Top-level domain component. | `"com"` |
| `vagrant_second_level_domain` | str | Second-level domain component. | `"example"` |
| `vagrant_domain_name` | str | DNS domain used by the service. | `"{{ vagrant_second_level_domain }}.{{ vagrant_top_level_domain }}"` |
| `vagrant_vms` | list | The virtual machines the role knows (below). | `default-server` and `default-workstation` |
| `vagrant_enabled_boxes` | list | Names of the machines in `vagrant_vms` that a run makes (below). | `[]` |
| `vagrant_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Virtual machines

Each entry of `vagrant_vms` is one machine; `defaults/main.yml` lists every key. A run makes only the machines that
`vagrant_enabled_boxes` names, by their `vagrant_vm_name`; by default that is none. For each of them the role writes a
Vagrantfile into `vagrant_build_dir` (under the user's home), runs `vagrant up` with VirtualBox, and makes the account
`vagrant_admin_user`.

Set your own machines in your inventory; the list replaces the two examples:

```yaml
vagrant_vms:
  - vagrant_vm_name: "web-server"
    vagrant_box: "debian/bookworm64"
    vagrant_os_family: "debian"
    vagrant_memory_mb: 2048
    vagrant_cpus: 1
    vagrant_gui_enabled: false
    vagrant_network_type: "public_network"
    vagrant_ip: "192.0.2.25"
    vagrant_netmask: "255.255.255.0"
    vagrant_bridge: "eth0"
    vagrant_build_dir: "/vagrant_builds/web-server"
    vagrant_admin_user: "admin"

vagrant_enabled_boxes:
  - web-server
```

With `vagrant_network_type: "nat"` the machine has Vagrant's own network and needs no address and no network card.

## Lifecycle

`absent` uninstalls Vagrant and leaves the machines that were made. `teardown` first runs `vagrant destroy -f` for every
machine in `vagrant_vms` whose build folder holds the Vagrantfile this role wrote, and removes what was written there; then
it uninstalls Vagrant and removes its repository and `~/.vagrant.d`. A machine that is not in `vagrant_vms`, or whose
Vagrantfile is not the role's, is not touched. Run `teardown` while Vagrant is still installed: it is Vagrant that
destroys the machines.
