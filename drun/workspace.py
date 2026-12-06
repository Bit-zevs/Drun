"""File-system tools for an agent, restricted to a dedicated workspace.

The implementation is based on the Workspace component from
Bit-zevs/Drun@lab-1/drun-assistant.
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, value):
        path = (self.root / value).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Путь выходит за пределы workspace")
        return path

    def read(self, path):
        with self.path(path).open(encoding="utf-8-sig") as stream:
            return stream.read(12000)

    def write(self, path, content):
        target = self.path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(content.encode())
        try:
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
        return str(target.relative_to(self.root))

    def instructions(self, path):
        target = self.path(path)
        current = target if target.is_dir() else target.parent
        folders = [current, *current.parents]
        output = {}
        for folder in reversed(folders):
            if folder.is_relative_to(self.root):
                for filename in ("AGENTS.md", "AGENTS.override.md"):
                    candidate = self.path(str(folder / filename))
                    if candidate.is_file():
                        relative = str(candidate.relative_to(self.root))
                        output[relative] = self.read(relative)
        return output

    def tree(self, path):
        root = self.path(path)
        entries = []
        for folder, dirs, files in os.walk(root):
            relative = Path(folder).relative_to(root)
            dirs[:] = sorted(d for d in dirs if d not in {".git", "__pycache__"}
                             and not (Path(folder) / d).is_symlink())
            entries.extend(str(relative / name) + "/" for name in dirs)
            entries.extend(str(relative / name) for name in sorted(files))
            if len(entries) >= 300:
                break
        return entries[:300]

    def skills(self):
        catalog = {}
        for base in ("skills", ".agents/skills"):
            for file in sorted(self.path(base).glob("*/SKILL.md")):
                relative = str(file.relative_to(self.root))
                source = self.read(relative)
                match = re.match(r"---\s*\n(.*?)\n---", source, re.S)
                if match:
                    header = match[1]
                    name = re.search(r"^name:\s*['\"]?([a-z0-9-]+)", header, re.M)
                    description = re.search(r"^description:[ \t]*(.*)", header, re.M)
                    if name and description and name[1] == file.parent.name:
                        value = description[1].strip()
                        if value in {"|", ">", "|-", ">-"}:
                            value = " ".join(re.findall(r"^[ \t]+(.+)", header[description.end():], re.M))
                        catalog[name[1]] = (value.strip("'\""), relative)
        return catalog

    def skill(self, name):
        return self.read(self.skills()[name][1])

    def shell(self, command, shell):
        runners = {"bash": ["bash", "-lc"], "pwsh": ["pwsh", "-NoProfile", "-NonInteractive", "-Command"]}
        args = runners[shell]
        # Docker stops the container even if the command launches child processes.
        result = subprocess.run([
            "docker", "run", "--rm", "--pull=never", "--network=none", "--read-only",
            "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=64", "--memory=256m", "--cpus=1",
            "--user=65534:65534", "--env=HOME=/tmp",
            "--tmpfs=/tmp:rw,nosuid,nodev,size=32m",
            "--mount", f"type=bind,source={self.root},target=/work,readonly",
            "drun-sandbox", "timeout", "-k", "2", "20", *args, command,
        ], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45)
        return {"code": result.returncode, "output": result.stdout[:12000].decode("utf-8", errors="replace")}

