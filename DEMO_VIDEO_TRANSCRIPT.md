# Demo Video Transcript & Second-by-Second Voiceover Guide

> **Total Duration:** 3 Minutes (0:00 – 3:00 / 180 Seconds)  
> **Target Video:** `FlagProof_Demo_Video.mp4`  
> **Voice Style:** Clear, professional, natural Indian English with confident technical cadence.

---

## 🎬 Second-by-Second Spoken Script

### **Part 1: The Hook & Introduction (0:00 – 0:25)**

| Time | On Screen Visual | Spoken Voiceover (Read Aloud) |
|---|---|---|
| **0:00 – 0:08** | Title Slide: FlagProof Shield Logo, *"Don't sample your flags. Prove them."* | *"Hello everyone! Welcome to FlagProof — the world's first formal verification engine and autonomous AI agent safety interlock for Flagsmith feature flags."* |
| **0:08 – 0:16** | Core Thesis Banner: *"The LLM proposes, the solver disposes, the human signs."* | *"As AI coding agents like Claude Code take over feature flag management, how do we guarantee that an AI agent never silently breaks production?"* |
| **0:16 – 0:25** | Key Badges: 102/102 Parity, 250 Tests Passed, Z3 + cvc5 Dual Solvers | *"FlagProof solves this mathematically. We don't guess, and we don't sample. We prove targeting rules with mathematical certainty."* |

---

### **Part 2: The Dilemma — Sampling vs. Formal Proof (0:25 – 0:55)**

| Time | On Screen Visual | Spoken Voiceover (Read Aloud) |
|---|---|---|
| **0:25 – 0:34** | Conventional Testing Card: Monte Carlo simulation running 2,000 users. Result: `2000/2000 PASSED (0 violations detected)`. | *"Here is the critical flaw with traditional testing. Teams run tests or sample 2,000 synthetic users. All 2,000 pass! This creates a dangerous, false sense of security."* |
| **0:34 – 0:43** | Multi-Segment Overlap Diagram: `beta_pro`, `eu_legacy_retired`, `eu_users`, `mobile_modern` intersecting. | *"Because the bug only happens when four distinct segments overlap: EU region, pro plan, retired signup date, and build 430. The chance of a random sample hitting this is less than 0.04%."* |
| **0:43 – 0:55** | FlagProof Z3 Solver Output: `I-001 VIOLATED` in 24.3ms. Concrete Witness: `usr_eu_pro_legacy_430`. | *"FlagProof doesn't sample points. It translates the entire Flagsmith AST into Z3 SMT logic. In just 24 milliseconds, it explores the infinite trait space and proves Invariant I-001 is violated with a concrete witness user!"* |

---

### **Part 3: Zero False Positives — Oracle Replay & Parity (0:55 – 1:20)**

| Time | On Screen Visual | Spoken Voiceover (Read Aloud) |
|---|---|---|
| **0:55 – 1:04** | Oracle Replay: Witness sent to `flagsmith-flag-engine` (11.1.2). State: `new_pricing=True` -> `CONFIRMED`. | *"Crucially, FlagProof has zero false positives. Every single counterexample witness is automatically replayed through the real `flagsmith-flag-engine` oracle to confirm the violation."* |
| **1:04 – 1:12** | Conformance Badge: `102 / 102` Official Flagsmith Engine Conformance Test Cases Agreed. | *"We verified FlagProof against Flagsmith's official `engine-test-data` suite: 102 out of 102 test cases agree with 100% parity."* |
| **1:12 – 1:20** | Dual Solver Card: Microsoft Z3 + Stanford cvc5 cross-check agreement. | *"To eliminate any solver bias, every proof bundle is exported to standard SMT-LIB 2.6 and independently verified by a second solver: Stanford cvc5."* |

---

### **Part 4: Claude Code AI Agent Safety Interlock (1:20 – 1:55)**

