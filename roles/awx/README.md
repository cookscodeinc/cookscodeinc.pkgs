# AWX

A web page that runs your Ansible, with a history of every run. The role installs [Ascender](https://github.com/ctrliq/ascender), the
build of AWX that is still maintained, with its own operator, on a Kubernetes that is there already: regular
Kubernetes, or K3s if you choose it. One machine with 4 GB of memory, 2 CPUs and 15 GB of free disk is enough; 8 GB are comfortable.

## From nothing, on one machine

```yaml
- hosts: "awx_servers"
  become: true
  roles:
    - role: "cookscodeinc.pkgs.containerd"
      vars:
        containerd_fresh_install_approved: true
        containerd_manage_kubernetes_config: true
    - role: "cookscodeinc.pkgs.kubernetes"
      vars:
        kubernetes_kubernetes_version: "1.36.7"
        kubernetes_runtime_profile: "standalone"
        kubernetes_cni_provider: "cilium"
        kubernetes_storage_provider: "local-path"
        kubernetes_manage_user_kubeconfig: false
    - role: "cookscodeinc.pkgs.awx"
      vars:
        awx_url: "https://awx.example.com"
        awx_admin_password: "{{ vault_awx_admin_password }}"
        awx_database_password: "{{ vault_awx_database_password }}"
        awx_secret_key: "{{ vault_awx_secret_key }}"
```

The run first looks and names everything that is in the way in one list. It ends when AWX answers with the version you asked for and
its administrator can sign in. The first run fetches some GB of images.

To look at the settings alone, also before the machine exists: `-e awx_look_only=true`.

**Keep the three secrets in your Vault.** The last two cannot be changed later, and a backup cannot be used without them.

AWX answers on `awx_node_port` in plain HTTP. Put a proxy with TLS in front and do not open that port to a network.

## Regular Kubernetes or K3s

AWX is the same on both, and so are the dumps, the way back, the copies and the socket. One setting says which one is there; the
role never installs or removes a Kubernetes.

| | `awx_kubernetes: "kubernetes"` (default) | `awx_kubernetes: "k3s"` |
| :--- | :--- | :--- |
| Made by | `cookscodeinc.pkgs.kubernetes`, kubeadm from apt or dnf | `cookscodeinc.pkgs.k3s`, one program |
| `awx_kubectl` | `["kubectl"]` | `["k3s", "kubectl"]` |
| `awx_kubeconfig` | `/etc/kubernetes/admin.conf` | `/etc/rancher/k3s/k3s.yaml` |
| `awx_images_folder` | `/var/lib/containerd` | `/var/lib/rancher/k3s` |
| Storage class | `kubernetes_storage_provider: "local-path"` | in it already |

For K3s, its role takes the place of the first two above, and one line is added to awx:

```yaml
    - role: "cookscodeinc.pkgs.k3s"
      vars:
        k3s_version: "v1.37.4+k3s1"
        k3s_sha256: "ad6b0a993104a25431e33689048daa021c446e0dbe084da22ab3efe4cea65107"
        k3s_config: {disable: ["traefik", "servicelb", "metrics-server"]}
    - role: "cookscodeinc.pkgs.awx"
      vars:
        awx_kubernetes: "k3s"
        # and the address and the secrets as above
```

**From one to the other**, with a dump. Both never run on one machine at the same time, so a new machine is the easy way; the old one
stays as it is until the new one works.

1. On the old machine: `systemctl start awx-backup`, which makes a dump in `awx_backup_folder`.
2. Set `awx_kubernetes` to the other kind and make the new machine with that kind of Kubernetes.
3. Put the dump on the new machine and run the role there with the **same three secrets**, `-e awx_restore_file=/path/awx-....dump` and
   `-e awx_restore_confirm=awx`. It installs AWX, puts the dump in and signs in.

## A proxy on another machine

When AWX is in a VM and the proxy on its host, name the host. The role keeps a socket there that leads to AWX by SSH, with a key of its own
as the account `awx-door`, which can reach that one port and nothing else; point the proxy at `/run/awx/http.sock` and give it the group `awx-door`. No port is opened, and
AWX's machine has to let in nothing but SSH from its host.

```yaml
awx_door_host: "proxy-1"
awx_door_upstream: "192.0.2.11:30080"
```

## Backup, and back again

Every night one dump of the database goes to `awx_backup_folder`; it counts only after it was read back. That and the three secrets are
all there is to save: projects are fetched again from their repository. To make one now: `systemctl start awx-backup`.

**Keep copies on another machine.** That machine then fetches the newest dump every night, with a key of its own that can do
nothing else, as the account `awx-copy`, which may read the dumps and no more. It
checks the checksum, keeps `awx_copy_keep` and never fills the disk.

```yaml
awx_copy_host: "backup-1"
awx_copy_folder: "/srv/backups/awx"
```

To go back to a dump, also on a new machine with the same secrets, run the role with
`-e awx_restore_file=/var/backups/awx/awx-....dump -e awx_restore_confirm=awx`. What AWX holds then is replaced.

## Behind a web proxy

On a machine whose only way out is a proxy, git takes it from the machine's environment (`/etc/environment`), and the images from the
containerd role (`containerd_https_proxy`). The role itself always reaches Kubernetes and AWX directly. Set `awx_node_address` when the
machine has no default route. AWX's own jobs and projects are not told of the proxy.

## Update

Write another `awx_version` with the `awx_operator_commit` of the same tag. Read Ascender's release notes first, and make a dump.

## Stop, remove

`awx_state: "absent"` stops everything and keeps the data; `present` starts it again. `awx_state: "teardown"` with
`-e awx_teardown_confirm=awx` deletes AWX **with its database**. The dumps and their copies stay in both cases, and so
does Kubernetes. The socket and the copying on the other machines go, and their two accounts here.

## Role Variables

| Variable | Type | Description | Default |
| :--- | :--- | :--- | :--- |
| `awx_state` | str | `present`; `absent`: stopped, the data stays; `teardown`: removed with its data. | `"present"` |
| `awx_teardown_confirm` | str | For `teardown`: the value of `awx_name`, typed on the command line. | `""` |
| `awx_name` | str | Name of this AWX in Kubernetes. Not to be changed later. | `"awx"` |
| `awx_version` | str | Release of Ascender and of its operator, which have the same number. | `"25.7.3"` |
| `awx_operator_repository` | str | Where the operator's manifests are fetched from. | `"https://github.com/ctrliq/ascender-operator.git"` |
| `awx_operator_commit` | str | The commit of that release, in full. A tag can be moved, a commit cannot. | `"7540dcaf8a1b504b07381503aeccc1084b615e7e"` |
| `awx_kubernetes` | str | The Kubernetes AWX runs on: `kubernetes` (kubeadm, role `cookscodeinc.pkgs.kubernetes`) or `k3s` (role `cookscodeinc.pkgs.k3s`). The next three follow it. | `"kubernetes"` |
| `awx_kubectl` | list | How kubectl is called; more arguments may follow. By `awx_kubernetes`: `["kubectl"]` or `["k3s", "kubectl"]`. | by `awx_kubernetes` |
| `awx_kubeconfig` | path | The file kubectl signs in with. By `awx_kubernetes`: `/etc/kubernetes/admin.conf` or `/etc/rancher/k3s/k3s.yaml`. | by `awx_kubernetes` |
| `awx_images_folder` | path | Where that Kubernetes keeps its images; its free space is looked at. By `awx_kubernetes`: `/var/lib/containerd` or `/var/lib/rancher/k3s`. | by `awx_kubernetes` |
| `awx_folder` | path | Folder for the manifests. No secret is in it. | `"/opt/awx"` |
| `awx_url` | str | The address people open, such as `https://awx.example.com`. Empty: only by address and port. | `""` |
| `awx_node_port` | int | The port on the machine, plain HTTP. Put a proxy with TLS in front. | `30080` |
| `awx_node_address` | str | The machine's own address, where the role itself reaches `awx_node_port`. | its default IPv4 address |
| `awx_admin_user` | str | The local administrator. | `"admin"` |
| `awx_admin_password` | str | Its password, at least 12 characters. From your Vault. | `""` |
| `awx_database_password` | str | Password of the database, at least 16 letters and digits. From your Vault. Cannot be changed later. | `""` |
| `awx_secret_key` | str | Key of AWX's stored credentials, at least 32 characters. From your Vault. Cannot be changed later. | `""` |
| `awx_storage_class` | str | Storage class of the database. Empty: the cluster's default. | `""` |
| `awx_database_size` | str | Size of the database's volume. | `"8Gi"` |
| `awx_extra_settings` | list | More of AWX's own settings, each with `setting` and `value`; the value is Python. LDAP goes here. | `[]` |
| `awx_wait_seconds` | int | How long AWX gets until it answers. The first time it fetches some GB of images. | `1800` |
| `awx_reach` | list | Servers with the manifests and images, which have to answer before the first install. Empty: not asked. | github.com, ghcr.io, quay.io |
| `awx_look_only` | bool | Only look at the settings and stop: no machine is asked, so it also runs before the machine exists. | `false` |
| `awx_memory_min_mib` | int | The run stops on a machine with less memory. | `3700` |
| `awx_disk_min_gib` | int | Before the first install: the run stops with less free space in `awx_images_folder`. | `15` |
| `awx_backup_enabled` | bool | A dump of the database every night. | `true` |
| `awx_backup_folder` | path | Where the dumps are. The role never removes this folder. | `"/var/backups/awx"` |
| `awx_backup_time` | str | When, by the machine's clock. | `"02:30"` |
| `awx_backup_keep` | int | How many dumps stay. | `14` |
| `awx_restore_file` | path | A dump on the machine to go back to in this run, typed on the command line. What AWX holds is replaced. | `""` |
| `awx_restore_confirm` | str | For `awx_restore_file`: the value of `awx_name`, typed on the command line. | `""` |
| `awx_copy_host` | str | A host of your inventory that keeps copies of the dumps. Empty: no copies. | `""` |
| `awx_copy_address` | str | The address that machine reaches this one by. | `"{{ ansible_host | default(inventory_hostname) }}"` |
| `awx_copy_folder` | path | The folder there. The role never removes it. | `""` |
| `awx_copy_mount` | path | A disk that has to be mounted there first. Empty: not checked. | `""` |
| `awx_copy_time` | str | When it copies, by that machine's clock. | `"03:30"` |
| `awx_copy_keep` | int | How many copies stay. | `30` |
| `awx_copy_free_percent` | int | No copy is made when less of that disk would be free. | `15` |
| `awx_door_host` | str | A host of your inventory whose proxy opens AWX, for AWX in a VM. Empty: no socket. | `""` |
| `awx_door_upstream` | str | AWX's machine as that one reaches it by SSH, and `awx_node_port`: `ADDRESS:PORT`. | `""` |
| `awx_door_folder` | path | Folder of the socket `http.sock` there, one level under /run. | `"/run/awx"` |
| `awx_door_group` | str | The group there that may open the socket. | `"awx-door"` |
| `awx_door_unit` | str | Name of the systemd unit there, and of its key in `/etc`. | `"awx-door"` |

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.
