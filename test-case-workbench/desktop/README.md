# Desktop distribution

The desktop package starts the same FastAPI platform on `127.0.0.1:8765` and opens it in an isolated Electron window. Its embedded Python runtime includes the frontend, Skill rules, validation scripts, XML converter and XMind exporter.

Build prerequisites are documented in `docs/architecture-and-usage.md`.

Packaged entry points:

```text
AI Test Case Workbench                                  Open the desktop UI
ai-test-case-workbench-tool cli health                  Invoke the platform CLI
ai-test-case-workbench-tool mcp                         Run the MCP stdio server
```

The console tool lives below the packaged application's `resources/runtime/ai-test-case-workbench-tool/` directory. Its MCP and CLI modes start the embedded platform automatically when it is not already running. Keeping it separate from the GUI executable makes MCP stdio reliable on Windows and usable without a display server on Linux.
