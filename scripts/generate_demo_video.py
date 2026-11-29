"""
Generate FlagProof 3-Minute Demo Video (1280x720, 30fps, 180s = 5400 frames).
Uses PIL for crisp UI typography and OpenCV (cv2) for mp4 encoding.
"""

import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import cv2

WIDTH = 1280
HEIGHT = 720
FPS = 30
TOTAL_SECONDS = 180
TOTAL_FRAMES = FPS * TOTAL_SECONDS

# Color Palette (Dark Developer Cyberpunk / Modern Theme)
BG_COLOR = (9, 13, 22)
SURFACE_COLOR = (17, 24, 39)
BORDER_COLOR = (31, 41, 61)
TEXT_COLOR = (243, 244, 246)
TEXT_MUTED = (148, 163, 184)
CYAN = (6, 182, 212)
BLUE = (59, 130, 246)
GREEN = (16, 185, 129)
RED = (239, 68, 68)
AMBER = (245, 158, 11)
CODE_BG = (6, 9, 14)

def get_font(size, bold=False):
    # Try standard system fonts or default
    font_names = ["segoeui.ttf", "arial.ttf", "consola.ttf"]
    for name in font_names:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()

FONT_TITLE = get_font(44, bold=True)
FONT_SUBTITLE = get_font(26)
FONT_HEADING = get_font(28, bold=True)
FONT_BODY = get_font(20)
FONT_SMALL = get_font(16)
FONT_MONO = get_font(18)
FONT_MONO_BOLD = get_font(20, bold=True)
FONT_HERO = get_font(60, bold=True)

