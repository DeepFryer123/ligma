# backend/app.py
"""
Flask backend that runs the jellyfish simulation in a background thread
and exposes the current world state as JSON at /world.
"""

from flask import Flask, jsonify
from flask_cors import CORS
import threading
import time
import random
import math
import json
import uuid

# ---------- Config ----------
WORLD_WIDTH = 60          # horizontal cells
WORLD_DEPTH = 40          # vertical cells (depth)
CELL_SIZE = 1.0           # for mapping to units in frontend
INITIAL_JELLY = 20
TICK_SECONDS = 0.08       # simulation step interval
NUTRIENT_REGEN = 0.002
SEED = 12345

# Make RNG deterministic for seed
rand = random.Random(SEED)

# ---------- Simulation classes ----------
class Tile:
    def __init__(self, depth_idx):
        self.depth = depth_idx / max(1, WORLD_DEPTH - 1)  # 0=surface, 1=bottom
        # light decays exponentially with depth
        self.light = math.exp(-4.0 * self.depth)
        self.nutrients = rand.uniform(0.2, 0.8)

class Jellyfish:
    def __init__(self, x, y):
        self.id = str(uuid.uuid4())
        self.x = x  # horizontal (0..WORLD_WIDTH-1)
        self.y = y  # depth index (0..WORLD_DEPTH-1), small y = near surface
        self.energy = rand.uniform(0.6, 1.0)
        self.vy = rand.choice([-1, 1])  # vertical drift
        self.h_speed = rand.uniform(-0.3, 0.3)  # horizontal wander
        self.biolum = rand.uniform(0.0, 1.0)  # base bioluminescence

    def act(self, world):
        # absorb local nutrients (scaled by light and depth)
        tile = world.grid[int(self.x) % WORLD_WIDTH][int(self.y) % WORLD_DEPTH]
        absorbed = min(tile.nutrients, 0.04)
        tile.nutrients -= absorbed
        # convert nutrients more efficiently in darker depths
        efficiency = 0.6 + (1.0 - tile.light) * 0.6
        self.energy += absorbed * efficiency

        # movement: vertical drift + random jitter + currents from world
        # vertical: slight buoyancy toward lower energy -> sink; higher energy -> float upward
        buoyancy = 0.05 * (0.8 - self.energy)
        self.y += self.vy * 0.3 + buoyancy + (rand.random() - 0.5) * 0.2

        # horizontal drift influenced by a smooth "current" vector from world
        current = world.get_current_at(int(self.x), int(self.y))
        self.x += self.h_speed + current + (rand.random() - 0.5) * 0.2

        # Occasionally flip vertical direction
        if rand.random() < 0.03:
            self.vy *= -1

        # Keep in bounds (wrap horizontally, clamp depth)
        self.x = (self.x + WORLD_WIDTH) % WORLD_WIDTH
        self.y = max(0, min(WORLD_DEPTH - 1, self.y))

        # energy consumption per tick
        self.energy -= 0.012
        # small energy cost for movement
        self.energy -= abs(self.h_speed) * 0.001 + abs(self.vy) * 0.001

        # reproduction if energy high
        if self.energy > 1.4 and rand.random() < 0.04:
            self.energy *= 0.55
            spawn_x = int(self.x + rand.randint(-2, 2)) % WORLD_WIDTH
            spawn_y = int(self.y + rand.randint(-1, 1))
            spawn_y = max(0, min(WORLD_DEPTH - 1, spawn_y))
            world.spawn_jelly(spawn_x, spawn_y)

        # die if energy too low
        if self.energy <= 0:
            world.mark_for_removal(self)

class OceanWorld:
    def __init__(self):
        # grid: width x depth
        self.grid = [[Tile(d) for d in range(WORLD_DEPTH)] for _ in range(WORLD_WIDTH)]
        self.entities = []
        self.to_remove = set()
        self.tick = 0
        # simple current field (horizontal) — procedural but deterministic
        self.current_field = [[math.sin((x * 0.1) + (y * 0.2) + (SEED % 100)) * 0.05
                               for y in range(WORLD_DEPTH)]
                               for x in range(WORLD_WIDTH)]

    def get_current_at(self, x, y):
        x = int(x) % WORLD_WIDTH
        y = max(0, min(WORLD_DEPTH - 1, int(y)))
        return self.current_field[x][y]

    def populate(self, n):
        for _ in range(n):
            x = rand.randrange(WORLD_WIDTH)
            y = rand.randrange(WORLD_DEPTH)
            self.entities.append(Jellyfish(x, y))

    def spawn_jelly(self, x, y):
        self.entities.append(Jellyfish(x, y))

    def mark_for_removal(self, entity):
        self.to_remove.add(entity.id)

    def step(self):
        self.to_remove.clear()
        for e in list(self.entities):
            e.act(self)
        # remove dead ones
        if self.to_remove:
            self.entities = [e for e in self.entities if e.id not in self.to_remove]
        # nutrient regen
        for x in range(WORLD_WIDTH):
            for y in range(WORLD_DEPTH):
                tile = self.grid[x][y]
                # more regen near surface (photosynthesis) but still small
                tile.nutrients = min(1.0, tile.nutrients + NUTRIENT_REGEN * (1.0 - tile.depth))
        self.tick += 1

    def serialize(self):
        # return a compact representation for frontend
        return {
            "tick": self.tick,
            "width": WORLD_WIDTH,
            "depth": WORLD_DEPTH,
            "cell_size": CELL_SIZE,
            "entities": [
                {"id": e.id,
                 "x": e.x,                # 0..WORLD_WIDTH
                 "depth_idx": e.y,       # 0..WORLD_DEPTH-1 (0=surface)
                 "energy": e.energy,
                 "biolum": e.biolum}
                 for e in self.entities
            ],
            # optionally include coarse fields (could be heavy)
            # we'll include a few aggregate stats for ease
            "stats": {
                "jelly_count": len(self.entities)
            }
        }

# ---------- Flask app ----------
app = Flask(__name__)
CORS(app)  # allow requests from frontend

world = OceanWorld()
world.populate(INITIAL_JELLY)

def run_simulation():
    while True:
        try:
            world.step()
        except Exception as e:
            print("Simulation error:", e)
        time.sleep(TICK_SECONDS)

# start simulation thread
sim_thread = threading.Thread(target=run_simulation, daemon=True)
sim_thread.start()

@app.route("/world")
def get_world():
    return jsonify(world.serialize())

@app.route("/health")
def health():
    return jsonify({"status": "ok", "tick": world.tick, "jelly_count": len(world.entities)})

if __name__ == "__main__":
    # run flask app
    app.run(host="0.0.0.0", port=5000, debug=False)
