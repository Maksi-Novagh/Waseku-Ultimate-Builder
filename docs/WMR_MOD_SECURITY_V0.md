# WMR Mod Security Analyzer - experimental v0

The first CLI implementation lives at \`runtime/wmr_mod_security.py\`.
It performs **offline byte-pattern triage only**, without running or loading
a mod and without accessing the game's installation. This is intentionally
a very limited first milestone, not an assurance of safety.

Run from repository root:

\`\`\`powershell
py -3 -m unittest tests.test_wmr_mod_security -v
py -3 .\runtime\wmr_mod_security.py inspect --dll "C:\path\to\an\approved-test-mod.dll"
\`\`\`

No mod executes. Output contains SHA-256, file size, categories of candidate
ASCII/UTF-16LE API strings and an explicit \`UNKNOWN_REQUIRES_REVIEW\` verdict.
It does not prove a candidate API call is actually present or reachable.
It does not establish a valid PE structure beyond the MZ prefix; a string
hit may be documentation, dead code or arbitrary bytes.

**Never equate zero findings with safety.** We need a structured PE/ECMA-335
parser and call-site evidence, plus a controlled runtime observer, before
the system can produce useful higher-confidence behavior claims.
Even those phases cannot claim to know everything a mod can do.
No automatic allowlist or installer is connected to this prototype.

Future direction:
- Extend the existing metadata-only \`Wmr.LegacyInspector\` to enumerate
  managed IL method references, DllImport declarations and Harmony hooks.
- Add native PE import scanning and optional isolated VM behavior analysis.
- Show per-finding evidence, trust boundaries, confidence, declared versus
  observed capabilities and file-hash-pinned approvals.
- Do not let untrusted in-process managed mods inherit an illusory sandbox:
  meaningful enforcement requires OS isolation or a restricted data-only API.
