"""Controlled agentic investigation workflow (Phase 6).

The workflow is a fixed LangGraph. Agents can only call read-only tools. Every
step, tool call and finding is persisted. Consequential decisions need a human.
"""
