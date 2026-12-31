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

## Jobs

With `awx_jobs_state: "present"` AWX runs your playbooks on `awx_machines`. The role writes everything into AWX: the project
from your Git server, the inventory in it, the sign-ins, the image, and one button (a job template) for each entry of `awx_buttons`.

```yaml
awx_jobs_state: "present"
awx_machines: ["web-1", "db-1"]
awx_machines_user: "admin"
awx_project_url: "https://git.example.com/example/config.git"
awx_project_user: "awx-reader"
awx_project_password: "{{ vault_awx_project_password }}"
awx_vault_password_file: "~/.vault-pass"
awx_job_image: "registry.example.com/example/ansible-ee:1.0"
awx_buttons:
  - {name: "Look only: base packages", tags: ["base"], check: true}
  - {name: "Base packages", tags: ["base"]}
```

- **Nothing starts by itself.** There is no schedule and no webhook, and a job never fetches new code. The button "Get the newest code" does
  that, for the project, its collections and the inventory; until you press it, jobs run the code of the last time. When it fails, AWX starts no job at all until it has
  succeeded; its own page and the role say why. The code is kept in a volume beside the database's, for one node (`ReadWriteOnce`): all of AWX has to run on it.
- **The sudo password is typed at every start** and is in no credential, so AWX also refuses to put a button on a schedule. Until the job begins, AWX keeps
  what you typed in its database, encrypted, and then blanks it.
- **The Vault password is in AWX**, read from `awx_vault_password_file` and encrypted with `awx_secret_key`. In plain words: **whoever gets into AWX can
  read everything in your Vault and sign in to every machine in `awx_machines`.** Let nobody else have an account in it.
- **A button always has tags**, which its user cannot change; the machines (`limit`) can be narrowed at the start. Leave out what would stop AWX, its
  machine, its proxy or your Git server under the running job, and plays that work on the machine you run Ansible on.
- **A job sees the variables your command line sees:** `group_vars` and `host_vars` of the project (`awx_vars_folder`) are linked beside its inventory. Files in
  your home folder, such as a public key a role reads, are not in AWX, and an `ansible.cfg` counts only when it is in the project.
- **Collections** come from where your project's `collections/requirements.yml` says, and what they depend on from Ansible Galaxy. Published ones by name, a private
  one from its Git repository at a release. With `awx_job_image` AWX takes the collections of others from that image (in `/usr/share/ansible/collections`;
  Kubernetes 1.36 or newer mounts it), so a dependency it holds is not asked from Galaxy:

  ```yaml
  collections:
    - {name: "cookscodeinc.pkgs", version: ">=1.0.0"}
    - {name: "https://git.example.com/example/private.collection.git", type: "git", version: "v1.0.0"}
  ```

  AWX offers `awx_project_user` only to the server of `awx_project_url`. So a private collection has to be on the same server as your project; the role has no second
  sign-in for another one. The image is fetched with the same account.
- The role needs the collection `awx.awx` where you run Ansible; the Python package `ansible` brings it up to version 13.

**AWX in a closed VM.** Name the machine around it in `awx_jobs_host`. It opens the ways by SSH, as for the socket above: one to the Git server
(`awx_jobs_git_way`), one that leads to the SSH port of `awx_machines` and to nothing else. The list is kept outside the VM. Changing it restarts that
service, which cuts a running job. A program on that machine has to answer at `awx_jobs_git_way`, such as the Git server itself or a proxy: a port that Docker
publishes with its `userland-proxy` off leads to the container's own address, which the service may not reach, and every fetch times out.

```yaml
awx_jobs_host: "host-1"
awx_jobs_git_way: "127.0.0.1:3000"
awx_project_url: "http://127.0.0.1:3000/example/config.git"
awx_machines_from: "192.0.2.10"
```

**To end it:** `awx_jobs_state: "absent"`, with the same `awx_machines`. The key goes from every machine and the sign-ins go from AWX. A machine that is
off is named; run it again when it is on.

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
`-e awx_restore_file=/var/backups/awx/awx-....dump -e awx_restore_confirm=awx`. What AWX holds then is replaced:
everything made after the dump is gone, also jobs, their output and sign-ins. It goes back whole or not at all. When something is
wrong with the dump, the role says so in the words of the database, and AWX starts again with what it held before. AWX is away for
some minutes. When such a run is broken off, run the role once more, with or without the dump.