| Time | On Screen Visual | Spoken Voiceover (Read Aloud) |
|---|---|---|
| **1:20 – 1:30** | Claude Code Interlock Architecture: `PreToolUse` Hook intercepting Flagsmith MCP write tools. | *"Now, let's look at the AI Agent Interlock. When an AI agent like Claude Code calls Flagsmith's MCP write tools, our `PreToolUse` hook intercepts the action before it touches Flagsmith."* |
| **1:30 – 1:40** | Terminal Execution: `uv run python scripts/demo_interlock.py` -> Step 1: Unsafe Write `DENIED`. | *"Watch this live: when the agent proposes an unsafe segment override, FlagProof proves the invariant violation, strictly denies execution, and returns the witness user so the agent can self-correct."* |
| **1:40 – 1:48** | Step 2: Safe Write -> Classified as Tier T2 (Expanding) with SHA-256 Proof Receipt. | *"When a proposed change is provably safe, FlagProof never gives blind approval. It classifies the risk tier, attaches a cryptographic SHA-256 proof receipt, and asks for human sign-off."* |
| **1:48 – 1:55** | Core Rule Card: *"The LLM proposes, the solver disposes, the human signs."* | *"Autonomous agents propose, the formal solver verifies, and a human engineer signs. Zero unverified changes can ever enter production."* |

---

### **Part 5: Reachability Atlas & Experiment Pre-Flight (1:55 – 2:25)**

| Time | On Screen Visual | Spoken Voiceover (Read Aloud) |
|---|---|---|
| **1:55 – 2:05** | Feature Cohort Atlas: 16 reachable states mapped across combinatorial user segments. | *"FlagProof also generates an interactive Feature Cohort Atlas. On our demo environment, it maps all 16 reachable flag states so engineers can visualize exactly which cohorts can reach which features."* |
| **2:05 – 2:15** | Experiment Pre-Flight Card: Multivariate A/B testing verification before rollout. | *"Before an A/B experiment starts, `flagproof preflight` proves that multivariate arms obey all invariants across every segment, preventing silent experiment leaks."* |
| **2:15 – 2:25** | Symbolic Ramp & Collide: Single-query 0–100% percentage split proof and multi-agent merge conflict check. | *"With `flagproof ramp`, percentage splits from 0 to 100% are proved safe in a single symbolic query, while `flagproof collide` prevents conflicting multi-agent pull requests."* |

---

### **Part 6: Conformance & Empirical Metrics (2:25 – 2:45)**

| Time | On Screen Visual | Spoken Voiceover (Read Aloud) |
|---|---|---|
| **2:25 – 2:32** | Test Suite Card: 250 Passed (0 Failures across unit, e2e, and property tests). | *"FlagProof is backed by an extensive test suite: 250 tests passed with zero failures across unit, integration, and property testing."* |
| **2:32 – 2:39** | Corpus Run: 102 Official Flagsmith environments executed with 0 crashes. | *"We ran `make corpus` across Flagsmith's entire test repository: 102 environments loaded and verified with zero crashes."* |
| **2:39 – 2:45** | Mutation Score: 5/5 targeted logic mutants killed (100% mutation kill rate). | *"100% of injected encoder logic mutations were caught and killed by our verification pipeline."* |

---

### **Part 7: Summary & Conclusion (2:45 – 3:00)**

| Time | On Screen Visual | Spoken Voiceover (Read Aloud) |
|---|---|---|
| **2:45 – 2:53** | Live Web Portal & GitHub Showcase: `https://monolithic-dev.github.io/FlagProof/` | *"FlagProof runs completely offline with zero external databases or cloud dependencies. You can explore our live interactive simulator and HTML reports directly in your browser."* |
| **2:53 – 3:00** | Final Hero Card: *"FlagProof — Don't sample your flags. Prove them. Thank you!"* | *"Thank you for watching! Remember: Don't sample your flags. Prove them with FlagProof."* |

---

## 💡 Quick Tips for Adding Your Voiceover
1. Play `FlagProof_Demo_Video.mp4` on full screen.
2. Open your microphone recorder (Windows Voice Recorder or Loom or CapCut).
3. Read each line from the table above during its corresponding timestamp.
4. Merge or save your video — you now have an authentic, 100% human-voiced winning demo video!
