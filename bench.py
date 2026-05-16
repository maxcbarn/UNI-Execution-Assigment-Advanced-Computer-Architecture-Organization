import subprocess
import re
import csv
import sys
import argparse
from itertools import product
from multiprocessing import Pool, cpu_count, set_start_method
from pathlib import Path
from datetime import datetime
import random
import time
import os

rootDir = os.path.dirname(os.path.abspath(__file__))  # more robust than os.getcwd()
simulatorDir = os.path.join(rootDir, "simplesim-3.0")


BENCHMARKS = {
    "LI_1": "./li.ss ./li.lsp",
    "VORTEX_2": "./vortex.ss ./tiny.in",
}
SIM = "./sim-outorder"
RESULTS_DIR = Path("results")
RESULTS_DIR.mkdir(exist_ok=True)
 
task1_parameters = {
    "task":            [1],
    "bench":           ["LI_1", "VORTEX_2"],
    "-bpred":          ["bimod"],
    "-issue:inorder":  [False, True],          
    "-fetch:ifqsize":  [2, 4, 8, 16],          
    "-decode:width":   [2, 4, 8, 16],          
    "-issue:width":    [2, 4, 8, 16],          
    "-commit:width":   [2, 4, 8, 16],          
    "-ruu:size":       [16],                   
    "-lsq:size":       [8],
    "-res:ialu":       [4],
    "-res:imult":      [1],
    "-res:fpalu":      [2],
    "-res:fpmult":     [1],
    "-res:memport":    [2],
}

task2_parameters = {
    "task":            [2],
    "bench":           ["LI_1", "VORTEX_2"],
    "-bpred":          ["bimod"],
    "-issue:inorder":  [False],
    "-fetch:ifqsize":  [2, 4, 8, 16, 32],      
    "-decode:width":   [4],                   
    "-issue:width":    [4],
    "-commit:width":   [4],
    "-ruu:size":       [8, 16, 32, 64],        
    "-lsq:size":       [8, 16],
    "-res:ialu":       [4],
    "-res:imult":      [1],
    "-res:fpalu":      [2],
    "-res:fpmult":     [1],
    "-res:memport":    [2],
}

task3_parameters = {
    "task":            [3],
    "bench":           ["LI_1", "VORTEX_2"],
    "-bpred":          ["nottaken", "taken", "bimod", "perfect"],
    "-issue:inorder":  [False],
    "-fetch:ifqsize":  [4, 8, 16, 32],        # ← added
    "-decode:width":   [4],
    "-issue:width":    [4],
    "-commit:width":   [4],
    "-ruu:size":       [8, 16, 32, 64, 128],  # ← added
    "-lsq:size":       [4, 8, 16, 32],        # ← added
    "-res:ialu":       [4],
    "-res:imult":      [1],
    "-res:fpalu":      [2],
    "-res:fpmult":     [1],
    "-res:memport":    [2],
}

task4_parameters = {
    "task":            [4],
    "bench":           ["LI_1" , "VORTEX_2"],
    "-bpred":          ["bimod"],
    "-issue:inorder":  [False],
    "-fetch:ifqsize":  [4, 8, 16],
    "-decode:width":   [2, 4, 8],
    "-issue:width":    [2, 4, 8],  
    "-commit:width":   [2, 4, 8],  
    "-ruu:size":       [16, 32, 64],
    "-lsq:size":       [8, 16, 32],
    "-res:ialu":       [4, 8],         
    "-res:imult":      [1],
    "-res:fpalu":      [2, 4],         
    "-res:fpmult":     [1, 2],
    "-res:memport":    [1, 2, 4], 
}
 
parameters = {
    "bench": ["LI_1", "VORTEX_2"],
    "-bpred": ["nottaken", "taken", "bimod", "perfect" ],
    "-issue:inorder": [False, True],
    "-fetch:ifqsize": [2, 4, 8, 16, 32],
    "-decode:width": [2, 4, 8, 16],
    "-issue:width": [2, 4, 8, 16], 
    "-commit:width": [2, 4, 8, 16],
    "-ruu:size": [8, 16, 32, 64],
    "-lsq:size": [4, 8, 16, 32],
    "-res:ialu": [2, 4, 8],
    "-res:imult": [1],
    "-res:fpalu": [1, 2, 4],
    "-res:fpmult": [1],
    "-res:memport": [1, 2, 4],
}
 
