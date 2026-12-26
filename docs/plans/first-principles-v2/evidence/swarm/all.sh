cd /private/tmp/swarm; rm -f results.jsonl
for r in 1 2; do python3 bench.py k8 $r; for a in solo k1 k2 k4; do python3 bench.py $a $r & done; wait; done
