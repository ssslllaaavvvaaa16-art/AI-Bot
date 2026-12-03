"""Audit all commits reachable from local refs. Report locations, never matched values."""
import re
import subprocess
from pathlib import PurePosixPath

PRIVATE_PATH = re.compile(
    r"(?:^|/)(?:research|secrets|output[^/]*)(?:/|$)"
    r"|(?:^|/)(?:settings(?:\.local)?\.json|envelope\.json|\.env(?:\.[^/]+)?)$"
    r"|\.(?:db(?:-wal|-shm)?|sqlite[\w.-]*|dpapi|eml|pst|ost|mbox|zip|7z|rar|tar(?:\.gz)?|pfx|p12|key|pem)$",
    re.I,
)
RULES = {
    "token": re.compile(rb"\b(?:ghp_|github_pat_|gh[ousr]_|AKIA|sk-[A-Za-z0-9])[-_A-Za-z0-9]{20,}"),
    "private-key": re.compile(rb"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
    "secret-literal": re.compile(rb"""(?im)^\s*['"]?(?:WMB_MAX_TOKEN|WMB_WEBHOOK_SECRET|WMB_SMTP_PASSWORD|MAX_BOT_TOKEN|SMTP_PASSWORD|API_TOKEN|PASSWORD)['"]?\s*[:=]\s*['"]([^'"\r\n]{8,})['"]\s*[,;]?\s*$"""),
    "credential-in-url": re.compile(rb"https?://[^/\s:<>]+:[^/\s@<>]+@[^/\s<>]+"),
    "chat-id-literal": re.compile(rb"""["']?(?:chat_id|chatId)["']?\s*[:=]\s*["']?-?\d{7,}\b"""),
}
EMAIL = re.compile(rb"\b[A-Za-z0-9_.+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b", re.I)


def git(*args):
    return subprocess.check_output(["git", *args])


def main():
    commits = git("rev-list", "--all").splitlines()
    blobs = {}
    findings = set()
    for commit in commits:
        for record in git("ls-tree", "-r", "-z", commit.decode()).split(b"\0"):
            if not record:
                continue
            meta, raw_path = record.split(b"\t", 1)
            _, kind, sha = meta.split()
            path = raw_path.decode("utf-8", "replace")
            if PRIVATE_PATH.search(path):
                findings.add(("private-path", path))
            if kind == b"blob":
                blobs.setdefault(sha, set()).add(path)
    for sha, paths in blobs.items():
        data = git("cat-file", "blob", sha.decode())
        paths = sorted(paths)
        if b"\0" in data or data.startswith(b"SQLite format 3"):
            findings.add(("binary-review", paths[0]))
            continue
        if all(PurePosixPath(path).name == "audit_git_history.py" for path in paths):
            continue
        for label, rule in RULES.items():
            if label == "secret-literal":
                matched = any(match.group(1) not in (b"WMB_MAX_TOKEN", b"WMB_WEBHOOK_SECRET", b"WMB_SMTP_PASSWORD")
                              for match in rule.finditer(data))
            else:
                matched = bool(rule.search(data))
            if matched:
                findings.add((label, paths[0]))
        if any(match.lower() != b"users.noreply.github.com" and not match.lower().endswith(b".invalid")
               for match in EMAIL.findall(data)):
            findings.add(("email-review", paths[0]))
    print(f"commits={len(commits)} blobs={len(blobs)} findings={len(findings)}")
    for kind, path in sorted(findings):
        print(f"{kind}: {path}")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
