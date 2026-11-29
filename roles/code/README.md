# Code

[Visual Studio Code](https://github.com/microsoft/vscode) (commonly known as VS Code) is a free, lightweight, and extensible source-code editor developed by Microsoft. Available across Windows, macOS, Linux, and web browsers, it combines the simplicity of a fast text editor with powerful developer tools like debugging, version control, and AI assistance.

## Role Variables

| Variable | Type | Description / Choices | Default |
| :--- | :--- | :--- | :--- |
| `code_state` | str | Requested lifecycle state. Supported operations follow the existing role tasks. | `"present"` |
| `code_download_url` | str | Base URL for the package repository. | `"https://packages.microsoft.com"` |
| `code_manage_plugins` | bool | Manage editor extensions. | `false` |
| `code_debug` | bool | Display the requested role state without exposing configuration secrets. | `false` |

## Author Information

Maintained by **Jared W. Cook** as part of the core infrastructure and package management ecosystem.
