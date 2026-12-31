# Standalone containerd

Install the distribution-provided standalone container runtime on an explicitly
approved empty Debian or Ubuntu systemd node. Use configured trusted package
repositories; this role does not add an external repository, install Docker
Engine, download upstream executables, or replace an existing runtime.
The APT-specific installation guard prevents package removal and suppresses
package-triggered service startup until the approved configuration is ready.

## Role Variables

| Variable | Type | Default | Meaning |
| --- | --- | --- | --- |
| `containerd_http_proxy` | str | `""` | Web proxy for http addresses |
| `containerd_https_proxy` | str | `""` | Web proxy for https addresses |
| `containerd_no_proxy` | str | `""` | Hosts, domains and networks reached directly |
| `containerd_state` | str | `present` | Package lifecycle: present, absent, teardown |
| `containerd_package_version` | str | `""` | Optional exact distribution package version |
| `containerd_fresh_install_approved` | bool | `false` | Explicit initial installation approval on an empty node |
| `containerd_manage_kubernetes_config` | bool | `false` | Seed the reviewed CRI configuration for Kubernetes |
| `containerd_removal_approved` | bool | `false` | Explicit retirement approval before runtime removal |
| `containerd_install_profile` | str | `online` | Online or preloaded configuration |
| `containerd_preloaded_guest_uuid` | str | `""` | Exact dedicated KVM guest identity |
| `containerd_preloaded_config_sha256` | str | `""` | Reviewed pristine package config digest |
| `containerd_sandbox_image` | str | `""` | Explicit sandbox image tag |
| `containerd_enable_service` | bool | `true` | Enable boot startup; must be false for preloaded |

For a newly provisioned VM, use:

```yaml
- role: cookscodeinc.pkgs.containerd
  vars:
    containerd_fresh_install_approved: true
    containerd_manage_kubernetes_config: true
- role: cookscodeinc.pkgs.kubernetes
  vars:
    kubernetes_runtime_profile: "standalone"
    kubernetes_manage_user_kubeconfig: false
    kubernetes_cni_provider: "cilium"
```

Set an exact reviewed distribution package version for reproducible deployments.
A mismatch on an installed node requires a separate migration; this role never
upgrades or downgrades an existing runtime automatically. On an empty node,
Ansible check mode can predict package installation but cannot validate the
not-yet-installed binary or effective runtime.

The configuration template supports containerd 1.x and 2.x CRI plugin paths
and selects the systemd cgroup driver for runc. It is validated with the
installed binary before installation. Existing configurations are not adopted
or overwritten: exact configuration identity is required for managed reruns.
If installation is interrupted before the configuration is seeded, review
the node separately rather than automatically adopting existing files.
The Kubernetes role checks actual CRI readiness and cgroup behavior.

Package removal requires explicit approval, no installed or running kubelet,
a stopped runtime service, and a simulated APT removal plan limited to containerd. Both absent and
teardown preserve configuration and runtime storage; they do not purge data.
Do not use this role to migrate an active Docker or Kubernetes node.

This is a reusable runtime prerequisite, not a cluster, sandbox, or proof
of workload isolation. Validate the selected package version against the
cluster release and test the complete VM runtime before admitting workloads.

## Preloaded runtime

The opt-in preloaded profile configures an already authenticated distribution
package on an exact dedicated KVM guest without contacting repositories.
It requires the exact package version, guest UUID, sandbox image tag and
disabled service startup and explicit first configuration approval. The caller
supplies the verified pristine package configuration digest if the package creates one. A nonmatching configuration
or existing runtime data is rejected before first configuration; managed
reruns require exact template identity. The caller must independently verify
the offline package closure and network containment before invoking the role.

This profile does not install packages, import images, or authorize workloads.
Check mode cannot prove live runtime configuration. The Kubernetes role still
validates live CRI readiness before control-plane initialization.

## Proxy, and starting again

With `containerd_http_proxy` or `containerd_https_proxy` set, the package install uses them and the daemon gets them
from `/etc/systemd/system/containerd.service.d/cookscodeinc-proxy.conf`; a changed file restarts a running daemon,
running containers stay. With both empty that file is removed, and so it is by `absent` and `teardown`. A run
that stops before the restart leaves a marker beside the file, and the next run restarts. A user name or password in a proxy address is
refused: Ansible prints a task's environment at `-vvv`, and `systemctl show` gives it to every local user. The preloaded profile takes no proxy.

With the fresh-install approval the role also installs again after its own `absent` (its configuration is still
there, `containerd_manage_kubernetes_config` was on), and finishes a run that stopped before the configuration was
written (no configuration file and no runtime data). A package that brings its own configuration file is not covered
by the second.
