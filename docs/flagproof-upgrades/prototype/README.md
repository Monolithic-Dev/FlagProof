# Prototype (reference only)

Pure demo-config prototypes used to produce the numbers in the upgrade pack. Not the production encoder: all traits assumed set, one bucket variable, hand-written 14-rule model.

```
pip install --break-system-packages z3-solver cvc5
python3 01_sanity_vs_spec.py                       # reproduces your frozen demo expectations
python3 02_atlas_overlap_depth.py                  # 32 combos, 16 reachable, overlap depth, atlas delta after fix
python3 03_exposure_collision_ramp_grid.py         # tiers, collision, order dependence, ramp (grid)
python3 04_z3_collide_ramp_whynot_simplify_bisect_cvc5.py   # Z3 versions + cvc5 recheck
python3 05_bench_corpus_and_segment_relations.py   # 16-proposal bench, segment relations, why-not
python3 06_experiment_preflight.py                 # pre-flight cases A/B/C
```

`fp_model.py` is the data-driven config and concrete evaluator; `fp_z3.py` is the symbolic evaluator. Run scripts from this directory (do not use `python -I`).
