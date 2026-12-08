"""No automatic human-input probe. Must be performed in the actual Desktop context."""

import sys

print(
    "BLOCKED: bare ctx.dispatch_tool('clarify', ...) has no callback in inspected Desktop/gateway path. A separately authorized real Desktop probe and a supported host callback seam are required. No Microsoft action, credential access or UI dispatch was performed."
)
sys.exit(2)
