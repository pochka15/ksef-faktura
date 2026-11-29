"""The files under one data folder (`~/.config/ksef`, `$KSEF_HOME` to change it). The only place that touches
the disk and the network; everything it returns is plain core data.

    Workspace      paths, reads, writes (workspace.py)
    ops            generate, plan/send, fetch, compare (ops.py), `build` an invoice from a job (build.py)
    job            JSON jobs for `ksef run` (job.py)
    keychain       the token store protocol and the macOS Keychain
"""

from workspace.keychain import MacKeychain, TokenStore
from workspace.store import SentRecord, Stored, WorkspaceError
from workspace.workspace import Workspace

__all__ = ["MacKeychain", "SentRecord", "Stored", "TokenStore", "Workspace", "WorkspaceError"]
