# satan-st CI overlay

Uses the current preserved-PATH `PythonBashBootstrap.java` (SHA-256 pinned by the guard) and the current consent-gated `satan-st.bash`. The wrapper adapts only the single PATH block to the exact input expected by the branch-pinned native hook; the hook then restores equivalent PATH-preserving behavior. It refuses version drift and commits only the restored manifest, bootstrap, and one shell asset in the disposable CI workspace.

The separate read-only SAF bridge is intentionally not mixed in: it belongs to a different package/runtime/API and cannot replace this all-files-access shell command without changing the requested behavior. The command itself asks Android to show the app-specific permission screen; user consent is required and never inferred.
