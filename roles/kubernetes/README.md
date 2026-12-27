# Kubernetes — `cookscodeinc.pkgs.kubernetes`

Ansible Galaxy role that installs Kubernetes with operating-system package managers and
configures an operational **kubeadm** cluster. Its optional CNI integrations are managed
inside this role, matching `tasks/plugins/` with `vars/plugins/`. The independent
`cookscodeinc.pkgs.helm` role runs first via `meta/main.yml` when managed CNI plugins are enabled.

## Lifecycle

- `present`: install packages through `cookscodeinc.utils.repo_add` and
  `cookscodeinc.utils.pkg_manager`, write kubeadm/kubelet/crictl configuration, validate
  running **containerd** CRI, bootstrap the control plane (or join an existing cluster),
  set up the user's kubeconfig, install exactly one CNI through Helm, and verify readiness.
- `absent`: remove Kubernetes packages while preserving cluster PKI and data.
- `teardown`: remove packages and the package repository. **No cluster reset unless**
  `kubernetes_reset_cluster_on_teardown: true` is set explicitly.

This role **does not install or replace Docker CE or containerd**. A running
containerd runtime with CRI support and compatible systemd cgroups is a
prerequisite. The default `existing` runtime profile preserves the established
Docker CE/containerd behavior. A dedicated node can instead use an externally
provisioned standalone containerd runtime without Docker Engine.

The opt-in `standalone` profile checks the active service, rejects active Docker
services, requires cgroup v2, and verifies live CRI readiness and systemd cgroups
on the default runc runtime before rendering cluster configuration or invoking
kubeadm. CRI network readiness is not required before CNI installation.
It does not change containerd configuration, stop Docker, or restart services.
Package provisioning, runtime configuration and actual VM isolation are separate
acceptance gates. A failed preflight does not roll back prerequisite packages.
There is no kind, `cri-dockerd`, Podman, or Flannel installation in this role.

## Supported Helm CNI providers

| `kubernetes_cni_provider` | Chart | Version default | Notes |
| --- | --- | --- | --- |
| `calico` | `projectcalico/tigera-operator` plus separately applied Calico CRDs | `v3.33.0` | Default; Kubernetes 1.37 tested |
| `cilium` | `oci://quay.io/cilium/charts/cilium` | `1.20.5` | Confirm upstream compatibility with Kubernetes 1.37 before production use |
| `external` | None | — | Requires `kubernetes_manage_plugins: false` and user-managed networking |

Calico 3.33 CRDs are rendered with the `admissionregistration.k8s.io/v1/MutatingAdmissionPolicy`
API compatibility flag for Kubernetes >=1.36 before installing the Tigera operator.
Cilium defaults to Kubernetes IPAM and **retains kube-proxy** rather than silently
changing cluster networking fundamentals. Both default to VXLAN encapsulation.

The role refuses to install a conflicting CNI Helm release or overwrite an existing
unmanaged Kubernetes CNI configuration. **Changing a live CNI is a migration**, not a
simple switch of a variable. It intentionally never uninstalls the other provider.

## A machine whose only way out is a proxy

A closed network often has no default route and no name server. Give the role the proxy and what it would otherwise find out by
the default route; the images come through the proxy of the containerd role (`containerd_https_proxy`):

```yaml
kubernetes_http_proxy: "http://192.0.2.1:3128"
kubernetes_https_proxy: "http://192.0.2.1:3128"
kubernetes_api_advertise_address: "192.0.2.2"  # the machine's own address; its kubelet gets the same one
kubernetes_cni_provider: "cilium"
kubernetes_cilium_custom_values: {k8sServiceHost: "192.0.2.2", k8sServicePort: 6443}
```

When the machine knows no name server, the pods get its own address as one: names inside the cluster work, others are refused.
The proxy has to let through `pkgs.k8s.io`, `registry.k8s.io`, `quay.io`, `packages.buildkite.com` (Helm), Docker's registry for
`local-path`, and the servers these send on to.

## Storage on one machine

kubeadm brings no storage class, so an application that asks for a volume waits for ever. For a cluster of one machine:

```yaml
kubernetes_storage_provider: "local-path"
```

