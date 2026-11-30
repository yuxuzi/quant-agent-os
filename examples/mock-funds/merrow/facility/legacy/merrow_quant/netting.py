def firm_gross(pod_weights):
    total = 0.0
    for book in pod_weights.values():
        total += sum(abs(w) for w in book.values())
    return total
