# ROS2 (Robotic Operating System)

[ros2](https://docs.ros.org/en/crystal/Installation/Linux-Install-Debians.html#linux-ros1-add-pkgs)  

**Notes:** [Distributions](https://docs.ros.org/en/jazzy/Releases.html)  

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `ros2_flavor` | str | ROS package flavor. | `"desktop"` |
| `ros2_state` | str | `present` adds the repository and installs; `absent` uninstalls the ROS 2 packages (shared dependencies stay); `teardown` also removes the repository. Choices: `present`, `absent`, `teardown`. | `"present"` |
| `ros2_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and container management ecosystem.
