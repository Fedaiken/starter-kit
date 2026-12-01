"""Line endings: the tracked `.gitattributes` alone decides that a text file is
LF on disk, on every OS and whatever `core.autocrlf` says on the machine.

Why: Git for Windows turns `core.autocrlf` on by default, so with plain
`* text=auto` every checkout wrote CRLF while every tool here writes LF. The
document gate then had to weigh a file as git would check it out, and a file
just written weighed less than the same file checked out. `* text=auto eol=lf`
ends that at the cause: one set of bytes on disk, on every machine, and the
gate weighs those bytes (`scripts/check_docs.py`, check 1).

Four cases: the attribute line proved on a throwaway repository with
`core.autocrlf=true` (LF with it, CRLF without it); a file declared
`eol=crlf` keeps CRLF, the one way to keep CRLF bytes; the line and the binary
kinds kept; and every tracked text file in this tree LF on disk, save a file
`.gitattributes` declares `eol=crlf`.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ATTRIBUTES = ROOT / ".gitattributes"
#: The line that makes every text checkout LF.
LF_LINE = "* text=auto eol=lf"
#: The binary kinds `.gitattributes` declares, so git never rewrites one.
BINARY = ("pdf", "docx", "xlsx", "png", "jpg", "jpeg", "heic", "zip")


def git(cwd: Path, *args: str) -> subprocess.CompletedProcess:
    """git with no GIT_* variable from the calling window and no global or
    system config: the case sets every setting it depends on."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(["git", "-c", "core.autocrlf=true", *args], cwd=str(cwd), env=env,
                          capture_output=True, check=True)


def checkout_under_autocrlf(tmp_path: Path, attributes: str) -> Path:
    """Commit LF files under `attributes` in a repository with core.autocrlf=true,
    clone it the same way, and return the clone: a checkout as a Windows machine makes one."""
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    git(src, "init", "-q", "-b", "main")
    git(src, "config", "core.autocrlf", "true")
    (src / ".gitattributes").write_text(attributes, encoding="utf-8", newline="\n")
    (src / "notes.md").write_bytes(b"one\ntwo\n")
    (src / "keep.bat").write_bytes(b"@echo off\nexit /b 0\n")
    git(src, "add", "-A")
    git(src, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
        "commit", "-q", "-m", "start")
    git(tmp_path, "clone", "-q", str(src), str(dst))
    return dst


def test_this_projects_attributes_check_text_out_lf_under_autocrlf(tmp_path):
    dst = checkout_under_autocrlf(tmp_path, ATTRIBUTES.read_text(encoding="utf-8"))
    assert (dst / "notes.md").read_bytes() == b"one\ntwo\n"


def test_without_the_line_the_same_checkout_is_crlf(tmp_path):
    kept = "".join(line for line in ATTRIBUTES.read_text(encoding="utf-8").splitlines(keepends=True)
                   if line.strip() != LF_LINE)
    dst = checkout_under_autocrlf(tmp_path, "* text=auto\n" + kept)
    assert (dst / "notes.md").read_bytes() == b"one\r\ntwo\r\n"


def test_a_file_declared_eol_crlf_keeps_crlf(tmp_path):
    attributes = ATTRIBUTES.read_text(encoding="utf-8") + "keep.bat eol=crlf\n"
    dst = checkout_under_autocrlf(tmp_path, attributes)
    assert (dst / "keep.bat").read_bytes() == b"@echo off\r\nexit /b 0\r\n"
    assert (dst / "notes.md").read_bytes() == b"one\ntwo\n"


def test_the_attributes_keep_the_lf_line_and_the_binary_kinds():
    lines = [line.strip() for line in ATTRIBUTES.read_text(encoding="utf-8").splitlines()]
    assert LF_LINE in lines, f".gitattributes lost `{LF_LINE}`: a checkout then follows core.autocrlf"
    missing = [kind for kind in BINARY if f"*.{kind} binary" not in lines]
    assert missing == [], f".gitattributes no longer declares these binary: {missing}"
    said = git(ROOT, "check-attr", "eol", "--", "CLAUDE.md").stdout.decode("utf-8")
    assert said.splitlines() == ["CLAUDE.md: eol: lf"]


def test_no_tracked_text_file_is_crlf_or_mixed_on_disk():
    """`git ls-files --eol`: a text file CRLF or mixed in this tree, and not
    declared `eol=crlf`, is named. A checkout cannot write one (the first case),
    so its writer did: a Python text write with no `newline="\\n"` is CRLF on
    Windows. Fix the writer, then put the file to LF (every CRLF as LF, nothing else)."""
    rows = git(ROOT, "ls-files", "--eol", "-z").stdout.decode("utf-8", "replace").split("\0")
    wrong = []
    for row in rows:
        meta, tab, rel = row.partition("\t")
        if not tab:
            continue
        on_disk = next((f for f in meta.split() if f.startswith("w/")), "")
        if on_disk in ("w/crlf", "w/mixed") and "eol=crlf" not in meta:
            wrong.append(f"{on_disk[2:]}: {rel}")
    assert wrong == [], (f"{len(wrong)} tracked text file(s) not LF on disk. Git checks text out LF, so the "
                         f"writer of each named file lacks newline=\"\\n\" (Python writes CRLF on Windows without "
                         f"it): pass it there, then put the file to LF.\n" + "\n".join(wrong))
