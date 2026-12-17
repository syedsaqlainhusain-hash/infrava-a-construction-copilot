"""Clients for services outside the company: WhatsApp, email, tracing.

Each is off until its credentials are in .env, and says so rather than
failing at import time. Nothing here decides *whether* to send: that is the
approval step's job (rule 3). These modules only deliver what was approved.
"""
