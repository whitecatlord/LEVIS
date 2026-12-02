"""Bounded stdlib witness: exact checkability and Monte Carlo resolution differ."""
import json,math,random
answer=[0]*4+[1]*4
opposite=answer[::-1]
rng=random.Random(12)
hits=0
for _ in range(199):
    perm=answer[:]
    rng.shuffle(perm)
    hits += perm==answer or perm==opposite
exact_p=2/math.comb(8,4)
estimated_p=(1+hits)/200
assert math.comb(8,4)==70
assert exact_p>0.01
assert hits==1 and estimated_p==0.01
print(json.dumps({'distinct_pairings':70,'seed':12,'shuffles':199,'hits':hits,'exact_two_direction_tail':exact_p,'estimated_tail':estimated_p,'witness':'sampling_can_cross_threshold_with_fewer_than_100_pairings'},indent=2))
