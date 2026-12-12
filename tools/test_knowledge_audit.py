#!/usr/bin/env python3
"""Stage2 knowledge audit checks for the 31 GLES knowledge cards.

Static checks only: no glslangValidator / Mesa / GLES headers are assumed.
GLSL snippets are extracted verbatim from the cards (never rewritten demos)
and checked for version/feature boundaries, fragment precision, desktop-only
constructs, reserved identifiers, and two structural bug classes found by
the audit (multiple unsized SSBO arrays; barrier() after a conditional
return). Negative controls mutate copies of real snippets and must fail.

Run: python3 -m unittest tools.test_knowledge_audit  (or this file directly)
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARDS = sorted((ROOT / "references/cards").glob("[0-9][0-9]-*.md"))
RULE_ID = re.compile(r"\b(?:GLES-[A-Z]+(?:-[A-Z]+)+|P112-[A-Z]+|R0\d\d)\b")

RESERVED = {
    "sample", "filter", "input", "output", "common", "partition", "active",
    "asm", "class", "union", "enum", "typedef", "template", "this", "goto",
    "inline", "noinline", "volatile", "public", "static", "extern",
    "external", "interface", "long", "short", "half", "fixed", "unsigned",
    "superp", "row_major", "cast", "namespace", "using", "sizeof",
}
DESKTOP_ONLY_300 = [
    r"\bgl_FragColor\b", r"\bgl_FragData\b", r"\btexture2D\s*\(",
    r"\btextureCube\s*\(", r"^\s*attribute\s", r"^\s*varying\s",
    r"\bgl_ModelViewMatrix\b", r"\bgl_ProjectionMatrix\b",
    r"\bgl_NormalMatrix\b", r"\bftransform\s*\(",
]
# feature -> minimum GLSL ES version (x100)
FEATURE_MIN = [
    (r"\blayout\s*\([^)]*local_size", 310, "compute local_size"),
    (r"\bbuffer\s+\w+\s*\{", 310, "SSBO"),
    (r"\blayout\s*\([^)]*\bbinding\s*=", 310, "layout(binding=)"),
    (r"\bearly_fragment_tests\b", 310, "early_fragment_tests"),
    (r"\bEmitVertex\s*\(", 320, "geometry EmitVertex"),
    (r"\blayout\s*\(\s*(points|lines|triangles)", 320, "geometry input layout"),
    (r"\bgl_GlobalInvocationID\b", 310, "compute built-ins"),
]


def strip_comments(src):
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def split_shaders(fence):
    """Split a fenced block that contains several shaders at #version."""
    parts, cur = [], []
    for line in fence.splitlines():
        if line.strip().startswith("#version") and any(
                l.strip() and not l.strip().startswith("//") for l in cur):
            parts.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur:
        parts.append("\n".join(cur))
    return [p for p in parts if p.strip()]


def check_snippet(src):
    """Return list of static-check issues for one GLSL snippet (verbatim)."""
    issues = []
    code = strip_comments(src)
    m = re.search(r"#version\s+(\d+)\s*(es)?", code)
    version = None
    if m:
        version = int(m.group(1))
        if version not in (100, 300, 310, 320):
            issues.append(f"unsupported #version {version}")
        if version >= 300 and not m.group(2):
            issues.append("#version >=300 without 'es' profile")
        before = code[:m.start()].strip()
        if before:
            issues.append(f"non-comment tokens before #version: {before[:40]!r}")
    # feature/version boundary (assume 300 es for version-less fragments,
    # which is the cards' declared baseline; 310+ features must say so)
    effective = version if version is not None else 300
    for pat, minimum, name in FEATURE_MIN:
        if re.search(pat, code) and effective < minimum:
            issues.append(f"{name} requires GLSL ES {minimum}, snippet is {effective}")
    if effective >= 300:
        for pat in DESKTOP_ONLY_300:
            if re.search(pat, code, flags=re.M):
                issues.append(f"desktop/ES2-only construct in ES {effective}: {pat}")
    # extension-gated built-ins must declare the extension
    if "gl_ViewID_OVR" in code and "GL_OVR_multiview" not in code:
        issues.append("gl_ViewID_OVR without GL_OVR_multiview* extension")
    if "__pixel_localEXT" in code and "GL_EXT_shader_pixel_local_storage" not in code:
        issues.append("__pixel_localEXT without PLS extension directive")
    # fragment precision: complete fragment-looking shaders need a default
    # precision statement or explicit precision on float in/out declarations
    is_fragment = bool(re.search(r"\bout\s+(?:\w+\s+)?vec4\b", code)) and \
        bool(re.search(r"\b(texture|discard|gl_FragCoord)\b", code))
    if is_fragment and effective >= 300 and "void main" in code:
        if not re.search(r"\bprecision\s+(lowp|mediump|highp)\s+float\s*;", code):
            unqualified = re.findall(
                r"^\s*(?:layout\([^)]*\)\s*)?(?:in|out)\s+(vec[234]|float)\s+\w+",
                code, flags=re.M)
            if unqualified:
                issues.append("fragment float declarations without precision")
    # reserved words used as identifiers (declaration position)
    for name in re.findall(r"\b(?:float|int|uint|bool|vec[234]|mat[234])\s+(\w+)\s*[=;,\[\(]", code):
        if name in RESERVED:
            issues.append(f"reserved word as identifier: {name}")
    # structural: at most one unsized array per buffer/uniform block, last
    for block in re.finditer(r"\b(?:buffer|uniform)\s+\w+\s*\{(.*?)\}\s*\w*\s*;", code, flags=re.S):
        unsized = re.findall(r"\w+\s*\[\s*\]\s*;", block.group(1))
        if len(unsized) > 1:
            issues.append(f"block with {len(unsized)} unsized arrays (only last member may be unsized)")
    # structural: barrier() after a conditional return in the same main
    main = re.search(r"void\s+main\s*\([^)]*\)\s*\{(.*)\}\s*$", code, flags=re.S)
    if main and "barrier()" in main.group(1):
        body = main.group(1)
        if re.search(r"\bif\s*\([^)]*\)\s*(?:\{[^}]*\})?\s*return\s*;", body) and \
                body.index("return") < body.index("barrier()"):
            issues.append("conditional return before barrier(): not all invocations reach it")
    return issues


