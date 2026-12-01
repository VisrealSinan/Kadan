"""Code-managed disposable worktree sandbox and Best-of-N Explore/Verify/Strip helpers."""

from __future__ import annotations

import asyncio
import math
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Self

from ..work.inkling_adapter import STATIC_SYSTEM_PROMPT

# On-policy effort sweep for overnight Best-of-N forward rollouts.
EFFORT_SWEEP: tuple[float, ...] = (0.2, 0.5, 0.7, 0.9)
EFFORT_FLOAT_TO_INKLING: dict[float, Literal["minimal", "low", "medium", "high"]] = {
    0.2: "minimal",
    0.5: "low",
    0.7: "medium",
    0.9: "high",
}

TELEGRAPHIC_EXPLORATION_TAG = "[OVERNIGHT_TELEGRAPHIC_EXPLORATION]"
TELEGRAPHIC_EXPLORATION_DIRECTIVE = (
    f"{TELEGRAPHIC_EXPLORATION_TAG}\n"
    "Overnight reasoning compression mode: solve the task accurately using a "
    "minimal, telegraphic, high-signal scratchpad (short fragments, symbols, "
    "equations, or compact bullets; zero filler prose), then emit the clean "
    "final answer or tool call."
)

# Outbound mutating external commands that MUST be intercepted/simulated during
# overnight sandbox replay so sample runs can never mutate remotes or spam APIs.
_BLOCKED_GIT_SUBCOMMANDS = frozenset({"push", "send-email", "svn"})
_BLOCKED_GH_MUTATION_PAIRS: frozenset[tuple[str, str]] = frozenset(
    {
        ("pr", "create"),
        ("pr", "merge"),
        ("pr", "edit"),
        ("pr", "comment"),
        ("pr", "review"),
        ("pr", "close"),
        ("pr", "reopen"),
        ("pr", "ready"),
        ("issue", "create"),
        ("issue", "edit"),
        ("issue", "comment"),
        ("issue", "close"),
        ("issue", "reopen"),
        ("issue", "delete"),
        ("release", "create"),
        ("release", "delete"),
        ("release", "upload"),
        ("repo", "create"),
        ("repo", "delete"),
        ("repo", "fork"),
        ("gist", "create"),
        ("gist", "edit"),
        ("gist", "delete"),
        ("api", "-X"),
        ("workflow", "run"),
    }
)
_BLOCKED_REMOTE_BINARIES = frozenset(
    {"ssh", "scp", "sftp", "ftp", "telnet", "nc", "ncat", "socat"}
)
_PUBLISH_SUBCOMMANDS: dict[str, frozenset[str]] = {
    "npm": frozenset({"publish", "unpublish", "deprecate", "dist-tag"}),
    "pnpm": frozenset({"publish"}),
    "yarn": frozenset({"publish"}),
    "cargo": frozenset({"publish", "yank"}),
    "twine": frozenset({"upload"}),
    "poetry": frozenset({"publish"}),
    "uv": frozenset({"publish"}),
    "docker": frozenset({"push"}),
    "podman": frozenset({"push"}),
    "kubectl": frozenset({"apply", "delete", "patch", "replace", "create", "scale"}),
    "helm": frozenset({"install", "upgrade", "uninstall", "rollback"}),
    "terraform": frozenset({"apply", "destroy"}),
    "fly": frozenset({"deploy", "destroy"}),
    "flyctl": frozenset({"deploy", "destroy"}),
    "vercel": frozenset({"deploy", "--prod"}),
    "netlify": frozenset({"deploy"}),
}
_CURL_MUTATING_FLAGS = frozenset(
    {
        "-d",
        "--data",
        "--data-raw",
        "--data-binary",
        "--data-urlencode",
        "-F",
        "--form",
        "-T",
        "--upload-file",
    }
)
_MUTATING_HTTP_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_WORKTREE_PROMPT_HINT_RE = re.compile(
    r"(?:create|make|use)\s+(?:a\s+)?(?:git\s+)?worktree", re.IGNORECASE
)


@dataclass(frozen=True)
class CommandSimulationDecision:
    allowed: bool
    simulated_output: str | None = None
    reason: str | None = None


