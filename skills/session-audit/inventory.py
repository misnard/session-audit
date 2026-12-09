#!/usr/bin/env python3
"""Read-only inventory of a Claude Code setup and its recent sessions.

  python3 -I inventory.py [--days 30]      -> JSON: environment, usage, sessions
  python3 -I inventory.py --prompts FILE   -> the human prompts of one session

Prints names and counts only: never setting values, env values, MCP URLs or
commands, hook commands, or file contents.
"""
import json, os, re, sys, glob
from collections import Counter
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
CLAUDE = os.path.join(HOME, ".claude")


def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return {}


def environment():
    s = load(os.path.join(CLAUDE, "settings.json"))
    cj = load(os.path.join(HOME, ".claude.json"))
    perms = s.get("permissions") or {}
    project_mcp = Counter()
    for p in (cj.get("projects") or {}).values():
        project_mcp.update((p.get("mcpServers") or {}).keys())
    skills_dir = os.path.join(CLAUDE, "skills")
    try:
        version = os.popen("claude --version 2>/dev/null").read().strip()
    except Exception:
        version = ""
    return {
        "claude_code_version": version,
        "model": s.get("model"),
        "effort": s.get("effortLevel"),
        "permission_mode": perms.get("defaultMode"),
        "allow_rules": len(perms.get("allow") or []),
        "deny_rules": len(perms.get("deny") or []),
        # hook types only (command/prompt/agent), never their commands
        "hooks": {ev: [h.get("type", "?") for m in (v or []) for h in (m.get("hooks") or [])]
                  for ev, v in (s.get("hooks") or {}).items()},
        "statusline": bool(s.get("statusLine")),
        "env_var_names": sorted((s.get("env") or {}).keys()),
        "plugins_enabled": sorted(k for k, v in (s.get("enabledPlugins") or {}).items() if v),
        "user_skills": sorted(d for d in os.listdir(skills_dir) if not d.startswith(".")) if os.path.isdir(skills_dir) else [],
        "mcp_user": {k: (v or {}).get("type", "stdio") for k, v in (cj.get("mcpServers") or {}).items()},
        "mcp_project": dict(project_mcp),
        "claude_ai_connectors": sorted(cj.get("claudeAiMcpEverConnected") or []),
        "global_claude_md": os.path.exists(os.path.join(CLAUDE, "CLAUDE.md")),
        "memory_files": len(glob.glob(os.path.join(CLAUDE, "projects", "*", "memory", "*.md"))),
    }


# Anti-patterns from "Unhobbling agent harnesses" (claude.dev, Dec 2026), as text
# signals. ponytail: regex heuristics, false positives expected (code samples,
# quoted text); the skill confirms each hit by reading it before reporting.
PATTERNS = {
    "booster": re.compile(r"\b(IMPORTANT|CRITICAL|MUST|NEVER|ALWAYS|MANDATORY|OBLIGATOIRE|JAMAIS|TOUJOURS)\b"),
    "verification-ritual": re.compile(r"double[- ]?check|re-?check|verify (again|twice)|make sure (to|you) (verify|check)|re ?v[ée]rifie|v[ée]rifie (bien|deux fois)", re.I),
    "reasoning-scaffold": re.compile(r"think (step by step|hard|harder)|ultrathink|<(thinking|brainstorm)>|r[ée]fl[ée]chis [ée]tape", re.I),
    "mandatory-delegation": re.compile(r"(always|toujours|syst[ée]matiquement)\W+(\w+\W+){0,4}(sub-?agents?|sous-agents?)|(un|one) (sub-?agent|agent) par|[ée]quipe d.agents|team of agents|dispatch (a |un )?sub-?agents?", re.I),
    "redundant-review": re.compile(r"(review|relecture|relis|v[ée]rif\w*) (after|apr[èe]s|[àa]) (each|every|chaque)", re.I),
    "undersized-budget": re.compile(r"token budget|budget de tokens|max(imum)? \d+ (words|mots|lines|lignes|tokens)", re.I),
}
ENV_LIMITS = re.compile(r"MAX_.*TOKENS|THINKING|TIMEOUT|AUTOCOMPACT|CONTEXT", re.I)


