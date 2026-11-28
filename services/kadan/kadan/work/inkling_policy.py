"""Fast, local deterministic safety, loop, and stream guardrails for Inkling Work.

All checks execute locally in sub-millisecond time with zero Hikari `/v1/decisions`
round-trips, so Inkling's live GPU KV cache and base weights stay resident across
every coding step without flush/re-upload or weight-swap ping-pong.
"""

from __future__ import annotations

import os
import re
import shlex
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

# Commands that always require explicit user approval regardless of session setting.
_HARD_APPROVAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"\brm\s+(?:-[a-zA-Z]*[rf][a-zA-Z]*|--recursive|--force)\b"),
        "recursive or forced file deletion",
    ),
    (
        re.compile(r"\bfind\b[^\n]*\s-delete\b"),
        "deleting files with find -delete",
    ),
    (
        re.compile(r"\bgit\s+push\b[^\n]*(--force|-f\b|--force-with-lease)"),
        "force pushing Git history",
    ),
    (re.compile(r"\bgit\s+reset\s+--hard\b"), "hard-resetting Git working tree"),
    (
        re.compile(r"\bgit\s+clean\s+-[a-zA-Z]*[fdx]"),
        "deleting untracked files with git clean",
    ),
    (re.compile(r"\bsudo\b|\bsu\s+"), "running a privileged command"),
    (
        re.compile(r"\b(mkfs|dd\s+if=|shutdown|reboot|halt|poweroff|systemctl)\b"),
        "destructive or system-level command",
    ),
    (
        re.compile(r"\b(curl|wget)\b[^|]*\|\s*(sh|bash|zsh|python3?|node)\b"),
        "piping remote content into a shell or interpreter",
    ),
    (
        re.compile(r"\bchmod\s+-R\b|\bchown\s+-R\b"),
        "recursive permission or ownership change",
    ),
)

_UNSAFE_SHELL_SUBSTITUTION_RE = re.compile(r"`|\$\(|\n")

_SAFE_READONLY_BINS = frozenset(
    {
        "awk",
        "basename",
        "cat",
        "cmp",
        "command",
        "cut",
        "date",
        "df",
        "diff",
        "dirname",
        "du",
        "echo",
        "egrep",
        "env",
        "false",
        "fd",
        "fgrep",
        "file",
        "find",
        "grep",
        "head",
        "id",
        "jq",
        "ll",
        "ls",
        "md5sum",
        "printf",
        "pwd",
        "readlink",
        "realpath",
        "rg",
        "sha256sum",
        "sort",
        "stat",
        "tail",
        "test",
        "tr",
        "tree",
        "true",
        "type",
        "uname",
        "uniq",
        "wc",
        "which",
        "whoami",
        "[",
    }
)

_SAFE_WORKSPACE_FILE_BINS = frozenset({"cp", "mkdir", "mv", "touch"})

_SAFE_DEV_TOOL_BINS = frozenset(
    {
        "black",
        "clang",
        "clang++",
        "cmake",
        "ctest",
        "dotnet",
        "esbuild",
        "eslint",
        "flake8",
        "g++",
        "gcc",
        "isort",
        "java",
        "javac",
        "jest",
        "make",
        "mypy",
        "ninja",
        "node",
        "php",
        "prettier",
        "pyright",
        "pytest",
        "rollup",
        "ruby",
        "ruff",
        "rustc",
        "tsc",
        "tsx",
        "vite",
        "vitest",
        "webpack",
    }
)

_SAFE_PYTHON_BINS = frozenset({"python", "python3"})
_SAFE_NODE_PKG_BINS = frozenset({"bun", "npm", "pnpm", "yarn"})
_SAFE_NODE_PKG_SUBCMDS = frozenset(
    {"--version", "-v", "check", "exec", "list", "ls", "outdated", "run", "test"}
)
_SAFE_GIT_SUBCMDS = frozenset(
    {
        "add",
        "blame",
        "branch",
        "check-ignore",
        "commit",
        "describe",
        "diff",
        "grep",
        "init",
        "log",
        "ls-files",
        "rev-parse",
        "show",
        "status",
    }
)
_SAFE_CARGO_SUBCMDS = frozenset(
    {"--version", "-V", "build", "check", "clippy", "doc", "fmt", "run", "test"}
)
_SAFE_GO_SUBCMDS = frozenset(
    {"build", "doc", "env", "fmt", "list", "run", "test", "version", "vet"}
)
_HEADLESS_BROWSER_BINS = frozenset(
    {"chromium", "chromium-browser", "firefox", "google-chrome", "google-chrome-stable"}
)
_ENV_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
_REDIR_TOKEN_RE = re.compile(r"^(?:\d*>>?|\d*<&|\d*>&|&>>?)(.*)$")