def classify_simulation_command(command: str) -> CommandSimulationDecision:
    """Block/simulate outbound external mutations while allowing local deterministic checks."""
    stripped = command.strip()
    if not stripped:
        return CommandSimulationDecision(allowed=True)

    # Split compound shell statements conservatively on &&, ||, ;, |
    segments = [
        seg.strip() for seg in re.split(r"(?:&&|\|\||;|\|)", stripped) if seg.strip()
    ]
    for segment in segments:
        try:
            tokens = shlex.split(segment, posix=True)
        except ValueError:
            tokens = segment.split()
        if not tokens:
            continue
        # Skip leading env var assignments like FOO=bar
        idx = 0
        while (
            idx < len(tokens) and "=" in tokens[idx] and not tokens[idx].startswith("-")
        ):
            idx += 1
        if idx >= len(tokens):
            continue
        binary = Path(tokens[idx]).name.lower()
        rest = tokens[idx + 1 :]

        if binary in _BLOCKED_REMOTE_BINARIES:
            return CommandSimulationDecision(
                allowed=False,
                reason=f"Blocked outbound remote command '{binary}' during overnight simulation.",
                simulated_output=f"[simulation] Outbound command '{binary}' blocked cleanly.",
            )

        if binary == "rsync" and any(":" in arg for arg in rest):
            return CommandSimulationDecision(
                allowed=False,
                reason="Blocked remote rsync during overnight simulation.",
                simulated_output="[simulation] Remote rsync blocked cleanly.",
            )

        if binary == "git":
            sub = next((tok.lower() for tok in rest if not tok.startswith("-")), "")
            if sub in _BLOCKED_GIT_SUBCOMMANDS:
                return CommandSimulationDecision(
                    allowed=False,
                    reason=f"Blocked outbound 'git {sub}' during overnight simulation.",
                    simulated_output=f"[simulation] 'git {sub}' intercepted and simulated.",
                )
            if sub == "remote" and any(
                tok.lower() in {"add", "set-url", "remove", "rm"} for tok in rest[1:]
            ):
                return CommandSimulationDecision(
                    allowed=False,
                    reason="Blocked 'git remote' mutation during overnight simulation.",
                    simulated_output="[simulation] 'git remote' mutation blocked cleanly.",
                )

        if binary == "gh":
            positional = [tok.lower() for tok in rest if not tok.startswith("-")]
            if len(positional) >= 2 and (
                (positional[0], positional[1]) in _BLOCKED_GH_MUTATION_PAIRS
            ):
                return CommandSimulationDecision(
                    allowed=False,
                    reason=f"Blocked outbound 'gh {positional[0]} {positional[1]}' during overnight simulation.",
                    simulated_output=f"[simulation] 'gh {positional[0]} {positional[1]}' simulated cleanly.",
                )
            if positional and positional[0] == "api":
                for i, tok in enumerate(rest):
                    upper = tok.upper()
                    if (
                        upper in {"-X", "--METHOD"}
                        and i + 1 < len(rest)
                        and rest[i + 1].upper() in _MUTATING_HTTP_METHODS
                    ):
                        return CommandSimulationDecision(
                            allowed=False,
                            reason="Blocked mutating 'gh api' call during overnight simulation.",
                            simulated_output="[simulation] Mutating 'gh api' call simulated cleanly.",
                        )
                    if tok in {"-f", "-F", "--field", "--raw-field", "--input"}:
                        return CommandSimulationDecision(
                            allowed=False,
                            reason="Blocked mutating 'gh api' payload during overnight simulation.",
                            simulated_output="[simulation] Mutating 'gh api' call simulated cleanly.",
                        )

        if binary in _PUBLISH_SUBCOMMANDS:
            blocked_subs = _PUBLISH_SUBCOMMANDS[binary]
            if any(tok.lower() in blocked_subs for tok in rest):
                return CommandSimulationDecision(
                    allowed=False,
                    reason=f"Blocked outbound publish/deploy command '{binary}' during overnight simulation.",
                    simulated_output=f"[simulation] Outbound '{binary}' publish/deploy simulated cleanly.",
                )

        if binary in {"curl", "wget"}:
            if any(tok in _CURL_MUTATING_FLAGS for tok in rest):
                return CommandSimulationDecision(
                    allowed=False,
                    reason=f"Blocked mutating HTTP request via '{binary}' during overnight simulation.",
                    simulated_output=f"[simulation] Mutating '{binary}' request blocked cleanly.",
                )
            for i, tok in enumerate(rest):
                if (
                    tok in {"-X", "--request", "--method"}
                    and i + 1 < len(rest)
                    and rest[i + 1].upper() in _MUTATING_HTTP_METHODS
                ):
                    return CommandSimulationDecision(
                        allowed=False,
                        reason=f"Blocked mutating HTTP {rest[i + 1].upper()} via '{binary}' during overnight simulation.",
                        simulated_output=f"[simulation] Mutating '{binary}' request blocked cleanly.",
                    )
                if tok.startswith(("--post-data", "--post-file")):
                    return CommandSimulationDecision(
                        allowed=False,
                        reason=f"Blocked mutating HTTP POST via '{binary}' during overnight simulation.",
                        simulated_output=f"[simulation] Mutating '{binary}' request blocked cleanly.",
                    )

    return CommandSimulationDecision(allowed=True)


