"""ServiceNow REST adapter layer.

All ServiceNow-specific HTTP concerns live behind :class:`ServiceNowClient` so
the tool layer stays clean and the whole package is easy to reuse across client
engagements.
"""

from .client import ServiceNowClient, ServiceNowError

__all__ = ["ServiceNowClient", "ServiceNowError"]
