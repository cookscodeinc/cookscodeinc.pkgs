# Pulse Audio

[PulseAudio](https://www.freedesktop.org/wiki/Software/PulseAudio/?__goaway_challenge=meta-refresh&__goaway_id=3ebae4f38716a27edf7606f4b3b1c9da&__goaway_referer=https%3A%2F%2Fwww.google.com%2F) is a general-purpose Linux sound server that acts as middleware between your applications and audio hardware. It enables advanced volume control, network audio streaming, and simultaneous audio routing, running securely on a per-user basis rather than globally as root

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `pulseaudio_state` | str | `present` installs and configures; `absent` stops the service and uninstalls; `teardown` also removes PulseAudio's settings and state. Both leave the dependencies (`pulseaudio_dep_pkg_names`) installed. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `pulseaudio_enable_network` | bool | Enable network access. | `true` |
| `pulseaudio_auth_anonymous` | int | PulseAudio anonymous authentication setting (existing numeric format). | `1` |
| `pulseaudio_is_server` | bool | Select server configuration. | `false` |
| `pulseaudio_server_ip` | str | Server address. | `""` |
| `pulseaudio_port` | str | Service port; retains the existing default value type. | `"4713"` |
| `pulseaudio_system_wide` | bool | Enable system-wide configuration. | `false` |
| `pulseaudio_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.

<!--
Authors Notes:

# https://gist.github.com/xarinatan/c415341ff34eab445cfb073988dcf6c1

Future Ideas:
* Setting up automatic service discovery (Avahi/mDNS) so we don't have to hardcode IP addresses.
* Mapping microphones and input devices to stream audio back the other way.
* Adding real-time CPU prioritization rules to prevent audio stuttering when the network gets busy.
-->