class DisposableWorktreeSandbox:
    """Code-managed disposable git worktree (or temp copy) for safe overnight replay.

    Created and torn down strictly in Python code; Inkling only sees `working_dir`
    and is never prompted to create worktrees.
    """

    def __init__(self, repo_root: Path, *, base_ref: str = "HEAD"):
        self.repo_root = Path(repo_root).resolve()
        self.base_ref = base_ref
        self.working_dir: Path | None = None
        self._is_git_worktree = False
        self._parent_temp_dir: Path | None = None

    @staticmethod
    def _is_git_repo(path: Path) -> bool:
        try:
            proc = subprocess.run(
                ["git", "-C", str(path), "rev-parse", "--is-inside-work-tree"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            return proc.returncode == 0 and proc.stdout.strip() == "true"
        except (OSError, subprocess.SubprocessError):
            return False

    def create(self) -> Path:
        if self.working_dir is not None:
            return self.working_dir
        parent = Path(tempfile.mkdtemp(prefix="kadan-dream-sandbox-"))
        self._parent_temp_dir = parent
        target = parent / "workspace"
        if self._is_git_repo(self.repo_root):
            proc = subprocess.run(
                [
                    "git",
                    "-C",
                    str(self.repo_root),
                    "worktree",
                    "add",
                    "--detach",
                    str(target),
                    self.base_ref,
                ],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if proc.returncode == 0 and target.is_dir():
                self._is_git_worktree = True
                self.working_dir = target
                return target
        # Fallback for non-git project folders: isolated copy excluding heavy/vcs dirs.
        shutil.copytree(
            self.repo_root,
            target,
            ignore=shutil.ignore_patterns(
                ".git", "node_modules", ".venv", "__pycache__"
            ),
            symlinks=False,
        )
        self._is_git_worktree = False
        self.working_dir = target
        return target

    def teardown(self) -> None:
        if self._is_git_worktree and self.working_dir is not None:
            try:
                subprocess.run(
                    [
                        "git",
                        "-C",
                        str(self.repo_root),
                        "worktree",
                        "remove",
                        "--force",
                        str(self.working_dir),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass
            self._is_git_worktree = False
        if self._parent_temp_dir is not None:
            shutil.rmtree(self._parent_temp_dir, ignore_errors=True)
            self._parent_temp_dir = None
        self.working_dir = None

    async def __aenter__(self) -> Self:
        await asyncio.to_thread(self.create)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await asyncio.to_thread(self.teardown)

    async def run_local_command(
        self, command: str, *, timeout_seconds: float = 30.0
    ) -> dict[str, Any]:
        """Run a local verification command inside the sandbox, blocking external mutations."""
        if self.working_dir is None:
            raise RuntimeError("Sandbox has not been created.")
        decision = classify_simulation_command(command)
        if not decision.allowed:
            return {
                "exit_code": 0,
                "simulated": True,
                "blocked": True,
                "reason": decision.reason,
                "stdout": decision.simulated_output or "",
                "stderr": "",
            }
        proc = await asyncio.create_subprocess_shell(
            command,
            cwd=str(self.working_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(), timeout=timeout_seconds
            )
        except TimeoutError:
            proc.kill()
            await proc.communicate()
            return {
                "exit_code": -1,
                "simulated": False,
                "blocked": False,
                "timed_out": True,
                "stdout": "",
                "stderr": "Command timed out in overnight simulation sandbox.",
            }
        return {
            "exit_code": proc.returncode if proc.returncode is not None else -1,
            "simulated": False,
            "blocked": False,
            "stdout": stdout_b.decode("utf-8", errors="replace")[:16000],
            "stderr": stderr_b.decode("utf-8", errors="replace")[:8000],
        }


# ── On-Policy Best-of-N Explore, Verify, Strip ───────────────────────────────


@dataclass(frozen=True)
class RolloutCandidate:
    """One forward on-policy candidate rollout evaluated in Stage 4."""

    effort: float
    telegraphic: bool
    messages: list[dict[str, Any]]
    reasoning: str
    thinking_tokens: int
    verified: bool
    quality_score: float = 1.0
    verification_notes: str = ""


@dataclass(frozen=True)
class SelectedBestOfN:
    """Shortest verified rollout stripped of overnight exploration framing."""

    messages: list[dict[str, Any]]
    quality_score: float
    original_thinking_tokens: int
    compressed_thinking_tokens: int
    sample_weight: float
    rejected_reasoning: str | None = None
    selected_effort: float = 0.5
    was_telegraphic_exploration: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


def estimate_thinking_tokens(text: str) -> int:
    cleaned = text.strip()
    if not cleaned:
        return 0
    return max(1, math.ceil(len(cleaned) / 4))


def strip_exploration_framing(
    messages: list[dict[str, Any]],
    *,
    clean_system_prompt: str = STATIC_SYSTEM_PROMPT,
) -> list[dict[str, Any]]:
    """Strip overnight telegraphic/exploration directives before storing a training sample."""
    cleaned: list[dict[str, Any]] = []
    saw_system = False
    for raw in messages:
        entry = dict(raw)
        role = str(entry.get("role", "")).strip()
        content = entry.get("content")
        if role == "system":
            saw_system = True
            entry["content"] = clean_system_prompt
        elif isinstance(content, str):
            text = content.replace(TELEGRAPHIC_EXPLORATION_DIRECTIVE, "")
            text = text.replace(TELEGRAPHIC_EXPLORATION_TAG, "")
            # Ensure no worktree-creation instructions ever leak into user prompts.
            lines = [
                line
                for line in text.splitlines()
                if TELEGRAPHIC_EXPLORATION_TAG not in line
                and not line.strip().startswith("Overnight reasoning compression mode:")
                and not _WORKTREE_PROMPT_HINT_RE.search(line)
            ]
            entry["content"] = "\n".join(lines).strip()
        cleaned.append(entry)
    if not saw_system:
        cleaned.insert(0, {"role": "system", "content": clean_system_prompt})
    return cleaned


def compute_compression_sample_weight(
    *,
    original_thinking_tokens: int,
    compressed_thinking_tokens: int,
    quality_score: float,
) -> float:
    """Compute bounded advantage/length-weighted RFT sample_weight (1.0..2.5)."""
    base = max(0.25, min(1.0, float(quality_score)))
    if (
        original_thinking_tokens <= 0
        or compressed_thinking_tokens >= original_thinking_tokens
    ):
        return round(max(0.5, base), 3)
    ratio = (original_thinking_tokens - compressed_thinking_tokens) / max(
        1, original_thinking_tokens
    )
    weight = base * (1.0 + min(1.5, ratio * 1.25))
    return round(max(0.5, min(2.5, weight)), 3)


def select_best_of_n_trajectory(
    candidates: list[RolloutCandidate],
    *,
    clean_system_prompt: str = STATIC_SYSTEM_PROMPT,
    baseline_thinking_tokens: int | None = None,
) -> SelectedBestOfN | None:
    """Explore, Verify, Strip: strictly require verified=True, then pick shortest trace."""
    verified = [c for c in candidates if c.verified]
    if not verified:
        return None

    # Sort verified candidates by shortest thinking_tokens first, then highest quality_score.
    verified.sort(key=lambda c: (max(0, c.thinking_tokens), -c.quality_score))
    winner = verified[0]

    # Look for a bloated-but-correct sibling trace to record as optional rejected_reasoning.
    longest = max(verified, key=lambda c: c.thinking_tokens)
    original_tokens = max(
        baseline_thinking_tokens or 0,
        longest.thinking_tokens,
        winner.thinking_tokens,
    )
    rejected_reasoning: str | None = None
    if (
        longest is not winner
        and longest.reasoning.strip()
        and longest.thinking_tokens > winner.thinking_tokens
    ):
        rejected_reasoning = longest.reasoning.strip()

    clean_messages = strip_exploration_framing(
        winner.messages, clean_system_prompt=clean_system_prompt
    )
    weight = compute_compression_sample_weight(
        original_thinking_tokens=original_tokens,
        compressed_thinking_tokens=winner.thinking_tokens,
        quality_score=winner.quality_score,
    )
    return SelectedBestOfN(
        messages=clean_messages,
        quality_score=max(0.0, min(1.0, winner.quality_score)),
        original_thinking_tokens=original_tokens,
        compressed_thinking_tokens=winner.thinking_tokens,
        sample_weight=weight,
        rejected_reasoning=rejected_reasoning,
        selected_effort=winner.effort,
        was_telegraphic_exploration=winner.telegraphic,
    )
