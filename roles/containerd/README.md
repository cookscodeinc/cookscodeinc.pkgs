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
| `containerd_state` | str | `present` | Package lifecycle: present, absent, teardown |
| `containerd_package_version` | str | `""` | Optional exact distribution package version |
| `containerd_fresh_install_approved` | bool | `false` | Explicit initial installation approval on an empty node |
| `containerd_manage_kubernetes_config` | bool | `false` | Seed the reviewed CRI configuration for Kubernetes |
| `containerd_removal_approved` | bool | `false` | Explicit retirement approval before runtime removal |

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
