# Concise 3-Minute Demo Video Voiceover Script

> **Total Words:** ~320 words (relaxed pace of ~105 words/minute — easy and calm to speak).  
> **Total Time:** Exactly 3 Minutes (0:00 – 3:00 / 180 Seconds).  
> **Video File:** `FlagProof_Demo_Video.mp4`

---

## 🎙️ Spoken Voiceover (Read Calmly Along With the Video)

### **Scene 1: Introduction (0:00 – 0:25)**
* **0:00 – 0:12**:  
  *"Hi everyone! This is **FlagProof** — a formal verification engine and AI agent safety interlock for Flagsmith feature flags."*
* **0:12 – 0:25**:  
  *"Our core rule is simple: **The LLM proposes, the solver disposes, and the human signs.**"*

---

### **Scene 2: Sampling vs. Formal Proof (0:25 – 0:55)**
* **0:25 – 0:38**:  
  *"Conventional testing samples 2,000 synthetic users. All 2,000 pass, giving teams a dangerous, false sense of security."*
* **0:38 – 0:55**:  
  *"FlagProof doesn't sample. It uses Microsoft Z3 to mathematically prove targeting rules in just 24 milliseconds, finding a real witness user who violates compliance."*

---

### **Scene 3: Zero False Positives & Parity (0:55 – 1:10)**
* **0:55 – 1:03**:  
  *"Every violation is automatically replayed through the real Flagsmith engine to guarantee **zero false positives**."*
* **1:03 – 1:10**:  
  *"We achieved 100% parity across all 102 official Flagsmith conformance test cases."*

---

### **Scene 4: Claude Code AI Agent Interlock (1:10 – 1:35)**
* **1:10 – 1:22**:  
  *"When an AI agent like Claude Code tries to edit feature flags via MCP, our Pre-Tool-Use hook intercepts the call before it touches Flagsmith."*
* **1:22 – 1:35**:  
  *"Unsafe changes are strictly denied with a concrete counterexample. Safe changes generate a cryptographic proof receipt for human sign-off."*

---

### **Scene 5: Feature Atlas & Pre-Flight (1:35 – 2:00)**
* **1:35 – 1:48**:  
  *"Our Feature Cohort Atlas maps all reachable states, visually pinpointing complex multi-segment overlaps."*
* **1:48 – 2:00**:  
  *"Pre-flight verification proves that A/B experiment arms obey safety rules before any user traffic is allocated."*

---

### **Scene 6: Full Architecture Pipeline (2:00 – 2:30)**
* **2:00 – 2:15**:  
  *"Here is the architecture: the AI agent proposes a change, our interlock intercepts it, and dual solvers — Z3 and Stanford cvc5 — verify the logic."*
* **2:15 – 2:30**:  
  *"The real engine confirms the result, and a human engineer signs off. Zero unverified code can ever reach production."*

---

### **Scene 7: Benchmarks & Wrap-Up (2:30 – 3:00)**
* **2:30 – 2:45**:  
  *"FlagProof has 250 passing tests, 100% mutation test score, and runs completely offline with zero cloud dependencies."*
* **2:45 – 3:00**:  
  *"Don't sample your flags. Prove them with FlagProof. Thank you!"*
