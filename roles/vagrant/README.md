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
