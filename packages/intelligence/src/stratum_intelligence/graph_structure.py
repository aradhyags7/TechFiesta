"""Graph metrics shared by the intelligence modules."""

from graphlib import TopologicalSorter


def directed_layer_count(accounts: tuple[str, ...], edges: set[tuple[str, str]]) -> int:
    """Count the longest chain of strongly connected components."""
    successors: dict[str, set[str]] = {account: set() for account in accounts}
    predecessors: dict[str, set[str]] = {account: set() for account in accounts}
    for source, target in edges:
        successors[source].add(target)
        predecessors[target].add(source)

    # Kosaraju's algorithm groups accounts that can reach each other.
    visited = set()
    finished = []
    for account in accounts:
        if account in visited:
            continue
        visited.add(account)
        stack = [(account, iter(successors[account]))]
        while stack:
            current, neighbors = stack[-1]
            neighbor = next(neighbors, None)
            if neighbor is None:
                finished.append(current)
                stack.pop()
            elif neighbor not in visited:
                visited.add(neighbor)
                stack.append((neighbor, iter(successors[neighbor])))

    component: dict[str, str] = {}
    for account in reversed(finished):
        if account in component:
            continue
        component[account] = account
        pending = [account]
        while pending:
            for neighbor in predecessors[pending.pop()]:
                if neighbor not in component:
                    component[neighbor] = account
                    pending.append(neighbor)

    upstream: dict[str, set[str]] = {group: set() for group in component.values()}
    for source, target in edges:
        if component[source] != component[target]:
            upstream[component[target]].add(component[source])
    depths: dict[str, int] = {}
    for group in TopologicalSorter(upstream).static_order():
        depths[group] = 1 + max((depths[parent] for parent in upstream[group]), default=0)
    return max(depths.values(), default=0)