## Behind a web proxy

On a machine whose only way out is a proxy, git takes it from the machine's environment (`/etc/environment`), and the images from the
containerd role (`containerd_https_proxy`). The role itself always reaches Kubernetes and AWX directly. Set `awx_node_address` when the
machine has no default route. `awx_galaxy_proxy` tells AWX's project updates of the proxy, for Ansible Galaxy only.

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
| `awx_storage_class` | str | Storage class of the database and of the jobs' project. Empty: the cluster's default. | `""` |
| `awx_database_size` | str | Size of the database's volume. | `"8Gi"` |
| `awx_projects_image` | str | The image that sets the rights of the folder of the jobs' project before AWX starts; it needs a shell, `chmod` and `chgrp`. This one AWX runs anyway. | `"ghcr.io/valkey-io/valkey:9-alpine"` |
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
| `awx_jobs_state` | str | `present`: AWX runs your Ansible (below, "Jobs"). `absent`: it holds no key and no password. Only while `awx_state` is `present`. | `"absent"` |
| `awx_machines` | list | The machines jobs may change: hosts of your inventory. The key is put on these and, with `awx_jobs_host`, no other can be reached. | `[]` |
| `awx_machines_user` | str | The account AWX signs in as on them. | `""` |
| `awx_machines_from` | str | The address jobs come from, as the machines see it. The key is good from there only; empty: from anywhere. | `""` |
| `awx_project_name` | str | Name of the project and of the inventory in AWX. | `"Ansible"` |
| `awx_project_url` | str | The Git repository with your playbooks and your inventory, without a sign-in in it. | `""` |
| `awx_project_branch` | str | The branch it is fetched from. | `"main"` |
| `awx_project_user` | str | A read-only account for that repository, the private collections of the same server, and the image. Empty: none is needed. | `""` |
| `awx_project_password` | str | Its password. From your Vault. | `""` |
| `awx_project_password_file` | path | Or a file with it, readable by root on `awx_jobs_host` (without that host: on AWX's machine). | `""` |
| `awx_playbook` | str | The playbook of every button that names no other. | `"site.yml"` |
| `awx_inventory_sources` | list | The files or folders of the inventory in that repository, in their order: `name`, `path` and optionally `vars`, the environment they are read with. Each is an inventory of its own in AWX, and `awx_project_name` is all of them together, as with several `-i`. | one, `inventory.yml` |
| `awx_vars_folder` | str | The folder of the project whose `group_vars` and `host_vars` a job reads. On the command line Ansible finds them beside the inventory; a job gets them there too. Empty: the project's own folder. | `""` |
| `awx_organization` | str | The organization in AWX that all of this belongs to. | `"Ansible"` |
| `awx_job_image` | str | The image jobs run in, with ansible-runner and your collections' needs, and with ncat when `awx_jobs_host` is set. Empty: Ascender's own, with ansible-core 2.16. | `""` |
| `awx_job_extra_vars` | dict | Extra variables of every button. The project is in `/runner/project` while a job runs. | `{}` |
| `awx_vault_password_file` | path | The file with your Vault password on the machine you run Ansible on, such as `~/.vault-pass`. AWX keeps the password, encrypted with `awx_secret_key`. | `""` |
| `awx_galaxy_proxy` | str | The web proxy through which a project update reaches Ansible Galaxy. Empty: directly. | `""` |
| `awx_buttons` | list | One job template each: `name`, `tags`, and optionally `description`, `playbook`, `limit` (a list; default: `awx_machines`), `check` (only look) and `extra_vars`. | `[]` |
| `awx_jobs_host` | str | For AWX in a VM that lets in SSH only: the host of your inventory around it, which opens the ways for the jobs. Empty: AWX's machine gets there by itself. | `""` |
| `awx_jobs_unit` | str | Name of the systemd unit there, and of its key in `/etc`. | `"awx-jobs"` |
| `awx_jobs_git_way` | str | The Git server as `awx_jobs_host` reaches it, `ADDRESS:PORT`. Empty: no way to one is needed. | `""` |
| `awx_jobs_git_port` | int | The port at `awx_node_address` where AWX finds it. | `13300` |
| `awx_jobs_socks_port` | int | The port at `awx_node_address` that leads to the machines. | `1080` |

## Author Information

Maintained by **Jared W. Cook** as part of Cook's Code, Inc.