def count_patterns(text):
    return {k: len(p.findall(text)) for k, p in PATTERNS.items() if p.search(text)}


def config_texts(cwds, enabled_plugins):
    """(kind, label, path) of every text Claude loads as instructions."""
    out = [("claude_md", "global", os.path.join(CLAUDE, "CLAUDE.md"))]
    out += [("user_skill", os.path.basename(os.path.dirname(p)), p) for p in glob.glob(os.path.join(CLAUDE, "skills", "*", "SKILL.md"))]
    out += [("user_agent", os.path.basename(p)[:-3], p) for p in glob.glob(os.path.join(CLAUDE, "agents", "*.md"))]
    names = {n.split("@")[0] for n in enabled_plugins} - {"session-audit"}
    for p in glob.glob(os.path.join(CLAUDE, "plugins", "cache", "**", "*.md"), recursive=True):
        parts = p.split(os.sep)
        plug = next((n for n in names if n in parts), None)
        if plug and (p.endswith("SKILL.md") or os.sep + "agents" + os.sep in p):
            out.append(("plugin", plug + ":" + (os.path.basename(os.path.dirname(p)) if p.endswith("SKILL.md") else os.path.basename(p)[:-3]), p))
    for i, cwd in enumerate(sorted(cwds)):
        label = f"project{i + 1}"  # anonymous; the path stays in "path" for local reading only
        for rel in ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md"):
            out.append(("project_md", label, os.path.join(cwd, rel)))
        out += [("project_skill", label, p) for p in glob.glob(os.path.join(cwd, ".claude", "skills", "*", "SKILL.md"))]
        out += [("project_agent", label, p) for p in glob.glob(os.path.join(cwd, ".claude", "agents", "*.md"))]
    seen, uniq = set(), []
    for o in out:  # symlinked skills (plugin + ~/.claude/skills) count once
        r = os.path.realpath(o[2])
        if os.path.isfile(r) and r not in seen:
            seen.add(r)
            uniq.append(o)
    return uniq


def size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def context_load(env, projects):
    """Approximate always-loaded context per project (bytes; ~4 bytes per token)."""
    glob_md = size(os.path.join(CLAUDE, "CLAUDE.md"))
    out = []
    for i, (cwd, pdir) in enumerate(sorted(projects.items())):
        files = [f for f in (os.path.join(cwd, r) for r in ("CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.md", "CLAUDE.local.md")) if os.path.isfile(f)]
        out.append({"label": f"project{i + 1}",
                    "steering_files": len(files),
                    "steering_bytes": glob_md + sum(size(f) for f in files),
                    "memory_index_bytes": size(os.path.join(CLAUDE, "projects", pdir, "memory", "MEMORY.md"))})
    return {"global_claude_md_bytes": glob_md,
            "projects": out,
            "plugins_enabled": len(env["plugins_enabled"]),
            "user_skills": len(env["user_skills"]),
            "mcp_servers": len(set(env["mcp_user"]) | set(env["mcp_project"])),
            "session_start_hooks": env["hooks"].get("SessionStart", [])}


def antipatterns(env, usage, sessions, cwds):
    config = []
    for kind, label, path in config_texts(cwds, env["plugins_enabled"]):
        try:
            text = open(path, errors="ignore").read()
        except OSError:
            continue
        hits = count_patterns(text)
        if hits:
            config.append({"kind": kind, "label": label, "path": path, "hits": hits})
    prompts = {}
    for s in sessions:
        for k, n in s.pop("prompt_patterns", {}).items():
            p = prompts.setdefault(k, {"sessions": 0, "occurrences": 0})
            p["sessions"] += 1
            p["occurrences"] += n
    configured = set(env["mcp_user"]) | set(env["mcp_project"])
    return {
        "config": config,
        "prompts": prompts,
        "mcp_configured_unused": sorted(m for m in configured if not any(m in u for u in usage["mcp"])),
        "limit_env_vars": [v for v in env["env_var_names"] if ENV_LIMITS.search(v)],
        "post_tool_hooks": env["hooks"].get("PostToolUse", []),
        "effort_default": env["effort"],
    }