def _matches_hard_approval(command: str) -> str | None:
    for pattern, label in _HARD_APPROVAL_PATTERNS:
        if pattern.search(command):
            return label
    return None


def _split_shell_segments(command: str) -> list[str] | None:
    """Split a shell command on `&&`, `||`, `;`, `|` while respecting quotes."""
    segments: list[str] = []
    current: list[str] = []
    quote: str | None = None
    escaped = False
    idx = 0
    length = len(command)

    while idx < length:
        ch = command[idx]
        if escaped:
            current.append(ch)
            escaped = False
            idx += 1
            continue
        if quote == "'":
            current.append(ch)
            if ch == "'":
                quote = None
            idx += 1
            continue
        if ch == "\\":
            current.append(ch)
            escaped = True
            idx += 1
            continue
        if quote == '"':
            current.append(ch)
            if ch == '"':
                quote = None
            idx += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            current.append(ch)
            idx += 1
            continue
        if command[idx : idx + 2] in ("&&", "||"):
            seg = "".join(current).strip()
            if seg:
                segments.append(seg)
            current.clear()
            idx += 2
            continue
        if ch in (";", "|"):
            seg = "".join(current).strip()
            if seg:
                segments.append(seg)
            current.clear()
            idx += 1
            continue
        current.append(ch)
        idx += 1

    if quote is not None:
        return None
    tail = "".join(current).strip()
    if tail:
        segments.append(tail)
    return segments


def _path_stays_in_workspace(raw_path: str, base_dir: Path) -> bool:
    cleaned = raw_path.strip()
    if not cleaned or cleaned == "/dev/null":
        return True
    if cleaned.startswith("~") or "$" in cleaned:
        return False
    try:
        root = base_dir.resolve()
        candidate = Path(cleaned)
        resolved = (
            candidate if candidate.is_absolute() else root / candidate
        ).resolve()
        return resolved.is_relative_to(root)
    except OSError:
        return False


def _arg_escapes_workspace(arg: str, base_dir: Path) -> bool:
    """Return True when an argument looks like a path pointing outside `base_dir`."""
    cleaned = arg.strip()
    if not cleaned or cleaned.startswith("-"):
        return False
    if (
        cleaned.startswith(("/", "~", "../"))
        or cleaned == ".."
        or "/../" in cleaned
        or cleaned.endswith("/..")
    ):
        return not _path_stays_in_workspace(cleaned, base_dir)
    return False


