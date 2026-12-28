# Vagrant

[Vagrant](https://developer.hashicorp.com/vagrant) is an open-source tool by HashiCorp for building, configuring, and managing reproducible virtualized development environments. By using a single Vagrantfile to define machine configurations (CPU, RAM, OS), it streamlines development with consistent, portable workflows across Windows, macOS, and Linux.  

The role installs Vagrant and its plugins. It makes no virtual machines.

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
| `vagrant_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |
