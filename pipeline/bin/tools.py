"""Run an external tool, keep its output, and show its error when it fails.

Shared by steps 2-4. When a tool fails, its stderr is printed to our stderr before the step exits,
so the reason reaches the job's log (CloudWatch on AWS Batch) instead of being lost.
"""
import subprocess
import sys


def run_tool(step, cmd, stdout_path=None, stderr_path=None):
    """Run cmd. Save stdout and/or stderr to files when paths are given. On failure, print stderr and exit 1."""
    try:
        done = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit(f"{step}: {cmd[0]} is not installed")
    if stdout_path:
        with open(stdout_path, "w") as f:
            f.write(done.stdout)
    if stderr_path:
        with open(stderr_path, "w") as f:
            f.write(done.stderr)
    if done.returncode != 0:
        print(f"{step}: {cmd[0]} failed with exit status {done.returncode}: {' '.join(cmd)}", file=sys.stderr)
        print(done.stderr.rstrip() or "(no error output)", file=sys.stderr)
        sys.exit(1)
    return done