def _segment_is_safe(segment: str, base_dir: Path) -> bool:
    try:
        tokens = shlex.split(segment, posix=True)
    except ValueError:
        return False
    if not tokens:
        return True

    # Strip leading KEY=VALUE env assignments.
    pos = 0
    while pos < len(tokens) and _ENV_ASSIGN_RE.match(tokens[pos]):
        pos += 1
    if pos >= len(tokens):
        return True

    # Inspect and filter simple redirections (allow /dev/null, fd dupes, and
    # workspace-local outputs; reject external redirections or heredocs).
    cleaned_tokens: list[str] = []
    idx = pos
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in ("<<", "<<<", "<"):
            return False
        if tok in (">", ">>", "&>", "&>>", "1>", "1>>", "2>", "2>>"):
            if idx + 1 >= len(tokens):
                return False
            target = tokens[idx + 1]
            if not _path_stays_in_workspace(target, base_dir):
                return False
            idx += 2
            continue
        redir = _REDIR_TOKEN_RE.match(tok)
        if redir:
            target = redir.group(1)
            if (
                target
                and not target.startswith("&")
                and not _path_stays_in_workspace(target, base_dir)
            ):
                return False
            idx += 1
            continue
        cleaned_tokens.append(tok)
        idx += 1

    if not cleaned_tokens:
        return True

    exe_raw = cleaned_tokens[0]
    exe = os.path.basename(exe_raw)
    args = cleaned_tokens[1:]

    if exe in _SAFE_READONLY_BINS:
        if exe == "find" and any(
            a in ("-exec", "-execdir", "-ok", "-delete") for a in args
        ):
            return False
        return not any(_arg_escapes_workspace(a, base_dir) for a in args)

    if exe == "sed":
        if any(a == "-i" or a.startswith("-i") for a in args):
            return False
        return not any(_arg_escapes_workspace(a, base_dir) for a in args)

    if exe in _SAFE_WORKSPACE_FILE_BINS:
        path_args = [a for a in args if not a.startswith("-")]
        return bool(path_args) and all(
            _path_stays_in_workspace(a, base_dir) for a in path_args
        )

    if exe in _SAFE_DEV_TOOL_BINS:
        return True

    if exe in _SAFE_PYTHON_BINS:
        # Block package installation (`python -m pip install ...`) in ask mode.
        return not (len(args) >= 2 and args[0] == "-m" and args[1] in ("pip", "pip3"))

    if exe in _SAFE_NODE_PKG_BINS:
        return bool(args) and args[0] in _SAFE_NODE_PKG_SUBCMDS

    if exe == "git":
        sub_idx = 0
        while sub_idx < len(args) and args[sub_idx].startswith("-"):
            if args[sub_idx] in ("-C", "-c", "--git-dir", "--work-tree"):
                sub_idx += 2
            else:
                sub_idx += 1
        return sub_idx < len(args) and args[sub_idx] in _SAFE_GIT_SUBCMDS

    if exe == "cargo":
        return bool(args) and args[0] in _SAFE_CARGO_SUBCMDS

    if exe == "go":
        return bool(args) and args[0] in _SAFE_GO_SUBCMDS

    if exe in _HEADLESS_BROWSER_BINS:
        return any(a == "--headless" or a.startswith("--headless=") for a in args)

    return False


def is_safe_workspace_command(command: str, working_dir: str | Path) -> bool:
    """Return True when every segment of `command` is a safe local workspace command."""
    stripped = command.strip()
    if not stripped or _UNSAFE_SHELL_SUBSTITUTION_RE.search(stripped):
        return False
    segments = _split_shell_segments(stripped)
    if not segments:
        return False
    base_dir = Path(working_dir)
    return all(_segment_is_safe(seg, base_dir) for seg in segments)


@dataclass(frozen=True)
class CommandApprovalDecision:
    requires_approval: bool
    reason: str
    source: Literal["hard_stop", "policy", "ask"]


def classify_command_approval(
    command: str,
    *,
    working_dir: str | Path,
    permission_mode: Literal["ask", "auto_edit", "full_auto"],
    session_approved: bool,
) -> CommandApprovalDecision:
    """Instant local safety policy deciding whether a shell command needs confirmation."""
    hard_reason = _matches_hard_approval(command)
    if hard_reason is not None:
        return CommandApprovalDecision(
            requires_approval=True,
            reason=f"Requires approval: {hard_reason}.",
            source="hard_stop",
        )
    if session_approved or permission_mode == "full_auto":
        return CommandApprovalDecision(
            requires_approval=False,
            reason="Allowed by session approval setting.",
            source="policy",
        )
    if is_safe_workspace_command(command, working_dir):
        return CommandApprovalDecision(
            requires_approval=False,
            reason="Standard local workspace inspection, build, or verification command.",
            source="policy",
        )
    return CommandApprovalDecision(
        requires_approval=True,
        reason="Confirm before running this command.",
        source="ask",
    )


@dataclass(frozen=True)
class StepRecord:
    tool_name: str
    signature: str
    is_error: bool
    summary: str


@dataclass(frozen=True)
class LoopGuardrailDecision:
    action: Literal["continue", "nudge", "ask_user"]
    message: str = ""
    trigger: str = ""


