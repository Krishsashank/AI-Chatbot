import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


DSA_PROBLEMS = [
    {
        "id": "dsa-1",
        "title": "Two Sum with Index Preservation",
        "difficulty": "Easy",
        "topic": "Hashing / Arrays",
        "prompt": "Given an integer array nums and an integer target, return indices of the two numbers such that they add up to target.",
        "hint_1": "Brute force checks all pairs in O(n^2). What lookup structure turns 'does target - x exist?' into O(1)?",
        "hint_2": "Store value -> index in a hash map while iterating once so you never pair an element with itself.",
    },
    {
        "id": "dsa-2",
        "title": "Longest Substring Without Repeating Characters",
        "difficulty": "Medium",
        "topic": "Sliding Window",
        "prompt": "Find the length of the longest substring without repeating characters.",
        "hint_1": "Maintain a window [left, right] where every character inside is unique.",
        "hint_2": "When s[right] was seen at index prev >= left, jump left directly to prev + 1.",
    },
    {
        "id": "dsa-3",
        "title": "Course Schedule Cycle Detection",
        "difficulty": "Medium",
        "topic": "Graphs / Topological Sort",
        "prompt": "Given numCourses and prerequisite pairs [a, b], determine if it is possible to finish all courses.",
        "hint_1": "Model prerequisites as a directed graph. Finishing all courses is equivalent to having no cycle.",
        "hint_2": "Use Kahn's BFS with in-degrees, or 3-color DFS (unvisited, visiting, visited).",
    },
    {
        "id": "dsa-4",
        "title": "LRU Cache Design",
        "difficulty": "Medium",
        "topic": "Design / LinkedList + HashMap",
        "prompt": "Design a data structure supporting O(1) get and put with least-recently-used eviction at capacity.",
        "hint_1": "A hash map gives O(1) key lookup, but how do you move an accessed key to most-recent in O(1)?",
        "hint_2": "Combine a hash map (key -> node) with a doubly linked list with sentinel head and tail nodes.",
    },
    {
        "id": "dsa-5",
        "title": "Binary Tree Level Order Traversal",
        "difficulty": "Medium",
        "topic": "Trees / BFS",
        "prompt": "Given the root of a binary tree, return the level order traversal of its nodes' values (left to right, level by level).",
        "hint_1": "Standard DFS goes deep first; which structure processes nodes in breadth-first order?",
        "hint_2": "Use a FIFO queue and snapshot len(queue) at the start of each level loop.",
    },
    {
        "id": "dsa-6",
        "title": "Coin Change Minimum Coins",
        "difficulty": "Medium",
        "topic": "Dynamic Programming",
        "prompt": "Given coin denominations and a target amount, compute the fewest coins needed to make up that amount, or -1 if impossible.",
        "hint_1": "Greedy fails for coin sets like [1, 3, 4] with amount 6. Think about optimal substructure for dp[a].",
        "hint_2": "Initialize dp[0..amount] = inf with dp[0] = 0, and update dp[a] = min(dp[a], 1 + dp[a - c]) for each coin c.",
    },
    {
        "id": "dsa-7",
        "title": "Search in Rotated Sorted Array",
        "difficulty": "Medium",
        "topic": "Binary Search",
        "prompt": "Find target in O(log n) time inside a strictly increasing array rotated at an unknown pivot.",
        "hint_1": "When you split at mid, at least one half [left..mid] or [mid..right] is still strictly sorted.",
        "hint_2": "Check which half is sorted via nums[left] <= nums[mid], then test if target lies inside its bounds.",
    },
    {
        "id": "dsa-8",
        "title": "Daily Temperatures (Next Warmer Day)",
        "difficulty": "Medium",
        "topic": "Monotonic Stack",
        "prompt": "For each day, return how many days you must wait until a warmer temperature, or 0 if none.",
        "hint_1": "You need the nearest greater element to the right. Avoid scanning rightwards repeatedly.",
        "hint_2": "Maintain a decreasing monotonic stack of indices; pop while current temp > stack top temp.",
    },
]


class RunPythonArgs(BaseModel):
    code: str = Field(..., min_length=1, max_length=4000)


class DailyDSAArgs(BaseModel):
    topic: str | None = None
    difficulty: str | None = None


BLOCKED_IMPORTS = ("os", "subprocess", "shutil", "socket", "http", "urllib", "pathlib", "ctypes")


def run_python_snippet(args: RunPythonArgs) -> dict[str, Any]:
    """Runs small pure-Python DSA/algorithm snippets in an isolated temp script with a 4s timeout."""
    lowered = args.code.lower()
    for mod in BLOCKED_IMPORTS:
        if f"import {mod}" in lowered or f"from {mod}" in lowered:
            return {
                "ok": False,
                "stdout": "",
                "stderr": f"Blocked restricted module '{mod}' in sandboxed code runner.",
            }

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as tmp:
        tmp.write(args.code)
        tmp_path = Path(tmp.name)

    try:
        proc = subprocess.run(
            [sys.executable, "-I", str(tmp_path)],
            capture_output=True,
            text=True,
            timeout=4,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout[:3000],
            "stderr": proc.stderr[:1500],
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "stdout": "",
            "stderr": "Execution timed out after 4 seconds.",
        }
    finally:
        tmp_path.unlink(missing_ok=True)


def get_daily_dsa(args: DailyDSAArgs) -> dict[str, Any]:
    candidates = DSA_PROBLEMS
    if args.topic:
        filtered = [p for p in candidates if args.topic.lower() in p["topic"].lower()]
        if filtered:
            candidates = filtered
    if args.difficulty:
        filtered = [p for p in candidates if args.difficulty.lower() == p["difficulty"].lower()]
        if filtered:
            candidates = filtered
    return {
        "problem": candidates[0],
        "coaching_rule": "Give Hint 1 first unless the student explicitly asks for Hint 2 or the full solution.",
    }