def card_snippets():
    out = []
    for card in CARDS:
        text = card.read_text(encoding="utf-8", errors="ignore")
        for fence in re.findall(r"```glsl\n(.*?)```", text, flags=re.S):
            for i, shader in enumerate(split_shaders(fence)):
                out.append((f"{card.name}#{i}", shader))
    return out


# Vendor-generalization scan: absolute vendor claims must carry a qualifier
# on the same line. Remaining hits are allowlisted with justification in
# docs/v1.1.5/knowledge-audit.md; new hits fail this test.
VENDOR_ABSOLUTES = re.compile(
    r"(Mali|Adreno|PowerVR|TBDR).{0,40}(零|免费|几乎零|全部适用|均为|所有|禁止|必须|永远|总是)"
    r"|(零带宽|零 overdraw|零成本|免费获得|近免费)")
QUALIFIERS = ("CONDITIONAL", "通常", "典型", "随", "实测", "可能", "先查", "量级", "不是", "非字面")
VENDOR_ALLOWLIST = set()  # populated only with audit-documented exceptions


class TestKnowledgeAudit(unittest.TestCase):
    def test_card_count_and_structure(self):
        self.assertEqual(len(CARDS), 31)
        readme = (ROOT / "references/cards/README.md").read_text(encoding="utf-8")
        for card in CARDS:
            text = card.read_text(encoding="utf-8", errors="ignore")
            for section in ("## 核心规则", "## 常见陷阱", "## 关联卡片"):
                self.assertIn(section, text, f"{card.name} missing {section}")
            # cards 18/24 use tool/matrix tables instead of a code section
            self.assertRegex(text, r"## (代码模式|工具速查|主机-真机测试矩阵)",
                             f"{card.name} missing code-pattern/equivalent section")
            self.assertIn(card.stem[3:], readme, f"{card.name} not in cards README")
            for link in re.findall(r"\]\((\d\d-[a-z0-9-]+\.md)\)", text):
                self.assertTrue((card.parent / link).is_file(), f"{card.name} -> {link}")

    def test_normative_marker_presence(self):
        corpus = ""
        for card in CARDS:
            text = card.read_text(encoding="utf-8", errors="ignore")
            corpus += text
            self.assertRegex(
                text, r"MUST|SHOULD|CONDITIONAL|必须|禁止|应当|优先|避免|不要|始终|默认",
                f"{card.name} has no normative marker")
        for level in ("MUST", "SHOULD", "CONDITIONAL"):
            self.assertIn(level, corpus)

    def test_rule_index_integrity(self):
        index = json.loads((ROOT / "references/rule-index.json").read_text())
        rules = index["rules"]
        ids = [r["id"] for r in rules]
        self.assertEqual(len(ids), len(set(ids)), "duplicate rule IDs")
        by_id = {r["id"]: r for r in rules}
        for r in rules:
            self.assertIn(r["severity"], ("MUST", "SHOULD", "CONDITIONAL"), r["id"])
            self.assertTrue((ROOT / r["card"]).is_file(), r["id"])
            self.assertTrue((ROOT / r["doc"]).is_file(), f"{r['id']} doc {r['doc']}")
            self.assertTrue(r["section"], r["id"])
        # stable families must match their registries exactly
        catalog = json.loads((ROOT / "benchmarks/rules/catalog.json").read_text())
        self.assertEqual({r["rule_id"] for r in catalog},
                         {i for i in ids if re.fullmatch(r"R0\d\d", i)})
        p112 = json.loads((ROOT / "docs/v1.1.2/rule-index.json").read_text())
        self.assertEqual({r["id"] for r in p112["rules"]},
                         {i for i in ids if i.startswith("P112-")})
        skill = json.loads((ROOT / "references/skill-index.json").read_text())
        self.assertLessEqual({i for i in ids if i.startswith("GLES-")},
                             set(skill.get("rules", {})))
        # every ID referenced in cards / SKILL / agents resolves
        scan = [ROOT / "SKILL.md", ROOT / "agents/openai.yaml",
                ROOT / "agents/claude-code.yaml"] + CARDS
        unresolved = {}
        for path in scan:
            for rid in RULE_ID.findall(path.read_text(encoding="utf-8", errors="ignore")):
                if rid not in by_id:
                    unresolved.setdefault(rid, []).append(str(path.relative_to(ROOT)))
        self.assertEqual(unresolved, {})

    def test_glsl_snippets_static(self):
        snippets = card_snippets()
        self.assertGreaterEqual(len(snippets), 12)
        failures = {name: check_snippet(src) for name, src in snippets}
        failures = {k: v for k, v in failures.items() if v}
        self.assertEqual(failures, {})

    def test_glsl_negative_controls(self):
        snippets = dict(card_snippets())
        # pick real snippets as mutation bases
        frag = next(s for n, s in snippets.items() if "precision mediump float" in s and "void main" in s)
        compute = next(s for n, s in snippets.items() if "local_size" in s)
        clustered = next(s for n, s in snippets.items() if "u_Counts" in s)
        cases = {
            "gl_FragColor in 300 es": frag.replace("o_Color", "gl_FragColor")
                if "o_Color" in frag else frag + "\n//x\nvoid f(){ gl_FragColor = vec4(1.0); }",
            "texture2D in 300 es": frag.replace("texture(", "texture2D(")
                if "texture(" in frag else frag + "\nvoid f(){ texture2D(u, v); }",
            "fragment precision removed": re.sub(r"precision\s+\w+\s+float\s*;", "", frag),
            "compute downgraded to 300 es": compute.replace("#version 310 es", "#version 300 es"),
            "binding qualifier in 300 es": compute.replace("#version 310 es", "#version 300 es"),
            "two unsized SSBO arrays": clustered.replace(
                "layout(std430,binding=2) writeonly buffer Lists { uint indices[]; } u_Lists;",
                "layout(std430,binding=2) writeonly buffer Lists { uint counts[]; uint indices[]; } u_Lists;"),
            "conditional return before barrier": compute.replace(
                "void main() {", "void main() {\n    if (gl_GlobalInvocationID.x > 9u) return;")
                if "barrier()" in compute else
                "#version 310 es\nlayout(local_size_x=64) in;\nvoid main(){ if (gl_GlobalInvocationID.x>9u) return; barrier(); }",
            "reserved identifier": frag + "\nvoid g(){ float sample = 1.0; }",
            "tokens before #version": "uniform float x;\n" + frag,
        }
        for name, mutated in cases.items():
            self.assertTrue(check_snippet(mutated), f"negative control not caught: {name}")

    def test_vendor_claim_scan(self):
        hits = []
        for card in CARDS:
            for lineno, line in enumerate(
                    card.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if VENDOR_ABSOLUTES.search(line) and not any(q in line for q in QUALIFIERS):
                    hits.append(f"{card.name}:{lineno}: {line.strip()[:90]}")
        self.assertEqual([h for h in hits if h not in VENDOR_ALLOWLIST], [])

    def test_stage3_mapping_and_earcut(self):
        skill = json.loads((ROOT / "references/skill-index.json").read_text())
        scenarios, orders = skill.get("scenarios", {}), skill.get("work_orders", {})
        self.assertEqual(sorted(scenarios), [f"g0{i}" for i in range(1, 9)])
        self.assertEqual(sorted(orders), [f"b{i:02d}" for i in range(1, 21)])
        for oid, order in orders.items():
            self.assertTrue(order.get("scenarios"), oid)
            self.assertLessEqual(set(order["scenarios"]), set(scenarios), oid)
        # earcut must not be vendored/used in code; docs may mention the ban
        offenders = []
        for path in ROOT.rglob("*"):
            if path.is_file() and path.suffix in (".py", ".cpp", ".hpp", ".h", ".c", ".js", ".ts", ".json") \
                    and ".git" not in path.parts and path.resolve() != Path(__file__).resolve():
                if "earcut" in path.read_text(encoding="utf-8", errors="ignore").lower():
                    offenders.append(str(path.relative_to(ROOT)))
        self.assertEqual(offenders, [])

    def test_card_rule_snippet_sync(self):
        # CI product_smoke asserts card 28 and rules/gpu-culling GLSL snippets
        # are identical; lock it locally so edits cannot drift between copies.
        import re
        def snip(path):
            m = re.findall(r"```glsl\n(.*?)\n```",
                           (ROOT / path).read_text(encoding="utf-8"), re.S)
            self.assertEqual(len(m), 1, path)
            return m[0]
        self.assertEqual(snip("references/cards/28-gpu-culling.md"),
                         snip("references/rules/gpu-culling.md"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
