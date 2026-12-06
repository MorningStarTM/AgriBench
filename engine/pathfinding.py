"""
Owns: A star search on the tile grid.

Finds the shortest route around blocked tiles for the farmer's walk, and
reports clearly when no route exists. Ties are broken in a fixed order so
routes are reproducible.

Two things make a route reproducible. The neighbour order is fixed by the
grid, and the queue breaks ties by insertion order rather than by whatever
the heap happens to hold. Nothing here draws a random number, so the same
start and the same goals always give the same route, on any machine.

Search is over four directions at a cost of one tick's worth of distance per
tile. Several goal tiles may be given at once, which is what the farmer
needs: standing anywhere beside the silo is as good as anywhere else, so the
search stops at whichever is nearest.
"""

import heapq


def manhattan(a, b):
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def find_path(grid, start, goals):
    """
    The shortest route from start to the nearest of goals.

    Returns the list of tiles to step onto, not including the tile the
    farmer is already on, or None when no route exists. Standing on a goal
    already gives an empty list, which is a route of no steps, not a
    failure: callers must test for None, never for falsiness.
    """
    start = tuple(start)
    goal_set = set(tuple(g) for g in goals)
    if not goal_set:
        return None
    if start in goal_set:
        return []
    if not grid.walkable(start[0], start[1]):
        return None

    # The heuristic never overestimates, because a step costs one and moves
    # one tile closer at best, so A star returns a shortest route.
    targets = sorted(goal_set)

    def estimate(tile):
        return min(manhattan(tile, goal) for goal in targets)

    order = 0
    queue = [(estimate(start), 0, order, start)]
    came_from = {start: None}
    best = {start: 0}

    while queue:
        _, cost, _, tile = heapq.heappop(queue)
        if tile in goal_set:
            return _walk_back(came_from, tile)
        if cost > best.get(tile, cost):
            continue
        for step in grid.neighbours(tile[0], tile[1]):
            moved = cost + 1
            if moved < best.get(step, moved + 1):
                best[step] = moved
                came_from[step] = tile
                order += 1
                heapq.heappush(queue, (moved + estimate(step), moved, order, step))

    return None


def _walk_back(came_from, tile):
    route = []
    while came_from[tile] is not None:
        route.append(tile)
        tile = came_from[tile]
    route.reverse()
    return route


def walk_ticks(route, speed):
    """
    How many ticks a route takes at this many tiles per tick.

    A part tick still costs a whole tick, because the engine has no smaller
    step than a tick.
    """
    if not route:
        return 0
    if speed <= 0:
        raise ValueError("walking speed must be positive")
    return -(-len(route) // int(speed))
