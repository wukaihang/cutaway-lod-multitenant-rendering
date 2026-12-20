"""Frozen camera IDs and method comparisons shared by collection and reporting."""
SEEDS = range(3301,3311)
CORE = ("B32","B33","FCH_SSE","FCH_CAFE","FLAT")
STEPS = [f"step_{n}_{h}" for n in (1,4,8) for h in (0,5,20)]
GROUPS = ("core","budgets","ablation","D2","D3","full","synthetic")