This runs [local-path-provisioner](https://github.com/rancher/local-path-provisioner), the one K3s has in it, pinned by version and digest,
and makes its class the default. Each volume is a folder under `kubernetes_local_path_folder` on that machine: nothing is
copied to another one, the size that was asked for is not a limit, and deleting the claim deletes the data. Keep backups. Setting
it back to `none` removes nothing. The folder also stays after a `teardown` that resets the cluster.

## Configuration and task organization

```text
roles/kubernetes/
├── README.md
├── defaults/main.yml
├── meta/{main.yml,argument_specs.yml}
├── tasks/
│   ├── main.yml
│   ├── state/{install.yml,uninstall.yml,teardown.yml}
│   ├── configure/{main.yml,01_seed.yml}
│   ├── cluster/{main.yml,preflight.yml,kubeadm.yml,join.yml,kubeconfig.yml,scheduling.yml,verify.yml}
│   └── plugins/{main.yml,calico.yml,cilium.yml,local-path.yml}
├── vars/{main.yml,debian.yml,ubuntu.yml,redhat.yml}
│   └── plugins/{calico.yml,cilium.yml,local-path.yml}
└── templates/{kubeadm-init-config.yaml.j2,kubeadm-join-config.yaml.j2,kubelet-config.yaml.j2,crictl.yaml.j2}
    └── plugins/{calico-values.yml.j2,cilium-values.yml.j2,local-path.yml.j2}
```

## Important public variables

| Variable | Default | Meaning |
| --- | --- | --- |
| `kubernetes_http_proxy` | `""` | Web proxy for the key, packages and charts, `http` |
| `kubernetes_https_proxy` | `""` | The same for `https` |
| `kubernetes_no_proxy` | `""` | Direct destinations; the cluster's own are added |
| `kubernetes_state` | `present` | `present`, `absent`, `teardown` |
| `kubernetes_kubernetes_version` | `1.37.2` | Version used for target repo series and kubeadm config |
| `kubernetes_manage_cluster` | `true` | Run kubeadm and cluster tasks |
| `kubernetes_engine` | `containerd` | Use existing containerd CRI socket |
| `kubernetes_manage_engine` | `true` | Verify containerd runtime rather than install it |
| `kubernetes_runtime_profile` | `existing` | Opt in to strict standalone runtime preflight |
| `kubernetes_bootstrap_profile` | `online` | Online or preloaded control-plane bootstrap |
| `kubernetes_preloaded_bootstrap_approved` | `false` | Explicit approval after containment review |
| `kubernetes_preloaded_guest_uuid` | `""` | Exact isolated KVM guest UUID |
| `kubernetes_preloaded_package_versions` | `{}` | Reviewed installed package versions |
| `kubernetes_preloaded_image_digests` | `{}` | Reviewed exact image references and repository digests |
| `kubernetes_offline_install_approved` | `false` | Explicit installation approval |
| `kubernetes_offline_bundle_dir` | `""` | Reviewed controller bundle directory |
| `kubernetes_offline_baseline` | `""` | Authenticated controller package baseline |
| `kubernetes_offline_manifest_sha256` | `""` | Trusted manifest digest |
| `kubernetes_offline_baseline_sha256` | `""` | Trusted baseline digest |
| `kubernetes_offline_guest_uuid` | `""` | Exact KVM guest UUID |
| `kubernetes_offline_package_versions` | `{}` | Exact seven-package version map |
| `kubernetes_offline_prepare_approved` | `false` | Approve controller download-only preparation |
| `kubernetes_offline_workspace` | `""` | Private controller workspace |
| `kubernetes_offline_repository_lock` | `""` | Reviewed signed repository lock file |
| `kubernetes_offline_repository_lock_sha256` | `""` | Trusted repository lock digest |
| `kubernetes_offline_keyring` | `""` | Reviewed binary Kubernetes repository keyring |
| `kubernetes_offline_keyring_sha256` | `""` | Trusted keyring digest |
| `kubernetes_offline_images_prepare_approved` | `false` | Approve local image archive construction |
| `kubernetes_offline_cilium_prepare_approved` | `false` | Approve controller-only offline Cilium preparation |
| `kubernetes_offline_cilium_contract` | `{}` | Independently reviewed offline Cilium artifact locks |
| `kubernetes_offline_cilium_import_approved` | `false` | Approve exact pre-bootstrap Cilium import |
| `kubernetes_offline_cilium_archive` | `""` | Reviewed Cilium OCI archive |
| `kubernetes_offline_cilium_archive_sha256` | `""` | Independent Cilium archive digest |
| `kubernetes_offline_cilium_image_digests` | `{}` | Exact two Cilium image tags and platform digests |
| `kubernetes_offline_system_network_approved` | `false` | Explicit offline system networking approval |
| `kubernetes_offline_system_manifests` | `{}` | Exact independently reviewed controller manifest paths and hashes |
| `kubernetes_offline_node_pod_cidr` | `""` | Expected IPv4 node Pod CIDR |
| `kubernetes_offline_images_import_approved` | `false` | Approve dedicated pre-bootstrap image import |
| `kubernetes_offline_images_source` | `""` | Reviewed manifest and blob directory |
| `kubernetes_offline_images_workspace` | `""` | Private archive output workspace |
| `kubernetes_offline_images_lock_sha256` | `""` | Trusted candidate image lock digest |
| `kubernetes_offline_images_receipt_sha256` | `""` | Trusted publisher verification receipt digest |
| `kubernetes_offline_images_archive` | `""` | Reviewed OCI archive path |
| `kubernetes_offline_images_archive_sha256` | `""` | Trusted OCI archive digest |
| `kubernetes_cni_provider` | `calico` | `calico`, `cilium`, `external` |
| `kubernetes_manage_plugins` | `true` | Enable Helm-managed CNI install |
| `kubernetes_calico_chart_version` | `v3.33.0` | Pin Calico chart + CRD versions |
| `kubernetes_cilium_chart_version` | `1.20.5` | Pin Cilium OCI chart |
| `kubernetes_calico_custom_values` | `{}` | Merge optional Calico Helm values |
| `kubernetes_cilium_custom_values` | `{}` | Merge optional Cilium Helm values |
| `kubernetes_storage_provider` | `none` | Storage class for volumes on the machine's own disk: `none` or `local-path`. |
| `kubernetes_local_path_version` | `v0.0.39` | Release of local-path-provisioner. |
| `kubernetes_local_path_digest` | `sha256:1032cd465cdc5be1a30ac0516d19faa853effcb8affba6b5a3d9c71779dc54a7` | Digest of that release's image. A new version comes with its own. |
| `kubernetes_local_path_helper_image` | `docker.io/library/busybox:1.38.0@sha256:850f8d5ddea5167d5818f023fbbf809d9dcffc9d3c844e597e26b27b401ab7d5` | Image that makes and removes the volumes' folders, with its digest. |
| `kubernetes_local_path_folder` | `/opt/local-path-provisioner` | Where the volumes are. The role never removes this folder. |
| `kubernetes_local_path_class` | `local-path` | Name of the storage class. |
| `kubernetes_local_path_default_class` | `true` | Volumes that name no class get this one. |
| `kubernetes_pod_subnet` | `""` | Empty selects `10.244.0.0/16` for managed CNIs |
| `kubernetes_manage_user_kubeconfig` | `true` | Install regular user's `~/.kube/config` |
| `kubernetes_kubeconfig_user` | `{{ ansible_user ... }}` | Regular Linux user for kubeconfig |
| `kubernetes_allow_control_plane_workloads` | `true` | Allow Pods on a single-node control plane |
| `kubernetes_manage_join` | `false` | Run `kubeadm join` instead of init |
| `kubernetes_reset_cluster_on_teardown` | `false` | Protect existing cluster state |
| `kubernetes_debug` | `true` | Show the result of the last checks |
| `kubernetes_download_url` | `https://pkgs.k8s.io/core` | Where the package repositories are |
| `kubernetes_install_crictl` | `true` | Install `cri-tools`, which the checks of containerd need |
| `kubernetes_kubeadm_api_version` | `kubeadm.k8s.io/v1beta4` | Version of kubeadm's configuration file |
| `kubernetes_kubelet_api_version` | `kubelet.config.k8s.io/v1beta1` | Version of the kubelet's configuration file |
| `kubernetes_cluster_name` | `kubernetes` | Name of the cluster |
| `kubernetes_control_plane_endpoint` | `""` | Shared address of several control planes, `HOST:PORT` |
| `kubernetes_api_advertise_address` | `""` | The node's own address; needed without a default route |
| `kubernetes_api_bind_port` | `6443` | Port of the API server |
| `kubernetes_service_subnet` | `10.96.0.0/12` | Network of the services |
| `kubernetes_dns_domain` | `cluster.local` | Domain inside the cluster |
| `kubernetes_manage_swap` | `true` | Switch swap off, now and in `/etc/fstab` |
| `kubernetes_manage_kernel_settings` | `true` | Load the kernel modules and set the sysctls |
| `kubernetes_verify_cluster` | `true` | Wait at the end until node and CoreDNS are ready |
| `kubernetes_wait_timeout` | `600` | Seconds for each wait |
| `kubernetes_node_name` | `""` | Name of the node; empty: the host name |
| `kubernetes_cri_socket` | `""` | Socket of the runtime; empty: containerd's own |
| `kubernetes_kubelet_cgroup_driver` | `systemd` | Only `systemd` is supported |
| `kubernetes_kubelet_rotate_certificates` | `true` | The kubelet renews its own certificate |
| `kubernetes_kubelet_cluster_dns` | `[]` | Name servers for pods; empty: CoreDNS |
| `kubernetes_kubelet_resolv_conf` | `""` | File with the name servers for CoreDNS; empty: the machine's |
| `kubernetes_join_api_server_endpoint` | `""` | For a join: the API server, `HOST:PORT` |
| `kubernetes_join_token` | `""` | For a join: the bootstrap token |
| `kubernetes_join_ca_cert_hashes` | `[]` | For a join: the hashes of the cluster's CA |
| `kubernetes_join_control_plane` | `false` | Join as another control plane |
| `kubernetes_join_certificate_key` | `""` | For that: the key of the uploaded certificates |
| `kubernetes_join_advertise_address` | `""` | For that: this node's own address |
| `kubernetes_user_kubeconfig_path` | `""` | Where the user's kubeconfig goes; empty: `~/.kube/config` |
| `kubernetes_manage_crictl_config` | `true` | Write `/etc/crictl.yaml` |
| `kubernetes_crictl_runtime_endpoint` | `""` | Runtime socket in it; empty: `kubernetes_cri_socket` |
| `kubernetes_crictl_image_endpoint` | `""` | Image socket in it; empty: the same |
| `kubernetes_crictl_timeout` | `5` | Seconds `crictl` waits |
| `kubernetes_crictl_debug` | `false` | Debug output of `crictl` |

## Example use

```yaml
---
- name: Install Kubernetes with Calico
  hosts: k8s-host
  become: true
  roles:
    - role: cookscodeinc.pkgs.kubernetes
      vars:
        kubernetes_state: present
        kubernetes_cni_provider: calico
        kubernetes_kubeconfig_user: owner
```

To use Cilium instead, select `kubernetes_cni_provider: cilium` **only on a new
cluster or after a planned network migration**. The switch is deliberately rejected
when another CNI is already installed.

## Dedicated execution VM profile

After a separate runtime provisioning step using the
`cookscodeinc.pkgs.containerd` role on Debian or Ubuntu, use Kubernetes on the verified VM,
not on the physical Docker host:

```yaml
kubernetes_runtime_profile: "standalone"
kubernetes_manage_engine: true
kubernetes_install_crictl: true
kubernetes_manage_user_kubeconfig: false
kubernetes_cni_provider: "cilium"
```

Select non-overlapping pod and service networks in the deployment inventory.
Keep the administrative kubeconfig on the trusted control plane. This profile
is a reusable cluster prerequisite for sandbox controllers and automation
operators such as AWX; it does not install either application or establish
worker containment. Use separate trust boundaries for untrusted agent workloads
and privileged automation, and independently verify live network policy,
access controls, image provenance and cleanup before admitting workloads.

## Verification

```bash
sudo crictl --runtime-endpoint unix:///run/containerd/containerd.sock info
kubectl cluster-info
kubectl get nodes -o wide
kubectl get pods -A
helm list -A
```

The role's `meta/main.yml` declares Helm as a conditional Ansible role dependency so
it runs before Kubernetes cluster tasks on Debian/Ubuntu. This is the Ansible role
dependency, not a requirement to configure Helm release deployments in the Helm role.
The chart releases are owned solely by the Kubernetes role.

**Red Hat caveat:** Kubernetes package repo handling is present for Red Hat, but
`cookscodeinc.pkgs.helm` currently supports only Debian/Ubuntu. Managed CNI plugins
fail clearly on Red Hat until the Helm role is extended through package-management
conventions.

## Upstream docs

- [Calico Helm](https://docs.tigera.io/calico/latest/getting-started/kubernetes/helm)
- [Cilium kubeadm](https://docs.cilium.io/en/stable/installation/k8s-install-kubeadm/)
- [Kubernetes kubeadm](https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/)


## Preloaded control-plane bootstrap

The default online profile is unchanged. An opt-in `preloaded` profile
consumes packages and images staged independently on an isolated Debian-family
node. It does not download, install or authenticate those artifacts itself.
The operator must independently verify package signatures, bundle provenance,
image digests, node identity and network isolation before invocation.

```yaml
kubernetes_bootstrap_profile: "preloaded"
kubernetes_runtime_profile: "standalone"
kubernetes_preloaded_bootstrap_approved: true
# Supply kubernetes_preloaded_guest_uuid from the reviewed inventory.
kubernetes_cni_provider: "external"
kubernetes_manage_plugins: false
kubernetes_manage_user_kubeconfig: false
kubernetes_allow_control_plane_workloads: false
kubernetes_manage_join: false
kubernetes_verify_cluster: true
# Supply exact reviewed package versions, image references and digests,
# explicit API address and pod/service networks from the dedicated inventory.
```

The preloaded profile skips repository setup and package installation,
requires exact package and kubeadm version parity, sets kubeadm's
`imagePullPolicy: Never` and checks local CRI image tags and digests against
the exact kubeadm image list. It requires the reviewed external CNI boundary;
no CNI chart, join, user kubeconfig, workload scheduling change or destructive
lifecycle is supported by this profile. It is not an air-gap implementation:
the hypervisor/network policy must independently prohibit unwanted egress.
The kubelet and other system components may still attempt network requests.
A successful control-plane bootstrap is not node readiness, CNI acceptance,
or permission to run agents. Check mode cannot prove the rendered image
configuration; run the preloaded profile only after staging and review.

## Offline package installation entry point

Use `tasks_from: offline_packages` to transfer and install an independently
authenticated controller bundle on a dedicated Ubuntu 22.04 KVM guest before
calling the preloaded containerd and Kubernetes profiles. This entry point
does not contact repositories, initialize a cluster or start the runtime.
It accepts the bounded seven-package closure (containerd, runc, kubeadm,
kubelet, kubectl, cri-tools and kubernetes-cni), independently locked by
manifest and baseline digests and exact versions. The isolated APT simulation
must match the entire closure; upgrades and removals are rejected. Existing
exact installed package state is an unchanged result. A partial installation
fails closed and retains staging for investigation.

Controller-side signed package staging and image provenance validation remain
independent prerequisites. The caller must verify guest isolation and pinned
SSH identity before invoking the entry point.


## Offline controller preparation

Invoke the `prepare_offline` task entry point on a dedicated localhost play
using the local connection as a normal non-root user. The controller must
already have APT, GPG verification tools and the trusted Ubuntu archive
keyring. The exact Ubuntu 22.04 package baseline, independently reviewed
Kubernetes signing key and repository lock are inputs, not discovered trust
anchors. The role refuses changed signed Kubernetes metadata and any
dependency plan differing from the exact seven-package version map.
It downloads archives into a new private workspace without installing
anything. The resulting manifest receipt is exposed as
`kubernetes_offline_prepared_receipt`. Review and retain this receipt;
subsequent deployment runs should reuse the accepted bundle rather than
resolve current repository metadata again.


The offline entry points have no implicit Helm or repository role dependency.
Helm installation is confined to the online Debian control-plane path when
plugin management is enabled.

## Offline control-plane images

The `prepare_offline_images` entry point runs unprivileged on a local
controller. Supply the reviewed candidate image lock and independently
trusted publisher verification receipt digests. The source directory must
contain `candidate-image-lock.json`, `publisher-verification-receipt.json`,
each repository's signed index and selected AMD64 manifest, and
`verified-blobs/` named by SHA256. Publisher signatures must already have
been independently verified; a self-asserted receipt is not a trust anchor.
The helper verifies the selected manifest's membership in the signed index,
all image content hashes and the platform, then constructs a deterministic
OCI archive with exact tag and repository digest aliases. Reusing an exact
archive is unchanged. The role exposes its identity in
`kubernetes_offline_images_prepared_receipt`.

The `offline_images` entry point transfers the independently reviewed archive
to the exact Ubuntu 22.04 KVM guest. Before importing it verifies the entire
archive, exact kubeadm image list, guest UUID, active containerd 2.2.x with ready CRI and systemd cgroups, disabled
boot startup, inactive kubelet and absence of existing workloads. It uses
local containerd import into the Kubernetes namespace, not a registry pull.
An already complete exact image set is unchanged; partial or unexpected
references are rejected, not overwritten. Every required tag and repository
digest must be visible through CRI after import; local content must also be
complete and unpacked using overlayfs. The caller must independently
verify network containment and pinned SSH identity. Run this entry point
before cluster initialization; it does not initialize Kubernetes or authorize
workloads. Import is not a substitute for build provenance review.


Preloaded bootstrap also requires explicit approval and an exact KVM guest
UUID. It refuses an enabled containerd or kubelet boot service, verifies
the requested node API address and disjoint node, Pod, and service networks,
and refuses incomplete control-plane state before configuration changes.
Kubelet starts for the current session only; automatic startup remains
disabled and is checked after initialization. The external lifecycle
controller must independently establish fail-closed host containment.
Kubeadm initialization output is suppressed because it can contain
bootstrap credentials.

## Offline Cilium preparation

Use `tasks_from: prepare_offline_cilium` on an unprivileged local controller
with `kubernetes_offline_cilium_prepare_approved: true`. The controller
Ansible Python environment must provide PyYAML. This is preparation only,
not installation or authorization to execute CNI images.

The contract requires absolute paths `source`, `workspace`, `helm` and
`values`; exact `cilium_version` and `kubernetes_version`; and independently
reviewed SHA256 values `lock_sha`, `chart_sha`, `helm_sha`, `values_sha`
and `render_sha`. The source contains the signed chart archive
`cilium-<version>.tgz`, `candidate-images.json`, each image's signed index
and selected AMD64 manifest, and `verified-blobs/` named by SHA256.
Publisher verification must already be performed and the lock independently
reviewed. A self-generated receipt is not sufficient proof of trust.

The prepared profile uses Kubernetes IPAM, IPv4 tunnel networking,
existing kube-proxy, no masquerading, no IPv6, no L7 proxy, and no Hubble.
The output permits only the reviewed Cilium agent and generic operator,
with exact platform digests and imagePullPolicy Never. The signed Envoy
image may exist in the input inventory but is not included or executed in
this minimal profile. CNI privileges and RBAC are part of the independently
reviewed exact manifest. Do not treat preparation as a runtime isolation
or build-provenance acceptance.

The role renders from the locally authenticated Helm binary and chart,
requires exact reviewed manifest bytes, validates the workload/image
closure, constructs a deterministic OCI archive, and returns the artifact
identities through `kubernetes_offline_cilium_prepared_receipt`. Repeat
preparation of identical content is unchanged. It does not access a
Kubernetes API, install packages, pull images or mutate the guest.

Use `tasks_from: offline_cilium_images` only after the original control-plane
image import has passed, before kubelet starts. Supply the independent
control-plane archive and digest, seven-image map, Cilium archive and digest,
two-image map, exact guest UUID and Kubernetes release. The explicit
Cilium import approval defaults to false. The entry point checks the full
content closure of both archives, checks disk staging capacity in /var/tmp,
requires the original exact runtime
references and unpacked content, and imports only the two additional
images without registry access. A complete combined set is unchanged;
unexpected, incomplete or conflicting images are rejected, not repaired.
It does not start kubelet, initialize Kubernetes or install Cilium.

### Dedicated preloaded node identity

The preloaded profile sets the kubelet node IP explicitly to the reviewed
private API address, so it does not rely on default-route discovery. A
separate control-plane endpoint, if supplied, must be that same address
and bind port. The rendered kubeadm configuration is validated before
starting kubelet. Bootstrap-token authentication is disabled at the API
server; the kubeadm bootstrap-token phase is retained because it also
configures node certificate rotation and API-to-kubelet access. Existing
control-plane manifests must already satisfy the authentication policy;
the role does not rewrite a running static Pod to change this setting.
After initialization, verify the actual static Pod argument, node
InternalIP and control-plane NoSchedule taint. This does not authorize
untrusted workloads, provide a join path, or establish restart containment.

### Offline static Pod image policy

For preloaded bootstrap, kubeadm receives an exact root-owned patch directory
outside its static Pod manifest directory. Four strategic patches pin etcd and
the control-plane containers to the independently reviewed platform digests
and set their image pull policy to Never. The role refuses incomplete or
different patch content instead of overwriting it. The API server and all
other static Pods must satisfy the policy on existing and newly initialized
control planes. The kubeadm addon phase is deliberately deferred; the
bootstrap-token phase is not skipped. CoreDNS and kube-proxy must be installed
from separately reviewed offline manifests before CNI acceptance. No online
profile behavior changes. Existing initialized control planes without this
policy require review rather than automatic static Pod rewriting.

### Offline system networking

The explicit `tasks_from: offline_system_network` entry point is a separate
guest-only phase after preloaded control-plane initialization and independent
outer containment acceptance. Supply the reviewed guest UUID, node name,
private API endpoint, Pod and service networks, allocated node Pod CIDR,
the seven control-plane and two Cilium image locks, and the independent
`kubernetes_offline_system_manifests` map. Its three keys are
`kube-proxy`, `coredns`, and `cilium`; each contains an absolute controller
`path` and exact `sha256` of the reviewed manifest. The controller Python
environment must provide PyYAML. The Cilium render must be the reduced
profile without cluster-wide secret reads or secret synchronization.

The controller verifies the whole resource and image inventory before
guest mutation. The guest must have the exact initialized API, node, static
Pod image policy, retained control-plane taint, disabled boot services and
local images. The entry point refuses to adopt unmarked existing objects,
or reconcile managed drift automatically. It adds a digest ownership
annotation and removes only kubeadm's create-only DNS resourceVersion
sentinel. It creates only missing reviewed resources, in dependency order,
using atomic create without overwriting existing objects. Server-side diff
checks managed drift on repeat runs. It checks rollout and
node readiness; it never removes the control-plane taint or installs
application workloads. A partial result requires operator review. Neither
the offline manifest validator nor the live CNI is an outer isolation
boundary. Verify live containment before and after this entry point.

## Repository signing key

Before the online package repository is written, the role reads the key it serves. The run stops, with the repository
untouched, when the key is not exactly the one with `kubernetes_repo_key_fingerprint` or has run out; it says so
`kubernetes_repo_key_warning_days` days before. Signature checking stays on. A later run takes a renewed key by itself.

`kubernetes_repo_key_url` reads the key from somewhere else, for example from the repository of a newer release when
that one already serves a renewed copy of the same key. The fingerprint is checked there too:

```yaml
kubernetes_repo_key_url: "https://packages.example.invalid/core:/stable:/v1.99/deb/Release.key"
```

The offline and preloaded profiles use their own staged keyring and are not covered.

## Kernel settings files

The role writes `/etc/sysctl.d/99-cookscodeinc-kubernetes.conf` and `/etc/modules-load.d/cookscodeinc-kubernetes.conf`.
A `*kubernetes.conf` file in those folders with exactly the same content is a second copy and is removed; a file with
anything else in it stays.

## Behind a web proxy

Set `kubernetes_http_proxy` and `kubernetes_https_proxy` for what this role fetches itself, and the `containerd_` pair
of the containerd role for the images. `kubeadm` is run without them, so no proxy is written into the control plane. An
address with a user name or password is refused, because Ansible would print it at `-vvv`.

```yaml
containerd_http_proxy: "http://proxy.example.invalid:3128"
containerd_https_proxy: "http://proxy.example.invalid:3128"
containerd_no_proxy: "localhost,127.0.0.1,.example.invalid,10.96.0.0/12"
kubernetes_http_proxy: "{{ containerd_http_proxy }}"
kubernetes_https_proxy: "{{ containerd_https_proxy }}"
```