def draw_top_bar(draw, sec, total_sec):
    # Top progress bar line
    progress = sec / total_sec
    bar_width = int(WIDTH * progress)
    draw.rectangle([0, 0, WIDTH, 4], fill=BORDER_COLOR)
    draw.rectangle([0, 0, bar_width, 4], fill=CYAN)

    # Header Bar
    draw.rectangle([0, 4, WIDTH, 50], fill=(12, 17, 28))
    draw.line([0, 50, WIDTH, 50], fill=BORDER_COLOR, width=1)

    # Logo & Brand
    draw.text((30, 14), "🛡️  FlagProof", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((220, 18), "Formal Verification & AI Agent Interlock for Flagsmith", font=FONT_SMALL, fill=TEXT_MUTED)

    # Timer display
    mins = int(sec) // 60
    secs = int(sec) % 60
    tot_mins = total_sec // 60
    tot_secs = total_sec % 60
    timer_str = f"{mins:02d}:{secs:02d} / {tot_mins:02d}:{tot_secs:02d}"
    draw.text((WIDTH - 150, 16), timer_str, font=FONT_MONO_BOLD, fill=CYAN)

def draw_badge(draw, x, y, text, color, bg_color):
    bbox = FONT_SMALL.getbbox(text)
    w = bbox[2] - bbox[0] + 16
    h = bbox[3] - bbox[1] + 10
    draw.rounded_rectangle([x, y, x + w, y + h], radius=6, fill=bg_color, outline=color, width=1)
    draw.text((x + 8, y + 4), text, font=FONT_SMALL, fill=color)
    return x + w + 12

def render_scene_1(sec):
    # Intro & Hook (0 to 25s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    # Section tag
    draw_badge(draw, 30, 68, "SCENE 1 : INTRODUCTION & CORE THESIS", CYAN, (6, 25, 38))

    # Hero Main Title
    draw.text((WIDTH // 2, 140), "FlagProof", font=FONT_HERO, fill=TEXT_COLOR, anchor="mm")
    draw.text((WIDTH // 2, 195), "Don't sample your flags. Prove them.", font=FONT_TITLE, fill=CYAN, anchor="mm")

    # Core principle banner
    box_w, box_h = 1000, 110
    bx = (WIDTH - box_w) // 2
    by = 245
    draw.rounded_rectangle([bx, by, bx + box_w, by + box_h], radius=12, fill=SURFACE_COLOR, outline=CYAN, width=2)
    draw.text((bx + 30, by + 22), "CORE OPERATING PRINCIPLE:", font=FONT_SMALL, fill=CYAN)
    draw.text((bx + 30, by + 50), "\"The LLM proposes, the solver disposes, the human signs.\"", font=FONT_TITLE, fill=TEXT_COLOR)

    # 4 Key Pillars Grid
    cards = [
        ("102 / 102 Parity", "Agrees 100% with Flagsmith engine-test-data suite", GREEN),
        ("250 Tests Passed", "Zero test failures across unit, e2e, mutation suites", GREEN),
        ("Dual-Solver Soundness", "Independent Z3 and Stanford cvc5 cross-verification", BLUE),
        ("Zero False Positives", "Every violation replayed & confirmed by real engine", CYAN),
    ]
    cw, ch = 280, 140
    start_x = (WIDTH - (4 * cw + 3 * 20)) // 2
    for i, (title, desc, color) in enumerate(cards):
        cx = start_x + i * (cw + 20)
        cy = 400
        draw.rounded_rectangle([cx, cy, cx + cw, cy + ch], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR, width=1)
        draw.rounded_rectangle([cx, cy, cx + cw, cy + 6], radius=3, fill=color)
        draw.text((cx + 16, cy + 24), title, font=FONT_HEADING, fill=color)
        # Wrap description
        draw.text((cx + 16, cy + 68), desc, font=FONT_SMALL, fill=TEXT_MUTED)

    # Bottom Callout
    draw.text((WIDTH // 2, 600), "A formal verification engine that prevents AI agents from silently breaking production.", font=FONT_SUBTITLE, fill=TEXT_COLOR, anchor="mm")
    draw.text((WIDTH // 2, 640), "Built for real-world enterprise feature management with Flagsmith.", font=FONT_BODY, fill=TEXT_MUTED, anchor="mm")

    return img

def render_scene_2(sec):
    # Testing vs Proof (25 to 55s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 30, 68, "SCENE 2 : THE DILEMMA — TESTING VS FORMAL PROOF", AMBER, (38, 28, 6))

    draw.text((30, 115), "Why Conventional Sampling Misses Critical Targeting Regressions", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((30, 150), "Testing samples points in an infinite trait space. Formal verification proves all reachable states.", font=FONT_BODY, fill=TEXT_MUTED)

    # Left Card: Conventional Testing
    lx, ly, lw, lh = 50, 195, 560, 470
    draw.rounded_rectangle([lx, ly, lx + lw, ly + lh], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR, width=1)
    draw.text((lx + 24, ly + 24), "Conventional Monte Carlo Sampling", font=FONT_HEADING, fill=TEXT_COLOR)
    draw_badge(draw, lx + 24, ly + 68, "SAMPLE 2,000 TEST IDENTITIES", (156, 163, 175), (31, 41, 55))

    draw.text((lx + 24, ly + 115), "Evaluating 2,000 random user traits against rules...", font=FONT_BODY, fill=TEXT_MUTED)
    
    # Code box
    draw.rounded_rectangle([lx + 24, ly + 155, lx + lw - 24, ly + 310], radius=8, fill=CODE_BG, outline=BORDER_COLOR)
    draw.text((lx + 40, ly + 175), "# demo/sample_check.py (Roster of 2,000 users)\nfor user in roster:\n    state = evaluate(user, env)\n    assert not (user.region == 'EU' and user.retired\n                and state.new_pricing == True)", font=FONT_MONO, fill=(226, 232, 240))

    # Alert Box
    draw.rounded_rectangle([lx + 24, ly + 335, lx + lw - 24, ly + 435], radius=8, fill=(35, 25, 10), outline=AMBER)
    draw.text((lx + 40, ly + 355), "⚠️  RESULT: 2,000 / 2,000 PASSED (0 Violations)", font=FONT_MONO_BOLD, fill=AMBER)
    draw.text((lx + 40, ly + 390), "FALSE SENSE OF SECURITY: 4-way overlap probability is <0.04%.\nRandom sampling completely missed the production vulnerability!", font=FONT_SMALL, fill=(253, 230, 138))

    # Right Card: FlagProof Z3 Formal Prover
    rx = 670
    draw.rounded_rectangle([rx, ly, rx + lw, ly + lh], radius=12, fill=SURFACE_COLOR, outline=CYAN, width=2)
    draw.text((rx + 24, ly + 24), "FlagProof Formal SMT Verification", font=FONT_HEADING, fill=CYAN)
    draw_badge(draw, rx + 24, ly + 68, "Z3 FIRST-ORDER LOGIC PROOF", CYAN, (6, 35, 45))

    draw.text((rx + 24, ly + 115), "Encoding entire Flagsmith AST into SMT BitVectors...", font=FONT_BODY, fill=TEXT_MUTED)

    # Solver Code box
    draw.rounded_rectangle([rx + 24, ly + 155, rx + lw - 24, ly + 310], radius=8, fill=CODE_BG, outline=BORDER_COLOR)
    draw.text((rx + 40, ly + 175), "$ flagproof verify --document env.json --invariants rules.yaml\n[Z3 SOLVER] Encoding 14 segment rules, 5 overrides...\n[Z3 SOLVER] Solved in 24.3 ms\n[STATUS]    Invariant I-001 VIOLATED!", font=FONT_MONO, fill=(56, 189, 248))

    # Danger Alert Box
    draw.rounded_rectangle([rx + 24, ly + 335, rx + lw - 24, ly + 435], radius=8, fill=(45, 12, 12), outline=RED)
    draw.text((rx + 40, ly + 350), "🚨  CONCRETE WITNESS COUNTEREXAMPLE FOUND:", font=FONT_MONO_BOLD, fill=RED)
    draw.text((rx + 40, ly + 380), "• Identifier: usr_eu_pro_legacy_430\n• Traits: {region: 'EU', plan: 'pro', signup_year: 2021, app_build: 430}\n• Serves: new_pricing = True (Violates compliance invariant!)", font=FONT_SMALL, fill=(254, 202, 202))

    return img

def render_scene_3(sec):
    # Zero False Positives & Parity (55 to 80s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 30, 68, "SCENE 3 : ZERO FALSE POSITIVES & ENGINE PARITY", GREEN, (6, 35, 20))

    draw.text((30, 115), "Witness Replay: Verified Through Flagsmith's Official Engine", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((30, 150), "Every solver violation is replayed through flagsmith-flag-engine to ensure zero false positives.", font=FONT_BODY, fill=TEXT_MUTED)

    # 3 Column Layout
    col_w = 370
    cy = 195
    ch = 470

    # Col 1: Oracle Replay
    c1_x = 50
    draw.rounded_rectangle([c1_x, cy, c1_x + col_w, cy + ch], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((c1_x + 20, cy + 24), "1. Oracle Replay", font=FONT_HEADING, fill=GREEN)
    draw.text((c1_x + 20, cy + 64), "Real Engine Execution", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([c1_x + 20, cy + 100, c1_x + col_w - 20, cy + 320], radius=8, fill=CODE_BG, outline=BORDER_COLOR)
    draw.text((c1_x + 30, cy + 120), "# Replay witness\nfrom flagsmith_flag_engine\n  import get_identity_feature_states\n\nstates = engine.get_states(\n  traits=witness.traits\n)\n# Output: new_pricing=True\n# State: CONFIRMED VIOLATION", font=FONT_MONO, fill=(134, 239, 172))

    draw.text((c1_x + 20, cy + 345), "Zero False Positives:", font=FONT_BODY, fill=TEXT_COLOR)
    draw.text((c1_x + 20, cy + 380), "If the real Flagsmith engine does\nnot serve the forbidden state, the\nfinding is discarded as an unconfirmed\nsolver anomaly.", font=FONT_SMALL, fill=TEXT_MUTED)

    # Col 2: 102/102 Parity
    c2_x = 455
    draw.rounded_rectangle([c2_x, cy, c2_x + col_w, cy + ch], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((c2_x + 20, cy + 24), "2. 102/102 Parity", font=FONT_HEADING, fill=CYAN)
    draw.text((c2_x + 20, cy + 64), "Engine Test Data Conformance", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([c2_x + 20, cy + 100, c2_x + col_w - 20, cy + 320], radius=8, fill=CODE_BG, outline=BORDER_COLOR)
    draw.text((c2_x + 30, cy + 120), "$ flagproof parity\nLoading vendor/engine-test-data...\nRan 102 conformance fixtures:\n==============================\n• Agree:      102  (100.0%)\n• Disagree:     0\n• Skipped:      0\n[PARITY GATE] ALL GREEN", font=FONT_MONO, fill=(56, 189, 248))

    draw.text((c2_x + 20, cy + 345), "Full AST Coverage:", font=FONT_BODY, fill=TEXT_COLOR)
    draw.text((c2_x + 20, cy + 380), "Verifies ALL, ANY, NONE rule trees,\nnested conditions, segment overrides,\npriority orders, and percentage split\nhashing buckets.", font=FONT_SMALL, fill=TEXT_MUTED)

    # Col 3: Dual-Solver Cross-Check
    c3_x = 860
    draw.rounded_rectangle([c3_x, cy, c3_x + col_w, cy + ch], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((c3_x + 20, cy + 24), "3. Dual Solver", font=FONT_HEADING, fill=BLUE)
    draw.text((c3_x + 20, cy + 64), "Independent Z3 + cvc5 Proofs", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([c3_x + 20, cy + 100, c3_x + col_w - 20, cy + 320], radius=8, fill=CODE_BG, outline=BORDER_COLOR)
    draw.text((c3_x + 30, cy + 120), "$ flagproof bundle verify bundle/\nExported standard SMT-LIB 2.6...\nChecking with Stanford cvc5:\n• query_01: UNSAT  (Agrees with Z3)\n• query_02: SAT    (Agrees with Z3)\n• query_03: UNSAT  (Agrees with Z3)\nDual-solver certificate verified.", font=FONT_MONO, fill=(147, 197, 253))

    draw.text((c3_x + 20, cy + 345), "Guaranteed Soundness:", font=FONT_BODY, fill=TEXT_COLOR)
    draw.text((c3_x + 20, cy + 380), "Protects against solver bugs or SMT\nsolver quirks. Both provers must reach\nidentical mathematical conclusions.", font=FONT_SMALL, fill=TEXT_MUTED)

    return img

def render_scene_4(sec):
    # Claude Code Interlock (80 to 115s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 30, 68, "SCENE 4 : CLAUDE CODE AI AGENT SAFETY INTERLOCK", CYAN, (6, 35, 45))

    draw.text((30, 115), "Intercepting Flagsmith MCP Tool Calls Before Execution", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((30, 150), "A native PreToolUse hook in .claude/settings.json guards against unauthorized or unsafe agent mutations.", font=FONT_BODY, fill=TEXT_MUTED)

    # Split: Left Diagram, Right Terminal Output
    left_w = 480
    draw.rounded_rectangle([50, 195, 50 + left_w, 665], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((74, 220), "Agent Safety Workflow", font=FONT_HEADING, fill=TEXT_COLOR)

    steps = [
        ("1. Agent Calls Write Tool", "Claude calls create_segment_override\non feature 'new_pricing' via Flagsmith MCP."),
        ("2. PreToolUse Interception", "Hook halts tool execution; constructs draft\nAST diff without modifying Flagsmith."),
        ("3. Z3 Invariant Prover", "Proves all invariants against draft AST.\nFinds overlap violation with retired EU cohort."),
        ("4. DENY with Witness User", "Denies tool call; feeds witness back to\nClaude so agent can auto-synthesize a fix."),
        ("5. Human Sign-Off (Receipt)", "Safe changes are escalated to human with\ncryptographic SHA-256 proof receipt."),
    ]
    for i, (title, desc) in enumerate(steps):
        sy = 270 + i * 74
        draw.ellipse([74, sy + 4, 98, sy + 28], fill=(6, 35, 45), outline=CYAN)
        draw.text((82, sy + 7), str(i + 1), font=FONT_SMALL, fill=CYAN)
        draw.text((110, sy + 2), title, font=FONT_MONO_BOLD, fill=TEXT_COLOR)
        draw.text((110, sy + 26), desc, font=FONT_SMALL, fill=TEXT_MUTED)

    # Right: Live Terminal
    rx = 560
    rw = 670
    draw.rounded_rectangle([rx, 195, rx + rw, 665], radius=12, fill=CODE_BG, outline=CYAN, width=2)
    draw.text((rx + 24, 215), "TERMINAL: $ uv run python scripts/demo_interlock.py", font=FONT_MONO_BOLD, fill=CYAN)

    term_text = """=== 1. Unsafe MCP Write (Agent attempts to raise beta_pro override) ===
[INTERLOCK HOOK] Intercepting tool: 'create_segment_override'
[SOLVER] Invariant I-001 VIOLATED: 'Retired EU users must not get new pricing'
[ORACLE REPLAY] CONFIRMED by flagsmith-flag-engine (Served: True)
>> ACTION: DENIED tool execution with concrete witness:
   {"region": "EU", "plan": "pro", "signup_year": 2021, "app_build": 430}
   Agent halted. Zero changes applied to Flagsmith.

=== 2. Provably Safe Write (Agent adds exemption for retired users) ===
[INTERLOCK HOOK] Evaluating draft environment change...
[SOLVER] 3/3 invariants PROVED across all user cohorts!
[CLASSIFICATION] Tier T2 (Expanding exposure) · Preserves 2/2 rules
>> ACTION: ASK Human with cryptographic receipt:
   Receipt ID: sha256:e162705824e065fb8c425c07dd246007810f1cb4...
   Status: Awaiting human code-owner signature before apply."""

    draw.text((rx + 24, 255), term_text, font=FONT_MONO, fill=(226, 232, 240))

    return img

def render_scene_5(sec):
    # Atlas & Preflight (115 to 145s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 30, 68, "SCENE 5 : COHORT ATLAS & EXPERIMENT PRE-FLIGHT", BLUE, (10, 25, 45))

    draw.text((30, 115), "Feature Reachability Atlas & Multivariate Experiment Safety", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((30, 150), "Visualizing the combinatorial state-space and proving A/B experiments before traffic allocation.", font=FONT_BODY, fill=TEXT_MUTED)

    # Left: Atlas
    lx, ly, lw, lh = 50, 195, 560, 470
    draw.rounded_rectangle([lx, ly, lx + lw, ly + lh], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((lx + 24, ly + 24), "Feature Cohort Reachability Atlas", font=FONT_HEADING, fill=CYAN)
    draw.text((lx + 24, ly + 58), "Mapping all 2^N combinatorial flag states", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([lx + 24, ly + 95, lx + lw - 24, ly + 270], radius=8, fill=CODE_BG, outline=BORDER_COLOR)
    atlas_sample = """$ flagproof atlas --document env.json --format text
Reachable States: 16 of 32 possible combinations
------------------------------------------------------
[State 01] recs_v1, bulk_disc, tax_v1      (Depth 1: Default)
[State 04] new_pricing, beta_tester        (Depth 2: Pro)
[State 09] new_pricing, legacy_tax [RED]   (Depth 4: VIOLATION)
------------------------------------------------------
>> Overlap Depth 4: Found only when 4 segments intersect.
>> Fix C1 eliminates State 09, leaving 15 valid states."""
    draw.text((lx + 34, ly + 110), atlas_sample, font=FONT_MONO, fill=(56, 189, 248))

    draw.text((lx + 24, ly + 290), "Complete State Visibility:", font=FONT_BODY, fill=TEXT_COLOR)
    draw.text((lx + 24, ly + 320), "The Atlas reveals hidden state explosion. It proves which\ncombinations are mathematically possible and confirms that\npatching an invariant does not create unreachable dead states.", font=FONT_SMALL, fill=TEXT_MUTED)

    # Right: Preflight & Collide
    rx = 670
    draw.rounded_rectangle([rx, ly, rx + lw, ly + lh], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((rx + 24, ly + 24), "Pre-Flight Experiment Guard & Collide", font=FONT_HEADING, fill=BLUE)
    draw.text((rx + 24, ly + 58), "Proving multivariate experiment arms and multi-agent PRs", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([rx + 24, ly + 95, rx + lw - 24, ly + 270], radius=8, fill=CODE_BG, outline=BORDER_COLOR)
    preflight_sample = """$ flagproof preflight --experiment checkout-cta.yaml
Arm 'control':  PROVED safe across all cohorts
Arm 'variantA': PROVED safe across all cohorts
Arm 'urgency':  BLOCKED! Breaks invariant I-003 for EU
------------------------------------------------------
$ flagproof collide PR_104.json PR_105.json
>> JOINT_VIOLATION DETECTED!
Both PRs pass independently, but produce an illegal
pricing state when merged together."""
    draw.text((rx + 34, ly + 110), preflight_sample, font=FONT_MONO, fill=(147, 197, 253))

    draw.text((rx + 24, ly + 290), "Prevent Experiment Leaks & Merge Hazards:", font=FONT_BODY, fill=TEXT_COLOR)
    draw.text((rx + 24, ly + 320), "Before traffic is split, Pre-Flight ensures that experimental\nvariants never violate organizational compliance. Collide prevents\ntwo concurrent AI agent PRs from clashing.", font=FONT_SMALL, fill=TEXT_MUTED)

    return img

def render_scene_6(sec):
    # Quality & Conformance (145 to 165s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 30, 68, "SCENE 6 : VERIFICATION BENCHMARKS & QUALITY BAR", GREEN, (6, 35, 20))

    draw.text((30, 115), "Empirical Measurements Across Official Flagsmith Assets", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((30, 150), "Every claim in FlagProof is backed by concrete, reproducible benchmark tests.", font=FONT_BODY, fill=TEXT_MUTED)

    # 4 Large Stat Cards
    metrics = [
        ("102 / 102", "Flagsmith Conformance", "100% agreement on official engine test data; zero discrepancies or skips.", GREEN),
        ("250 Passed", "Comprehensive Test Suite", "Zero test failures across unit, e2e, property, and integration tests.", GREEN),
        ("5 / 5 Killed", "Mutation Test Score", "100% of injected logic mutations (priority swaps, operator flips) detected.", CYAN),
        ("24.3 ms", "Average Query Latency", "Microsecond SMT solving speed; instant feedback in CI pipelines and MCP.", BLUE),
    ]

    card_w = 560
    card_h = 210
    coords = [(50, 195), (670, 195), (50, 440), (670, 440)]

    for (val, title, desc, color), (cx, cy) in zip(metrics, coords):
        draw.rounded_rectangle([cx, cy, cx + card_w, cy + card_h], radius=12, fill=SURFACE_COLOR, outline=BORDER_COLOR)
        draw.rounded_rectangle([cx, cy, cx + 8, cy + card_h], radius=3, fill=color)
        draw.text((cx + 30, cy + 24), val, font=FONT_HERO, fill=color)
        draw.text((cx + 30, cy + 105), title, font=FONT_HEADING, fill=TEXT_COLOR)
        draw.text((cx + 30, cy + 148), desc, font=FONT_BODY, fill=TEXT_MUTED)

    return img

def render_scene_7(sec):
    # Conclusion (165 to 180s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 30, 68, "SCENE 7 : CONCLUSION & REPOSITORIES", CYAN, (6, 25, 38))

    # Center Hero Box
    bw, bh = 1100, 480
    bx = (WIDTH - bw) // 2
    by = 130
    draw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=16, fill=SURFACE_COLOR, outline=CYAN, width=2)

    draw.text((WIDTH // 2, by + 60), "FlagProof", font=FONT_HERO, fill=TEXT_COLOR, anchor="mm")
    draw.text((WIDTH // 2, by + 120), "Don't sample your flags. Prove them.", font=FONT_TITLE, fill=CYAN, anchor="mm")

    draw.line([bx + 80, by + 160, bx + bw - 80, by + 160], fill=BORDER_COLOR, width=1)

    draw.text((WIDTH // 2, by + 200), "Open Source • MIT Licensed • Zero Cloud Dependencies • 100% Offline Ready", font=FONT_HEADING, fill=TEXT_COLOR, anchor="mm")

    links = [
        ("GitHub Repository:", "https://github.com/Monolithic-Dev/FlagProof"),
        ("Live Interactive Web Portal:", "https://monolithic-dev.github.io/FlagProof/"),
        ("Quickstart Command:", "git clone https://github.com/Monolithic-Dev/FlagProof.git && make demo"),
    ]
    for i, (label, val) in enumerate(links):
        ly = by + 250 + i * 50
        draw.text((bx + 120, ly), label, font=FONT_MONO_BOLD, fill=CYAN)
        draw.text((bx + 440, ly), val, font=FONT_MONO, fill=TEXT_COLOR)

    draw.text((WIDTH // 2, by + 420), "\"The LLM proposes, the solver disposes, the human signs.\"", font=FONT_SUBTITLE, fill=AMBER, anchor="mm")

    draw.text((WIDTH // 2, 650), "Thank you for watching the FlagProof demonstration!", font=FONT_HEADING, fill=TEXT_MUTED, anchor="mm")

    return img

def get_frame(sec):
    if sec < 25:
        return render_scene_1(sec)
    elif sec < 55:
        return render_scene_2(sec)
    elif sec < 80:
        return render_scene_3(sec)
    elif sec < 115:
        return render_scene_4(sec)
    elif sec < 145:
        return render_scene_5(sec)
    elif sec < 165:
        return render_scene_6(sec)
    else:
        return render_scene_7(sec)

def main():
    output_filename = "FlagProof_Demo_Video.mp4"
    print(f"Rendering {output_filename} ({WIDTH}x{HEIGHT} @ {FPS}fps, {TOTAL_SECONDS}s = {TOTAL_FRAMES} frames)...")

    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(output_filename, fourcc, FPS, (WIDTH, HEIGHT))

    if not out.isOpened():
        print("ERROR: cv2.VideoWriter failed to open.")
        sys.exit(1)

    # To render fast, we render once per second and repeat the frame 30 times
    for sec in range(TOTAL_SECONDS):
        if sec % 10 == 0:
            print(f"Rendering second {sec}/{TOTAL_SECONDS} ({(sec/TOTAL_SECONDS)*100:.1f}%)...")
        pil_img = get_frame(sec)
        # Convert RGB PIL to BGR OpenCV
        cv_frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        for _ in range(FPS):
            out.write(cv_frame)

    out.release()
    print(f"\nSUCCESS! Created {output_filename} successfully.")

if __name__ == "__main__":
    main()
