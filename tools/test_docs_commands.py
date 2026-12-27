#!/usr/bin/env python3
"""Regression checks for shell commands shown in the active documentation.

Active set (explicit): README.md, SKILL.md, docs/v1.1.5/**/*.md, docs/v1.1.6/**/*.md,
references/**/*.md, examples/**/*.md and agents/* (path entries only).
Historical docs -- everything else under docs/ (v1.0.x-v1.1.4 plans,
traceability and evidence) -- are excluded: they intentionally record
commands as run at the time, including external evidence scripts that are
not in this repository.  Their count is computed and reported by
test_active_set_and_historical_exclusion.

What is checked for every fenced shell block (sh/bash/shell/console/zsh,
plus unlabeled fences whose every line is a known command) in active docs:

* ``bash -n`` syntax (skipped when bash is absent) and no stray diff
  markers (``+ python ...``), which bash -n alone accepts;
* referenced in-repo paths exist (python entry points, ``cd``/``gradle -p``/
  ``godot --path`` targets, unittest discover dirs + patterns, executed
  .sh files, other known-top-level paths), with explicit placeholder and
  generated-output allowlists below;
* flags of ``python <script> ...`` invocations are valid per the script's
  own argparse ``--help`` output, fetched at test time (top level plus any
  subcommand help named in the invocation), so CLI changes such as new
  gles.py options need no test edits.  Inline ``python tools/gles.py ...``
  invocations in prose are flag-checked the same way;
* blocks that need a device/SDK/provider/network or contain placeholder
  paths state that condition in the surrounding text.

Safe documented gles.py commands (route/diagnose/check/doctor with no
placeholder, device, evidence or store arguments) are actually executed
with PYTHONDONTWRITEBYTECODE=1 and a timeout, and must exit 0 with JSON
on stdout.  ``doctor`` is executed too when the CLI provides it, even if
no doc shows it.  Nothing else from the docs is executed.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
SHELL_LANGS = {"sh", "bash", "shell", "console", "zsh"}
COMMAND_STARTERS = ("python", "python3", "adb", "gradle", "godot", "bash", "sh")
KNOWN_TOP = ("tools", "benchmarks", "examples", "references", "docs", "assets", "agents")

# --- Explicit placeholder / allowlist handling -------------------------------
# Tokens matching these are reader-supplied placeholders, not repo paths.
PLACEHOLDER_RES = [
    re.compile(r"^/path/to(/|$)"),
    re.compile(r"^path/to(/|$)"),
    re.compile(r"<[^>]+>"),                      # <serial>, <目录>, ...
    re.compile(r"^(DRIVER|REPORT)[A-Z_]*(\.json)?$"),
    re.compile(r"^[A-Z_]+_REPORT\.json$"),
    re.compile(r"^NEW_RESULT_DIRECTORY$"),
    re.compile(r"^SHA256_FROM_BUILD$"),
    re.compile(r"^YYYY-MM-DD$"),
    re.compile(r"^emulator-\d+$"),               # example adb serial
    re.compile(r"^(capture\.pftrace|capture\.metadata\.json|graph\.json|trace\.json)$"),
    re.compile(r"\$[A-Za-z_{]"),                 # shell variables
]
# Generated build outputs referenced by install/run commands.
GENERATED_RES = [
    re.compile(r"(^|/)build/outputs/.*\.apk$"),
    re.compile(r"^/tmp/"),
]
# Flags whose value is an output the command creates, not an input path.
OUTPUT_FLAGS = {"--output", "--replay-out", "--archive", "--store", "-o"}
# Python entry points without argparse: flags cannot be help-validated.
# Any other non-argparse script gaining documented flags fails this test
# until it is reviewed and added here with a reason.
NON_ARGPARSE_ALLOWLIST = {
    "benchmarks/product_smoke/odd_video.py": "positional shader/output args only",
    "examples/validation/compile-legacy.py": "no arguments; CXX env override",
    "examples/android_cases/resource-switch/verify-g04.py": "manual argv parsing",
    "tools/check_v115_agent_preflight.py": "no arguments",
}
# Documented commands that may be executed by this test.
SAFE_SUBCOMMANDS = {"route", "diagnose", "check", "doctor"}
SAFE_FLAGS = {"--api", "--backend", "--symbol", "--extension"}
# Surrounding-text markers proving a device/SDK/network/placeholder block
# states its verification condition (bilingual; docs mix zh/en).
CONDITION_KEYWORDS = [
    "placeholder", "substitute", "replace", "provisioned", "trusted",
    "installed", "install", "prewarmed", "authorized", "connected",
    "network", "offline", "requires", "required", "existing", "actual",
    "not_run", "占位", "替换", "已安装", "已配置", "已预热", "已连接",
    "网络", "离线", "需要", "须", "实际", "已有", "新目录", "尚不存在",
    "同一 shell", "序列号",
]


def is_placeholder(token):
    return any(r.search(token) for r in PLACEHOLDER_RES)


def is_generated(token):
    return any(r.search(token) for r in GENERATED_RES)


def active_files():
    files = [ROOT / "README.md", ROOT / "SKILL.md"]
    for version in ("v1.1.5", "v1.1.6"):
        files += sorted((ROOT / "docs" / version).rglob("*.md"))
    files += sorted((ROOT / "references").rglob("*.md"))
    files += sorted((ROOT / "examples").rglob("*.md"))
    return files


def historical_files():
    return [p for p in sorted((ROOT / "docs").rglob("*.md"))
            if p.relative_to(ROOT).parts[1] not in {"v1.1.5", "v1.1.6"}]


FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})\s*([A-Za-z0-9_-]*)\s*$")


def shell_blocks(path):
    """Yield (start_line, lang, body_lines, all_lines) for shell fences."""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    i = 0
    while i < len(lines):
        m = FENCE_RE.match(lines[i])
        if not m:
            i += 1
            continue
        marker, lang, start, body = m.group(1)[0], m.group(2).lower(), i + 1, []
        i += 1
        while i < len(lines):
            m2 = FENCE_RE.match(lines[i])
            if m2 and m2.group(1)[0] == marker and not m2.group(2):
                break
            body.append(lines[i])
            i += 1
        i += 1
        if lang in SHELL_LANGS:
            yield start, lang, body, lines
        elif lang == "":
            code = [b.strip() for b in body if b.strip() and not b.strip().startswith("#")]
            if code and all(c.split()[0].rstrip("\\") in COMMAND_STARTERS
                            or re.match(r"^[A-Z_]+=\S+\s+(python3?|adb|gradle)\b", c)
                            for c in code):
                yield start, "(unlabeled)", body, lines


def logical_lines(body):
    out, buf = [], ""
    for line in body:
        buf = buf + line.rstrip()
        if buf.endswith("\\"):
            buf = buf[:-1] + " "
            continue
        out.append(buf)
        buf = ""
    if buf:
        out.append(buf)
    return out


def segments(line):
    """Split one logical shell line into argv lists per simple command."""
    line = line.strip()
    if not line or line.startswith("#"):
        return []
    line = re.sub(r"^\$\s+", "", line)  # console prompt
    try:
        lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        lexer.commenters = "#"
        toks = list(lexer)
    except ValueError:
        toks = line.split()
    result, current = [], []
    for tok in toks:
        if tok in ("|", "||", "&&", ";", ">", ">>", "<", "(", ")"):
            if current:
                result.append(current)
            current = [tok] if tok in (">", ">>") else []
        else:
            current.append(tok)
    if current:
        result.append(current)
    return result


def command_argv(seg):
    """Strip redirections and VAR=value prefixes; return (cmd, args)."""
    if not seg or seg[0] in (">", ">>"):
        return None, []
    i = 0
    while i < len(seg) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", seg[i]):
        i += 1
    if i >= len(seg):
        return None, []
    return seg[i], seg[i + 1:]


def collect():
    blocks, invocations = [], []  # invocations: (doc, line, script, argv)
    for path in active_files():
        rel = path.relative_to(ROOT).as_posix()
        for start, lang, body, lines in shell_blocks(path):
            segs = []
            for line in logical_lines(body):
                for seg in segments(line):
                    cmd, args = command_argv(seg)
                    if cmd:
                        segs.append((cmd, args, seg))
                        if cmd in ("python", "python3", "py") and args \
                                and args[0].endswith(".py"):
                            invocations.append((rel, start, args[0], args[1:]))
            blocks.append(dict(doc=rel, start=start, lang=lang, body=body,
                               lines=lines, segs=segs))
    # Inline gles.py invocations in prose (flag validation + safe execution).
    seen = {(s, tuple(a)) for _, _, s, a in invocations}
    for path in active_files():
        rel = path.relative_to(ROOT).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        for m in re.finditer(r"python3?\s+(tools/gles\.py)\b([^\n`]*)", text):
            rest = re.split(r"\s(?:\|\||&&|\||>)\s", m.group(2))[0]
            try:
                argv = shlex.split(rest)
            except ValueError:
                continue
            if (m.group(1), tuple(argv)) not in seen:
                seen.add((m.group(1), tuple(argv)))
                line = text[:m.start()].count("\n") + 1
                invocations.append((rel, line, m.group(1), argv))
    return blocks, invocations


BLOCKS, INVOCATIONS = collect()


def fetch_help(script, sub=None):
    cmd = [sys.executable, script] + ([sub] if sub else []) + ["--help"]
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=ENV, capture_output=True,
                           text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"{' '.join(cmd)}: {e}"
    if r.returncode != 0:
        return None, f"{' '.join(cmd)} exited {r.returncode}: {(r.stdout + r.stderr)[:200]}"
    return r.stdout + r.stderr, None


def help_flags(text):
    return set(re.findall(r"--[a-zA-Z0-9][a-zA-Z0-9-]*", text or ""))


def help_choices(text):
    """Positional/subcommand choices from --help, excluding flag values.

    ``--api {unknown,3.0,3.1}`` is a flag's value set, not subcommands;
    ``{route,check,doctor}`` standing alone in the usage is.
    """
    choices = set()
    for m in re.finditer(r"\{([^{}]+)\}", text or ""):
        before = (text[:m.start()]).rstrip()
        if re.search(r"--[a-zA-Z0-9-]+=?$", before):
            continue
        choices.update(t.strip() for t in m.group(1).split(","))
    return choices


class DocsCommandsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Fetch --help for every documented argparse script (parallel),
        # then subcommand helps for choice tokens used in invocations.
        scripts = sorted({s for _, _, s, _ in INVOCATIONS
                          if (ROOT / s).exists()
                          and "argparse" in (ROOT / s).read_text(errors="replace")})
        cls.help, cls.help_errors = {}, []
        with ThreadPoolExecutor(max_workers=8) as pool:
            for script, (text, err) in zip(scripts, pool.map(fetch_help, scripts)):
                cls.help[(script, None)] = text
                if err:
                    cls.help_errors.append(err)
        subs = sorted({(s, tok) for _, _, s, argv in INVOCATIONS
                       for tok in argv
                       if tok in help_choices(cls.help.get((s, None)))})
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = pool.map(lambda ss: fetch_help(*ss), subs)
            for key, (text, err) in zip(subs, results):
                cls.help[key] = text
                if err:
                    cls.help_errors.append(err)

    def test_active_set_and_historical_exclusion(self):
        active = {p.relative_to(ROOT).as_posix() for p in active_files()}
        historical = {p.relative_to(ROOT).as_posix() for p in historical_files()}
        print(f"\n[docs-commands] active docs={len(active)} "
              f"historical docs excluded={len(historical)} "
              f"shell blocks={len(BLOCKS)} "
              f"commands={sum(len(b['segs']) for b in BLOCKS)} "
              f"python invocations={len(INVOCATIONS)}")
        self.assertTrue(active.isdisjoint(historical))
        self.assertGreater(len(historical), 0)
        # Parser must not silently find nothing.
        self.assertGreaterEqual(len(BLOCKS), 30)
        self.assertGreaterEqual(sum(len(b["segs"]) for b in BLOCKS), 80)
        for required in ("README.md", "SKILL.md", "docs/v1.1.5/advisor-evidence.md", "docs/v1.1.6/baseline.md"):
            self.assertIn(required, active)

    def test_bash_syntax_and_no_stray_diff_markers(self):
        bash = shutil.which("bash")
        for b in BLOCKS:
            where = f"{b['doc']}:{b['start']}"
            for line in b["body"]:
                self.assertIsNone(
                    re.search(r"(^|\s)\+\s+(python3?|bash|sh|adb|gradle|godot)\b", line),
                    f"{where}: stray diff marker in {line!r}")
                self.assertFalse(line.startswith("+ "),
                                 f"{where}: stray diff marker in {line!r}")
            if bash:
                r = subprocess.run([bash, "-n"], input="\n".join(b["body"]),
                                   capture_output=True, text=True, timeout=10)
                self.assertEqual(r.returncode, 0,
                                 f"{where}: bash -n failed: {r.stderr.strip()}")
        if not bash:
            self.skipTest("bash absent; syntax check skipped")

    def test_referenced_repo_paths_exist(self):
        problems = []
        for b in BLOCKS:
            where = f"{b['doc']}:{b['start']}"
            for cmd, args, seg in b["segs"]:
                if cmd.endswith(".sh") and "/" in cmd and not is_placeholder(cmd):
                    if not (ROOT / cmd).exists():
                        problems.append(f"{where}: executed script {cmd} missing")
                if cmd == "cd" and args and not is_placeholder(args[0]):
                    if not (ROOT / args[0]).is_dir():
                        problems.append(f"{where}: cd target {args[0]} missing")
                if cmd == "cp" and args and not is_placeholder(args[0]):
                    if not (ROOT / args[0]).exists():
                        problems.append(f"{where}: cp source {args[0]} missing")
                for i, tok in enumerate(args):
                    prev = args[i - 1] if i else ""
                    if prev in OUTPUT_FLAGS or tok.startswith("-"):
                        continue
                    if is_placeholder(tok) or is_generated(tok) or "://" in tok:
                        continue
                    if tok.endswith(".apk"):
                        problems.append(f"{where}: apk path {tok} is neither a "
                                        "build/outputs path nor /tmp output")
                        continue
                    top = tok.split("/", 1)[0]
                    if "/" in tok and top in KNOWN_TOP:
                        if not (ROOT / tok).exists():
                            problems.append(f"{where}: referenced path {tok} missing")
                # unittest discover target + pattern must match real tests.
                if cmd in ("python", "python3") and args[:2] == ["-m", "unittest"]:
                    if "-s" in args:
                        start = args[args.index("-s") + 1]
                        pattern = (args[args.index("-p") + 1]
                                   if "-p" in args else "test*.py")
                        if not (ROOT / start).is_dir():
                            problems.append(f"{where}: discover dir {start} missing")
                        elif not list((ROOT / start).glob(pattern)):
                            problems.append(f"{where}: no {pattern} under {start}")
        # agents/*.yaml context_files paths must exist (CRLF-safe).
        for agent in sorted((ROOT / "agents").glob("*")):
            if agent.is_file():
                for m in re.finditer(r"^\s*-\s+path:\s*(\S+)\s*$",
                                     agent.read_text(errors="replace"), re.M):
                    if not (ROOT / m.group(1).strip()).exists():
                        problems.append(f"agents/{agent.name}: path {m.group(1)} missing")
        self.assertEqual(problems, [])

    def test_python_entry_points_and_flags(self):
        self.assertEqual(self.help_errors, [])
        problems = []
        for doc, line, script, argv in INVOCATIONS:
            where = f"{doc}:{line}"
            if not (ROOT / script).exists():
                problems.append(f"{where}: entry point {script} missing")
                continue
            flags = [t.split("=", 1)[0] for t in argv if t.startswith("--")]
            top_help = self.help.get((script, None))
            if top_help is None:
                if flags and script not in NON_ARGPARSE_ALLOWLIST:
                    problems.append(
                        f"{where}: {script} has no argparse --help but doc uses "
                        f"{flags}; review and allowlist it explicitly")
                continue
            known = help_flags(top_help)
            choices = help_choices(top_help)
            for tok in argv:
                if tok in choices:
                    known |= help_flags(self.help.get((script, tok)))
            for flag in flags:
                if flag not in known:
                    problems.append(f"{where}: {script} has no flag {flag} "
                                    f"(per --help at test time)")
            if choices and argv and not any(t in choices for t in argv):
                problems.append(f"{where}: {script} invocation {argv} names no "
                                f"valid subcommand/choice from --help {sorted(choices)}")
        self.assertEqual(problems, [])

    def test_condition_stated_for_device_sdk_network_placeholder_blocks(self):
        problems, marked = [], 0
        for b in BLOCKS:
            text = "\n".join(b["body"])
            needs = (
                any(cmd in ("adb", "gradle", "godot") for cmd, _, _ in b["segs"])
                or "update_radar.py" in text
                or "--serial" in text
                or any(is_placeholder(tok) for _, args, _ in b["segs"] for tok in args)
            )
            if not needs:
                continue
            start = b["start"] - 1  # 0-based fence line
            context = "\n".join(b["lines"][max(0, start - 25):start + len(b["body"]) + 12])
            if any(k in context.lower() for k in CONDITION_KEYWORDS):
                marked += 1
            else:
                problems.append(f"{b['doc']}:{b['start']}: device/SDK/network/"
                                "placeholder command without stated condition")
        print(f"[docs-commands] condition-marked blocks={marked}")
        self.assertEqual(problems, [])

    def test_safe_documented_gles_commands_execute(self):
        top_help = self.help.get(("tools/gles.py", None)) or ""
        subcommands = help_choices(top_help)
        to_run, seen = [], set()
        for doc, line, script, argv in INVOCATIONS:
            if script != "tools/gles.py" or not argv:
                continue
            if argv[0] not in SAFE_SUBCOMMANDS:
                continue
            flags = {t.split("=", 1)[0] for t in argv if t.startswith("--")}
            if not flags <= SAFE_FLAGS:
                continue
            if any(is_placeholder(t) for t in argv):
                continue
            if tuple(argv) not in seen:
                seen.add(tuple(argv))
                to_run.append(argv)
        if "doctor" in subcommands and ("doctor",) not in seen:
            to_run.append(["doctor"])
        self.assertTrue(any(a[0] == "route" for a in to_run),
                        "no documented safe route command found")
        self.assertTrue(any(a[0] == "check" for a in to_run),
                        "no documented safe check command found")
        def run_one(argv):
            return argv, subprocess.run(
                [sys.executable, "tools/gles.py", *argv], cwd=ROOT, env=ENV,
                capture_output=True, text=True, timeout=20)

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(run_one, to_run))
        executed = 0
        for argv, r in results:
            self.assertEqual(r.returncode, 0,
                             f"gles.py {argv} exited {r.returncode}: "
                             f"{(r.stdout + r.stderr)[:400]}")
            payload = json.loads(r.stdout)  # must be machine-readable JSON
            self.assertIsInstance(payload, dict)
            if argv[:2] == ["route", "G04"]:
                self.assertIn("g04", json.dumps(payload).lower())
            if argv[0] == "check" and "glVertexAttribPointer" in argv:
                self.assertIn("CORE", json.dumps(payload))
            executed += 1
        print(f"[docs-commands] safe gles.py commands executed={executed}: "
              f"{[' '.join(a) for a in to_run]}")


if __name__ == "__main__":
    unittest.main()