def evaluate_loop_state(
    recent_steps: Sequence[StepRecord],
    *,
    nudges_since_progress: int = 0,
) -> LoopGuardrailDecision:
    """Deterministic local loop detector with zero LLM calls and zero KV-cache impact."""
    if len(recent_steps) < 3:
        return LoopGuardrailDecision(action="continue")

    consecutive_errors = 0
    for step in reversed(recent_steps):
        if step.is_error:
            consecutive_errors += 1
        else:
            break

    if consecutive_errors >= 6:
        return LoopGuardrailDecision(
            action="ask_user",
            trigger=f"{consecutive_errors} consecutive tool failures",
            message=(
                "Several consecutive tool steps failed and I need your guidance on how to proceed."
            ),
        )
    if consecutive_errors >= 3 and (
        consecutive_errors == 3 or consecutive_errors % 2 == 1
    ):
        last_err = recent_steps[-1]
        return LoopGuardrailDecision(
            action="nudge",
            trigger=f"{consecutive_errors} consecutive tool failures",
            message=(
                f"Recovery check: the last {consecutive_errors} tool calls failed "
                f"(latest: {last_err.tool_name}: {last_err.summary[:160]}). "
                "Inspect the exact error, adjust your arguments or approach, and avoid repeating failed calls."
            ),
        )

    window = recent_steps[-6:]
    sig_counts: dict[str, int] = {}
    for step in window:
        sig_counts[step.signature] = sig_counts.get(step.signature, 0) + 1
    top_sig, top_count = max(sig_counts.items(), key=lambda pair: pair[1])
    if top_count >= 3 and recent_steps[-1].signature == top_sig:
        tool_name = recent_steps[-1].tool_name
        if nudges_since_progress >= 2 or top_count >= 5:
            return LoopGuardrailDecision(
                action="ask_user",
                trigger=f"repeated {tool_name} call ({top_count}x)",
                message=(
                    f"I have repeated the same `{tool_name}` action without making progress. "
                    "How would you like me to proceed?"
                ),
            )
        return LoopGuardrailDecision(
            action="nudge",
            trigger=f"repeated {tool_name} call ({top_count}x)",
            message=(
                f"Recovery check: you repeated the same `{tool_name}` call {top_count} times. "
                "Stop re-running unchanged inspection or command steps — proceed directly to "
                "writing or editing the files, try a different approach, or call ask_user if blocked."
            ),
        )

    return LoopGuardrailDecision(action="continue")


class StreamRepetitionWatchdog:
    """Real-time detector for degenerate repetition loops in uncapped token streams.

    Watches the rolling tail of streamed reasoning/text without imposing an arbitrary
    token limit on healthy long plans or large source files.
    """

    def __init__(
        self,
        *,
        window_chars: int = 8_192,
        check_interval_chars: int = 256,
        min_period_chars: int = 32,
        max_period_chars: int = 400,
        min_consecutive_repeats: int = 8,
    ):
        self._window_chars = window_chars
        self._check_interval = check_interval_chars
        self._min_period = min_period_chars
        self._max_period = max_period_chars
        self._min_repeats = min_consecutive_repeats
        self._buffer = ""
        self._since_check = 0

    def reset(self) -> None:
        self._buffer = ""
        self._since_check = 0

    def feed(self, chunk: str) -> str | None:
        if not chunk:
            return None
        self._buffer += chunk
        if len(self._buffer) > self._window_chars:
            self._buffer = self._buffer[-self._window_chars :]
        self._since_check += len(chunk)
        if self._since_check < self._check_interval:
            return None
        self._since_check = 0
        return self._detect()

    def _detect(self) -> str | None:
        buf = self._buffer
        anchor_len = self._min_period
        if len(buf) < anchor_len * self._min_repeats:
            return None

        # 1. Exact periodic suffix check using anchor positions of the last 32 chars.
        anchor = buf[-anchor_len:]
        search_end = len(buf) - anchor_len
        search_start = max(0, search_end - self._max_period)
        pos = buf.rfind(anchor, search_start, search_end)
        while pos != -1:
            period = search_end - pos
            if period >= self._min_period:
                needed = period * self._min_repeats
                if len(buf) >= needed:
                    unit = buf[-period:]
                    if unit.strip() and buf[-needed:] == unit * self._min_repeats:
                        return (
                            f"Detected degenerate {period}-character repetition loop "
                            f"({self._min_repeats}+ consecutive repeats)."
                        )
            if pos <= search_start:
                break
            pos = buf.rfind(anchor, search_start, pos)

        # 2. Repeated identical non-trivial line check in the trailing lines.
        lines = [line.strip() for line in buf.splitlines() if len(line.strip()) >= 24]
        tail_lines = lines[-24:]
        if len(tail_lines) >= 16:
            counts: dict[str, int] = {}
            for line in tail_lines:
                counts[line] = counts.get(line, 0) + 1
            most = max(counts.values())
            if most >= 14 and len(counts) <= 3:
                return f"Detected repeated line loop ({most} identical lines in tail)."

        return None
