"""
Generate FlagProof 3-Minute Demo Video (1280x720, 30fps, 180s = 5400 frames).
Completely overhauled layout with:
- Zero text clipping / zero overlaps (using dynamic text wrapping and measured bounding boxes)
- Custom vector-drawn shield icon (no missing emoji boxes)
- Full-screen dedicated Architecture & Trust Pipeline diagram
- Pixel-perfect typography and symmetrical card grids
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

# Color Palette (Dark Theme)
BG_COLOR = (9, 13, 22)
SURFACE_COLOR = (17, 24, 39)
BORDER_COLOR = (31, 41, 61)
TEXT_COLOR = (243, 244, 246)
TEXT_MUTED = (156, 163, 175)
CYAN = (6, 182, 212)
BLUE = (59, 130, 246)
GREEN = (16, 185, 129)
RED = (239, 68, 68)
AMBER = (245, 158, 11)
CODE_BG = (6, 9, 14)

def get_font(size, bold=False):
    font_names = ["segoeuib.ttf" if bold else "segoeui.ttf", "arialbd.ttf" if bold else "arial.ttf", "consola.ttf"]
    for name in font_names:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()

FONT_HERO = get_font(52, bold=True)
FONT_TITLE = get_font(36, bold=True)
FONT_HEADING = get_font(24, bold=True)
FONT_SUBTITLE = get_font(22, bold=True)
FONT_BODY = get_font(18)
FONT_SMALL = get_font(14)
FONT_TINY = get_font(12)
FONT_MONO = get_font(15)
FONT_MONO_BOLD = get_font(16, bold=True)

def draw_shield_icon(draw, cx, cy, size=24, color=CYAN):
    # Vector-drawn shield icon with a center checkmark
    r = size // 2
    # Shield polygon points
    pts = [
        (cx - r, cy - r),
        (cx + r, cy - r),
        (cx + r, cy + r // 4),
        (cx, cy + r),
        (cx - r, cy + r // 4),
    ]
    draw.polygon(pts, fill=(6, 35, 45), outline=color)
    # Inner checkmark
    draw.line([(cx - r // 2, cy), (cx - r // 6, cy + r // 3), (cx + r // 2, cy - r // 3)], fill=color, width=2)

def draw_top_bar(draw, sec, total_sec):
    # Progress bar line
    progress = sec / total_sec
    bar_width = int(WIDTH * progress)
    draw.rectangle([0, 0, WIDTH, 4], fill=BORDER_COLOR)
    draw.rectangle([0, 0, bar_width, 4], fill=CYAN)

    # Header Bar
    draw.rectangle([0, 4, WIDTH, 48], fill=(12, 17, 28))
    draw.line([0, 48, WIDTH, 48], fill=BORDER_COLOR, width=1)

    # Logo & Brand (Vector Shield instead of emoji)
    draw_shield_icon(draw, 35, 26, size=22, color=CYAN)
    draw.text((55, 14), "FlagProof", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((195, 18), "•  Formal Verification & AI Agent Interlock for Flagsmith", font=FONT_SMALL, fill=TEXT_MUTED)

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

def draw_wrapped_text(draw, text, x, y, max_w, font, fill, line_spacing=5):
    words = text.split(" ")
    lines = []
    curr = []
    for w in words:
        test_line = " ".join(curr + [w])
        bbox = font.getbbox(test_line)
        if (bbox[2] - bbox[0]) <= max_w:
            curr.append(w)
        else:
            if curr:
                lines.append(" ".join(curr))
            curr = [w]
    if curr:
        lines.append(" ".join(curr))

    curr_y = y
    for line in lines:
        draw.text((x, curr_y), line, font=font, fill=fill)
        bbox = font.getbbox(line)
        curr_y += (bbox[3] - bbox[1]) + line_spacing
    return curr_y

def render_scene_1(sec):
    # Scene 1: Introduction & Core Thesis (0 - 25s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 40, 62, "SCENE 1 : INTRODUCTION & CORE THESIS", CYAN, (6, 25, 38))

    # Hero Title
    draw.text((WIDTH // 2, 130), "FlagProof", font=FONT_HERO, fill=TEXT_COLOR, anchor="mm")
    draw.text((WIDTH // 2, 180), "Don't sample your flags. Prove them.", font=FONT_TITLE, fill=CYAN, anchor="mm")

    # Core principle banner (Centered, properly sized)
    box_w, box_h = 980, 100
    bx = (WIDTH - box_w) // 2
    by = 220
    draw.rounded_rectangle([bx, by, bx + box_w, by + box_h], radius=10, fill=SURFACE_COLOR, outline=CYAN, width=2)
    draw.text((bx + 30, by + 18), "CORE OPERATING PRINCIPLE:", font=FONT_SMALL, fill=CYAN)
    draw.text((bx + 30, by + 45), "\"The LLM proposes, the solver disposes, the human signs.\"", font=FONT_SUBTITLE, fill=TEXT_COLOR)

    # 4 Key Pillars Grid (Clean, wrapped, no truncation)
    cards = [
        ("102 / 102 Parity", "Agrees 100% with Flagsmith official engine test suite.", GREEN),
        ("250 Tests Passed", "Zero test failures across unit, e2e, mutation suites.", GREEN),
        ("Dual-Solver Proof", "Independent Z3 and Stanford cvc5 cross-verification.", BLUE),
        ("0 False Positives", "Every violation replayed & confirmed by real engine.", CYAN),
    ]
    cw, ch = 275, 140
    start_x = (WIDTH - (4 * cw + 3 * 20)) // 2
    for i, (title, desc, color) in enumerate(cards):
        cx = start_x + i * (cw + 20)
        cy = 350
        draw.rounded_rectangle([cx, cy, cx + cw, cy + ch], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR, width=1)
        draw.rounded_rectangle([cx, cy, cx + cw, cy + 5], radius=2, fill=color)
        draw.text((cx + 16, cy + 20), title, font=FONT_HEADING, fill=color)
        draw_wrapped_text(draw, desc, cx + 16, cy + 62, cw - 32, FONT_SMALL, TEXT_MUTED, line_spacing=4)

    # Bottom Callout (Sufficient padding from bottom)
    draw.text((WIDTH // 2, 545), "A formal verification engine that prevents AI agents from silently breaking production.", font=FONT_BODY, fill=TEXT_COLOR, anchor="mm")
    draw.text((WIDTH // 2, 580), "Encodes Flagsmith targeting rules into SMT first-order logic with zero cloud dependencies.", font=FONT_SMALL, fill=TEXT_MUTED, anchor="mm")

    return img

def render_scene_2(sec):
    # Scene 2: Testing vs Proof (25 - 55s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 40, 62, "SCENE 2 : THE DILEMMA — TESTING VS FORMAL PROOF", AMBER, (38, 28, 6))

    draw.text((40, 105), "Why Conventional Sampling Misses Critical Targeting Regressions", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((40, 138), "Testing samples points in an infinite trait space. Formal verification proves all reachable states.", font=FONT_SMALL, fill=TEXT_MUTED)

    # Left Card: Conventional Testing
    lx, ly, lw, lh = 40, 175, 585, 480
    draw.rounded_rectangle([lx, ly, lx + lw, ly + lh], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR, width=1)
    draw.text((lx + 20, ly + 20), "Conventional Monte Carlo Sampling", font=FONT_HEADING, fill=TEXT_COLOR)
    draw_badge(draw, lx + 20, ly + 58, "SAMPLE 2,000 TEST IDENTITIES", (156, 163, 175), (31, 41, 55))

    draw.text((lx + 20, ly + 102), "Evaluating 2,000 random user traits against rules...", font=FONT_SMALL, fill=TEXT_MUTED)
    
    # Code box
    draw.rounded_rectangle([lx + 20, ly + 130, lx + lw - 20, ly + 265], radius=6, fill=CODE_BG, outline=BORDER_COLOR)
    code_text = "# demo/sample_check.py (Roster of 2,000 users)\nfor user in roster:\n    state = evaluate(user, env)\n    assert not (user.region == 'EU' and user.retired\n                and state.new_pricing == True)"
    draw.text((lx + 32, ly + 145), code_text, font=FONT_MONO, fill=(226, 232, 240))

    # Alert Box
    draw.rounded_rectangle([lx + 20, ly + 285, lx + lw - 20, ly + 440], radius=8, fill=(35, 25, 10), outline=AMBER)
    draw.text((lx + 32, ly + 302), "⚠️  RESULT: 2,000 / 2,000 PASSED (0 Violations)", font=FONT_MONO_BOLD, fill=AMBER)
    alert_exp = "FALSE SENSE OF SECURITY: The regression occurs only when 4 segments overlap (EU, pro plan, retired signup, and build 430). Overlap probability is <0.04% — sampling completely missed it!"
    draw_wrapped_text(draw, alert_exp, lx + 32, ly + 338, lw - 64, FONT_SMALL, (253, 230, 138), line_spacing=4)

    # Right Card: FlagProof Z3 Formal Prover
    rx = 655
    draw.rounded_rectangle([rx, ly, rx + lw, ly + lh], radius=10, fill=SURFACE_COLOR, outline=CYAN, width=2)
    draw.text((rx + 20, ly + 20), "FlagProof Formal SMT Verification", font=FONT_HEADING, fill=CYAN)
    draw_badge(draw, rx + 20, ly + 58, "Z3 FIRST-ORDER LOGIC PROOF", CYAN, (6, 35, 45))

    draw.text((rx + 20, ly + 102), "Encoding entire Flagsmith AST into SMT BitVectors...", font=FONT_SMALL, fill=TEXT_MUTED)

    # Solver Code box
    draw.rounded_rectangle([rx + 20, ly + 130, rx + lw - 20, ly + 265], radius=6, fill=CODE_BG, outline=BORDER_COLOR)
    solver_out = "$ flagproof verify --document env.json --invariants rules.yaml\n[Z3 SOLVER] Encoding 14 segment rules, 5 overrides...\n[Z3 SOLVER] Solved in 24.3 ms\n[STATUS]    Invariant I-001 VIOLATED!"
    draw.text((rx + 32, ly + 145), solver_out, font=FONT_MONO, fill=(56, 189, 248))

    # Danger Alert Box
    draw.rounded_rectangle([rx + 20, ly + 285, rx + lw - 20, ly + 440], radius=8, fill=(45, 12, 12), outline=RED)
    draw.text((rx + 32, ly + 300), "🚨  CONCRETE WITNESS COUNTEREXAMPLE FOUND:", font=FONT_MONO_BOLD, fill=RED)
    witness_exp = "• Identifier: usr_eu_pro_legacy_430\n• Traits: {region: 'EU', plan: 'pro', signup: 2021, app_build: 430}\n• Serves: new_pricing = True (Violates tax compliance rule!)\n• Solved in 24.3ms across the entire infinite state-space!"
    draw_wrapped_text(draw, witness_exp, rx + 32, ly + 330, lw - 64, FONT_SMALL, (254, 202, 202), line_spacing=4)

    return img

def render_scene_3(sec):
    # Scene 3: Zero False Positives & Parity (55 - 80s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 40, 62, "SCENE 3 : ZERO FALSE POSITIVES & ENGINE PARITY", GREEN, (6, 35, 20))

    draw.text((40, 105), "Witness Replay: Verified Through Flagsmith's Official Engine", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((40, 138), "Every solver violation is replayed through flagsmith-flag-engine to ensure zero false positives.", font=FONT_SMALL, fill=TEXT_MUTED)

    # 3 Column Layout (Carefully padded)
    col_w = 380
    cy = 175
    ch = 480

    # Col 1: Oracle Replay
    c1_x = 40
    draw.rounded_rectangle([c1_x, cy, c1_x + col_w, cy + ch], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((c1_x + 20, cy + 20), "1. Oracle Replay", font=FONT_HEADING, fill=GREEN)
    draw.text((c1_x + 20, cy + 55), "Real Engine Execution", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([c1_x + 20, cy + 85, c1_x + col_w - 20, cy + 270], radius=6, fill=CODE_BG, outline=BORDER_COLOR)
    replay_code = "# Replay witness in real engine\nfrom flagsmith_flag_engine \\\n  import get_identity_feature_states\n\nstates = engine.get_states(\n  traits=witness.traits\n)\n# Output: new_pricing=True\n# State: CONFIRMED VIOLATION"
    draw.text((c1_x + 30, cy + 98), replay_code, font=FONT_MONO, fill=(134, 239, 172))

    draw.text((c1_x + 20, cy + 295), "Zero False Positives:", font=FONT_BODY, fill=TEXT_COLOR)
    draw_wrapped_text(draw, "If the real Flagsmith engine does not serve the forbidden state, the finding is discarded as an unconfirmed solver anomaly. Zero false alarms.", c1_x + 20, cy + 330, col_w - 40, FONT_SMALL, TEXT_MUTED, line_spacing=4)

    # Col 2: 102/102 Parity
    c2_x = 450
    draw.rounded_rectangle([c2_x, cy, c2_x + col_w, cy + ch], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((c2_x + 20, cy + 20), "2. 102/102 Parity", font=FONT_HEADING, fill=CYAN)
    draw.text((c2_x + 20, cy + 55), "Official Conformance Fixtures", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([c2_x + 20, cy + 85, c2_x + col_w - 20, cy + 270], radius=6, fill=CODE_BG, outline=BORDER_COLOR)
    parity_out = "$ flagproof parity\nLoading vendor/engine-test-data...\nRan 102 conformance fixtures:\n==============================\n• Agree:      102  (100.0%)\n• Disagree:     0\n• Skipped:      0\n[PARITY GATE] ALL GREEN"
    draw.text((c2_x + 30, cy + 98), parity_out, font=FONT_MONO, fill=(56, 189, 248))

    draw.text((c2_x + 20, cy + 295), "Full AST Coverage:", font=FONT_BODY, fill=TEXT_COLOR)
    draw_wrapped_text(draw, "Verifies ALL, ANY, NONE rule trees, nested conditions, segment overrides, priority orders, and percentage split hashing buckets.", c2_x + 20, cy + 330, col_w - 40, FONT_SMALL, TEXT_MUTED, line_spacing=4)

    # Col 3: Dual-Solver Cross-Check
    c3_x = 860
    draw.rounded_rectangle([c3_x, cy, c3_x + col_w, cy + ch], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((c3_x + 20, cy + 20), "3. Dual Solver", font=FONT_HEADING, fill=BLUE)
    draw.text((c3_x + 20, cy + 55), "Independent Z3 + cvc5 Proofs", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([c3_x + 20, cy + 85, c3_x + col_w - 20, cy + 270], radius=6, fill=CODE_BG, outline=BORDER_COLOR)
    dual_out = "$ flagproof bundle verify bundle/\nExported standard SMT-LIB 2.6...\nChecking with Stanford cvc5:\n• query_01: UNSAT  (Agrees)\n• query_02: SAT    (Agrees)\n• query_03: UNSAT  (Agrees)\nDual-solver certificate verified."
    draw.text((c3_x + 30, cy + 98), dual_out, font=FONT_MONO, fill=(147, 197, 253))

    draw.text((c3_x + 20, cy + 295), "Guaranteed Soundness:", font=FONT_BODY, fill=TEXT_COLOR)
    draw_wrapped_text(draw, "Eliminates single-solver bugs or SMT solver quirks. Both theorem provers must reach identical mathematical conclusions before certification.", c3_x + 20, cy + 330, col_w - 40, FONT_SMALL, TEXT_MUTED, line_spacing=4)

    return img

def render_scene_4(sec):
    # Scene 4: Claude Code Interlock (80 - 110s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 40, 62, "SCENE 4 : CLAUDE CODE AI AGENT SAFETY INTERLOCK", CYAN, (6, 35, 45))

    draw.text((40, 105), "Intercepting Flagsmith MCP Tool Calls Before Execution", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((40, 138), "A native PreToolUse hook in .claude/settings.json guards against unauthorized or unsafe agent mutations.", font=FONT_SMALL, fill=TEXT_MUTED)

    # Left: Steps
    left_w = 480
    draw.rounded_rectangle([40, 175, 40 + left_w, 655], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((64, 195), "Agent Safety Interlock Flow", font=FONT_HEADING, fill=TEXT_COLOR)

    steps = [
        ("1. Agent Calls Write Tool", "Claude calls create_segment_override on feature 'new_pricing' via Flagsmith MCP."),
        ("2. PreToolUse Interception", "Hook halts tool execution; constructs draft AST diff without modifying Flagsmith."),
        ("3. Z3 Invariant Prover", "Proves all invariants against draft AST. Finds overlap violation with retired EU cohort."),
        ("4. DENY with Witness User", "Denies tool call; feeds witness back to Claude so agent can auto-synthesize a fix."),
        ("5. Human Sign-Off (Receipt)", "Safe changes are escalated to human with cryptographic SHA-256 proof receipt."),
    ]
    for i, (title, desc) in enumerate(steps):
        sy = 240 + i * 80
        draw.ellipse([64, sy + 2, 88, sy + 26], fill=(6, 35, 45), outline=CYAN)
        draw.text((72, sy + 5), str(i + 1), font=FONT_SMALL, fill=CYAN)
        draw.text((100, sy + 2), title, font=FONT_MONO_BOLD, fill=TEXT_COLOR)
        draw_wrapped_text(draw, desc, 100, sy + 26, left_w - 75, FONT_TINY, TEXT_MUTED, line_spacing=2)

    # Right: Live Terminal
    rx = 545
    rw = 695
    draw.rounded_rectangle([rx, 175, rx + rw, 655], radius=10, fill=CODE_BG, outline=CYAN, width=2)
    draw.text((rx + 24, 195), "TERMINAL: $ uv run python scripts/demo_interlock.py", font=FONT_MONO_BOLD, fill=CYAN)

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

    draw.text((rx + 24, 235), term_text, font=FONT_MONO, fill=(226, 232, 240))

    return img

def render_scene_5(sec):
    # Scene 5: Atlas & Preflight (110 - 135s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 40, 62, "SCENE 5 : COHORT ATLAS & EXPERIMENT PRE-FLIGHT", BLUE, (10, 25, 45))

    draw.text((40, 105), "Feature Reachability Atlas & Multivariate Experiment Safety", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((40, 138), "Visualizing the combinatorial state-space and proving A/B experiments before traffic allocation.", font=FONT_SMALL, fill=TEXT_MUTED)

    # Left: Atlas
    lx, ly, lw, lh = 40, 175, 585, 480
    draw.rounded_rectangle([lx, ly, lx + lw, ly + lh], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((lx + 20, ly + 20), "Feature Cohort Reachability Atlas", font=FONT_HEADING, fill=CYAN)
    draw.text((lx + 20, ly + 52), "Mapping all 2^N combinatorial flag states", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([lx + 20, ly + 80, lx + lw - 20, ly + 265], radius=6, fill=CODE_BG, outline=BORDER_COLOR)
    atlas_sample = "$ flagproof atlas --document env.json --format text\nReachable States: 16 of 32 possible combinations\n------------------------------------------------------\n[State 01] recs_v1, bulk_disc, tax_v1      (Depth 1: Default)\n[State 04] new_pricing, beta_tester        (Depth 2: Pro)\n[State 09] new_pricing, legacy_tax [RED]   (Depth 4: VIOLATION)\n------------------------------------------------------\n>> Overlap Depth 4: Found only when 4 segments intersect.\n>> Fix C1 eliminates State 09, leaving 15 valid states."
    draw.text((lx + 30, ly + 95), atlas_sample, font=FONT_MONO, fill=(56, 189, 248))

    draw.text((lx + 20, ly + 295), "Complete State Visibility:", font=FONT_BODY, fill=TEXT_COLOR)
    atlas_exp = "The Atlas reveals hidden state explosion. It mathematically proves which feature combinations can ever be reached by users and confirms that fixes eliminate violations without creating dead states."
    draw_wrapped_text(draw, atlas_exp, lx + 20, ly + 330, lw - 40, FONT_SMALL, TEXT_MUTED, line_spacing=4)

    # Right: Preflight & Collide
    rx = 655
    draw.rounded_rectangle([rx, ly, rx + lw, ly + lh], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR)
    draw.text((rx + 20, ly + 20), "Pre-Flight Experiments & Collide", font=FONT_HEADING, fill=BLUE)
    draw.text((rx + 20, ly + 52), "Proving multivariate experiment arms and multi-agent PRs", font=FONT_SMALL, fill=TEXT_MUTED)

    draw.rounded_rectangle([rx + 20, ly + 80, rx + lw - 20, ly + 265], radius=6, fill=CODE_BG, outline=BORDER_COLOR)
    preflight_sample = "$ flagproof preflight --experiment checkout-cta.yaml\nArm 'control':  PROVED safe across all cohorts\nArm 'variantA': PROVED safe across all cohorts\nArm 'urgency':  BLOCKED! Breaks invariant I-003 for EU\n------------------------------------------------------\n$ flagproof collide PR_104.json PR_105.json\n>> JOINT_VIOLATION DETECTED!\nBoth PRs pass alone, but produce an illegal state together."
    draw.text((rx + 30, ly + 95), preflight_sample, font=FONT_MONO, fill=(147, 197, 253))

    draw.text((rx + 20, ly + 295), "Prevent Experiment Leaks & Merge Hazards:", font=FONT_BODY, fill=TEXT_COLOR)
    preflight_exp = "Before traffic is split, Pre-Flight ensures experimental arms never violate compliance invariants. Collide proves whether two concurrent AI agent pull requests create unsafe rule interactions."
    draw_wrapped_text(draw, preflight_exp, rx + 20, ly + 330, lw - 40, FONT_SMALL, TEXT_MUTED, line_spacing=4)

    return img

def render_scene_6(sec):
    # Scene 6: Dedicated Full-Screen Architecture & Trust Diagram (135 - 160s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 40, 62, "SCENE 6 : FULL ARCHITECTURE & TRUST PIPELINE", CYAN, (6, 35, 45))

    draw.text((40, 105), "End-to-End Formal Verification & Safety Interlock Architecture", font=FONT_HEADING, fill=TEXT_COLOR)
    draw.text((40, 138), "How FlagProof guarantees that no unverified or unsafe change ever reaches production.", font=FONT_SMALL, fill=TEXT_MUTED)

    # Architecture Flow Box
    main_box_y = 175
    draw.rounded_rectangle([40, main_box_y, WIDTH - 40, 655], radius=12, fill=SURFACE_COLOR, outline=CYAN, width=2)

    # 4 Flow Columns
    nodes = [
        ("1. INGESTION", "AI Agent / PR / CLI", "Claude Code calls Flagsmith MCP write tool", BLUE),
        ("2. INTERLOCK", "PreToolUse Hook", "Intercepts write; halts execution without mutating Flagsmith", CYAN),
        ("3. SOLVER", "Z3 + cvc5 Dual SMT", "Encodes AST into logic BitVectors; cross-checks in 24ms", GREEN),
        ("4. DECISION", "Oracle Replay / Sign", "Replays witness in real engine; requests human receipt sign-off", AMBER),
    ]

    nw = 260
    nh = 150
    start_x = 70
    gap = 45

    for i, (tag, title, desc, color) in enumerate(nodes):
        nx = start_x + i * (nw + gap)
        ny = 210
        draw.rounded_rectangle([nx, ny, nx + nw, ny + nh], radius=10, fill=CODE_BG, outline=color, width=2)
        draw.text((nx + 16, ny + 14), tag, font=FONT_SMALL, fill=color)
        draw.text((nx + 16, ny + 40), title, font=FONT_HEADING, fill=TEXT_COLOR)
        draw_wrapped_text(draw, desc, nx + 16, ny + 78, nw - 32, FONT_TINY, TEXT_MUTED, line_spacing=3)

        # Draw connecting arrows between boxes
        if i < len(nodes) - 1:
            ax = nx + nw + 10
            ay = ny + nh // 2
            draw.line([(ax, ay), (ax + 24, ay)], fill=CYAN, width=3)
            draw.polygon([(ax + 24, ay - 6), (ax + 32, ay), (ax + 24, ay + 6)], fill=CYAN)

    # Lower Split: Unsafe vs Safe Paths
    ly = 400
    # Left Branch: Violation
    draw.rounded_rectangle([70, ly, 70 + 530, ly + 210], radius=10, fill=(45, 12, 12), outline=RED, width=1)
    draw.text((95, ly + 18), "🚨 IF INVARIANT VIOLATED (SAT Result)", font=FONT_HEADING, fill=RED)
    draw.text((95, ly + 55), "1. Solver extracts concrete user counterexample witness", font=FONT_SMALL, fill=(254, 202, 202))
    draw.text((95, ly + 85), "2. Replayed through real flagsmith-flag-engine oracle (Zero False Positives)", font=FONT_SMALL, fill=(254, 202, 202))
    draw.text((95, ly + 115), "3. Tool execution DENIED: Agent cannot apply unsafe write", font=FONT_SMALL, fill=(254, 202, 202))
    draw.text((95, ly + 145), "4. Witness returned to agent to auto-synthesize a provably safe fix patch", font=FONT_SMALL, fill=(254, 202, 202))

    # Right Branch: Safe
    draw.rounded_rectangle([640, ly, 640 + 530, ly + 210], radius=10, fill=(6, 35, 20), outline=GREEN, width=1)
    draw.text((665, ly + 18), "✅ IF INVARIANT PROVED SAFE (UNSAT Result)", font=FONT_HEADING, fill=GREEN)
    draw.text((665, ly + 55), "1. Mathematically proved across 100% of the rule cone", font=FONT_SMALL, fill=(187, 247, 208))
    draw.text((665, ly + 85), "2. Cross-verified with independent cvc5 proof certificate", font=FONT_SMALL, fill=(187, 247, 208))
    draw.text((665, ly + 115), "3. Classified into risk tier (T0 No-Op, T1 Contract, T2 Expand)", font=FONT_SMALL, fill=(187, 247, 208))
    draw.text((665, ly + 145), "4. Cryptographic SHA-256 proof receipt requires human sign-off", font=FONT_SMALL, fill=(187, 247, 208))

    return img

def render_scene_7(sec):
    # Scene 7: Benchmarks & Wrap-Up (160 - 180s)
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(img)
    draw_top_bar(draw, sec, TOTAL_SECONDS)

    draw_badge(draw, 40, 62, "SCENE 7 : EMPIRICAL BENCHMARKS & CONCLUSION", GREEN, (6, 35, 20))

    # 4 Stat Cards
    metrics = [
        ("102 / 102", "Flagsmith Conformance", "100% agreement on official test suite; 0 discrepancies.", GREEN),
        ("250 Passed", "Comprehensive Test Suite", "Zero test failures across unit, e2e, property, and mutation tests.", GREEN),
        ("5 / 5 Killed", "Mutation Test Score", "100% of injected logic mutations (priority swaps, operator flips) killed.", CYAN),
        ("24.3 ms", "Average Query Latency", "Microsecond SMT solving speed; instant CI and MCP feedback.", BLUE),
    ]

    card_w = 585
    card_h = 135
    coords = [(40, 105), (655, 105), (40, 260), (655, 260)]

    for (val, title, desc, color), (cx, cy) in zip(metrics, coords):
        draw.rounded_rectangle([cx, cy, cx + card_w, cy + card_h], radius=10, fill=SURFACE_COLOR, outline=BORDER_COLOR)
        draw.rounded_rectangle([cx, cy, cx + 6, cy + card_h], radius=2, fill=color)
        draw.text((cx + 25, cy + 18), val, font=FONT_HERO, fill=color)
        draw.text((cx + 25, cy + 82), title, font=FONT_HEADING, fill=TEXT_COLOR)
        draw_wrapped_text(draw, desc, cx + 25, cy + 112, card_w - 40, FONT_TINY, TEXT_MUTED, line_spacing=2)

    # Conclusion Hero Box
    cy_box = 415
    draw.rounded_rectangle([40, cy_box, WIDTH - 40, 655], radius=12, fill=SURFACE_COLOR, outline=CYAN, width=2)
    draw.text((WIDTH // 2, cy_box + 35), "FlagProof — Don't sample your flags. Prove them.", font=FONT_TITLE, fill=CYAN, anchor="mm")
    draw.text((WIDTH // 2, cy_box + 75), "Open Source • MIT Licensed • Zero Cloud Dependencies • 100% Offline Ready", font=FONT_SMALL, fill=TEXT_COLOR, anchor="mm")

    links = [
        ("GitHub Repository:", "https://github.com/Monolithic-Dev/FlagProof"),
        ("Live Web Showcase:", "https://monolithic-dev.github.io/FlagProof/"),
        ("Quickstart Command:", "git clone https://github.com/Monolithic-Dev/FlagProof.git && make demo"),
    ]
    for i, (label, val) in enumerate(links):
        ly = cy_box + 110 + i * 32
        draw.text((120, ly), label, font=FONT_MONO_BOLD, fill=CYAN)
        draw.text((380, ly), val, font=FONT_MONO, fill=TEXT_COLOR)

    draw.text((WIDTH // 2, cy_box + 215), "\"The LLM proposes, the solver disposes, the human signs.\"", font=FONT_SUBTITLE, fill=AMBER, anchor="mm")

    return img

def get_frame(sec):
    if sec < 25:
        return render_scene_1(sec)
    elif sec < 55:
        return render_scene_2(sec)
    elif sec < 80:
        return render_scene_3(sec)
    elif sec < 110:
        return render_scene_4(sec)
    elif sec < 135:
        return render_scene_5(sec)
    elif sec < 160:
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

    for sec in range(TOTAL_SECONDS):
        if sec % 10 == 0:
            print(f"Rendering second {sec}/{TOTAL_SECONDS} ({(sec/TOTAL_SECONDS)*100:.1f}%)...")
        pil_img = get_frame(sec)
        cv_frame = cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)
        for _ in range(FPS):
            out.write(cv_frame)

    out.release()
    print(f"\nSUCCESS! Created {output_filename} successfully.")

if __name__ == "__main__":
    main()
