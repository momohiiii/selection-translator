# Changes to Selection Translator

Run both commands from this directory on Windows x64:

```powershell
python -B -m unittest discover -s tests -v
python -B build_release.py
```

| Rule | Enforcement |
| --- | --- |
| Change the Windows logon task only when the user changes the startup setting or explicitly runs the install command. | `login_startup.py` owns task registration. `startup.ps1` delegates to it. Desktop tests cover saving preferences with logon already enabled and explicitly changing the checkbox. |
| A release ZIP must initialize Python, Tk, and the app from its extracted files. | `build_release.py` starts the bundled Python with an isolated empty profile before replacing the artifact. The Windows workflow runs the same build. |
| Keep local credentials and settings outside source and release artifacts. | Local preferences use user-scoped DPAPI and Windows user storage. The build starts from a source allowlist, scans ZIP members, and verifies that the isolated profile starts without a key. Tests exercise private paths and suspected tokens. |
| Resolve the automatic target in `deepseek_service.resolve_target`. | The request and result formatting use the same resolved language. Regression tests cover English typography, Han text, and explicit target choices. |