def is_valid(p: dict) -> bool:
    fetch = p["-fetch:ifqsize"]
    decode = p["-decode:width"]
    issue = p["-issue:width"]
    commit = p["-commit:width"]
    ruu = p["-ruu:size"]
    lsq = p["-lsq:size"]
    ialu = p["-res:ialu"]
    fpalu = p["-res:fpalu"]
    mport = p["-res:memport"]
 
    if decode > fetch:  return False
    if issue  > decode: return False
    if commit > issue:  return False
    if ruu < issue * 2: return False
    if lsq > ruu: return False
    if ialu  > issue * 2: return False
    if fpalu > issue * 2: return False
    if mport > issue: return False
 
    return True
 
def deduplicate_configs(configs):
    unique = []
    seen = set()

    for p, bench in configs:
        key = (
            bench,
            tuple(sorted(p.items()))
        )

        if key not in seen:
            seen.add(key)
            unique.append((p, bench))

    return unique
 
def build_cmd(p: dict, bench: str) -> str:
    cmd = [SIM]
    for flag, val in p.items():
        if flag == "-issue:inorder":
            if val:                        
                cmd.append("-issue:inorder")
        if flag == "task":
            continue
        else:
            cmd += [flag, str(val)]
    cmd += BENCHMARKS[bench].split()
    return " ".join(cmd)

def extract(pattern, text, cast=float, default=None):
    m = re.search(pattern, text)
    return cast(m.group(1)) if m else default

def run_one(args) -> dict | None:
    ( ( index , ( p, bench ) ) , size ) = args
    print( f"   Running {index} of {size}")
    cmd = build_cmd(p, bench)
 
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,     
        cwd=simulatorDir,
        shell=True
    )
    out = res.stdout + res.stderr

    if not out.strip():
        return None
    
    sim_cycle = extract(r"sim_cycle\s+(\d+)", out, int)
    ipc = extract(r"sim_IPC\s+([\d.]+)", out)
    cpi = extract(r"sim_CPI\s+([\d.]+)", out)
    exec_bw = extract(r"sim_exec_BW\s+([\d.]+)", out)
    bp_lookups = extract(r"bpred_\w+\.lookups\s+(\d+)", out, int)
    bp_hits = extract(r"bpred_\w+\.addr_hits\s+(\d+)", out, int)
    bp_dirrate = extract(r"bpred_\w+\.bpred_dir_rate\s+([\d.]+)", out)

    bpred_acc = (
        round(bp_hits / bp_lookups, 4)
        if bp_hits and bp_lookups else None
    )

    il1_miss = extract(r"il1\.miss_rate\s+([\d.]+)", out)
    dl1_miss = extract(r"dl1\.miss_rate\s+([\d.]+)", out)
    ul2_miss = extract(r"ul2\.miss_rate\s+([\d.]+)", out)
    ifq_occ = extract(r"ifq_occupancy\s+([\d.]+)", out)
    ruu_occ = extract(r"ruu_occupancy\s+([\d.]+)", out)
    lsq_occ = extract(r"lsq_occupancy\s+([\d.]+)", out)
    ifq_full = extract(r"ifq_full\s+([\d.]+)", out)
    ruu_full = extract(r"ruu_full\s+([\d.]+)", out)
    lsq_full = extract(r"lsq_full\s+([\d.]+)", out)

    if sim_cycle is None:
        return None

    return {
        "bench": bench,
        **p,
        "cycles": sim_cycle,
        "ipc": ipc,
        "cpi": cpi,
        "exec_bw": exec_bw,
        "bpred_acc": bpred_acc,
        "bpred_dir_rate": bp_dirrate,
        "il1_miss_rate": il1_miss,
        "dl1_miss_rate": dl1_miss,
        "ul2_miss_rate": ul2_miss,
        "ifq_occ": ifq_occ,
        "ruu_occ": ruu_occ,
        "lsq_occ": lsq_occ,
        "ifq_full": ifq_full,
        "ruu_full": ruu_full,
        "lsq_full": lsq_full,
    }
    return None
 
