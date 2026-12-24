"""Add "First Look" to Finder's right-click menu for PDFs.

    .venv/bin/python -m src.install_quick_action

It writes one small Automator file to ~/Library/Services. To remove the menu
item, delete that file. Run this again if the project folder moves.
"""

import plistlib
import shlex
import sys
import uuid
from pathlib import Path

from src.config import PROJECT

NAME = "First Look"
SERVICES = Path.home() / "Library" / "Services"


def shell_script(dry_run=False):
    python = shlex.quote(str(PROJECT / ".venv" / "bin" / "python"))
    flag = " --dry-run" if dry_run else ""
    # "&" lets Finder carry on while the run continues in the background.
    return f'cd {shlex.quote(str(PROJECT))} || exit 1\nnohup {python} -m src.launch{flag} "$@" >/dev/null 2>&1 &\n'


def build(folder, dry_run=False):
    """Write the action into `folder` and return its path."""
    contents = folder / f"{NAME}.workflow" / "Contents"
    contents.mkdir(parents=True, exist_ok=True)
    info = {"NSServices": [{
        "NSMenuItem": {"default": NAME},
        "NSMessage": "runWorkflowAsService",
        "NSRequiredContext": {"NSApplicationIdentifier": "com.apple.finder"},
        "NSSendFileTypes": ["com.adobe.pdf"],
    }]}
    action = {
        "AMAccepts": {"Container": "List", "Optional": True, "Types": ["com.apple.cocoa.string"]},
        "AMActionVersion": "2.0.3",
        "AMApplication": ["Automator"],
        "AMProvides": {"Container": "List", "Types": ["com.apple.cocoa.string"]},
        "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action",
        "ActionName": "Run Shell Script",
        "ActionParameters": {
            "COMMAND_STRING": shell_script(dry_run),
            "CheckedForUserDefaultShell": True,
            "inputMethod": 1,  # pass the chosen files as arguments
            "shell": "/bin/zsh",
            "source": "",
        },
        "BundleIdentifier": "com.apple.RunShellScript",
        "CFBundleVersion": "2.0.3",
        "Class Name": "RunShellScriptAction",
        "InputUUID": str(uuid.uuid4()).upper(),
        "OutputUUID": str(uuid.uuid4()).upper(),
        "UUID": str(uuid.uuid4()).upper(),
    }
    document = {
        "AMApplicationBuild": "523", "AMApplicationVersion": "2.10", "AMDocumentVersion": "2",
        "actions": [{"action": action, "isViewVisible": 1}],
        "connectors": {},
        "workflowMetaData": {
            "serviceApplicationBundleID": "com.apple.finder",
            "serviceInputTypeIdentifier": "com.apple.Automator.fileSystemObject.PDF",
            "serviceOutputTypeIdentifier": "com.apple.Automator.nothing",
            "serviceProcessesInput": 0,
            "workflowTypeIdentifier": "com.apple.Automator.servicesMenu",
        },
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    (contents / "document.wflow").write_bytes(plistlib.dumps(document))
    return contents.parent


if __name__ == "__main__":
    print(f"Installed: {build(SERVICES)}", file=sys.stdout)