def human_text(d):
    """Text of a message typed by the human, or None (tool results, meta)."""
    if d.get("type") != "user" or d.get("isMeta"):
        return None
    c = (d.get("message") or {}).get("content")
    if isinstance(c, list):
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    return c if isinstance(c, str) and c.strip() else None


def scan(path):
    st = Counter()
    skills, mcp, models, slash = Counter(), Counter(), Counter(), Counter()
    first = last = cwd = None
    pat = Counter()
    for line in open(path, errors="ignore"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        cwd = cwd or d.get("cwd")
        ts = d.get("timestamp")
        if ts:
            first, last = first or ts, ts
        m = d.get("message") or {}
        c = m.get("content")
        if d.get("type") == "assistant":
            if m.get("model"):
                models[m["model"]] += 1
            for x in c if isinstance(c, list) else []:
                if isinstance(x, dict) and x.get("type") == "tool_use":
                    st["tool_calls"] += 1
                    n = x.get("name", "")
                    if n == "Skill":
                        skills[(x.get("input") or {}).get("skill", "?")] += 1
                    elif n in ("Agent", "Task"):
                        st["subagents"] += 1
                    elif n.startswith("mcp__"):
                        mcp[n.split("__")[1]] += 1
        for x in c if isinstance(c, list) else []:
            if isinstance(x, dict) and x.get("type") == "tool_result":
                t = str(x.get("content"))[:400]
                if x.get("is_error"):
                    st["tool_errors"] += 1
                if "denied by the Claude Code auto mode" in t:
                    st["classifier_denials"] += 1
                elif "doesn't want to proceed" in t or "user rejected" in t.lower():
                    st["user_rejections"] += 1
        t = human_text(d)
        if t is None:
            continue
        if "continued from a previous conversation" in t:
            st["compactions"] += 1
        elif "[Request interrupted" in t:
            st["interrupts"] += 1
        elif t.lstrip().startswith("<command-name>"):
            mt = re.search(r"<command-name>(/[\w:.-]+)", t)
            if mt:
                slash[mt.group(1)] += 1
        elif not t.lstrip().startswith(("<local-command", "<task-notification", "<bash-", "<teammate-message")):
            st["human_prompts"] += 1
            # ponytail: pasted blocks count as the dev's prompt; the skill checks hits by reading them
            pat.update(count_patterns(t))
    return dict(st, prompt_patterns=dict(pat), cwd=cwd), first, last, skills, mcp, models, slash


def inventory(days):
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    sessions = []
    tot = {k: Counter() for k in ("skills", "mcp", "models", "slash")}
    for f in glob.glob(os.path.join(CLAUDE, "projects", "*", "*.jsonl")):
        st, first, last, *usage = scan(f)
        if not last or last < since:
            continue
        for k, u in zip(tot, usage):
            tot[k].update(u)
        sessions.append({"file": f, "project": os.path.basename(os.path.dirname(f)),
                         "first": first, "last": last, **st})
    sessions.sort(key=lambda s: s["last"])
    env = environment()
    usage = {"sessions": len(sessions),
             "projects": len({s["project"] for s in sessions}),
             **{k: dict(v.most_common()) for k, v in tot.items()}}
    projects = {}
    for s in sessions:
        cwd = s.pop("cwd")
        if cwd:
            projects.setdefault(cwd, s["project"])
    cwds = set(projects)
    return {
        "window_days": days,
        "environment": env,
        "usage": usage,
        "antipatterns": antipatterns(env, usage, sessions, cwds),
        "context_load": context_load(env, projects),
        "sessions": sessions,
    }


def prompts(path):
    for line in open(path, errors="ignore"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        t = human_text(d)
        if not t or t.lstrip().startswith(("<local-command", "<bash-stdout")):
            continue
        if "<task-notification>" in t:
            t = "<task-notification>"
        elif "continued from a previous conversation" in t:
            t = "<<COMPACTION>>"
        print(f"[{(d.get('timestamp') or '')[5:16]}] {t.strip()[:1200]}\n")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--prompts"]:
        prompts(a[1])
    else:
        print(json.dumps(inventory(int(a[a.index("--days") + 1]) if "--days" in a else 30), indent=1))