def format_time(seconds):
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60

    return f"{hours}h {minutes}m {secs}s"

def main():
    os.chdir( simulatorDir )
    start = time.time()
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry_run", action="store_true", help="Count combos and print first 5 commands")
    parser.add_argument("--run", action="store_true", help="Run the executiion of the comands")
    parser.add_argument("--workers", type=int, default=max(1, cpu_count() - 1), help="Parallel workers (default: ncpus-1)")
    args = parser.parse_args()
 
 
    valid_combos = []
    total_combos = 0
    
    flags = list(task1_parameters.keys())
    values = list(task1_parameters.values())
    
    for combo in product(*values):
        p = dict(zip(flags, combo))
        bench = p.pop("bench")
        if is_valid(p):
            valid_combos.append((p, bench))
        total_combos += 1
    
    flags = list(task2_parameters.keys())
    values = list(task2_parameters.values())
 
    for combo in product(*values):
        p = dict(zip(flags, combo))
        bench = p.pop("bench")
        if is_valid(p):
            valid_combos.append((p, bench))
        total_combos += 1
        
    flags = list(task3_parameters.keys())
    values = list(task3_parameters.values())
 
    for combo in product(*values):
        p = dict(zip(flags, combo))
        bench = p.pop("bench")
        if is_valid(p):
            valid_combos.append((p, bench))
        total_combos += 1
        
    flags = list(task4_parameters.keys())
    values = list(task4_parameters.values())
 
    for combo in product(*values):
        p = dict(zip(flags, combo))
        bench = p.pop("bench")
        if is_valid(p):
            valid_combos.append((p, bench))
        total_combos += 1
 
    valid = len(valid_combos)

    with open("../results/valid_combos.csv", "w", newline="") as f:
        writer = None
        for p, bench in valid_combos:
            row = {"bench": bench, **p}
            if writer is None:
                writer = csv.DictWriter(f, fieldnames=row.keys())
                writer.writeheader()

            writer.writerow(row)


    print(f"\n{'══════════════════════════════════════════════════════════════════════════════'}")
    print(f"  Raw combinations (no filter)      : {total_combos:,}")
    print(f"  Valid after constraint filter     : {valid:,}")
    print(f"  Filtered out (illegal)            : {total_combos - valid:,}")
    print(f"  Workers                           : {args.workers}")
    est_seq = valid
    est_par = est_seq // args.workers
    print(f"  Est. time @ 2 min per sim  (seq)  : ~{est_seq*2:,} min")
    print(f"  Est. time @ 2 min per sim (par)   : ~{est_par*2:,} min")
    print(f"{'══════════════════════════════════════════════════════════════════════════════'}\n")
 
    if args.dry_run:
        for item in valid_combos[:5]:
            p, bench = item
            print(" ", build_cmd(p, bench))
        return
    
    if not args.run:
        return   

    random.shuffle(valid_combos)
    random.shuffle(valid_combos)
    random.shuffle(valid_combos)
    random.shuffle(valid_combos)
    
    indexed_combos = [
        ((idx, combo), valid)
        for idx, combo in enumerate(valid_combos, 1)
    ]
    
    with Pool(processes=args.workers) as pool:
        with open("../results/all_results.csv", "w", newline="") as f:
            writer = None
            for i, row in enumerate(pool.imap_unordered(run_one, indexed_combos), 1):
                if row:
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=row.keys())
                        writer.writeheader()

                    writer.writerow(row)

    end = time.time()

    elapsed = end - start
    
    print(f"\n-------------------------------------------------")
    print(f"Total elapsed time: {format_time(elapsed)}")
    print(f"\n-------------------------------------------------")

if __name__ == "__main__":
    set_start_method("fork")
    main()