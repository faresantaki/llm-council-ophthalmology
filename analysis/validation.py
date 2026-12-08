# SPDX-License-Identifier: MIT
"""Validation checks that remain active with Python optimization enabled."""


def require(condition, message):
    if not condition:
        raise ValueError(message)
