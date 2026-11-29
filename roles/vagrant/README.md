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

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `vagrant_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `vagrant_top_level_domain` | str | Top-level domain component. | `"com"` |
| `vagrant_second_level_domain` | str | Second-level domain component. | `"example"` |
| `vagrant_domain_name` | str | DNS domain used by the service. | `"{{ vagrant_second_level_domain }}.{{ vagrant_top_level_domain }}"` |
| `vagrant_enabled_boxes` | list | Vagrant box configuration list. | `[]` |
| `vagrant_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |
