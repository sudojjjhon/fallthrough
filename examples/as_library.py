import json

from fallthrough import Router, load

router = Router(load(), daily_budget=1.00)
reply = router.complete({"model": "smart", "messages": [{"role": "user", "content": "Name three sorting algorithms."}]})

print(reply.model, reply.status)
print(json.loads(reply.read())["choices"][0]["message"]["content"])
print(f"spent today: ${router.ledger.spent_today():.5f}")
