"""Importing this package registers every agent with the orchestrator."""
from app.agents import (  # noqa: F401
    approval, contacts, crm, discovery, followups, learning, personalization, qualification, replies, research,
    scheduling,
)
