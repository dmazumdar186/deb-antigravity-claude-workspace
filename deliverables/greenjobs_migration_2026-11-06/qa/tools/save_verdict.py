"""description: Save a redteam-lens agent's final text exactly as the gate reads it.
inputs: argv agent_id lens outdir prefix
outputs: <outdir>/<prefix>_<lens>.txt"""
import sys, glob
from pathlib import Path
sys.path.insert(0, "execution/infrastructure")
import redteam_gate as rg
aid, lens, outdir, prefix = sys.argv[1:5]
hits = glob.glob(str(rg.transcript_root() / "**" / f"agent-{aid}.jsonl"), recursive=True)
if not hits: sys.exit(f"no transcript for {aid}")
text = rg.transcript_final_text(Path(hits[0]), aid, False)
if not text.lstrip().startswith(f"LENS: {lens}"): sys.exit(f"final text is not LENS: {lens}")
p = Path(outdir); p.mkdir(parents=True, exist_ok=True)
f = p / f"{prefix}_{lens}.txt"; f.write_text(text, encoding="utf-8")
print(f, text.splitlines()[2])
