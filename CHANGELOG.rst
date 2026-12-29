===============================
cookscodeinc pkgs Release Notes
===============================

.. contents:: Topics

v1.0.0
======

Release Summary
---------------

This is the initial release of the cookscodeinc.pkgs collection. Ansible roles for system package management.

Minor Changes
-------------

- Add Molecule role contract scenarios and opt-in disposable-target runtime tests.
- Add non-rotating host keytab extraction, delivery and cleanup routines for MIT Kerberos.
- Add package lifecycles for AppArmor, NVIDIA, SELinux, Vault and the WireGuard web interfaces.
- Complete missing argument specifications and debug toggles for existing package roles.
- Implement the package-managed K3s and Podman lifecycle and add Jellyfin and Podman Molecule scenarios.
- Manage the virtual console configuration without removing shared system packages.
- Mirror validated Galaxy collection archives and checksums to GitHub Releases when enabled.
- Preview project documentation locally with Docker Compose and live reload.
- Reconcile shared development tooling, protected CLA storage, documentation, and Galaxy publication.
- Use the shared Cook's Code, Inc. spelling dictionary and align development dependencies with the collection template.

Breaking Changes / Porting Guide
--------------------------------

- Use the cookscodeinc namespace and updated fully qualified collection names.

Bugfixes
--------

- Correct stale task references, invalid parameters, metadata and YAML lint findings.
- Keep Ansible lint dependencies compatible with Python 3.11.
- Supply the documented DHCP prefix-length default and recognize the Quickemu lifecycle variable.
- Use role-specific internal result and fact names for compatibility with updated Ansible lint.

New Plugins
-----------

Filter
~~~~~~

- cookscodeinc.pkgs.to_ntlm - Convert a plaintext password into an NTLM MD4 hash.
